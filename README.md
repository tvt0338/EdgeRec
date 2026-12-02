# EdgeRec – Gợi ý phim cá nhân hóa trên thiết bị & Federated Learning

**EdgeRec** là hệ thống gợi ý phim kết hợp **BPR–Matrix Factorization (BPR-MF)** học ngay trên thiết bị, **Federated Learning (Sparse FedAvg)** đồng bộ tri thức phim giữa Web và các máy Android, cùng **Admin Dashboard** kiểm duyệt phim đóng góp từ người dùng.

Vector sở thích người dùng (`userEmbedding`) luôn nằm cục bộ. Máy chủ chỉ nhận catalog, đóng góp phim và bản cập nhật thưa của `itemEmbeddings` / `itemBiases`.

---

## Tính năng

- **Gợi ý trên thiết bị:** BPR-MF cập nhật theo lượt yêu thích và đánh giá 1★–5★; gợi ý phim tương tự bằng Cosine Similarity. Android lưu trong Room; Web lưu `web_state.json`.
- **Federated Learning chạy ngầm:** thiết bị gửi sparse delta qua `/api/fl/submit`, nhận model toàn cục qua `/api/fl/global`. Có thêm mô phỏng đa client Flower (`federated/simulate.py`).
- **TMDB & YouTube:** poster, mô tả tiếng Việt (`vi-VN`, fallback `en-US`), điểm TMDB, trailer YouTube phát trực tuyến. Nút **Xem phim** mở tìm kiếm YouTube `"Phim <tên> <năm>"`.
- **Đóng góp phim & Admin (`/admin`):** tìm TMDB → xác nhận → metadata/poster/trailer → chống trùng → chờ duyệt → Admin thêm vào catalog và warm-start vector BPR-MF.
- **Truy cập ngoài LAN:** `python -m ml.src.serve_ngrok` mở backend `0.0.0.0:7860` kèm tunnel HTTPS; URL ghi vào `ml/data/raw/backend_url.txt` để APK dùng trên 4G/Wi-Fi khác mạng.

---

## Cấu trúc dự án

```text
EdgeRec/
├── android/                 # Kotlin, Jetpack Compose, Room, BPR on-device
├── federated/               # Mô phỏng Flower FedAvg (Python)
├── icon_app/                # Icon Web + launcher Android
├── ml/                      # Pipeline BPR-MF, HTTP server, Admin
│   ├── data/raw/            # MovieLens 1M (tự tải) + TMDB key
│   ├── data/processed/      # Dữ liệu đã tiền xử lý, cache TMDB
│   ├── data/exports/        # movies.json, bpr_mf.json
│   └── src/                 # preprocess, train, evaluate, serve, …
├── reports/                 # Biểu đồ và metrics sau evaluate / FL
└── README.md
```

---

## Công nghệ

| Thành phần | Công nghệ |
|---|---|
| Android | Kotlin, Jetpack Compose, Material 3, Room (`compileSdk 35`, `minSdk 26`, `targetSdk 35`) |
| Gợi ý | Python, PyTorch, NumPy, Pandas, BPR-MF |
| Federated Learning | Flower (`flwr`), Sparse FedAvg |
| Backend | `ThreadingHTTPServer`, SQLite (`edgerec_admin.db`), ngrok |
| Dữ liệu | MovieLens 1M, TMDB API v3 |

---

## Cài đặt & chạy

### 1. Môi trường Python

```powershell
pip install -r ml/requirements.txt
pip install -r federated/requirements.txt
```

- Giải nén **MovieLens 1M** vào `ml/data/raw/ml-1m/` (`ratings.dat`, `movies.dat`, `users.dat`). Xem `ml/data/raw/README.md`.
- Tạo `ml/data/raw/tmdb_api_key.txt` và dán TMDB API Key (file này đã nằm trong `.gitignore`).

### 2. Huấn luyện & xuất mô hình

Từ thư mục gốc `EdgeRec`:

```powershell
python -m ml.src.preprocess
python -m ml.src.train
python -m ml.src.evaluate
python -m ml.src.enrich_metadata
python -m ml.src.export_model
python -m ml.src.download_posters
```

Tùy chọn mô phỏng Flower FedAvg (cần checkpoint `ml/experiments/runs/bpr_mf.pt`):

```powershell
python -m federated.simulate --n-clients 4 --rounds 5
python -m ml.src.export_model --federated
```

Chỉ số và biểu đồ được ghi vào `reports/` (`metrics.json`, `fl_metrics.json`, PNG/PDF).

### 3. Backend (Web + API cho APK)

**Nội bộ (LAN):**

```powershell
python -m ml.src.serve
```

- Web: `http://127.0.0.1:7860`
- Admin: `http://127.0.0.1:7860/admin`

**Công khai (ngrok):**

```powershell
winget install Ngrok.Ngrok
ngrok config add-authtoken <TOKEN>
python -m ml.src.serve_ngrok
```

Script ghi URL `https://...` vào `ml/data/raw/backend_url.txt`.

### 4. Ứng dụng Android

1. Mở thư mục `android/` bằng Android Studio → **Sync Project with Gradle Files** → cài lên máy ảo hoặc điện thoại.
2. Nếu đã chạy `serve_ngrok` trước khi build, URL hiện tại được nhúng vào `BuildConfig.BACKEND_URL`.
3. Khi URL ngrok đổi: tab **Đóng góp** → dán URL mới → **Kết nối máy chủ** (không cần build lại).

---

## Ghi chú dữ liệu & bảo mật

- Không commit MovieLens (`.dat` / `.zip`), TMDB key, `backend_url.txt`, hay thư mục `.agents/` (skill Cursor chỉ dùng local).
- Poster Android nằm trong `android/app/src/main/assets/posters/` sau `download_posters`.
- Catalog demo trong assets sẽ bị ghi đè khi chạy `export_model` trên MovieLens thật.
