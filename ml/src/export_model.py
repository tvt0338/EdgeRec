from __future__ import annotations

import argparse
import json

import pandas as pd
import torch

from ml.src.config import (
    ANDROID_ASSETS,
    ANDROID_MODEL_FILE,
    ANDROID_MOVIES_FILE,
    EXPORTS_DIR,
    EXPORTS_MODEL_FILE,
    EXPORTS_MOVIES_FILE,
    PROCESSED_DIR,
    RUNS_DIR,
    ServeConfig,
    TMDB_CACHE_FILE,
)
from ml.src.enrich_metadata import apply_cache_to_catalog, load_tmdb_cache


def movies_catalog(movies: pd.DataFrame, item_to_idx: dict[str, int]) -> list[dict]:
    rows = []
    for _, m in movies.iterrows():
        mid = int(m["movie_id"])
        if str(mid) not in item_to_idx:
            continue
        title = str(m["title"])
        year = None
        if title.endswith(")") and "(" in title:
            maybe = title[title.rfind("(") + 1 : -1]
            if maybe.isdigit():
                year = int(maybe)
        rows.append(
            {
                "movieId": mid,
                "itemIndex": int(item_to_idx[str(mid)]),
                "title": title,
                "year": year,
                "genres": str(m["genres"]).split("|"),
                "overview": "",
                "posterUrl": "",
                "trailerKey": "",
                "trailerUrl": "",
                "voteAverage": 0.0,
            }
        )
    rows.sort(key=lambda r: r["itemIndex"])
    return rows


def run(*, sync_android: bool | None = None, federated: bool = False) -> None:
    ckpt_path = RUNS_DIR / ("bpr_mf_fed.pt" if federated else "bpr_mf.pt")
    movies_path = PROCESSED_DIR / "movies.csv"
    if not ckpt_path.is_file():
        hint = "python -m federated.simulate" if federated else "python -m ml.src.train"
        print(f"[TODO] Chưa có checkpoint ({ckpt_path}). Chạy trước: {hint}")
        return
    if not movies_path.is_file():
        print("[TODO] Chưa có movies.csv. Preprocess trước.")
        return

    serve_cfg = ServeConfig()
    do_sync_android = serve_cfg.sync_android_assets if sync_android is None else sync_android

    blob = torch.load(ckpt_path, map_location="cpu", weights_only=False)
    maps = blob["maps"]
    sd = blob["state_dict"]
    item_emb = sd["item_emb.weight"].cpu().tolist()
    item_bias = sd["item_bias.weight"].cpu().squeeze(-1).tolist()
    user_emb = sd["user_emb.weight"].cpu().mean(dim=0).tolist()

    payload = {
        "embeddingDim": blob["dim"],
        "nItems": blob["n_items"],
        "itemEmbeddings": item_emb,
        "itemBiases": item_bias,
        "coldStartUserEmbedding": user_emb,
        "learningRate": 0.05,
        "weightDecay": 1.0e-4,
        "notes": "Global item factors from BPR-MF. Local user vector is trained on-device.",
    }

    movies = pd.read_csv(movies_path)
    catalog: dict = {
        "movies": movies_catalog(movies, maps["item_to_idx"]),
        "posterNote": "Poster/overview tạm để trống (chạy python -m ml.src.enrich_metadata để đồng bộ TMDB).",
    }
    cache = load_tmdb_cache(TMDB_CACHE_FILE)
    poster_count = 0
    if cache:
        catalog, poster_count = apply_cache_to_catalog(catalog, cache)

    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    model_text = json.dumps(payload)
    movies_text = json.dumps(catalog, ensure_ascii=False, indent=2)
    EXPORTS_MODEL_FILE.write_text(model_text, encoding="utf-8")
    EXPORTS_MOVIES_FILE.write_text(movies_text, encoding="utf-8")

    if do_sync_android:
        ANDROID_ASSETS.mkdir(parents=True, exist_ok=True)
        ANDROID_MODEL_FILE.parent.mkdir(parents=True, exist_ok=True)
        ANDROID_MODEL_FILE.write_text(model_text, encoding="utf-8")
        ANDROID_MOVIES_FILE.write_text(movies_text, encoding="utf-8")
        dest_msg = f"{EXPORTS_DIR} and Android assets"
    else:
        dest_msg = str(EXPORTS_DIR)

    print(f"Exported model + catalog ({poster_count}/{len(catalog['movies'])} posters) → {dest_msg}.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Export BPR-MF model and movie catalog.")
    parser.add_argument(
        "--federated",
        action="store_true",
        help="Xuất từ checkpoint Federated Learning (bpr_mf_fed.pt).",
    )
    parser.add_argument(
        "--no-android-sync",
        action="store_true",
        help="Chỉ export ra ml/data/exports/, chưa ghi sang android/assets.",
    )
    args = parser.parse_args()
    run(
        sync_android=False if args.no_android_sync else None,
        federated=args.federated,
    )


if __name__ == "__main__":
    main()
