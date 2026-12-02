
from __future__ import annotations

import argparse
import json
import mimetypes
import time
import urllib.error
import urllib.request

from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from ml.src.config import (
    ANDROID_ASSETS,
    ANDROID_MOVIES_FILE,
    EXPORTS_DIR,
    EXPORTS_MOVIES_FILE,
)


POSTERS_DIR = ANDROID_ASSETS / "posters"


def load_catalog() -> dict[str, Any]:
    """Đọc catalog phim đã được enrich metadata."""
    for path in (EXPORTS_MOVIES_FILE, ANDROID_MOVIES_FILE):
        if path.is_file():
            print(f"Đọc catalog: {path}")
            return json.loads(path.read_text(encoding="utf-8"))

    raise FileNotFoundError(
        "Không tìm thấy movies.json. "
        "Hãy chạy python -m ml.src.export_model trước."
    )


def download_one(movie: dict[str, Any], force: bool = False) -> tuple[str, str]:
    """Tải một poster. Trả về movieId và trạng thái."""
    movie_id = str(movie.get("movieId", "")).strip()
    url = str(movie.get("posterUrl") or "").strip()

    if not movie_id or not movie_id.isdigit():
        return movie_id or "unknown", "invalid_movie_id"

    if not url.startswith("https://image.tmdb.org/"):
        return movie_id, "no_valid_poster_url"

    output = POSTERS_DIR / f"{movie_id}.jpg"

    if output.is_file() and output.stat().st_size > 0 and not force:
        return movie_id, "already_exists"

    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "EdgeRec/0.1",
            "Accept": "image/*",
        },
    )

    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                image_data = response.read()

            # Kiểm tra dữ liệu có thực sự là ảnh hay không.
            is_image = (
                image_data.startswith(b"\xff\xd8\xff")  # JPEG
                or image_data.startswith(b"\x89PNG\r\n\x1a\n")  # PNG
                or image_data.startswith(b"RIFF") and image_data[8:12] == b"WEBP"
            )

            if not is_image:
                return movie_id, "invalid_image"

            POSTERS_DIR.mkdir(parents=True, exist_ok=True)

            temp_file = output.with_suffix(".tmp")
            temp_file.write_bytes(image_data)
            temp_file.replace(output)

            return movie_id, "downloaded"

        except (urllib.error.URLError, TimeoutError, OSError):
            if attempt < 2:
                time.sleep(attempt + 1)

    return movie_id, "failed"


def save_catalog(catalog: dict[str, Any]) -> None:
    """Cập nhật catalog để Android dùng poster nội bộ."""
    content = json.dumps(catalog, ensure_ascii=False, indent=2)

    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    ANDROID_ASSETS.mkdir(parents=True, exist_ok=True)

    EXPORTS_MOVIES_FILE.write_text(content, encoding="utf-8")
    ANDROID_MOVIES_FILE.write_text(content, encoding="utf-8")


def run(limit: int | None = None, workers: int = 4, force: bool = False):
    catalog = load_catalog()
    movies = catalog.get("movies") or []

    # Chỉ lấy những phim có URL poster.
    targets = [
        movie for movie in movies
        if str(movie.get("posterUrl") or "").startswith(
            "https://image.tmdb.org/"
        )
    ]

    if limit is not None:
        targets = targets[:limit]

    POSTERS_DIR.mkdir(parents=True, exist_ok=True)

    print(f"Tổng số phim trong catalog: {len(movies)}")
    print(f"Số poster cần xử lý: {len(targets)}")
    print(f"Thư mục lưu ảnh: {POSTERS_DIR}")
    print(f"Số luồng tải: {workers}")
    print("-" * 55)

    stats = {
        "downloaded": 0,
        "already_exists": 0,
        "failed": 0,
        "invalid_image": 0,
        "no_valid_poster_url": 0,
        "invalid_movie_id": 0,
    }

    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [
            executor.submit(download_one, movie, force)
            for movie in targets
        ]

        for index, future in enumerate(as_completed(futures), start=1):
            movie_id, status = future.result()
            stats[status] = stats.get(status, 0) + 1

            if index % 50 == 0 or index == len(futures):
                print(
                    f"Tiến độ: {index}/{len(futures)} | "
                    f"Tải mới: {stats['downloaded']} | "
                    f"Lỗi: {stats['failed']}"
                )

    # Chỉ thay URL bằng đường dẫn nội bộ nếu ảnh đã tải thành công.
    local_count = 0

    for movie in movies:
        movie_id = str(movie.get("movieId", "")).strip()
        local_file = POSTERS_DIR / f"{movie_id}.jpg"

        if local_file.is_file() and local_file.stat().st_size > 0:
            movie["posterUrl"] = f"posters/{movie_id}.jpg"
            local_count += 1

    catalog["posterNote"] = (
        f"Offline posters: {local_count}/{len(movies)} phim có poster nội bộ."
    )

    save_catalog(catalog)

    print("\n========== KẾT QUẢ ==========")
    print(f"Tải mới thành công: {stats['downloaded']}")
    print(f"Đã tồn tại: {stats['already_exists']}")
    print(f"Không có URL poster: {stats['no_valid_poster_url']}")
    print(f"Dữ liệu ảnh không hợp lệ: {stats['invalid_image']}")
    print(f"Lỗi tải: {stats['failed']}")
    print(f"Tổng poster nội bộ: {local_count}/{len(movies)}")
    print(f"Thư mục ảnh: {POSTERS_DIR}")
    print("Đã cập nhật exports/movies.json và Android/movies.json")


def main():
    parser = argparse.ArgumentParser(
        description="Download TMDB posters for EdgeRec."
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Chỉ tải N poster đầu tiên để thử nghiệm.",
    )

    parser.add_argument(
        "--workers",
        type=int,
        default=4,
        help="Số luồng tải đồng thời (mặc định 4).",
    )

    parser.add_argument(
        "--force",
        action="store_true",
        help="Tải lại cả những poster đã tồn tại.",
    )

    args = parser.parse_args()

    if args.limit is not None and args.limit < 0:
        parser.error("--limit phải lớn hơn hoặc bằng 0.")

    if args.workers < 1:
        parser.error("--workers phải lớn hơn hoặc bằng 1.")

    run(
        limit=args.limit,
        workers=args.workers,
        force=args.force,
    )


if __name__ == "__main__":
    main()
