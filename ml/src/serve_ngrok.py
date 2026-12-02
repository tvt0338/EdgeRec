from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from ml.src.config import ML_ROOT, ServeConfig

BACKEND_URL_FILE = ML_ROOT / "data" / "raw" / "backend_url.txt"


def _fetch_ngrok_https_url(timeout_sec: float = 20.0) -> str:
    deadline = time.monotonic() + timeout_sec
    api_url = "http://127.0.0.1:4040/api/tunnels"
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(api_url, timeout=2.0) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                for t in data.get("tunnels") or []:
                    pub = str(t.get("public_url") or "").strip()
                    if pub.startswith("https://"):
                        return pub.rstrip("/")
        except Exception:
            pass
        time.sleep(0.5)
    return ""


def main() -> None:
    cfg = ServeConfig()
    parser = argparse.ArgumentParser(description="Start EdgeRec backend + ngrok public HTTPS tunnel.")
    parser.add_argument("--port", type=int, default=cfg.port)
    args = parser.parse_args()

    ngrok_bin = shutil.which("ngrok")
    if not ngrok_bin:
        print(
            "[Chưa cài ngrok] Không tìm thấy lệnh 'ngrok' trên máy.\n"
            "Cách cài nhanh trên Windows:\n"
            "  1. Chạy: winget install Ngrok.Ngrok   (hoặc tải tại https://ngrok.com/download)\n"
            "  2. Đăng nhập tài khoản ngrok miễn phí và gắn token:\n"
            "     ngrok config add-authtoken <TOKEN_CỦA_BẠN>\n"
            "  3. Chạy lại: python -m ml.src.serve_ngrok",
            flush=True,
        )
        return

    print(f"Đang khởi động EdgeRec server trên cổng {args.port}...", flush=True)
    server_proc = subprocess.Popen(
        [sys.executable, "-m", "ml.src.serve", "--host", "0.0.0.0", "--port", str(args.port)]
    )
    time.sleep(1.5)

    print(f"Đang mở đường dẫn công khai qua ngrok (cổng {args.port})...", flush=True)
    ngrok_proc = subprocess.Popen(
        [ngrok_bin, "http", str(args.port)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.STDOUT,
    )

    try:
        public_url = _fetch_ngrok_https_url(timeout_sec=20.0)
        if not public_url:
            print(
                "[Lưu ý] Chưa lấy được link ngrok tự động.\n"
                "Hãy kiểm tra xem bạn đã chạy 'ngrok config add-authtoken <TOKEN>' chưa,\n"
                "hoặc chạy thủ công ở 2 cửa sổ terminal:\n"
                f"  Terminal 1: python -m ml.src.serve --port {args.port}\n"
                f"  Terminal 2: ngrok http {args.port}",
                flush=True,
            )
        else:
            BACKEND_URL_FILE.parent.mkdir(parents=True, exist_ok=True)
            BACKEND_URL_FILE.write_text(public_url + "\n", encoding="utf-8")
            print("\n" + "=" * 64, flush=True)
            print(f"Đường dẫn công khai (mọi mạng 4G/Wi-Fi): {public_url}", flush=True)
            print(f"Trang quản trị Admin:                   {public_url}/admin", flush=True)
            print(f"Đã lưu tự động vào:                     {BACKEND_URL_FILE}", flush=True)
            print("-" * 64, flush=True)
            print("Để điện thoại dùng qua 4G / mạng bất kỳ:", flush=True)
            print("  • Cách 1 (không cần build lại): Mở app → tab Đóng góp → dán link trên vào ô Địa chỉ máy chủ.", flush=True)
            print("  • Cách 2 (build sẵn vào APK): Build lại APK trong Android Studio (Gradle tự đọc backend_url.txt).", flush=True)
            print("=" * 64 + "\n", flush=True)

        while True:
            if server_proc.poll() is not None:
                print("Server EdgeRec đã dừng.", flush=True)
                break
            if ngrok_proc.poll() is not None:
                print("Tiến trình ngrok đã dừng (kiểm tra authtoken hoặc kết nối mạng).", flush=True)
                break
            time.sleep(1.0)
    except KeyboardInterrupt:
        print("\nĐang tắt EdgeRec server và ngrok...", flush=True)
    finally:
        for p in (ngrok_proc, server_proc):
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=5)
                except Exception:
                    p.kill()


if __name__ == "__main__":
    main()
