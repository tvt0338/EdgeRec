from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ROOT = Path(__file__).resolve().parents[2]
ML_ROOT = ROOT / "ml"
RAW_DIR = ML_ROOT / "data" / "raw" / "ml-1m"
PROCESSED_DIR = ML_ROOT / "data" / "processed"
EXPORTS_DIR = ML_ROOT / "data" / "exports"
RUNS_DIR = ML_ROOT / "experiments" / "runs"
REPORTS_DIR = ROOT / "reports"
ANDROID_ASSETS = ROOT / "android" / "app" / "src" / "main" / "assets"

TMDB_KEY_FILE = ML_ROOT / "data" / "raw" / "tmdb_api_key.txt"
TMDB_CACHE_FILE = PROCESSED_DIR / "tmdb_cache.json"
WEB_STATE_FILE = PROCESSED_DIR / "web_state.json"
ADMIN_DB_FILE = PROCESSED_DIR / "edgerec_admin.db"

EXPORTS_MODEL_FILE = EXPORTS_DIR / "bpr_mf.json"
EXPORTS_MOVIES_FILE = EXPORTS_DIR / "movies.json"
ANDROID_MODEL_FILE = ANDROID_ASSETS / "model" / "bpr_mf.json"
ANDROID_MOVIES_FILE = ANDROID_ASSETS / "movies.json"


@dataclass
class TmdbConfig:
    api_base: str = "https://api.themoviedb.org/3"
    image_base: str = "https://image.tmdb.org/t/p/w500"
    language: str = "vi-VN"
    fallback_language: str = "en-US"
    include_adult: bool = False
    timeout: float = 12.0
    request_delay: float = 0.03
    workers: int = 8
    max_retries: int = 3
    save_every: int = 100


@dataclass
class ServeConfig:
    host: str = "0.0.0.0"
    port: int = 7860
    prefer_exports: bool = True
    sync_android_assets: bool = True


@dataclass
class TrainConfig:
    embedding_dim: int = 64
    lr: float = 0.005
    weight_decay: float = 5e-4
    epochs: int = 40
    patience: int = 6
    batch_size: int = 2048
    neg_per_pos: int = 4
    optimizer: str = "adam"
    seed: int = 42
    k_list: tuple[int, ...] = (5, 10, 20)
    # Validation metric used to pick the best epoch (test is never used here).
    selection_k: int = 10
    min_rating: int = 4
    # Smoke-test only — not for the thesis report.
    synthetic_users: int = 64
    synthetic_items: int = 80
    synthetic_interactions: int = 1200
