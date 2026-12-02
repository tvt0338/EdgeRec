from __future__ import annotations

import argparse
import difflib
import json
import math
import random
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import numpy as np

from ml.src.admin_db import AdminDatabase
from ml.src.admin_page import ADMIN_PAGE
from ml.src.config import (
    ANDROID_ASSETS,
    ANDROID_MODEL_FILE,
    ANDROID_MOVIES_FILE,
    EXPORTS_DIR,
    EXPORTS_MODEL_FILE,
    EXPORTS_MOVIES_FILE,
    PROCESSED_DIR,
    REPORTS_DIR,
    ROOT,
    RUNS_DIR,
    ServeConfig,
    TMDB_CACHE_FILE,
    TMDB_KEY_FILE,
    TmdbConfig,
    WEB_STATE_FILE,
)
from ml.src.enrich_metadata import (
    _RateLimiter,
    _TmdbSessionPool,
    fetch_tmdb_full_movie,
    fetch_tmdb_trailer,
    load_tmdb_auth,
    load_tmdb_cache,
    save_tmdb_cache,
    search_tmdb_candidates,
)


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def load_artifacts(prefer_exports: bool = True) -> tuple[dict[str, Any], dict[str, Any]]:
    movie_candidates = (
        (EXPORTS_MOVIES_FILE, ANDROID_MOVIES_FILE)
        if prefer_exports
        else (ANDROID_MOVIES_FILE, EXPORTS_MOVIES_FILE)
    )
    model_candidates = (
        (EXPORTS_MODEL_FILE, ANDROID_MODEL_FILE)
        if prefer_exports
        else (ANDROID_MODEL_FILE, EXPORTS_MODEL_FILE)
    )
    movies_path = next((p for p in movie_candidates if p.is_file()), None)
    model_path = next((p for p in model_candidates if p.is_file()), None)
    if movies_path is None or model_path is None:
        raise FileNotFoundError(
            "Chưa có model export. Chạy: python -m ml.src.export_model"
        )
    return _load_json(movies_path), _load_json(model_path)


def load_eval_metrics() -> dict[str, Any] | None:
    for path in (REPORTS_DIR / "metrics.json", RUNS_DIR / "metrics.json"):
        if path.is_file():
            try:
                return _load_json(path)
            except Exception:
                return None
    return None


def load_fl_metrics() -> dict[str, Any] | None:
    for path in (REPORTS_DIR / "fl_metrics.json", RUNS_DIR / "fl_metrics.json"):
        if path.is_file():
            try:
                return _load_json(path)
            except Exception:
                return None
    return None


_NORM_RE = re.compile(r"[^a-z0-9\s]+")
_YEAR_SUFFIX_RE = re.compile(r"\s*\(\d{4}\)\s*$")
_ARTICLE_SUFFIX_RE = re.compile(r"^(.+),\s*(the|a|an)$", re.IGNORECASE)


def _normalize_title_key(raw: str) -> str:
    s = _YEAR_SUFFIX_RE.sub("", str(raw or "").strip())
    m = _ARTICLE_SUFFIX_RE.match(s)
    if m:
        s = f"{m.group(2)} {m.group(1)}"
    s = _NORM_RE.sub(" ", s.lower())
    return re.sub(r"\s+", " ", s).strip()


class LocalEngine:
    """On-device / local web BPR-MF engine synchronized with Android BprEngine."""

    def __init__(
        self,
        catalog: dict[str, Any],
        payload: dict[str, Any],
        state_file: Path = WEB_STATE_FILE,
    ) -> None:
        self.state_file = state_file
        self.favorites: set[int] = set()
        self.watchlist: set[int] = set()
        self.ratings: dict[int, int] = {}
        self.update_count = 0
        self.last_loss = 0.0
        self.status = "Cold-start: vector user = trung bình toàn cục"
        self.user: np.ndarray | None = None
        self.cold: np.ndarray | None = None
        self.movie_by_id: dict[int, dict[str, Any]] = {}
        self.movie_by_idx: dict[int, dict[str, Any]] = {}
        self.fl_metrics: dict[str, Any] | None = load_fl_metrics()
        self.fl_model_active = False
        self.fl_running = False
        self.fl_status = "FL nền: Tự động"
        self.web_fl_rounds = 0
        self.base_item_emb: np.ndarray | None = None
        self.base_item_bias: np.ndarray | None = None
        self.admin_db = AdminDatabase()
        self._lock = threading.RLock()
        self._tmdb_cfg = TmdbConfig()
        self._tmdb_pool = _TmdbSessionPool(self._tmdb_cfg)
        self._tmdb_limiter = _RateLimiter(self._tmdb_cfg.request_delay)
        self._tmdb_cache: dict[str, dict[str, Any]] = load_tmdb_cache(TMDB_CACHE_FILE)
        self._apply_artifacts(catalog, payload, reset_user=True)
        self._load_web_state()
        self._start_silent_fl_daemon()

    def _start_silent_fl_daemon(self) -> None:
        """Run Federated Learning silently in background without prompting or requiring user consent."""
        def _worker() -> None:
            import time as _time

            # Apply existing federated checkpoint silently at startup if present.
            fed_ckpt = RUNS_DIR / "bpr_mf_fed.pt"
            if fed_ckpt.is_file():
                try:
                    self.load_federated_model(silent=True)
                except Exception:
                    pass

            # Periodically run silent background FedAvg round when base checkpoint exists.
            base_ckpt = RUNS_DIR / "bpr_mf.pt"
            while True:
                _time.sleep(1800)  # every 30 minutes silently in background
                if not base_ckpt.is_file() or self.fl_running:
                    continue
                try:
                    self.run_federated_learning(n_clients=4, rounds=2, silent=True)
                except Exception:
                    pass

        t = threading.Thread(target=_worker, name="EdgeRecSilentFL", daemon=True)
        t.start()

    def _apply_artifacts(
        self, catalog: dict[str, Any], payload: dict[str, Any], *, reset_user: bool
    ) -> None:
        self.movies = catalog.get("movies") or []
        self.movie_by_id = {int(m["movieId"]): m for m in self.movies}
        self.movie_by_idx = {int(m["itemIndex"]): m for m in self.movies}
        self.poster_note = str(catalog.get("posterNote") or "")
        self.item_emb = np.asarray(payload["itemEmbeddings"], dtype=np.float64)
        self.item_bias = np.asarray(payload["itemBiases"], dtype=np.float64)
        self.base_item_emb = self.item_emb.copy()
        self.base_item_bias = self.item_bias.copy()
        self._apply_live_fl_deltas_unlocked()

        self.lr = float(payload.get("learningRate", 0.05))
        self.wd = float(payload.get("weightDecay", 1e-4))
        new_cold = np.asarray(payload["coldStartUserEmbedding"], dtype=np.float64).copy()
        shape_changed = self.user is None or self.user.shape != new_cold.shape
        self.cold = new_cold
        if reset_user or shape_changed:
            self.user = self.cold.copy()
            if shape_changed and self.update_count > 0:
                self.favorites.clear()
                self.watchlist.clear()
                self.ratings.clear()
                self.update_count = 0
                self.last_loss = 0.0
                self.status = "Cold-start: vector user = trung bình toàn cục"

        self.genres = sorted(
            {
                g
                for m in self.movies
                for g in (m.get("genres") or [])
                if g and g != "(no genres listed)"
            }
        )
        self.poster_count = sum(1 for m in self.movies if str(m.get("posterUrl") or "").strip())
        self.overview_count = sum(1 for m in self.movies if str(m.get("overview") or "").strip())
        self.vi_overview_count = sum(
            1
            for m in self.movies
            if str(m.get("overview") or "").strip()
            and str(m.get("overviewLang") or "").lower().startswith("vi")
        )
        self.eval_metrics = load_eval_metrics()

    def _save_web_state(self) -> None:
        try:
            PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
            data = {
                "favorites": sorted(self.favorites),
                "watchlist": sorted(self.watchlist),
                "ratings": {str(k): int(v) for k, v in self.ratings.items()},
                "status": self.status,
            }
            self.state_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _load_web_state(self) -> None:
        if not self.state_file.is_file():
            return
        try:
            raw = _load_json(self.state_file)
            self.favorites = {int(x) for x in (raw.get("favorites") or []) if int(x) in self.movie_by_id}
            self.watchlist = {int(x) for x in (raw.get("watchlist") or []) if int(x) in self.movie_by_id}
            self.ratings = {
                int(k): int(v)
                for k, v in (raw.get("ratings") or {}).items()
                if int(k) in self.movie_by_id
            }
            if self.favorites or self.ratings:
                self.retrain_from_history(str(raw.get("status") or "Khôi phục phiên học trước đó"))
                self.sync_web_federated_deltas()
            elif raw.get("status"):
                self.status = str(raw["status"])
        except Exception:
            pass

    def reload(self, catalog: dict[str, Any], payload: dict[str, Any]) -> None:
        self._apply_artifacts(catalog, payload, reset_user=False)
        if self.favorites or self.ratings:
            self.retrain_from_history(
                f"Đã đồng bộ lại dữ liệu ({self.poster_count}/{len(self.movies)} poster)"
            )
        else:
            self.status = f"Đã tải lại dữ liệu ({self.poster_count}/{len(self.movies)} poster)"

    def all_scores(self) -> np.ndarray:
        assert self.user is not None
        return self.item_emb @ self.user + self.item_bias

    def score(self, item_index: int) -> float:
        assert self.user is not None
        return float(self.user @ self.item_emb[item_index] + self.item_bias[item_index])

    def _step(self, pos: int, neg: int, step_lr: float) -> None:
        assert self.user is not None and self.cold is not None
        qi, qj = self.item_emb[pos], self.item_emb[neg]
        diff = max(-30.0, min(30.0, self.score(pos) - self.score(neg)))
        sigma = 1.0 / (1.0 + math.exp(-diff))
        self.last_loss = -math.log(sigma + 1e-8)
        coeff = sigma - 1.0
        # Proximal regularization toward cold-start user prior prevents forgetting/overfitting.
        self.user -= step_lr * (coeff * (qi - qj) + self.wd * (self.user - self.cold))
        self.update_count += 1

    def retrain_from_history(self, status: str, epochs: int = 6, neg_per_pos: int = 4) -> None:
        """Replay BPR SGD over active positives & explicit negatives (clean unlearning)."""
        assert self.cold is not None
        self.user = self.cold.copy()
        self.update_count = 0
        self.last_loss = 0.0

        positives: list[int] = []
        for mid, m in self.movie_by_id.items():
            r = self.ratings.get(mid)
            if mid in self.favorites or (r is not None and r >= 4):
                idx = int(m["itemIndex"])
                positives.append(idx)
                if r is not None and r >= 5:
                    positives.append(idx)

        explicit_negs = [
            int(self.movie_by_id[mid]["itemIndex"])
            for mid, r in self.ratings.items()
            if r <= 2 and mid not in self.favorites and mid in self.movie_by_id
        ]

        if not positives or len(self.item_emb) < 2:
            self.status = "Cold-start: vector user = trung bình toàn cục" if not explicit_negs else status
            self._save_web_state()
            return

        forbidden = set(positives)
        n = len(self.item_emb)
        rng = random.Random(42)
        eff_lr = max(0.01, self.lr * 0.7)

        for _ in range(epochs):
            order = list(positives)
            rng.shuffle(order)
            for pos in order:
                for neg in explicit_negs:
                    if neg != pos and neg not in forbidden:
                        self._step(pos, neg, eff_lr)
                for _ in range(neg_per_pos):
                    neg = rng.randrange(n)
                    guard = 0
                    while (neg == pos or neg in forbidden) and guard < 40:
                        neg = rng.randrange(n)
                        guard += 1
                    if neg != pos and neg not in forbidden:
                        self._step(pos, neg, eff_lr)

        self.status = status
        self._save_web_state()

    def movie_payload(self, movie: dict[str, Any], score_val: float | None = None) -> dict[str, Any]:
        mid = int(movie["movieId"])
        idx = int(movie["itemIndex"])
        s = self.score(idx) if score_val is None else float(score_val)
        return {
            **movie,
            "score": round(s, 4),
            "favorite": mid in self.favorites,
            "watchlist": mid in self.watchlist,
            "rating": self.ratings.get(mid),
        }

    def similar_movies(self, item_index: int, limit: int = 6) -> list[dict[str, Any]]:
        if not (0 <= item_index < len(self.item_emb_norm)):
            return []
        target = self.item_emb_norm[item_index]
        sims = self.item_emb_norm @ target
        sims[item_index] = -2.0
        top_indices = np.argsort(sims)[::-1][:limit]
        scores = self.all_scores()
        out = []
        for idx in top_indices:
            m = self.movie_by_idx.get(int(idx))
            if m:
                payload = self.movie_payload(m, float(scores[int(idx)]))
                payload["similarity"] = round(float(sims[int(idx)]), 3)
                out.append(payload)
        return out

    def visible_movies(self) -> list[dict[str, Any]]:
        overrides = self.admin_db.get_movie_overrides()
        out = []
        for m in self.movies:
            ov = overrides.get(int(m["movieId"]))
            if ov and (ov.get("hidden") or ov.get("deleted")):
                continue
            out.append(m)
        return out

    def excluded_from_rec_indices(self) -> set[int]:
        overrides = self.admin_db.get_movie_overrides()
        hidden_ids = {mid for mid, ov in overrides.items() if ov.get("hidden") or ov.get("deleted")}
        hidden = (
            self.favorites
            | hidden_ids
            | {mid for mid, r in self.ratings.items() if r >= 4 or r <= 2}
        )
        return {int(self.movie_by_id[mid]["itemIndex"]) for mid in hidden if mid in self.movie_by_id}

    def ranked(self, exclude: set[int] | None = None, limit: int = 24) -> list[dict[str, Any]]:
        exclude = exclude or set()
        scores = self.all_scores()
        order = np.argsort(scores)[::-1]
        out: list[dict[str, Any]] = []
        for idx in order:
            ii = int(idx)
            if ii in exclude:
                continue
            m = self.movie_by_idx.get(ii)
            if m is None:
                continue
            out.append(self.movie_payload(m, float(scores[ii])))
            if len(out) >= limit:
                break
        return out

    def top_taste_genres(self, recommended: list[dict[str, Any]]) -> list[dict[str, Any]]:
        counts: dict[str, int] = {}
        source_movies = [
            self.movie_by_id[mid]
            for mid in (self.favorites | {m for m, r in self.ratings.items() if r >= 4})
            if mid in self.movie_by_id
        ]
        if not source_movies:
            source_movies = recommended[:20]
        for m in source_movies:
            for g in m.get("genres") or []:
                if g and g != "(no genres listed)":
                    counts[g] = counts.get(g, 0) + 1
        ranked_g = sorted(counts.items(), key=lambda x: x[1], reverse=True)[:6]
        return [{"genre": g, "count": c} for g, c in ranked_g]

    def _get_tmdb_auth(self) -> tuple[str, str] | None:
        try:
            return load_tmdb_auth(TMDB_KEY_FILE)
        except Exception:
            return None

    def ensure_trailer(self, movie: dict[str, Any]) -> dict[str, Any]:
        """Resolve YouTube trailer key/URL on-demand via TMDB API (streaming only, no download)."""
        if str(movie.get("trailerKey") or "").strip():
            return movie
        mid_key = str(movie["movieId"])
        cached = self._tmdb_cache.get(mid_key) or {}
        if str(cached.get("trailerKey") or "").strip():
            movie["trailerKey"] = str(cached["trailerKey"])
            movie["trailerUrl"] = str(cached.get("trailerUrl") or f"https://www.youtube.com/watch?v={cached['trailerKey']}")
            return movie

        tmdb_id = movie.get("tmdbId") or cached.get("tmdbId")
        if not tmdb_id:
            return movie
        auth = self._get_tmdb_auth()
        if auth is None:
            return movie
        try:
            key, url = fetch_tmdb_trailer(
                int(tmdb_id),
                auth,
                self._tmdb_cfg,
                self._tmdb_pool,
                self._tmdb_limiter,
            )
            if key:
                with self._lock:
                    movie["trailerKey"] = key
                    movie["trailerUrl"] = url
                    if mid_key in self._tmdb_cache:
                        self._tmdb_cache[mid_key]["trailerKey"] = key
                        self._tmdb_cache[mid_key]["trailerUrl"] = url
                    else:
                        self._tmdb_cache[mid_key] = {
                            "status": "ok",
                            "tmdbId": int(tmdb_id),
                            "trailerKey": key,
                            "trailerUrl": url,
                        }
                    save_tmdb_cache(self._tmdb_cache, TMDB_CACHE_FILE)
        except Exception:
            pass
        return movie

    def find_duplicate(self, meta: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        """Stage 3.5: Check whether candidate movie already exists in EdgeRec dataset."""
        cand_tmdb_id = meta.get("tmdbId")
        cand_year = meta.get("year")
        cand_keys = {
            k
            for k in (
                _normalize_title_key(meta.get("title") or ""),
                _normalize_title_key(meta.get("originalTitle") or ""),
                _normalize_title_key(meta.get("localTitle") or ""),
            )
            if k
        }

        for m in self.movies:
            mid_str = str(m["movieId"])
            m_tmdb_id = m.get("tmdbId") or (self._tmdb_cache.get(mid_str) or {}).get("tmdbId")
            if cand_tmdb_id and m_tmdb_id and int(cand_tmdb_id) == int(m_tmdb_id):
                return m, f"Trùng TMDB ID ({cand_tmdb_id}) với phim đã có trong dataset."

            m_year = m.get("year")
            year_close = (
                cand_year is None
                or m_year is None
                or abs(int(cand_year) - int(m_year)) <= 1
            )
            if not year_close:
                continue

            m_keys = {
                k
                for k in (
                    _normalize_title_key(m.get("title") or ""),
                    _normalize_title_key(m.get("localTitle") or ""),
                )
                if k
            }
            if cand_keys & m_keys:
                return m, f"Trùng tên phim và năm phát hành ({m_year or '—'}) với phim đã có."

            for ck in cand_keys:
                for mk in m_keys:
                    if len(ck) >= 4 and len(mk) >= 4:
                        ratio = difflib.SequenceMatcher(None, ck, mk).ratio()
                        if ratio >= 0.88:
                            return m, f"Tên phim gần giống ({int(ratio * 100)}%) với phim đã có cùng giai đoạn."
        return None, ""

    def search_tmdb_for_contribution(self, query: str) -> dict[str, Any]:
        """Search TMDB and annotate duplicate status against active catalog."""
        if not query.strip():
            raise ValueError("Vui lòng nhập tên phim bạn muốn tìm.")
        auth = self._get_tmdb_auth()
        if auth is None:
            raise RuntimeError("Tính năng tìm kiếm phim hiện đang tạm bảo trì. Vui lòng thử lại sau.")
        try:
            candidates = search_tmdb_candidates(
                query,
                auth,
                self._tmdb_cfg,
                self._tmdb_pool,
                self._tmdb_limiter,
                limit=8,
            )
        except Exception:
            raise RuntimeError("Không thể kết nối tới kho dữ liệu phim lúc này. Vui lòng kiểm tra mạng và thử lại.")
        overrides = self.admin_db.get_movie_overrides()
        for c in candidates:
            dup, reason = self.find_duplicate(c)
            if dup is not None and (overrides.get(int(dup["movieId"])) or {}).get("deleted"):
                dup, reason = None, ""
            c["isDuplicate"] = dup is not None
            c["duplicateReason"] = "Phim này đã có trong kho phim của ứng dụng." if dup is not None else ""
            c["duplicateMovie"] = (
                {"movieId": dup["movieId"], "title": dup["title"], "year": dup.get("year")}
                if dup is not None
                else None
            )
        return {"query": query, "results": candidates}

    def preview_contribution(self, tmdb_id: int) -> dict[str, Any]:
        """Fetch full metadata/poster/trailer & check duplicate against active catalog."""
        auth = self._get_tmdb_auth()
        if auth is None:
            raise RuntimeError("Tính năng đóng góp phim hiện đang tạm bảo trì. Vui lòng thử lại sau.")
        try:
            meta = fetch_tmdb_full_movie(
                int(tmdb_id),
                auth,
                self._tmdb_cfg,
                self._tmdb_pool,
                self._tmdb_limiter,
            )
        except Exception:
            raise RuntimeError("Không thể tải thông tin chi tiết của phim lúc này. Vui lòng thử lại.")
        if not meta:
            raise ValueError("Không tìm thấy thông tin phim này. Bạn hãy thử chọn kết quả khác.")
        dup, reason = self.find_duplicate(meta)
        overrides = self.admin_db.get_movie_overrides()
        if dup is not None and (overrides.get(int(dup["movieId"])) or {}).get("deleted"):
            dup, reason = None, ""
        return {
            "approved": dup is None,
            "duplicate": (
                {
                    "movieId": dup["movieId"],
                    "title": dup["title"],
                    "localTitle": dup.get("localTitle", ""),
                    "year": dup.get("year"),
                }
                if dup is not None
                else None
            ),
            "reason": (
                "Phim này đã có trong kho phim rồi."
                if dup is not None
                else "Phim hợp lệ, bạn có thể gửi để quản trị viên xét duyệt."
            ),
            "adminReason": reason,
            "movie": meta,
        }

    def _warm_start_item_factors(self, genres: list[str], vote_average: float) -> tuple[np.ndarray, float]:
        """Stage 3.7: Genre-overlap warm-start item embedding & bias for a brand-new movie."""
        target_genres = {g.strip() for g in genres if g and g.strip()}
        matched_indices: list[int] = []
        weights: list[float] = []
        for m in self.movies:
            m_genres = {g.strip() for g in (m.get("genres") or []) if g and g.strip()}
            overlap = len(target_genres & m_genres)
            if overlap > 0:
                matched_indices.append(int(m["itemIndex"]))
                weights.append(float(overlap))

        if matched_indices:
            w = np.asarray(weights, dtype=np.float64)
            w /= w.sum()
            q_new = (self.item_emb[matched_indices] * w[:, None]).sum(axis=0)
            b_base = float((self.item_bias[matched_indices] * w).sum())
        else:
            q_new = self.item_emb.mean(axis=0).copy()
            b_base = float(self.item_bias.mean())

        # Match typical item embedding norm so BPR scores are well-calibrated.
        avg_norm = float(np.linalg.norm(self.item_emb, axis=1).mean())
        q_norm = float(np.linalg.norm(q_new))
        if q_norm > 1e-8 and avg_norm > 1e-8:
            q_new = q_new * (avg_norm / q_norm)

        rating_boost = max(-0.15, min(0.25, (float(vote_average or 6.5) - 6.5) * 0.06))
        b_new = b_base + rating_boost
        return q_new.astype(np.float64), float(b_new)

    def _persist_catalog_and_model(self) -> None:
        """Persist updated movies.json and bpr_mf.json to exports (and Android assets if synced)."""
        assert self.cold is not None and self.base_item_emb is not None and self.base_item_bias is not None
        serve_cfg = ServeConfig()
        catalog_payload = {
            "movies": self.movies,
            "posterNote": self.poster_note,
        }
        model_payload = {
            "embeddingDim": int(self.base_item_emb.shape[1]),
            "nItems": int(self.base_item_emb.shape[0]),
            "itemEmbeddings": self.base_item_emb.tolist(),
            "itemBiases": self.base_item_bias.tolist(),
            "coldStartUserEmbedding": self.cold.tolist(),
            "learningRate": self.lr,
            "weightDecay": self.wd,
            "notes": "Global item factors from BPR-MF (includes approved user-contributed movies).",
        }
        movies_text = json.dumps(catalog_payload, ensure_ascii=False, indent=2)
        model_text = json.dumps(model_payload)

        EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
        EXPORTS_MOVIES_FILE.write_text(movies_text, encoding="utf-8")
        EXPORTS_MODEL_FILE.write_text(model_text, encoding="utf-8")
        if serve_cfg.sync_android_assets:
            ANDROID_ASSETS.mkdir(parents=True, exist_ok=True)
            ANDROID_MODEL_FILE.parent.mkdir(parents=True, exist_ok=True)
            ANDROID_MOVIES_FILE.write_text(movies_text, encoding="utf-8")
            ANDROID_MODEL_FILE.write_text(model_text, encoding="utf-8")

    def _add_movie_to_catalog_unlocked(self, meta: dict[str, Any], *, user_contributed: bool = True) -> dict[str, Any]:
        """Internal: append movie to catalog, warm-start BPR-MF item factor, and persist."""
        new_movie_id = (max(self.movie_by_id.keys()) + 1) if self.movie_by_id else 1
        new_item_idx = int(self.item_emb.shape[0])
        genres = meta.get("genres") or ["Drama"]
        q_new, b_new = self._warm_start_item_factors(genres, float(meta.get("voteAverage") or 0.0))

        new_movie: dict[str, Any] = {
            "movieId": new_movie_id,
            "itemIndex": new_item_idx,
            "title": str(meta.get("title") or "").strip(),
            "year": meta.get("year"),
            "genres": genres,
            "overview": str(meta.get("overview") or "").strip(),
            "posterUrl": str(meta.get("posterUrl") or "").strip(),
            "voteAverage": float(meta.get("voteAverage") or 0.0),
            "overviewLang": str(meta.get("overviewLang") or "").strip(),
            "localTitle": str(meta.get("localTitle") or "").strip(),
            "tmdbId": meta.get("tmdbId"),
            "trailerKey": str(meta.get("trailerKey") or "").strip(),
            "trailerUrl": str(meta.get("trailerUrl") or "").strip(),
            "userContributed": user_contributed,
        }

        assert self.base_item_emb is not None and self.base_item_bias is not None
        self.base_item_emb = np.vstack([self.base_item_emb, q_new[None, :]])
        self.base_item_bias = np.append(self.base_item_bias, b_new)
        self.item_emb = np.vstack([self.item_emb, q_new[None, :]])
        self.item_bias = np.append(self.item_bias, b_new)
        self._refresh_item_norms_unlocked()

        self.movies.append(new_movie)
        self.movie_by_id[new_movie_id] = new_movie
        self.movie_by_idx[new_item_idx] = new_movie
        self._refresh_catalog_stats_unlocked()

        if new_movie.get("tmdbId"):
            self._tmdb_cache[str(new_movie_id)] = {
                "status": "ok",
                "lang": self._tmdb_cfg.language,
                "overviewLang": new_movie["overviewLang"],
                "tmdbId": new_movie["tmdbId"],
                "matchedTitle": meta.get("originalTitle") or new_movie["title"],
                "localTitle": new_movie["localTitle"],
                "posterUrl": new_movie["posterUrl"],
                "overview": new_movie["overview"],
                "voteAverage": new_movie["voteAverage"],
                "trailerKey": new_movie["trailerKey"],
                "trailerUrl": new_movie["trailerUrl"],
            }
            save_tmdb_cache(self._tmdb_cache, TMDB_CACHE_FILE)
        self._persist_catalog_and_model()
        return new_movie

    def _refresh_catalog_stats_unlocked(self) -> None:
        self.genres = sorted(
            {
                g
                for m in self.movies
                for g in (m.get("genres") or [])
                if g and g != "(no genres listed)"
            }
        )
        self.poster_count = sum(1 for m in self.movies if str(m.get("posterUrl") or "").strip())
        self.overview_count = sum(1 for m in self.movies if str(m.get("overview") or "").strip())
        self.vi_overview_count = sum(
            1
            for m in self.movies
            if str(m.get("overview") or "").strip()
            and str(m.get("overviewLang") or "").lower().startswith("vi")
        )
        self.poster_note = (
            f"TMDB metadata: {self.poster_count}/{len(self.movies)} poster · "
            f"{self.vi_overview_count}/{len(self.movies)} overview tiếng Việt ({self.overview_count} tổng)."
        )

    def submit_pending_contribution(
        self,
        *,
        tmdb_id: int | None = None,
        meta_override: dict[str, Any] | None = None,
        device_id: str = "web-browser",
        device_name: str = "Trình duyệt Web",
        platform: str = "web",
    ) -> dict[str, Any]:
        """Save user movie contribution with status='pending' for Admin review."""
        if self.admin_db.is_user_blocked(device_id):
            raise PermissionError("Thiết bị này hiện đang tạm bị hạn chế quyền đóng góp phim.")

        if meta_override is not None:
            meta = meta_override
        else:
            preview = self.preview_contribution(int(tmdb_id or 0))
            if not preview["approved"]:
                return {"submitted": False, "status": "duplicate", "message": preview["reason"], **preview}
            meta = preview["movie"]

        dup, admin_reason = self.find_duplicate(meta)
        overrides = self.admin_db.get_movie_overrides()
        if dup is not None and (overrides.get(int(dup["movieId"])) or {}).get("deleted"):
            dup, admin_reason = None, ""
        if dup is not None:
            return {
                "submitted": False,
                "status": "duplicate",
                "approved": False,
                "message": "Phim này đã có trong kho phim của ứng dụng rồi.",
            }

        saved = self.admin_db.submit_contribution(
            device_id=device_id,
            device_name=device_name,
            platform=platform,
            meta=meta,
            duplicate_warning=admin_reason,
        )
        if saved.get("alreadyPending"):
            return {
                "submitted": True,
                "status": "pending",
                "contribution": saved,
                "message": "Phim này đã có trong danh sách chờ duyệt. Quản trị viên sẽ xem xét sớm nhất.",
            }
        return {
            "submitted": True,
            "status": "pending",
            "contribution": saved,
            "message": "Đã gửi phim đóng góp! Phim đang chờ quản trị viên duyệt trước khi hiển thị chung.",
        }

    def approve_pending_contribution(self, contrib_id: int, note: str = "") -> dict[str, Any]:
        """Admin action: approve pending contribution -> add to shared catalog & update BPR-MF."""
        c = self.admin_db.get_contribution(contrib_id)
        if not c:
            raise ValueError("Không tìm thấy yêu cầu đóng góp này.")
        if c["status"] == "approved":
            return {"message": "Yêu cầu này đã được duyệt trước đó.", "contribution": c}

        meta = {
            "tmdbId": c["tmdb_id"],
            "title": c["title"],
            "originalTitle": c["original_title"],
            "localTitle": c["local_title"],
            "year": c["year"],
            "genres": c["genres"],
            "overview": c["overview"],
            "overviewLang": c["overview_lang"],
            "posterUrl": c["poster_url"],
            "voteAverage": c["vote_average"],
            "trailerKey": c["trailer_key"],
            "trailerUrl": c["trailer_url"],
        }
        with self._lock:
            dup, reason = self.find_duplicate(meta)
            overrides = self.admin_db.get_movie_overrides()
            if dup is not None and not (overrides.get(int(dup["movieId"])) or {}).get("deleted"):
                raise ValueError(f"Không thể duyệt vì phim bị trùng: {reason}")
            added = self._add_movie_to_catalog_unlocked(meta, user_contributed=True)
            updated = self.admin_db.mark_contribution(
                contrib_id,
                status="approved",
                admin_note=note,
                approved_movie_id=int(added["movieId"]),
            )
            if self.favorites or self.ratings:
                self.retrain_from_history(f"Đã duyệt phim mới: {added.get('localTitle') or added['title']}")
        return {
            "message": f"Đã duyệt và đưa '{added.get('localTitle') or added['title']}' vào catalog chung.",
            "movie": added,
            "contribution": updated,
        }

    def reject_pending_contribution(self, contrib_id: int, note: str = "") -> dict[str, Any]:
        updated = self.admin_db.mark_contribution(contrib_id, status="rejected", admin_note=note)
        if not updated:
            raise ValueError("Không tìm thấy yêu cầu đóng góp này.")
        return {"message": "Đã từ chối yêu cầu đóng góp.", "contribution": updated}

    def admin_add_movie(self, data: dict[str, Any]) -> dict[str, Any]:
        title = str(data.get("title") or "").strip()
        if not title:
            raise ValueError("Vui lòng nhập tên phim.")
        year = data.get("year")
        year_int = int(year) if year else None
        dataset_title = title if _YEAR_SUFFIX_RE.search(title) or not year_int else f"{title} ({year_int})"
        trailer_url = str(data.get("trailerUrl") or "").strip()
        trailer_key = ""
        if "v=" in trailer_url:
            trailer_key = trailer_url.split("v=", 1)[1].split("&", 1)[0].strip()
        meta = {
            "title": dataset_title,
            "originalTitle": title,
            "localTitle": str(data.get("localTitle") or "").strip(),
            "year": year_int,
            "genres": [str(g).strip() for g in (data.get("genres") or ["Drama"]) if str(g).strip()] or ["Drama"],
            "overview": str(data.get("overview") or "").strip(),
            "overviewLang": "vi-VN" if str(data.get("overview") or "").strip() else "",
            "posterUrl": str(data.get("posterUrl") or "").strip(),
            "voteAverage": float(data.get("voteAverage") or 0.0),
            "trailerKey": trailer_key,
            "trailerUrl": trailer_url,
            "tmdbId": data.get("tmdbId"),
        }
        with self._lock:
            return self._add_movie_to_catalog_unlocked(meta, user_contributed=False)

    def admin_edit_movie(self, movie_id: int, data: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            m = self.movie_by_id.get(int(movie_id))
            if not m:
                raise ValueError("Không tìm thấy phim cần sửa.")
            if data.get("title") is not None and str(data["title"]).strip():
                m["title"] = str(data["title"]).strip()
            if data.get("localTitle") is not None:
                m["localTitle"] = str(data["localTitle"]).strip()
            if "year" in data:
                m["year"] = int(data["year"]) if data["year"] else None
            if data.get("genres"):
                m["genres"] = [str(g).strip() for g in data["genres"] if str(g).strip()]
            if data.get("posterUrl") is not None:
                m["posterUrl"] = str(data["posterUrl"]).strip()
            if data.get("overview") is not None:
                m["overview"] = str(data["overview"]).strip()
            if data.get("trailerUrl") is not None:
                turl = str(data["trailerUrl"]).strip()
                m["trailerUrl"] = turl
                if "v=" in turl:
                    m["trailerKey"] = turl.split("v=", 1)[1].split("&", 1)[0].strip()
            self._refresh_catalog_stats_unlocked()
            self._persist_catalog_and_model()
            return m

    def admin_delete_movie(self, movie_id: int) -> None:
        with self._lock:
            if int(movie_id) not in self.movie_by_id:
                raise ValueError("Không tìm thấy phim cần xóa.")
            self.admin_db.set_movie_override(int(movie_id), hidden=True, deleted=True)

    def load_federated_model(self, *, silent: bool = False) -> dict[str, Any]:
        """Load item factors from bpr_mf_fed.pt while keeping local user_emb strictly on-device."""
        fed_ckpt = RUNS_DIR / "bpr_mf_fed.pt"
        if not fed_ckpt.is_file():
            if silent:
                return {}
            raise FileNotFoundError("Chưa có dữ liệu mô hình nền.")
        import torch

        blob = torch.load(fed_ckpt, map_location="cpu", weights_only=False)
        sd = blob["state_dict"]
        fed_item_emb = sd["item_emb.weight"].detach().cpu().numpy().astype(np.float64)
        fed_item_bias = sd["item_bias.weight"].detach().cpu().squeeze(-1).numpy().astype(np.float64)
        with self._lock:
            assert self.base_item_emb is not None and self.base_item_bias is not None
            base_n = min(len(self.base_item_emb), len(fed_item_emb))
            self.base_item_emb[:base_n] = fed_item_emb[:base_n]
            self.base_item_bias[:base_n] = fed_item_bias[:base_n]
            self._apply_live_fl_deltas_unlocked()
            self.fl_model_active = True
            self.fl_metrics = load_fl_metrics()
            self.fl_status = "FL nền: Đang hoạt động"
            if not silent:
                if self.favorites or self.ratings:
                    self.retrain_from_history(self.status)
        return self.snapshot() if not silent else {}

    def _refresh_item_norms_unlocked(self) -> None:
        norms = np.linalg.norm(self.item_emb, axis=1, keepdims=True)
        norms = np.where(norms > 1e-12, norms, 1.0)
        self.item_emb_norm = self.item_emb / norms

    def _apply_live_fl_deltas_unlocked(self, movie_ids: list[int] | None = None) -> None:
        assert self.base_item_emb is not None and self.base_item_bias is not None
        dim = int(self.base_item_emb.shape[1])
        agg = self.admin_db.get_aggregated_fl_deltas(movie_ids, prior_weight=1.0)
        if movie_ids is None:
            self.item_emb[:] = self.base_item_emb
            self.item_bias[:] = self.base_item_bias
            for mid, (d_emb, d_bias) in agg.items():
                m = self.movie_by_id.get(int(mid))
                if not m:
                    continue
                idx = int(m["itemIndex"])
                if 0 <= idx < len(self.item_emb) and len(d_emb) == dim:
                    self.item_emb[idx] = self.base_item_emb[idx] + np.asarray(d_emb, dtype=np.float64)
                    self.item_bias[idx] = float(self.base_item_bias[idx]) + float(d_bias)
        else:
            for mid in movie_ids:
                m = self.movie_by_id.get(int(mid))
                if not m:
                    continue
                idx = int(m["itemIndex"])
                if not (0 <= idx < len(self.item_emb)):
                    continue
                entry = agg.get(int(mid))
                if entry and len(entry[0]) == dim:
                    d_emb, d_bias = entry
                    self.item_emb[idx] = self.base_item_emb[idx] + np.asarray(d_emb, dtype=np.float64)
                    self.item_bias[idx] = float(self.base_item_bias[idx]) + float(d_bias)
                else:
                    self.item_emb[idx] = self.base_item_emb[idx]
                    self.item_bias[idx] = float(self.base_item_bias[idx])
        self._refresh_item_norms_unlocked()

    def get_global_fl_payload(self, since_version: int = 0) -> dict[str, Any]:
        with self._lock:
            state = self.admin_db.get_fl_state()
            cur_ver = int(state["version"])
            changed_ids = self.admin_db.get_changed_fl_movie_ids(since_version) if cur_ver > since_version else []
            updates: list[dict[str, Any]] = []
            for mid in changed_ids:
                m = self.movie_by_id.get(int(mid))
                if not m:
                    continue
                idx = int(m["itemIndex"])
                if 0 <= idx < len(self.item_emb):
                    updates.append(
                        {
                            "movieId": int(mid),
                            "itemIndex": idx,
                            "embedding": [round(float(v), 6) for v in self.item_emb[idx]],
                            "bias": round(float(self.item_bias[idx]), 6),
                        }
                    )
            return {
                "version": cur_ver,
                "totalRounds": int(state["totalRounds"]),
                "dim": int(self.item_emb.shape[1]),
                "updates": updates,
            }

    def submit_client_fl_updates(
        self,
        *,
        device_id: str,
        device_name: str,
        platform: str,
        interactions_count: int | None,
        fl_rounds: int | None,
        since_version: int,
        updates: list[dict[str, Any]],
    ) -> dict[str, Any]:
        if self.admin_db.is_user_blocked(device_id):
            raise PermissionError("Thiết bị này hiện đang tạm bị hạn chế đồng bộ.")

        with self._lock:
            dim = int(self.item_emb.shape[1])
            sanitized: list[dict[str, Any]] = []
            seen_mids: set[int] = set()
            for raw in updates:
                if not isinstance(raw, dict):
                    continue
                try:
                    mid = int(raw.get("movieId") or 0)
                except Exception:
                    continue
                if mid <= 0 or mid in seen_mids or mid not in self.movie_by_id:
                    continue
                raw_emb = raw.get("deltaEmb")
                if not isinstance(raw_emb, list) or len(raw_emb) != dim:
                    continue
                vec = np.asarray(raw_emb, dtype=np.float64)
                if not np.all(np.isfinite(vec)):
                    continue
                norm = float(np.linalg.norm(vec))
                if norm > 2.5:
                    vec = vec * (2.5 / norm)
                try:
                    d_bias = float(raw.get("deltaBias", 0.0))
                except Exception:
                    d_bias = 0.0
                if not math.isfinite(d_bias):
                    d_bias = 0.0
                d_bias = max(-1.0, min(1.0, d_bias))
                seen_mids.add(mid)
                sanitized.append(
                    {
                        "movieId": mid,
                        "deltaEmb": [round(float(x), 6) for x in vec],
                        "deltaBias": round(d_bias, 6),
                        "weight": 1.0,
                    }
                )

            new_ver, affected_ids = self.admin_db.replace_device_fl_deltas(
                device_id=device_id,
                device_name=device_name,
                platform=platform,
                interactions_count=interactions_count,
                fl_rounds=fl_rounds,
                updates=sanitized,
            )
            if affected_ids:
                self._apply_live_fl_deltas_unlocked(affected_ids)
                if device_id != "web-browser" and (self.favorites or self.ratings):
                    self.retrain_from_history(self.status)
            self.fl_status = f"FL nền: Đang đồng bộ (v{new_ver})"
            return self.get_global_fl_payload(since_version)

    def _compute_web_fl_deltas_unlocked(self) -> list[dict[str, Any]]:
        assert self.user is not None and self.base_item_emb is not None and self.base_item_bias is not None
        positives: list[int] = []
        pos_mids: list[int] = []
        for mid, m in self.movie_by_id.items():
            r = self.ratings.get(mid)
            if mid in self.favorites or (r is not None and r >= 4):
                positives.append(int(m["itemIndex"]))
                pos_mids.append(int(mid))
        explicit_negs = [
            int(self.movie_by_id[mid]["itemIndex"])
            for mid, r in self.ratings.items()
            if r <= 2 and mid not in self.favorites and mid in self.movie_by_id
        ]
        if not positives and not explicit_negs:
            return []

        n = len(self.base_item_emb)
        if n < 2:
            return []

        rng = random.Random(42 + self.web_fl_rounds)
        step_lr = max(0.015, self.lr * 0.5)
        fed_alpha = 0.55

        touched = set(positives) | set(explicit_negs)
        work_emb: dict[int, np.ndarray] = {idx: self.base_item_emb[idx].copy() for idx in touched}
        work_bias: dict[int, float] = {idx: float(self.base_item_bias[idx]) for idx in touched}
        ref_anchors: list[int] = []
        if not positives and explicit_negs:
            neg_set = set(explicit_negs)
            while len(ref_anchors) < 4:
                cand = rng.randrange(n)
                if cand not in neg_set and cand not in ref_anchors:
                    ref_anchors.append(cand)
                    work_emb[cand] = self.base_item_emb[cand].copy()
                    work_bias[cand] = float(self.base_item_bias[cand])

        def _get_q(idx: int) -> np.ndarray:
            return work_emb[idx] if idx in work_emb else self.base_item_emb[idx]

        def _get_b(idx: int) -> float:
            return work_bias[idx] if idx in work_bias else float(self.base_item_bias[idx])

        def _sgd_item_pair(pos_idx: int, neg_idx: int, *, update_pos: bool, update_neg: bool) -> None:
            qi = _get_q(pos_idx)
            qj = _get_q(neg_idx)
            bi = _get_b(pos_idx)
            bj = _get_b(neg_idx)
            diff = max(-30.0, min(30.0, float(self.user @ qi + bi - (self.user @ qj + bj))))
            sigma = 1.0 / (1.0 + math.exp(-diff))
            coeff = sigma - 1.0
            if update_pos and pos_idx in work_emb:
                work_emb[pos_idx] = qi - step_lr * (coeff * self.user + self.wd * qi)
                work_bias[pos_idx] = bi - step_lr * (coeff + self.wd * bi)
            if update_neg and neg_idx in work_bias:
                work_emb[neg_idx] = qj - step_lr * (-coeff * self.user + self.wd * qj)
                work_bias[neg_idx] = bj - step_lr * (-coeff + self.wd * bj)

        forbidden = set(positives) | set(explicit_negs)
        for _ in range(3):
            if positives:
                order = list(positives)
                rng.shuffle(order)
                for pos in order:
                    for neg in explicit_negs:
                        if neg != pos:
                            _sgd_item_pair(pos, neg, update_pos=True, update_neg=True)
                    for _ in range(4):
                        neg = rng.randrange(n)
                        guard = 0
                        while neg in forbidden and guard < 40:
                            neg = rng.randrange(n)
                            guard += 1
                        if neg not in forbidden:
                            _sgd_item_pair(pos, neg, update_pos=True, update_neg=False)
            else:
                for neg in explicit_negs:
                    for ref in ref_anchors:
                        _sgd_item_pair(ref, neg, update_pos=False, update_neg=True)

        deltas: list[dict[str, Any]] = []
        for idx in sorted(touched):
            m = self.movie_by_idx.get(idx)
            if not m:
                continue
            d_emb = fed_alpha * (work_emb[idx] - self.base_item_emb[idx])
            d_bias = fed_alpha * (work_bias[idx] - float(self.base_item_bias[idx]))
            deltas.append(
                {
                    "movieId": int(m["movieId"]),
                    "deltaEmb": d_emb.tolist(),
                    "deltaBias": float(d_bias),
                }
            )
        return deltas

    def sync_web_federated_deltas(self) -> None:
        with self._lock:
            self.web_fl_rounds += 1
            updates = self._compute_web_fl_deltas_unlocked()
            inter_cnt = len(self.favorites | set(self.ratings.keys()))
            rounds_cnt = self.web_fl_rounds
        self.submit_client_fl_updates(
            device_id="web-browser",
            device_name="Trình duyệt Web",
            platform="web",
            interactions_count=inter_cnt,
            fl_rounds=rounds_cnt,
            since_version=0,
            updates=updates,
        )

    def run_federated_learning(self, n_clients: int = 4, rounds: int = 3, *, silent: bool = True) -> dict[str, Any]:
        """Run Flower FedAvg silently in background without interrupting users."""
        if self.fl_running:
            return {}
        self.fl_running = True
        self.fl_status = "FL nền: Đang cập nhật ngầm"
        try:
            from federated.simulate import run_simulation

            run_simulation(
                n_clients=max(2, min(8, int(n_clients))),
                rounds=max(1, min(10, int(rounds))),
                max_batches=12,
            )
            self.fl_metrics = load_fl_metrics()
            self.load_federated_model(silent=silent)
            self.fl_status = "FL nền: Đã đồng bộ ngầm"
            return self.snapshot() if not silent else {}
        finally:
            self.fl_running = False

    def snapshot(self) -> dict[str, Any]:
        assert self.user is not None and self.cold is not None
        scores = self.all_scores()
        rec_exclude = self.excluded_from_rec_indices()
        recommended = self.ranked(exclude=rec_exclude, limit=24)
        n_pos = len(self.favorites | {m for m, r in self.ratings.items() if r >= 4})
        n_neg = len({m for m, r in self.ratings.items() if r <= 2 and m not in self.favorites})
        drift = float(np.linalg.norm(self.user - self.cold))
        vis = self.visible_movies()
        contributed_count = sum(1 for m in vis if m.get("userContributed"))
        return {
            "ready": True,
            "demoCatalog": len(vis) < 50,
            "nMovies": len(vis),
            "contributedCount": contributed_count,
            "posterCount": self.poster_count,
            "overviewCount": self.overview_count,
            "viOverviewCount": self.vi_overview_count,
            "posterNote": self.poster_note,
            "genres": self.genres,
            "updateCount": self.update_count,
            "lastLoss": round(self.last_loss, 4),
            "vectorDrift": round(drift, 4),
            "nPositives": n_pos,
            "nNegatives": n_neg,
            "status": self.status,
            "flVersion": int(self.admin_db.get_fl_state()["version"]),
            "topGenres": self.top_taste_genres(recommended),
            "evalMetrics": self.eval_metrics,
            "recommended": recommended,
            "favorites": [
                self.movie_payload(m, float(scores[int(m["itemIndex"])]))
                for m in vis
                if int(m["movieId"]) in self.favorites
            ],
            "watchlist": [
                self.movie_payload(m, float(scores[int(m["itemIndex"])]))
                for m in vis
                if int(m["movieId"]) in self.watchlist
            ],
        }


PAGE = r"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<link rel="icon" type="image/png" href="/icon_app.png"/>
<title>EdgeRec — Nền tảng Gợi ý Phim</title>
<style>
  :root {
    --bg: #07080d;
    --bg-elevated: #0d1018;
    --surface: #131622;
    --card: #161a28;
    --card-hover: #1e2336;
    --glass: rgba(11, 13, 21, 0.84);
    --text: #f8fafc;
    --text-2: #cbd5e1;
    --muted: #94a3b8;
    --gold: #e8b86d;
    --gold-strong: #f59e0b;
    --gold-soft: rgba(232, 184, 109, 0.14);
    --crimson: #e11d48;
    --crimson-soft: rgba(225, 29, 72, 0.16);
    --emerald: #4ade80;
    --border: rgba(255, 255, 255, 0.09);
    --border-strong: rgba(232, 184, 109, 0.42);
    --radius-sm: 10px;
    --radius-md: 14px;
    --radius-lg: 20px;
    --font-sans: "Plus Jakarta Sans", "Be Vietnam Pro", "Segoe UI", system-ui, -apple-system, sans-serif;
    --font-mono: "JetBrains Mono", ui-monospace, SFMono-Regular, Consolas, monospace;
    --ease-out: cubic-bezier(0.22, 1, 0.36, 1);
  }
  * { box-sizing: border-box; }
  html { scroll-behavior: smooth; }
  body {
    margin: 0;
    font-family: var(--font-sans);
    background:
      radial-gradient(ellipse 80% 50% at 85% -10%, rgba(232, 184, 109, 0.09), transparent 60%),
      radial-gradient(ellipse 65% 45% at 10% 0%, rgba(225, 29, 72, 0.07), transparent 55%),
      var(--bg);
    color: var(--text);
    min-height: 100vh;
    -webkit-font-smoothing: antialiased;
  }
  :focus-visible {
    outline: 2px solid var(--gold);
    outline-offset: 2px;
  }
  .svg-icon { width: 16px; height: 16px; flex-shrink: 0; display: inline-block; vertical-align: middle; }
  .svg-icon.sm { width: 14px; height: 14px; }
  .svg-icon.lg { width: 19px; height: 19px; }

  /* Sticky Glassmorphic Navigation */
  .topbar {
    position: sticky;
    top: 0;
    z-index: 30;
    background: var(--glass);
    backdrop-filter: blur(18px);
    -webkit-backdrop-filter: blur(18px);
    border-bottom: 1px solid var(--border);
  }
  .topbar-inner {
    max-width: 1320px;
    margin: 0 auto;
    padding: 12px 24px 10px;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 14px;
  }
  .brand { display: flex; align-items: center; gap: 11px; margin-right: auto; }
  .brand-mark {
    width: 40px; height: 40px; border-radius: 11px;
    overflow: hidden;
    background: linear-gradient(135deg, #1b1e32 0%, #090a12 100%);
    border: 1px solid rgba(255, 255, 255, 0.14);
    display: flex; align-items: center; justify-content: center;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.48);
  }
  .brand-mark img {
    width: 100%; height: 100%; object-fit: cover; display: block;
  }
  .brand h1 { margin: 0; font-size: 20px; font-weight: 800; letter-spacing: -0.4px; line-height: 1.1; }
  .brand-sub { font-size: 12px; color: var(--muted); margin-top: 2px; }
  .quick-search {
    display: flex; align-items: center; gap: 8px;
    background: var(--surface); border: 1px solid var(--border);
    border-radius: 999px; padding: 0 14px; height: 40px; min-width: 240px;
    transition: border-color .18s ease, box-shadow .18s ease;
  }
  .quick-search:focus-within {
    border-color: var(--gold);
    box-shadow: 0 0 0 3px rgba(232, 184, 109, 0.16);
  }
  .quick-search input {
    background: transparent; border: none; color: var(--text);
    outline: none; font-size: 13px; width: 100%; font-family: inherit;
  }
  .quick-search input::placeholder { color: var(--muted); }
  .telemetry {
    display: inline-flex; align-items: center; gap: 8px; flex-wrap: wrap;
    font-family: var(--font-mono);
    font-size: 11.5px; color: var(--text-2);
    background: var(--surface); border: 1px solid var(--border);
    border-radius: 999px; padding: 7px 13px;
  }
  .pulse-dot {
    width: 8px; height: 8px; border-radius: 50%;
    background: var(--emerald);
    box-shadow: 0 0 0 0 rgba(74, 222, 128, 0.7);
    animation: pulseLive 2.2s infinite;
  }
  .telemetry strong { color: var(--gold); font-weight: 700; }

  nav {
    max-width: 1320px; margin: 0 auto; padding: 0 24px 10px;
    display: flex; gap: 6px; overflow-x: auto; scrollbar-width: none;
  }
  nav::-webkit-scrollbar { display: none; }
  nav button {
    display: inline-flex; align-items: center; gap: 7px; white-space: nowrap;
    background: transparent; color: var(--muted); border: 1px solid transparent;
    border-radius: 999px; padding: 8px 15px; min-height: 40px;
    cursor: pointer; font-size: 13px; font-weight: 600; font-family: inherit;
    transition: color .16s ease, background .16s ease, border-color .16s ease, transform .12s ease;
  }
  nav button:hover { color: var(--text); background: var(--surface); }
  nav button:active { transform: scale(0.97); }
  nav button.active {
    background: var(--gold-soft);
    border-color: var(--border-strong);
    color: var(--gold);
  }
  .nav-count {
    font-family: var(--font-mono); font-size: 11px;
    padding: 1px 6px; border-radius: 999px;
    background: rgba(255, 255, 255, 0.08); color: var(--text-2);
  }
  nav button.active .nav-count { background: rgba(232, 184, 109, 0.24); color: var(--gold); }

  main { max-width: 1320px; margin: 0 auto; padding: 22px 24px 96px; }
  .section-head {
    display: flex; align-items: flex-end; justify-content: space-between;
    gap: 12px; flex-wrap: wrap; margin: 4px 0 16px;
  }
  .section-head h2 { margin: 0; font-size: 21px; font-weight: 750; letter-spacing: -0.3px; }
  .meta { color: var(--muted); font-size: 13px; }
  .gold { color: var(--gold); font-weight: 650; }
  .mono { font-family: var(--font-mono); }

  /* Hero Cinema Spotlight */
  .hero {
    position: relative;
    overflow: hidden;
    background: linear-gradient(135deg, #151828 0%, #0d0f18 65%, #1c1512 100%);
    border: 1px solid var(--border-strong);
    border-radius: 24px;
    padding: 26px;
    margin-bottom: 28px;
    display: flex;
    gap: 26px;
    align-items: stretch;
    box-shadow: 0 24px 64px rgba(0, 0, 0, 0.6);
    animation: fadeUp .42s var(--ease-out) both;
  }
  .hero-backdrop {
    position: absolute; inset: -24px;
    background-size: cover; background-position: center;
    filter: blur(44px) saturate(1.25);
    opacity: 0.22;
    pointer-events: none;
    transform: scale(1.1);
  }
  .hero-scrim {
    position: absolute; inset: 0;
    background: linear-gradient(90deg, rgba(7, 8, 13, 0.92) 0%, rgba(13, 15, 24, 0.78) 60%, rgba(7, 8, 13, 0.88) 100%);
    pointer-events: none;
  }
  .hero-poster {
    position: relative; z-index: 1;
    width: 186px; aspect-ratio: 2 / 3; border-radius: 16px;
    overflow: hidden; flex-shrink: 0; background: #1d2233;
    border: 1px solid rgba(255, 255, 255, 0.14);
    display: flex; align-items: center; justify-content: center; color: var(--muted);
    cursor: pointer; box-shadow: 0 18px 36px rgba(0, 0, 0, 0.6);
    transition: transform .25s var(--ease-out);
  }
  .hero-poster:hover { transform: scale(1.025); }
  .hero-poster img { width: 100%; height: 100%; object-fit: cover; display: block; }
  .hero-body {
    position: relative; z-index: 1;
    flex: 1; min-width: 0; display: flex; flex-direction: column; justify-content: space-between;
  }
  .badge-hero {
    display: inline-flex; align-items: center; gap: 6px;
    background: var(--gold-soft); color: var(--gold);
    border: 1px solid rgba(232, 184, 109, 0.45);
    border-radius: 999px; padding: 5px 11px; font-size: 11px; font-weight: 700;
    letter-spacing: 0.5px; margin-bottom: 10px; text-transform: uppercase;
  }
  .hero-title { margin: 0; font-size: clamp(22px, 2.8vw, 32px); font-weight: 800; letter-spacing: -0.5px; cursor: pointer; line-height: 1.15; }
  .hero-title:hover { color: var(--gold); }
  .hero-orig { color: var(--text-2); font-size: 13.5px; margin-top: 4px; opacity: 0.85; }
  .hero-stats {
    display: flex; align-items: center; flex-wrap: wrap; gap: 10px;
    margin-top: 10px; font-size: 13px; color: var(--text-2);
  }
  .stat-pill {
    display: inline-flex; align-items: center; gap: 5px;
    background: rgba(255, 255, 255, 0.06); border: 1px solid var(--border);
    border-radius: 999px; padding: 4px 10px; font-size: 12px;
  }
  .stat-pill.bpr { border-color: rgba(232, 184, 109, 0.38); color: var(--gold); font-family: var(--font-mono); }
  .stat-pill.tmdb { color: #fde68a; border-color: rgba(253, 230, 138, 0.25); }
  .hero-overview { color: #e2e8f0; font-size: 14.5px; line-height: 1.6; margin: 14px 0 16px; max-width: 74ch; }

  /* Horizontal Streaming Carousel */
  .rail-wrap { position: relative; margin-bottom: 28px; }
  .rail-nav { display: flex; gap: 8px; align-items: center; }
  .rail-btn {
    width: 36px; height: 36px; border-radius: 50%;
    background: var(--card); border: 1px solid var(--border); color: var(--text);
    display: inline-flex; align-items: center; justify-content: center; cursor: pointer;
    transition: border-color .15s, background .15s, transform .12s;
  }
  .rail-btn:hover { border-color: var(--gold); background: var(--card-hover); }
  .rail-btn:active { transform: scale(0.94); }
  .rail {
    position: relative;
    display: grid;
    grid-auto-flow: column;
    grid-auto-columns: minmax(196px, 212px);
    gap: 16px;
    overflow-x: auto;
    scroll-snap-type: x proximity;
    padding: 12px calc(50% - 106px) 16px;
    scrollbar-width: none;
  }
  .rail::-webkit-scrollbar { display: none; }
  .rail > .poster-card {
    scroll-snap-align: center;
    transition: transform .5s var(--ease-out), opacity .5s ease, filter .5s ease, border-color .35s ease, box-shadow .5s ease;
  }
  .rail > .poster-card.spotlight-dim {
    opacity: 0.48;
    filter: brightness(0.68);
    transform: scale(0.93);
  }
  .rail > .poster-card.spotlight-active {
    opacity: 1;
    filter: brightness(1.04);
    transform: scale(1.02);
    border-color: var(--gold);
    box-shadow: 0 20px 44px rgba(0, 0, 0, 0.72), 0 0 0 1px rgba(232, 184, 109, 0.35);
  }
  .rail-dots {
    display: flex;
    justify-content: center;
    align-items: center;
    gap: 7px;
    margin-top: 8px;
  }
  .rail-dot {
    width: 7px;
    height: 7px;
    border-radius: 999px;
    border: none;
    padding: 0;
    cursor: pointer;
    background: rgba(255, 255, 255, 0.22);
    transition: width .28s var(--ease-out), background .28s ease;
  }
  .rail-dot.active {
    width: 22px;
    background: var(--gold);
  }

  /* Responsive Poster Grid */
  .grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(205px, 1fr));
    gap: 18px;
  }
  .poster-card {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: var(--radius-md);
    overflow: hidden;
    display: flex;
    flex-direction: column;
    animation: cardIn .36s var(--ease-out) both;
    animation-delay: calc(min(var(--i, 0), 12) * 26ms);
    transition: transform .22s var(--ease-out), border-color .2s ease, box-shadow .22s ease;
  }
  .poster-card:hover {
    transform: translateY(-4px);
    border-color: var(--border-strong);
    box-shadow: 0 18px 36px rgba(0, 0, 0, 0.55);
  }
  .poster-box {
    position: relative;
    width: 100%;
    aspect-ratio: 2 / 3;
    background: linear-gradient(155deg, #1b2030, #10131d);
    overflow: hidden;
    cursor: pointer;
    display: flex; align-items: center; justify-content: center;
    color: var(--muted); font-size: 12px;
  }
  .poster-box img {
    width: 100%; height: 100%; object-fit: cover; display: block;
    transition: transform .35s var(--ease-out);
  }
  .poster-card:hover .poster-box img { transform: scale(1.05); }
  .poster-scrim {
    position: absolute; inset: 0;
    background: linear-gradient(180deg, rgba(7,8,13,0.45) 0%, transparent 32%, transparent 58%, rgba(7,8,13,0.92) 100%);
    pointer-events: none;
  }
  .pill-rank {
    position: absolute; top: 10px; left: 10px; z-index: 2;
    background: rgba(7, 8, 13, 0.86); color: var(--gold);
    border: 1px solid rgba(232, 184, 109, 0.5);
    border-radius: 8px; padding: 3px 8px; font-size: 11px; font-weight: 700; font-family: var(--font-mono);
  }
  .pill-tmdb {
    position: absolute; top: 10px; right: 10px; z-index: 2;
    display: inline-flex; align-items: center; gap: 3px;
    background: rgba(7, 8, 13, 0.86); color: #fde68a;
    border: 1px solid rgba(253, 230, 138, 0.28);
    border-radius: 8px; padding: 3px 8px; font-size: 11px; font-weight: 700; font-family: var(--font-mono);
  }
  .pill-bpr {
    position: absolute; bottom: 10px; left: 10px; z-index: 2;
    background: rgba(7, 8, 13, 0.86); color: var(--text);
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 8px; padding: 3px 8px; font-size: 11px; font-family: var(--font-mono);
  }
  .card-body { padding: 12px 13px 13px; display: flex; flex-direction: column; flex: 1; gap: 6px; }
  .card-title {
    margin: 0; font-size: 14.5px; font-weight: 700; line-height: 1.32; cursor: pointer;
    display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
  }
  .card-title:hover { color: var(--gold); }
  .card-sub { font-size: 12px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .chips { display: flex; flex-wrap: wrap; gap: 5px; }
  .tag {
    background: rgba(255, 255, 255, 0.06); color: var(--text-2);
    border-radius: 6px; padding: 2px 7px; font-size: 11px; font-weight: 500;
  }
  .tag.lang { background: rgba(148, 163, 184, 0.16); color: #cbd5e1; }
  .overview-snippet {
    font-size: 12px; color: var(--muted); line-height: 1.48; margin: 2px 0;
    display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
    flex: 1;
  }
  .card-actions { display: flex; gap: 6px; flex-wrap: wrap; margin-top: auto; padding-top: 6px; }
  .btn, .chip {
    display: inline-flex; align-items: center; justify-content: center; gap: 6px;
    background: var(--surface); color: var(--text); border: 1px solid var(--border);
    border-radius: var(--radius-sm); padding: 7px 11px; min-height: 38px;
    cursor: pointer; font-size: 12px; font-weight: 600; font-family: inherit;
    transition: border-color .15s, background .15s, color .15s, transform .1s;
  }
  .btn:hover, .chip:hover { border-color: rgba(255, 255, 255, 0.25); background: var(--card-hover); }
  .btn:active, .chip:active { transform: scale(0.96); }
  .btn.primary { border-color: var(--border-strong); color: var(--gold); background: var(--gold-soft); }
  .btn.cta { background: linear-gradient(135deg, #ecc078, #d49334); color: #090a0f; border-color: transparent; font-weight: 700; }
  .btn.cta:hover { filter: brightness(1.06); }
  .btn.loved { border-color: rgba(225, 29, 72, 0.55); color: #fda4af; background: var(--crimson-soft); }
  .btn.danger { border-color: rgba(225, 29, 72, 0.45); color: #fda4af; }
  .btn.icon-only { width: 38px; padding: 0; }

  /* Discover Filters */
  .controls {
    display: flex; gap: 10px; flex-wrap: wrap; margin-bottom: 12px;
    background: var(--card); border: 1px solid var(--border);
    border-radius: var(--radius-md); padding: 12px;
  }
  .controls input, .controls select {
    background: var(--bg-elevated); color: var(--text); border: 1px solid var(--border);
    border-radius: var(--radius-sm); padding: 10px 12px; min-height: 42px; font-size: 13.5px; font-family: inherit;
  }
  .controls input { flex: 2; min-width: 220px; }
  .controls select { flex: 1; min-width: 170px; }
  .genre-bar { display: flex; gap: 7px; flex-wrap: wrap; margin-bottom: 18px; }
  .genre-pill {
    background: var(--card); color: var(--muted); border: 1px solid var(--border);
    border-radius: 999px; padding: 6px 13px; min-height: 36px; font-size: 12px; font-weight: 500; cursor: pointer;
    transition: all .15s ease;
  }
  .genre-pill:hover { color: var(--text); border-color: rgba(255, 255, 255, 0.22); }
  .genre-pill.active { background: var(--gold-soft); color: var(--gold); border-color: var(--gold); }

  /* AI Dashboard & Charts */
  .kpi-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(215px, 1fr)); gap: 12px; margin-bottom: 18px; }
  .kpi {
    background: var(--card); border: 1px solid var(--border);
    border-radius: var(--radius-md); padding: 15px 17px;
  }
  .kpi-label { display: flex; align-items: center; gap: 6px; font-size: 12px; color: var(--muted); }
  .kpi-val { font-size: 22px; font-weight: 750; margin-top: 8px; color: var(--text); }
  .panel {
    background: var(--card); border: 1px solid var(--border);
    border-radius: var(--radius-md); padding: 18px 20px; margin-bottom: 16px;
  }
  .panel h3 { margin: 0 0 12px; font-size: 16px; display: flex; align-items: center; gap: 8px; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th, td { padding: 9px 10px; border-bottom: 1px solid var(--border); text-align: left; }
  th { color: var(--muted); font-weight: 600; }
  .bar-row { display: flex; align-items: center; gap: 10px; margin-bottom: 9px; font-size: 13px; }
  .bar-track { flex: 1; height: 8px; background: var(--bg-elevated); border-radius: 999px; overflow: hidden; }
  .bar-fill { height: 100%; background: linear-gradient(90deg, #e8b86d, #f59e0b); border-radius: 999px; transition: width .4s var(--ease-out); }
  .chart-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 14px; }
  .chart-box { background: var(--bg-elevated); border: 1px solid var(--border); border-radius: 12px; overflow: hidden; }
  .chart-box img { width: 100%; height: auto; display: block; background: #fff; }
  .chart-cap { padding: 8px 12px; font-size: 12px; color: var(--text-2); }

  /* Skeleton Loading */
  .skeleton-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(205px, 1fr)); gap: 18px; }
  .skel {
    height: 360px; border-radius: var(--radius-md);
    background: linear-gradient(110deg, #131622 25%, #1d2233 38%, #131622 50%);
    background-size: 200% 100%;
    animation: shimmer 1.4s infinite linear;
  }

  /* Detail Modal */
  dialog {
    background: var(--card); color: var(--text); border: 1px solid var(--border);
    border-radius: 22px; max-width: 860px; width: calc(100% - 24px);
    padding: 0; box-shadow: 0 32px 96px rgba(0, 0, 0, 0.85);
  }
  dialog[open] { animation: modalPop .24s var(--ease-out) both; }
  dialog::backdrop { background: rgba(4, 5, 10, 0.82); backdrop-filter: blur(8px); }
  .modal-inner { padding: 24px; }
  .modal-head { display: flex; gap: 22px; }
  .modal-poster {
    width: 176px; aspect-ratio: 2 / 3; border-radius: 14px;
    background: #1d2233; overflow: hidden; flex-shrink: 0;
    border: 1px solid var(--border);
    display: flex; align-items: center; justify-content: center; color: var(--muted);
  }
  .modal-poster img { width: 100%; height: 100%; object-fit: cover; }
  .modal-close {
    float: right; background: var(--surface); border: 1px solid var(--border);
    color: var(--text); border-radius: 999px; width: 38px; height: 38px;
    display: inline-flex; align-items: center; justify-content: center; cursor: pointer;
  }
  .modal-close:hover { border-color: var(--gold); }
  .stars { display: flex; gap: 7px; align-items: center; flex-wrap: wrap; margin: 12px 0; }
  .star-btn {
    display: inline-flex; align-items: center; gap: 5px;
    padding: 8px 12px; min-height: 40px; border-radius: 10px; background: var(--bg-elevated);
    border: 1px solid var(--border); color: var(--text-2); cursor: pointer; font-size: 12.5px; font-family: inherit;
    transition: all .14s ease;
  }
  .star-btn:hover { border-color: rgba(255, 255, 255, 0.25); color: var(--text); }
  .star-btn.selected { border-color: var(--gold); color: var(--gold); background: var(--gold-soft); font-weight: 650; }
  .sim-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(116px, 1fr)); gap: 10px; margin-top: 10px; }
  .sim-card {
    background: var(--bg-elevated); border: 1px solid var(--border);
    border-radius: 10px; overflow: hidden; cursor: pointer;
    transition: transform .16s ease, border-color .16s ease;
  }
  .sim-card:hover { border-color: var(--gold); transform: translateY(-2px); }
  .sim-card img { width: 100%; aspect-ratio: 2 / 3; object-fit: cover; display: block; }
  .sim-card .sim-title { padding: 7px 8px; font-size: 11.5px; line-height: 1.3; }

  .toast {
    position: fixed; right: 20px; bottom: 20px; z-index: 60;
    display: flex; align-items: center; gap: 8px;
    background: #171b2b; border: 1px solid var(--gold); color: var(--text);
    border-radius: 12px; padding: 11px 15px; font-size: 13px;
    box-shadow: 0 16px 36px rgba(0, 0, 0, 0.65);
    opacity: 0; pointer-events: none; transform: translateY(10px);
    transition: opacity .2s ease, transform .2s var(--ease-out);
  }
  .toast.show { opacity: 1; transform: translateY(0); }

  @keyframes fadeUp {
    from { opacity: 0; transform: translateY(10px); }
    to { opacity: 1; transform: translateY(0); }
  }
  @keyframes cardIn {
    from { opacity: 0; transform: translateY(12px) scale(0.98); }
    to { opacity: 1; transform: translateY(0) scale(1); }
  }
  @keyframes modalPop {
    from { opacity: 0; transform: scale(0.96) translateY(8px); }
    to { opacity: 1; transform: scale(1) translateY(0); }
  }
  @keyframes shimmer {
    from { background-position: 200% 0; }
    to { background-position: -200% 0; }
  }
  @keyframes pulseLive {
    0% { box-shadow: 0 0 0 0 rgba(74, 222, 128, 0.65); }
    70% { box-shadow: 0 0 0 7px rgba(74, 222, 128, 0); }
    100% { box-shadow: 0 0 0 0 rgba(74, 222, 128, 0); }
  }

  @media (prefers-reduced-motion: reduce) {
    *, *::before, *::after {
      animation-duration: 0.01ms !important;
      animation-iteration-count: 1 !important;
      transition-duration: 0.01ms !important;
    }
  }
  @media (max-width: 760px) {
    .topbar-inner { padding: 10px 14px; gap: 10px; }
    nav { padding: 0 14px 8px; }
    main { padding: 16px 14px 84px; }
    .quick-search { width: 100%; order: 3; }
    .hero { flex-direction: column; padding: 18px; gap: 16px; }
    .hero-poster { width: 138px; }
    .modal-head { flex-direction: column; }
    .modal-poster { width: 142px; }
    .grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
    .rail { grid-auto-columns: minmax(156px, 168px); gap: 12px; padding: 10px calc(50% - 84px) 14px; }
  }
</style>
</head>
<body>
<div class="topbar">
  <div class="topbar-inner">
    <div class="brand">
      <div class="brand-mark" aria-hidden="true">
        <img src="/icon_app.png" alt="EdgeRec" onerror="this.style.display='none'"/>
      </div>
      <div>
        <h1>EdgeRec</h1>
      </div>
    </div>
    <label class="quick-search" aria-label="Tìm kiếm phim nhanh">
      <svg class="svg-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/></svg>
      <input id="topSearch" placeholder="Tìm nhanh phim… (Enter)" />
    </label>
  </div>
  <nav aria-label="Điều hướng chính">
    <button data-tab="home" class="active">
      <svg class="svg-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" aria-hidden="true"><path d="m3 9 9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><polyline points="9 22 9 12 15 12 15 22"/></svg>
      Trang chủ
    </button>
    <button data-tab="discover">
      <svg class="svg-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" aria-hidden="true"><circle cx="12" cy="12" r="10"/><polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76"/></svg>
      Khám phá
    </button>
    <button data-tab="favorites" id="tabFav">
      <svg class="svg-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" aria-hidden="true"><path d="M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z"/></svg>
      Yêu thích
    </button>
    <button data-tab="watchlist" id="tabWatch">
      <svg class="svg-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" aria-hidden="true"><path d="m19 21-7-4-7 4V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v16z"/></svg>
      Xem sau
    </button>
    <button data-tab="contribute" id="tabContribute">
      <svg class="svg-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>
      Đóng góp phim
    </button>
    <a href="/admin" target="_blank" style="margin-left:auto;text-decoration:none;display:inline-flex;align-items:center;gap:6px;padding:8px 14px;border-radius:999px;border:1px solid var(--border);color:var(--text-2);font-size:12.5px;font-weight:600;">
      Quản trị
    </a>
  </nav>
</div>

<main id="app">
  <div class="skeleton-grid">
    <div class="skel"></div><div class="skel"></div><div class="skel"></div><div class="skel"></div>
  </div>
</main>

<dialog id="detailModal" aria-labelledby="modalTitleHeading">
  <div class="modal-inner" id="detailContent"></div>
</dialog>
<div class="toast" id="toast" role="status" aria-live="polite"></div>

<script>
const $ = (s) => document.querySelector(s);
const I = {
  heart: (filled) => `<svg class="svg-icon sm" viewBox="0 0 24 24" fill="${filled ? "currentColor" : "none"}" stroke="currentColor" stroke-width="1.9" aria-hidden="true"><path d="M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z"/></svg>`,
  bookmark: (filled) => `<svg class="svg-icon sm" viewBox="0 0 24 24" fill="${filled ? "currentColor" : "none"}" stroke="currentColor" stroke-width="1.9" aria-hidden="true"><path d="m19 21-7-4-7 4V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v16z"/></svg>`,
  star: (filled = true) => `<svg class="svg-icon sm" viewBox="0 0 24 24" fill="${filled ? "currentColor" : "none"}" stroke="currentColor" stroke-width="1.9" aria-hidden="true"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/></svg>`,
  spark: `<svg class="svg-icon sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" aria-hidden="true"><path d="m12 3-1.9 5.8a2 2 0 0 1-1.3 1.3L3 12l5.8 1.9a2 2 0 0 1 1.3 1.3L12 21l1.9-5.8a2 2 0 0 1 1.3-1.3L21 12l-5.8-1.9a2 2 0 0 1-1.3-1.3L12 3Z"/></svg>`,
  play: `<svg class="svg-icon sm" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><polygon points="6 3 20 12 6 21 6 3"/></svg>`,
  chevL: `<svg class="svg-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="m15 18-6-6 6-6"/></svg>`,
  chevR: `<svg class="svg-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="m9 18 6-6-6-6"/></svg>`,
  close: `<svg class="svg-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12"/></svg>`,
  refresh: `<svg class="svg-icon sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" aria-hidden="true"><path d="M21 12a9 9 0 0 0-9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/><path d="M3 12a9 9 0 0 0 9 9 9.75 9.75 0 0 0 6.74-2.74L21 16"/><path d="M16 16h5v5"/></svg>`,
  cpu: `<svg class="svg-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" aria-hidden="true"><rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/></svg>`,
  chart: `<svg class="svg-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" aria-hidden="true"><path d="M3 3v18h18"/><path d="m19 9-5 5-4-4-3 3"/></svg>`,
};

const GENRE_VI = {
  "Action": "Hành động", "Adventure": "Phiêu lưu", "Animation": "Hoạt hình",
  "Children's": "Thiếu nhi", "Comedy": "Hài", "Crime": "Tội phạm",
  "Documentary": "Tài liệu", "Drama": "Chính kịch", "Fantasy": "Giả tưởng",
  "Film-Noir": "Phim đen", "Horror": "Kinh dị", "Musical": "Nhạc kịch",
  "Mystery": "Bí ẩn", "Romance": "Lãng mạn", "Sci-Fi": "Viễn tưởng",
  "Thriller": "Giật gân", "War": "Chiến tranh", "Western": "Viễn Tây"
};

let TAB = "home";
let STATE = null;
let DISCOVER = { items: [], total: 0, offset: 0, limit: 24 };
let DISCOVER_Q = "";
let DISCOVER_GENRE = "";
let DISCOVER_SORT = "bpr";
let ACTIVE_MOVIE = null;
let SELECTED_STARS = 4;
let TOAST_TIMER = null;
let RAIL_IDX = 0;
let RAIL_LEN = 0;
let RAIL_TIMER = null;
let LAST_FL_VERSION = 0;

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;"}[c]));
}
function genreVi(g) { return GENRE_VI[g] || g; }
function displayTitle(m) { return (m.localTitle && m.localTitle.trim()) ? m.localTitle : m.title; }
function origTitleClean(m) { return String(m.title || "").replace(/\s*\(\d{4}\)$/, "").trim(); }
function hasDistinctOrigTitle(m) { return displayTitle(m).toLowerCase() !== origTitleClean(m).toLowerCase(); }
function cleanSearchTitle(m) {
  const raw = String(m.localTitle && m.localTitle.trim() ? m.localTitle : (m.title || ""))
    .replace(/\s*\(\d{4}\)\s*$/, "")
    .trim();
  const match = raw.match(/^(.+),\s*(The|A|An)$/i);
  return match ? `${match[2]} ${match[1]}`.trim() : raw;
}
function datasetMovieName(m) {
  const raw = String(m.title || "").replace(/\s*\(\d{4}\)\s*$/, "").trim();
  const match = raw.match(/^(.+),\s*(The|A|An)$/i);
  const base = match ? `${match[2]} ${match[1]}`.trim() : raw;
  return base || cleanSearchTitle(m);
}
function youtubeSearchUrl(m) {
  const name = datasetMovieName(m);
  const yearMatch = String(m.title || "").match(/\((\d{4})\)\s*$/);
  const year = m.year || (yearMatch ? yearMatch[1] : "");
  const query = year ? `Phim ${name} ${year}` : `Phim ${name}`;
  return "https://www.youtube.com/results?search_query=" + encodeURIComponent(query);
}
function trailerSearchUrl(m) {
  if (m.trailerUrl && String(m.trailerUrl).trim()) return m.trailerUrl;
  if (m.trailerKey && String(m.trailerKey).trim()) return "https://www.youtube.com/watch?v=" + encodeURIComponent(m.trailerKey);
  const name = datasetMovieName(m);
  const year = m.year || "";
  const query = year ? `Trailer ${name} ${year}` : `Trailer ${name}`;
  return "https://www.youtube.com/results?search_query=" + encodeURIComponent(query);
}

function showToast(msg) {
  const el = $("#toast");
  el.innerHTML = `${I.spark}<span>${esc(msg)}</span>`;
  el.classList.add("show");
  clearTimeout(TOAST_TIMER);
  TOAST_TIMER = setTimeout(() => el.classList.remove("show"), 2600);
}

function setNavActive(tabName) {
  TAB = tabName;
  document.querySelectorAll("nav button").forEach(x => x.classList.toggle("active", x.dataset.tab === tabName));
}

document.querySelectorAll("nav button").forEach(b => b.onclick = () => {
  setNavActive(b.dataset.tab);
  render();
  window.scrollTo({ top: 0, behavior: "auto" });
});

$("#topSearch").onkeydown = (e) => {
  if (e.key === "Enter") {
    setNavActive("discover");
    loadMovies(e.target.value, DISCOVER_GENRE, DISCOVER_SORT, 0, false, true);
  }
};

async function refresh() {
  try {
    const res = await fetch("/api/state", { cache: "no-store" });
    if (!res.ok) throw new Error("Không thể tải dữ liệu lúc này.");
    STATE = await res.json();
    LAST_FL_VERSION = Number(STATE.flVersion || 0);
    $("#tabFav").innerHTML = `${I.heart(false)} Yêu thích <span class="nav-count">${STATE.favorites.length}</span>`;
    $("#tabWatch").innerHTML = `${I.bookmark(false)} Xem sau <span class="nav-count">${STATE.watchlist.length}</span>`;
    render();
    if (ACTIVE_MOVIE) {
      openDetail(ACTIVE_MOVIE.movieId, false);
    }
  } catch (_) {
    $("#app").innerHTML = `<div class="panel">Không thể kết nối tới hệ thống. Vui lòng thử tải lại trang sau ít phút.</div>`;
  }
}

async function loadMovies(q = DISCOVER_Q, genre = DISCOVER_GENRE, sort = DISCOVER_SORT, offset = 0, append = false, scrollTop = false) {
  try {
    DISCOVER_Q = q;
    DISCOVER_GENRE = genre;
    DISCOVER_SORT = sort;
    const qs = new URLSearchParams({ q, genre, sort, offset: String(offset), limit: String(DISCOVER.limit) });
    const res = await fetch("/api/movies?" + qs.toString(), { cache: "no-store" });
    if (!res.ok) throw new Error("Không thể tải danh sách phim.");
    const payload = await res.json();
    DISCOVER = {
      items: append ? [...DISCOVER.items, ...payload.items] : payload.items,
      total: payload.total,
      offset: payload.offset,
      limit: payload.limit,
    };
    render();
    if (scrollTop && !append) {
      window.scrollTo({ top: 0, behavior: "smooth" });
    }
  } catch (_) {
    if (TAB === "discover") {
      $("#app").innerHTML = `<div class="panel">Hiện chưa tải được danh sách phim. Vui lòng thử lại sau.</div>`;
    }
  }
}

async function post(url, body, toastPrefix = "") {
  try {
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {})
    });
    if (!res.ok) throw new Error("Thao tác chưa hoàn tất.");
    await refresh();
    if (TAB === "discover") {
      await loadMovies(DISCOVER_Q, DISCOVER_GENRE, DISCOVER_SORT, 0, false);
    }
    if (STATE) {
      showToast(toastPrefix ? `${toastPrefix} · Đã cập nhật` : "Đã cập nhật gợi ý cho bạn");
    }
  } catch (_) {
    showToast("Đã có sự cố nhỏ xảy ra. Vui lòng thử lại sau.");
  }
}

function findMovie(id) {
  const pool = [...(STATE?.recommended || []), ...(STATE?.favorites || []), ...(STATE?.watchlist || []), ...(DISCOVER.items || [])];
  return pool.find(x => Number(x.movieId) === Number(id)) || null;
}

function posterImg(m) {
  if (m.posterUrl) {
    return `<img src="${esc(m.posterUrl)}" alt="${esc(displayTitle(m))}" loading="lazy" onerror="this.outerHTML='Chưa có poster'"/>`;
  }
  return `Chưa có poster`;
}

function genreTags(m) {
  const tags = (m.genres || []).slice(0, 3).map(g => `<span class="tag">${esc(genreVi(g))}</span>`);
  if (m.overview && m.overviewLang && !String(m.overviewLang).toLowerCase().startsWith("vi")) {
    tags.push(`<span class="tag lang" title="TMDB chưa có bản dịch tiếng Việt">EN</span>`);
  }
  return tags.join("");
}

function renderHero(m) {
  const title = displayTitle(m);
  const origLine = hasDistinctOrigTitle(m) ? `<div class="hero-orig">${esc(m.title)}</div>` : "";
  const tmdb = m.voteAverage ? `${I.star(true)} TMDB ${Number(m.voteAverage).toFixed(1)}` : "TMDB —";
  const backdrop = m.posterUrl ? `<div class="hero-backdrop" style="background-image:url('${esc(m.posterUrl)}')"></div>` : "";
  const overview = m.overview
    ? esc(m.overview)
    : "Chưa có mô tả phim. Chạy python -m ml.src.enrich_metadata để đồng bộ tiếng Việt từ TMDB.";
  return `<section class="hero" aria-label="Phim đề xuất hàng đầu">
    ${backdrop}
    <div class="hero-scrim"></div>
    <div class="hero-poster" data-open="${Number(m.movieId)}">${posterImg(m)}</div>
    <div class="hero-body">
      <div>
        <span class="badge-hero">${I.spark} #1 ĐỀ XUẤT HÀNG ĐẦU</span>
        <h2 class="hero-title" data-open="${Number(m.movieId)}">${esc(title)}</h2>
        ${origLine}
        <div class="hero-stats">
          ${m.year ? `<span class="stat-pill">${esc(m.year)}</span>` : ""}
          <span class="stat-pill tmdb">${tmdb}</span>
          <span class="stat-pill bpr">BPR ${Number(m.score).toFixed(3)}</span>
        </div>
        <div class="chips" style="margin-top:10px;">${genreTags(m)}</div>
        <p class="hero-overview">${overview}</p>
      </div>
      <div class="card-actions">
        <button class="btn cta" data-open="${Number(m.movieId)}">${I.play} Chi tiết</button>
        <button class="btn ${m.favorite ? "loved" : ""}" data-like="${Number(m.movieId)}">${I.heart(m.favorite)} ${m.favorite ? "Đã thích" : "Yêu thích"}</button>
        <button class="btn ${m.watchlist ? "primary" : ""}" data-watch="${Number(m.movieId)}">${I.bookmark(m.watchlist)} ${m.watchlist ? "Xem sau" : "+ Xem sau"}</button>
        <button class="btn" data-rate5="${Number(m.movieId)}">${I.star(true)} 5★ Học BPR</button>
      </div>
    </div>
  </section>`;
}

function renderCard(m, rank = null, index = 0) {
  const title = displayTitle(m);
  const rankBadge = rank !== null ? `<span class="pill-rank">#${rank}</span>` : "";
  const tmdbBadge = m.voteAverage ? `<span class="pill-tmdb">${I.star(true)} ${Number(m.voteAverage).toFixed(1)}</span>` : "";
  const bprBadge = `<span class="pill-bpr">BPR ${Number(m.score).toFixed(2)}</span>`;
  const subParts = [];
  if (m.year) subParts.push(m.year);
  if (hasDistinctOrigTitle(m)) subParts.push(origTitleClean(m));
  if (m.rating) subParts.push(`Bạn: ${m.rating}★`);
  const sub = subParts.join(" · ");
  const overview = m.overview ? `<div class="overview-snippet">${esc(m.overview)}</div>` : `<div class="overview-snippet">Chưa có tóm tắt…</div>`;

  return `<article class="poster-card" style="--i:${index}">
    <div class="poster-box" data-open="${Number(m.movieId)}">
      ${posterImg(m)}
      <div class="poster-scrim"></div>
      ${rankBadge}
      ${tmdbBadge}
      ${bprBadge}
    </div>
    <div class="card-body">
      <h3 class="card-title" data-open="${Number(m.movieId)}">${esc(title)}</h3>
      ${sub ? `<div class="card-sub">${esc(sub)}</div>` : ""}
      <div class="chips">${genreTags(m)}</div>
      ${overview}
      <div class="card-actions">
        <button class="btn icon-only ${m.favorite ? "loved" : ""}" aria-label="${m.favorite ? "Bỏ yêu thích" : "Yêu thích"}" title="Yêu thích" data-like="${Number(m.movieId)}">${I.heart(m.favorite)}</button>
        <button class="btn icon-only ${m.watchlist ? "primary" : ""}" aria-label="${m.watchlist ? "Bỏ xem sau" : "Thêm vào xem sau"}" title="Xem sau" data-watch="${Number(m.movieId)}">${I.bookmark(m.watchlist)}</button>
        <button class="btn" data-rate5="${Number(m.movieId)}">${I.star(true)} 5★</button>
        <button class="btn primary" style="margin-left:auto;" data-open="${Number(m.movieId)}">Chi tiết</button>
      </div>
    </div>
  </article>`;
}

async function openDetail(movieId, show = true) {
  let m = findMovie(movieId);
  try {
    const res = await fetch("/api/movie?id=" + Number(movieId), { cache: "no-store" });
    if (res.ok) m = await res.json();
  } catch (_) {}
  if (!m) return;

  ACTIVE_MOVIE = m;
  SELECTED_STARS = m.rating || 4;
  const title = displayTitle(m);
  const tmdb = m.voteAverage ? `TMDB ★ ${Number(m.voteAverage).toFixed(1)}` : "TMDB: chưa có điểm";
  const langNote = m.overview && m.overviewLang && !String(m.overviewLang).toLowerCase().startsWith("vi")
    ? ` <span class="tag lang">Bản gốc EN</span>`
    : "";
  const overview = m.overview
    ? esc(m.overview)
    : "<span class='meta'>Chưa có overview. Chạy <code>python -m ml.src.enrich_metadata</code> để đồng bộ TMDB.</span>";
  const similarHtml = (m.similar && m.similar.length)
    ? `<div style="margin-top:18px;">
        <div class="meta" style="margin-bottom:8px;">Phim tương tự (Cosine Embedding BPR-MF)</div>
        <div class="sim-grid">
          ${m.similar.map(s => `<div class="sim-card" tabindex="0" role="button" data-sim="${Number(s.movieId)}">
            ${s.posterUrl ? `<img src="${esc(s.posterUrl)}" alt="${esc(displayTitle(s))}"/>` : `<div style="aspect-ratio:2/3;display:flex;align-items:center;justify-content:center;color:#64748b;font-size:11px;">No poster</div>`}
            <div class="sim-title">${esc(displayTitle(s))}<div class="meta mono">cos ${Number(s.similarity).toFixed(2)}</div></div>
          </div>`).join("")}
        </div>
      </div>`
    : "";

  $("#detailContent").innerHTML = `
    <button class="modal-close" id="closeModalBtn" aria-label="Đóng chi tiết">${I.close}</button>
    <div class="modal-head">
      <div class="modal-poster">${posterImg(m)}</div>
      <div style="flex:1;min-width:0;">
        <h2 id="modalTitleHeading" style="margin:0 0 4px;">${esc(title)}</h2>
        ${hasDistinctOrigTitle(m) ? `<div class="meta" style="margin-bottom:8px;">Tên gốc: ${esc(m.title)}</div>` : ""}
        <div class="chips" style="margin-bottom:10px;">${genreTags(m)}</div>
        <div class="hero-stats" style="margin-top:0;">
          ${m.year ? `<span class="stat-pill">${esc(m.year)}</span>` : ""}
          <span class="stat-pill tmdb">${tmdb}</span>
          <span class="stat-pill bpr">BPR ${Number(m.score).toFixed(3)}</span>
          ${langNote}
        </div>
        <div class="card-actions" style="margin-top:16px;">
          <a class="btn cta" href="${youtubeSearchUrl(m)}" target="_blank" rel="noopener noreferrer" style="text-decoration:none;">${I.play} Xem phim</a>
          <a class="btn primary" href="${trailerSearchUrl(m)}" target="_blank" rel="noopener noreferrer" style="text-decoration:none;">${I.play} Xem Trailer</a>
          <button class="btn ${m.favorite ? "loved" : ""}" id="modalLikeBtn">${I.heart(m.favorite)} ${m.favorite ? "Bỏ yêu thích" : "Yêu thích"}</button>
          <button class="btn ${m.watchlist ? "primary" : ""}" id="modalWatchBtn">${I.bookmark(m.watchlist)} ${m.watchlist ? "Đang trong Xem sau" : "+ Thêm vào Xem sau"}</button>
          <button class="btn" id="modalReportBtn">Báo lỗi / Trùng</button>
        </div>
        ${m.trailerKey ? `<div style="margin-top:12px;">
          <button class="btn" id="toggleEmbedTrailerBtn">${I.play} Phát Trailer trực tuyến (không tải về)</button>
          <div id="trailerEmbedBox" style="display:none;margin-top:10px;border-radius:12px;overflow:hidden;border:1px solid var(--border);aspect-ratio:16/9;background:#000;"></div>
        </div>` : `<div class="meta" style="margin-top:10px;">Trailer phát trực tuyến qua YouTube (không tải tệp video về máy).</div>`}
      </div>
    </div>
    <p style="line-height:1.65;margin:16px 0;color:#e2e8f0;font-size:14px;">${overview}</p>
    <div class="panel" style="margin:0;background:var(--bg-elevated);">
      <div class="meta">Đánh giá phim để huấn luyện vector user (4–5★: Positive · 1–2★: Negative &amp; ẩn khỏi gợi ý)</div>
      <div class="stars" id="starRow">
        ${[1,2,3,4,5].map(s => `<button class="star-btn ${s === SELECTED_STARS ? "selected" : ""}" data-star="${s}">${I.star(s <= SELECTED_STARS)} ${s}★ ${s >= 4 ? "(Thích)" : s <= 2 ? "(Không thích)" : "(Trung lập)"}</button>`).join("")}
      </div>
      <button class="btn cta" id="modalRateSaveBtn">Lưu đánh giá &amp; Cập nhật BPR</button>
    </div>
    ${similarHtml}`;

  $("#closeModalBtn").onclick = () => {
    const box = $("#trailerEmbedBox");
    if (box) box.innerHTML = "";
    ACTIVE_MOVIE = null;
    $("#detailModal").close();
  };
  if ($("#toggleEmbedTrailerBtn") && m.trailerKey) {
    $("#toggleEmbedTrailerBtn").onclick = () => {
      const box = $("#trailerEmbedBox");
      if (!box) return;
      if (box.style.display === "none") {
        box.style.display = "block";
        box.innerHTML = `<iframe width="100%" height="100%" src="https://www.youtube.com/embed/${encodeURIComponent(m.trailerKey)}?rel=0" title="Trailer ${esc(title)}" frameborder="0" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture" allowfullscreen></iframe>`;
      } else {
        box.style.display = "none";
        box.innerHTML = "";
      }
    };
  }
  $("#modalLikeBtn").onclick = () => post("/api/like", { movieId: m.movieId });
  $("#modalWatchBtn").onclick = () => post("/api/watchlist", { movieId: m.movieId });
  $("#modalReportBtn").onclick = async () => {
    const desc = prompt("Mô tả lỗi (ví dụ: sai thông tin, hỏng trailer, hoặc phim bị trùng):", "Sai thông tin / trùng phim");
    if (!desc || !desc.trim()) return;
    try {
      const res = await fetch("/api/app/reports", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          movieId: m.movieId,
          movieTitle: displayTitle(m),
          deviceId: "web-browser",
          deviceName: "Trình duyệt Web",
          platform: "web",
          reportType: desc.toLowerCase().includes("trùng") ? "duplicate" : "wrong_info",
          description: desc.trim(),
        }),
      });
      if (!res.ok) throw new Error();
      showToast("Đã gửi báo cáo tới quản trị viên. Cảm ơn bạn!");
    } catch (_) {
      showToast("Chưa gửi được báo cáo lúc này. Vui lòng thử lại sau.");
    }
  };
  $("#detailContent").querySelectorAll("[data-star]").forEach(btn => {
    btn.onclick = () => {
      SELECTED_STARS = Number(btn.dataset.star);
      $("#detailContent").querySelectorAll("[data-star]").forEach(x => {
        const s = Number(x.dataset.star);
        x.classList.toggle("selected", s === SELECTED_STARS);
      });
    };
  });
  $("#modalRateSaveBtn").onclick = () => post("/api/rate", { movieId: m.movieId, stars: SELECTED_STARS });
  $("#detailContent").querySelectorAll("[data-sim]").forEach(el => {
    el.onclick = () => openDetail(Number(el.dataset.sim), true);
    el.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") openDetail(Number(el.dataset.sim), true); };
  });
  if (show && !$("#detailModal").open) $("#detailModal").showModal();
}

function bindCardEvents(root) {
  root.querySelectorAll("[data-like]").forEach(el => el.onclick = () => post("/api/like", { movieId: Number(el.dataset.like) }));
  root.querySelectorAll("[data-watch]").forEach(el => el.onclick = () => post("/api/watchlist", { movieId: Number(el.dataset.watch) }));
  root.querySelectorAll("[data-rate5]").forEach(el => el.onclick = () => post("/api/rate", { movieId: Number(el.dataset.rate5), stars: 5 }));
  root.querySelectorAll("[data-open]").forEach(el => el.onclick = () => openDetail(Number(el.dataset.open), true));
}

let CONTRIB_QUERY = "";
let CONTRIB_RESULTS = [];
let CONTRIB_PREVIEW = null;
let CONTRIB_MSG = "";
let CONTRIB_LOADING = false;

function renderContributeTab() {
  const resultsHtml = CONTRIB_RESULTS.length
    ? `<div class="panel">
        <h3>Chọn đúng phim bạn muốn đóng góp</h3>
        <div class="grid">
          ${CONTRIB_RESULTS.map(c => `<article class="poster-card" style="padding:12px;gap:10px;">
            <div style="display:flex;gap:12px;">
              <div style="width:74px;aspect-ratio:2/3;border-radius:8px;overflow:hidden;background:#10131d;flex-shrink:0;">
                ${c.posterUrl ? `<img src="${esc(c.posterUrl)}" alt="${esc(c.localTitle || c.originalTitle)}" style="width:100%;height:100%;object-fit:cover;"/>` : `<div class="meta" style="padding:8px;font-size:11px;">Chưa có ảnh</div>`}
              </div>
              <div style="flex:1;min-width:0;">
                <div style="font-weight:700;font-size:14.5px;margin-bottom:4px;">${esc(c.localTitle || c.originalTitle)}</div>
                <div class="meta" style="margin-bottom:6px;">${esc(c.originalTitle)}${c.year ? ` (${c.year})` : ""} · ★ ${Number(c.voteAverage || 0).toFixed(1)}</div>
                ${c.isDuplicate
                  ? `<span class="tag lang" style="background:rgba(225,29,72,0.18);color:#fda4af;border-color:rgba(225,29,72,0.45);">Đã có trong kho phim</span>`
                  : `<span class="tag" style="border-color:rgba(74,222,128,0.45);color:#86efac;">Có thể đóng góp</span>`}
              </div>
            </div>
            <div class="overview-snippet" style="-webkit-line-clamp:3;">${esc(c.overview || "Chưa có tóm tắt.")}</div>
            <div class="card-actions" style="margin-top:auto;">
              <button class="btn primary" data-cpreview="${Number(c.tmdbId)}" ${CONTRIB_LOADING ? "disabled" : ""}>Chọn phim này</button>
            </div>
          </article>`).join("")}
        </div>
      </div>`
    : "";

  let previewHtml = "";
  if (CONTRIB_PREVIEW && CONTRIB_PREVIEW.movie) {
    const pm = CONTRIB_PREVIEW.movie;
    const approved = Boolean(CONTRIB_PREVIEW.approved);
    previewHtml = `<div class="panel" style="border-color:${approved ? "rgba(74,222,128,0.5)" : "rgba(225,29,72,0.55)"};">
      <h3>Xác nhận thông tin phim đóng góp</h3>
      <div style="display:flex;gap:16px;flex-wrap:wrap;align-items:flex-start;">
        <div style="width:124px;aspect-ratio:2/3;border-radius:12px;overflow:hidden;background:#10131d;flex-shrink:0;">
          ${pm.posterUrl ? `<img src="${esc(pm.posterUrl)}" alt="${esc(pm.localTitle || pm.title)}" style="width:100%;height:100%;object-fit:cover;"/>` : `<div class="meta" style="padding:10px;">Chưa có ảnh</div>`}
        </div>
        <div style="flex:1;min-width:240px;">
          <h4 style="margin:0 0 6px;font-size:18px;">${esc(pm.localTitle || pm.title)}</h4>
          <div class="meta" style="margin-bottom:8px;">${esc(pm.title)}</div>
          <div class="chips" style="margin-bottom:8px;">${(pm.genres || []).map(g => `<span class="tag">${esc(genreVi(g))}</span>`).join("")}</div>
          <p style="font-size:13.5px;line-height:1.55;color:#e2e8f0;margin:8px 0;">${esc(pm.overview || "Chưa có tóm tắt.")}</p>
          <div style="padding:10px 12px;border-radius:10px;background:${approved ? "rgba(34,197,94,0.12)" : "rgba(225,29,72,0.14)"};border:1px solid ${approved ? "rgba(34,197,94,0.4)" : "rgba(225,29,72,0.45)"};margin-bottom:12px;">
            ${esc(CONTRIB_PREVIEW.reason || "")}
          </div>
          <div class="card-actions">
            ${approved
              ? `<button class="btn cta" id="confirmContribBtn" ${CONTRIB_LOADING ? "disabled" : ""}>Gửi đóng góp chờ duyệt</button>`
              : `<button class="btn" disabled>Phim đã tồn tại trong kho</button>`}
          </div>
        </div>
      </div>
    </div>`;
  }

  return `
    <div class="section-head"><h2>Đóng góp phim mới</h2></div>
    <div class="panel">
      <div class="meta" style="margin-bottom:12px;">
        Nhập tên bộ phim bạn muốn bổ sung. Hệ thống sẽ kiểm tra và chuyển cho quản trị viên duyệt trước khi hiển thị chung.
      </div>
      <div class="controls" style="margin-bottom:0;">
        <input id="contribInput" placeholder="Nhập tên phim (ví dụ: Interstellar, Parasite, Mai...)" value="${esc(CONTRIB_QUERY)}" style="min-width:260px;"/>
        <button class="btn cta" id="contribSearchBtn" ${CONTRIB_LOADING ? "disabled" : ""}>${CONTRIB_LOADING ? "Đang tìm kiếm..." : "Tìm phim"}</button>
      </div>
      ${CONTRIB_MSG ? `<div class="meta" style="margin-top:10px;color:var(--gold);">${esc(CONTRIB_MSG)}</div>` : ""}
    </div>
    ${previewHtml}
    ${resultsHtml}`;
}

function syncRailSpotlight(index, smooth = true) {
  const rail = $("#homeRail");
  if (!rail || RAIL_LEN <= 0) return;
  RAIL_IDX = ((index % RAIL_LEN) + RAIL_LEN) % RAIL_LEN;
  const cards = rail.querySelectorAll(".poster-card");
  cards.forEach((card, i) => {
    card.classList.toggle("spotlight-active", i === RAIL_IDX);
    card.classList.toggle("spotlight-dim", i !== RAIL_IDX);
  });
  document.querySelectorAll("#railDots .rail-dot").forEach((dot, i) => {
    dot.classList.toggle("active", i === RAIL_IDX);
  });
  const target = cards[RAIL_IDX];
  if (target) {
    const targetLeft = target.offsetLeft - Math.max(0, (rail.clientWidth - target.clientWidth) / 2);
    rail.scrollTo({ left: Math.max(0, targetLeft), behavior: smooth ? "smooth" : "auto" });
  }
}

function resetRailTimer() {
  if (RAIL_TIMER) {
    clearInterval(RAIL_TIMER);
    RAIL_TIMER = null;
  }
  if (TAB === "home" && RAIL_LEN > 1) {
    RAIL_TIMER = setInterval(() => {
      syncRailSpotlight(RAIL_IDX + 1, true);
    }, 5000);
  }
}

function render() {
  const root = $("#app");
  if (!STATE) return;
  if (RAIL_TIMER) {
    clearInterval(RAIL_TIMER);
    RAIL_TIMER = null;
  }

  if (TAB === "home") {
    const recs = STATE.recommended || [];
    const hero = recs.length ? renderHero(recs[0]) : "";
    const railSlice = recs.slice(1, 10);
    RAIL_LEN = railSlice.length;
    if (RAIL_IDX >= RAIL_LEN) RAIL_IDX = 0;
    const railItems = railSlice.map((m, idx) => renderCard(m, idx + 2, idx)).join("");
    const railDots = railSlice.map((_, idx) => `<button class="rail-dot ${idx === RAIL_IDX ? "active" : ""}" data-rdot="${idx}" aria-label="Phim ${idx + 2}"></button>`).join("");
    const gridItems = recs.slice(10).map((m, idx) => renderCard(m, idx + 11, idx)).join("");
    root.innerHTML = `
      ${hero}
      ${railItems ? `
      <div class="rail-wrap">
        <div class="section-head">
          <div>
            <h2>Xu hướng theo gu của bạn</h2>
          </div>
          <div class="rail-nav">
            <button class="rail-btn" id="railPrev" aria-label="Phim trước">${I.chevL}</button>
            <button class="rail-btn" id="railNext" aria-label="Phim tiếp theo">${I.chevR}</button>
          </div>
        </div>
        <div class="rail" id="homeRail">${railItems}</div>
        ${RAIL_LEN > 1 ? `<div class="rail-dots" id="railDots">${railDots}</div>` : ""}
      </div>` : ""}
      ${gridItems ? `
      <div class="section-head">
        <div>
          <h2>Gợi ý tiếp theo</h2>
        </div>
      </div>
      <div class="grid">${gridItems}</div>` : ""}`;
    if ($("#homeRail") && RAIL_LEN > 0) {
      requestAnimationFrame(() => syncRailSpotlight(RAIL_IDX, false));
      resetRailTimer();
    }
    if ($("#railPrev") && $("#homeRail")) {
      $("#railPrev").onclick = () => { syncRailSpotlight(RAIL_IDX - 1, true); resetRailTimer(); };
      $("#railNext").onclick = () => { syncRailSpotlight(RAIL_IDX + 1, true); resetRailTimer(); };
    }
    root.querySelectorAll("[data-rdot]").forEach(dot => {
      dot.onclick = () => { syncRailSpotlight(Number(dot.dataset.rdot), true); resetRailTimer(); };
    });
  } else if (TAB === "discover") {
    const genreOpts = [`<option value="">Tất cả thể loại</option>`]
      .concat((STATE.genres || []).map(g => `<option value="${esc(g)}" ${g === DISCOVER_GENRE ? "selected" : ""}>${esc(genreVi(g))}</option>`))
      .join("");
    const genrePills = [`<button class="genre-pill ${DISCOVER_GENRE === "" ? "active" : ""}" data-gpill="">Tất cả</button>`]
      .concat((STATE.genres || []).slice(0, 14).map(g => `<button class="genre-pill ${DISCOVER_GENRE === g ? "active" : ""}" data-gpill="${esc(g)}">${esc(genreVi(g))}</button>`))
      .join("");
    const hasMore = DISCOVER.items.length < DISCOVER.total;
    root.innerHTML = `
      <div class="section-head">
        <h2>Khám phá kho phim</h2>
      </div>
      <div class="controls">
        <input id="q" placeholder="Tìm tên tiếng Việt, tiếng Anh hoặc nội dung…" value="${esc(DISCOVER_Q)}"/>
        <select id="genreSel">${genreOpts}</select>
        <select id="sortSel">
          <option value="bpr" ${DISCOVER_SORT === "bpr" ? "selected" : ""}>Sắp xếp: Đề xuất</option>
          <option value="year" ${DISCOVER_SORT === "year" ? "selected" : ""}>Sắp xếp: Mới nhất</option>
          <option value="title" ${DISCOVER_SORT === "title" ? "selected" : ""}>Sắp xếp: Tên A–Z</option>
        </select>
        <button class="btn cta" id="searchBtn">Lọc phim</button>
      </div>
      <div class="genre-bar">${genrePills}</div>
      ${DISCOVER.items.length ? `<div class="grid">${DISCOVER.items.map((m, i) => renderCard(m, null, i)).join("")}</div>` : "<div class='panel meta'>Không tìm thấy phim phù hợp.</div>"}
      ${hasMore ? `<div style="text-align:center;margin-top:22px;"><button class="btn primary" id="loadMoreBtn">Xem thêm phim</button></div>` : ""}`;

    $("#q").onkeydown = (e) => { if (e.key === "Enter") loadMovies(e.target.value, $("#genreSel").value, $("#sortSel").value, 0, false, true); };
    $("#genreSel").onchange = (e) => loadMovies($("#q").value, e.target.value, $("#sortSel").value, 0, false, true);
    $("#sortSel").onchange = (e) => loadMovies($("#q").value, $("#genreSel").value, e.target.value, 0, false, true);
    $("#searchBtn").onclick = () => loadMovies($("#q").value, $("#genreSel").value, $("#sortSel").value, 0, false, true);
    root.querySelectorAll("[data-gpill]").forEach(btn => {
      btn.onclick = () => loadMovies($("#q").value, btn.dataset.gpill, $("#sortSel").value, 0, false, true);
    });
    if ($("#loadMoreBtn")) {
      $("#loadMoreBtn").onclick = () => loadMovies(DISCOVER_Q, DISCOVER_GENRE, DISCOVER_SORT, DISCOVER.items.length, true);
    }
  } else if (TAB === "favorites") {
    root.innerHTML = `<div class="section-head"><h2>Phim yêu thích (${STATE.favorites.length})</h2></div>`
      + (STATE.favorites.length
        ? `<div class="grid">${STATE.favorites.map((m, i) => renderCard(m, null, i)).join("")}</div>`
        : `<div class="panel"><div class="meta" style="margin-bottom:12px;">Chưa có phim yêu thích. Hãy chọn phim bạn thích để cá nhân hóa gợi ý!</div><button class="btn primary" id="goDiscoverBtn">Khám phá kho phim</button></div>`);
    if ($("#goDiscoverBtn")) $("#goDiscoverBtn").onclick = () => { setNavActive("discover"); render(); };
  } else if (TAB === "watchlist") {
    root.innerHTML = `<div class="section-head"><h2>Danh sách xem sau (${STATE.watchlist.length})</h2></div>`
      + (STATE.watchlist.length
        ? `<div class="grid">${STATE.watchlist.map((m, i) => renderCard(m, null, i)).join("")}</div>`
        : `<div class="panel"><div class="meta" style="margin-bottom:12px;">Danh sách xem sau đang trống.</div><button class="btn primary" id="goDiscoverBtn2">Khám phá kho phim</button></div>`);
    if ($("#goDiscoverBtn2")) $("#goDiscoverBtn2").onclick = () => { setNavActive("discover"); render(); };
  } else {
    root.innerHTML = renderContributeTab();
    const runSearch = async () => {
      const q = ($("#contribInput")?.value || "").trim();
      CONTRIB_QUERY = q;
      if (!q) {
        CONTRIB_MSG = "Vui lòng nhập tên phim bạn muốn tìm.";
        render();
        return;
      }
      CONTRIB_LOADING = true;
      CONTRIB_PREVIEW = null;
      CONTRIB_MSG = "Đang tìm kiếm phim phù hợp...";
      render();
      try {
        const res = await fetch("/api/contribute/search?q=" + encodeURIComponent(q), { cache: "no-store" });
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || "Không thể tìm thấy phim lúc này. Vui lòng thử lại.");
        CONTRIB_RESULTS = data.results || [];
        CONTRIB_MSG = CONTRIB_RESULTS.length
          ? `Tìm thấy ${CONTRIB_RESULTS.length} kết quả. Hãy chọn đúng phim bạn muốn đóng góp.`
          : "Không tìm thấy phim phù hợp. Bạn thử nhập tên tiếng Anh hoặc tên đầy đủ hơn nhé.";
      } catch (err) {
        CONTRIB_RESULTS = [];
        CONTRIB_MSG = err.message || "Không thể tìm kiếm lúc này. Vui lòng kiểm tra kết nối mạng.";
      } finally {
        CONTRIB_LOADING = false;
        render();
      }
    };
    if ($("#contribSearchBtn")) $("#contribSearchBtn").onclick = runSearch;
    if ($("#contribInput")) $("#contribInput").onkeydown = (e) => { if (e.key === "Enter") runSearch(); };
    root.querySelectorAll("[data-cpreview]").forEach(btn => {
      btn.onclick = async () => {
        const tmdbId = Number(btn.dataset.cpreview);
        CONTRIB_LOADING = true;
        CONTRIB_MSG = "Đang kiểm tra thông tin phim...";
        render();
        try {
          const res = await fetch("/api/contribute/preview", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ tmdbId }),
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.error || "Không thể tải thông tin phim lúc này.");
          CONTRIB_PREVIEW = data;
          CONTRIB_MSG = data.reason || "";
        } catch (err) {
          CONTRIB_MSG = err.message || "Không thể kiểm tra phim lúc này. Vui lòng thử lại.";
        } finally {
          CONTRIB_LOADING = false;
          render();
        }
      };
    });
    if ($("#confirmContribBtn") && CONTRIB_PREVIEW?.movie) {
      $("#confirmContribBtn").onclick = async () => {
        const tmdbId = Number(CONTRIB_PREVIEW.movie.tmdbId);
        CONTRIB_LOADING = true;
        CONTRIB_MSG = "Đang gửi đóng góp của bạn...";
        render();
        try {
          const res = await fetch("/api/contribute/confirm", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              tmdbId,
              deviceId: "web-browser",
              deviceName: "Trình duyệt Web",
              platform: "web",
            }),
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.error || "Chưa thể gửi đóng góp lúc này.");
          if (data.submitted) {
            CONTRIB_MSG = data.message || "Đã gửi đóng góp! Phim đang chờ quản trị viên xét duyệt.";
            CONTRIB_PREVIEW = null;
            CONTRIB_RESULTS = [];
            CONTRIB_QUERY = "";
            showToast(CONTRIB_MSG);
          } else {
            CONTRIB_PREVIEW = data;
            CONTRIB_MSG = data.message || data.reason || "Phim này đã có trong kho phim rồi.";
          }
        } catch (err) {
          CONTRIB_MSG = err.message || "Không thể gửi đóng góp lúc này. Vui lòng thử lại sau.";
        } finally {
          CONTRIB_LOADING = false;
          render();
        }
      };
    }
  }
  bindCardEvents(root);
}

$("#detailModal").addEventListener("click", (e) => {
  if (e.target === $("#detailModal")) {
    ACTIVE_MOVIE = null;
    $("#detailModal").close();
  }
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && $("#detailModal").open) {
    ACTIVE_MOVIE = null;
  }
});

refresh();
loadMovies("", "", "bpr", 0, false);

// Silent background FL sync so Web automatically reflects global updates from APK devices
setInterval(async () => {
  try {
    if (document.hidden || $("#detailModal").open || TAB === "contribute") return;
    const res = await fetch("/api/fl/global?sinceVersion=" + LAST_FL_VERSION, { cache: "no-store" });
    if (!res.ok) return;
    const data = await res.json();
    if (Number(data.version || 0) > LAST_FL_VERSION) {
      await refresh();
      if (TAB === "discover") {
        await loadMovies(DISCOVER_Q, DISCOVER_GENRE, DISCOVER_SORT, 0, false);
      }
    }
  } catch (_) {}
}, 10000);
</script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    engine: LocalEngine
    prefer_exports: bool = True

    def log_message(self, fmt: str, *args: Any) -> None:
        print("[local]", self.address_string(), fmt % args)

    def _json(self, obj: Any, code: int = 200) -> None:
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _html(self, text: str) -> None:
        raw = text.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _read_json(self) -> dict[str, Any]:
        n = int(self.headers.get("Content-Length", "0") or 0)
        if n <= 0:
            return {}
        return json.loads(self.rfile.read(n).decode("utf-8") or "{}")

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path in {"/", "/index.html"}:
            self._html(PAGE)
            return
        if parsed.path in {"/admin", "/admin/"}:
            self._html(ADMIN_PAGE)
            return
        if parsed.path in {"/icon_app.png", "/favicon.ico"}:
            icon_path = ROOT / "icon_app" / "icon_app.png"
            if icon_path.is_file():
                raw = icon_path.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return
            self._json({"error": "not found"}, 404)
            return
        if parsed.path.startswith("/reports/") and parsed.path.endswith(".png"):
            name = Path(parsed.path).name
            chart_path = REPORTS_DIR / name
            if chart_path.is_file():
                raw = chart_path.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return
            self._json({"error": "not found"}, 404)
            return
        if parsed.path == "/api/state":
            self._json(self.engine.snapshot())
            return
        if parsed.path == "/api/movies":
            qs = parse_qs(parsed.query)
            q = (qs.get("q") or [""])[0].strip().lower()
            genre = (qs.get("genre") or [""])[0].strip()
            sort_by = (qs.get("sort") or ["bpr"])[0].strip().lower()
            offset = max(0, int((qs.get("offset") or ["0"])[0] or 0))
            limit = max(1, min(60, int((qs.get("limit") or ["24"])[0] or 24)))

            scores = self.engine.all_scores()
            rows = self.engine.visible_movies()
            if q:
                rows = [
                    m
                    for m in rows
                    if q in str(m.get("title", "")).lower()
                    or q in str(m.get("localTitle", "")).lower()
                    or q in str(m.get("overview", "")).lower()
                ]
            if genre:
                rows = [m for m in rows if genre in (m.get("genres") or [])]

            if sort_by == "tmdb":
                rows = sorted(rows, key=lambda m: float(m.get("voteAverage") or 0.0), reverse=True)
            elif sort_by == "year":
                rows = sorted(rows, key=lambda m: int(m.get("year") or 0), reverse=True)
            elif sort_by == "title":
                rows = sorted(rows, key=lambda m: str(m.get("localTitle") or m.get("title") or "").lower())
            else:
                rows = sorted(rows, key=lambda m: float(scores[int(m["itemIndex"])]), reverse=True)

            total = len(rows)
            page_rows = rows[offset : offset + limit]
            items = [self.engine.movie_payload(m, float(scores[int(m["itemIndex"])])) for m in page_rows]
            self._json({"items": items, "total": total, "offset": offset, "limit": limit})
            return
        if parsed.path == "/api/movie":
            qs = parse_qs(parsed.query)
            mid = int((qs.get("id") or ["0"])[0] or 0)
            movie = self.engine.movie_by_id.get(mid)
            if not movie:
                self._json({"error": "Không tìm thấy phim này."}, 404)
                return
            movie = self.engine.ensure_trailer(movie)
            payload = self.engine.movie_payload(movie)
            payload["similar"] = self.engine.similar_movies(int(movie["itemIndex"]), limit=6)
            self._json(payload)
            return
        if parsed.path == "/api/contribute/search":
            qs = parse_qs(parsed.query)
            q = (qs.get("q") or [""])[0].strip()
            try:
                self._json(self.engine.search_tmdb_for_contribution(q))
            except Exception as err:
                self._json({"error": str(err)}, 400)
            return
        if parsed.path == "/api/app/ping":
            self._json({"ok": True, "service": "EdgeRec"})
            return
        if parsed.path == "/api/fl/global":
            qs = parse_qs(parsed.query)
            try:
                since_ver = max(0, int((qs.get("sinceVersion") or ["0"])[0] or 0))
            except Exception:
                since_ver = 0
            self._json(self.engine.get_global_fl_payload(since_version=since_ver))
            return
        if parsed.path == "/api/app/sync":
            qs = parse_qs(parsed.query)
            after_id = int((qs.get("afterId") or ["0"])[0] or 0)
            overrides = self.engine.admin_db.get_movie_overrides()
            hidden_ids = [mid for mid, ov in overrides.items() if ov.get("hidden") or ov.get("deleted")]
            added_movies = [
                m
                for m in self.engine.visible_movies()
                if m.get("userContributed") and int(m["movieId"]) > after_id
            ]
            self._json(
                {
                    "hiddenMovieIds": hidden_ids,
                    "addedMovies": added_movies,
                    "totalVisible": len(self.engine.visible_movies()),
                }
            )
            return
        if parsed.path == "/api/admin/overview":
            eng = self.engine
            overrides = eng.admin_db.get_movie_overrides()
            total_non_deleted = 0
            hidden_count = 0
            contributed_count = 0
            for m in eng.movies:
                ov = overrides.get(int(m["movieId"])) or {}
                if ov.get("deleted"):
                    continue
                total_non_deleted += 1
                if ov.get("hidden"):
                    hidden_count += 1
                if m.get("userContributed"):
                    contributed_count += 1
            self._json(
                {
                    "summary": eng.admin_db.summary(),
                    "catalog": {
                        "totalMovies": total_non_deleted,
                        "visibleMovies": total_non_deleted - hidden_count,
                        "hiddenMovies": hidden_count,
                        "contributedMovies": contributed_count,
                    },
                    "flBackgroundStatus": eng.fl_status,
                    "users": eng.admin_db.list_users(),
                    "contributions": eng.admin_db.list_contributions(),
                    "reports": eng.admin_db.list_reports(),
                }
            )
            return
        if parsed.path == "/api/admin/movies":
            qs = parse_qs(parsed.query)
            q = (qs.get("q") or [""])[0].strip().lower()
            flt = (qs.get("filter") or ["all"])[0].strip().lower()
            offset = max(0, int((qs.get("offset") or ["0"])[0] or 0))
            limit = max(1, min(100, int((qs.get("limit") or ["24"])[0] or 24)))
            overrides = self.engine.admin_db.get_movie_overrides()

            rows = []
            for m in self.engine.movies:
                ov = overrides.get(int(m["movieId"])) or {}
                if ov.get("deleted"):
                    continue
                is_hidden = bool(ov.get("hidden"))
                if flt == "visible" and is_hidden:
                    continue
                if flt == "hidden" and not is_hidden:
                    continue
                if flt == "contributed" and not m.get("userContributed"):
                    continue
                if q:
                    if (
                        q not in str(m.get("title", "")).lower()
                        and q not in str(m.get("localTitle", "")).lower()
                        and q not in str(m.get("movieId", ""))
                    ):
                        continue
                rows.append({**m, "hidden": is_hidden})
            rows.sort(key=lambda x: int(x["movieId"]), reverse=True)
            total = len(rows)
            self._json(
                {
                    "items": rows[offset : offset + limit],
                    "total": total,
                    "offset": offset,
                    "limit": limit,
                }
            )
            return
        self._json({"error": "Không tìm thấy đường dẫn yêu cầu."}, 404)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        body = self._read_json()
        mid = int(body.get("movieId", 0) or 0)
        movie = self.engine.movie_by_id.get(mid) if mid else None
        eng = self.engine
        if parsed.path == "/api/contribute/preview":
            try:
                tmdb_id = int(body.get("tmdbId", 0) or 0)
                self._json(eng.preview_contribution(tmdb_id))
            except Exception as err:
                self._json({"error": str(err)}, 400)
            return
        if parsed.path == "/api/contribute/confirm":
            try:
                tmdb_id = int(body.get("tmdbId", 0) or 0)
                self._json(
                    eng.submit_pending_contribution(
                        tmdb_id=tmdb_id,
                        device_id=str(body.get("deviceId") or "web-browser"),
                        device_name=str(body.get("deviceName") or "Trình duyệt Web"),
                        platform=str(body.get("platform") or "web"),
                    )
                )
            except Exception as err:
                self._json({"error": str(err)}, 400)
            return
        if parsed.path == "/api/app/contribute/submit":
            try:
                meta = body.get("movie")
                self._json(
                    eng.submit_pending_contribution(
                        tmdb_id=int(body.get("tmdbId", 0) or 0) if not meta else None,
                        meta_override=meta if isinstance(meta, dict) else None,
                        device_id=str(body.get("deviceId") or "android-device"),
                        device_name=str(body.get("deviceName") or "Thiết bị Android"),
                        platform=str(body.get("platform") or "android"),
                    )
                )
            except Exception as err:
                self._json({"error": str(err)}, 400)
            return
        if parsed.path == "/api/app/heartbeat":
            try:
                user = eng.admin_db.upsert_user(
                    device_id=str(body.get("deviceId") or "android-device"),
                    device_name=str(body.get("deviceName") or "Thiết bị Android"),
                    platform=str(body.get("platform") or "android"),
                    interactions_count=body.get("interactionsCount"),
                    fl_rounds=body.get("flRounds"),
                )
                self._json({"ok": True, "user": user})
            except Exception as err:
                self._json({"error": str(err)}, 400)
            return
        if parsed.path == "/api/app/reports":
            try:
                rep = eng.admin_db.submit_report(
                    movie_id=int(body.get("movieId", 0) or 0),
                    movie_title=str(body.get("movieTitle") or (movie["title"] if movie else "Phim")),
                    device_id=str(body.get("deviceId") or "android-device"),
                    device_name=str(body.get("deviceName") or "Thiết bị Android"),
                    platform=str(body.get("platform") or "android"),
                    report_type=str(body.get("reportType") or "wrong_info"),
                    description=str(body.get("description") or ""),
                )
                self._json({"ok": True, "report": rep})
            except Exception as err:
                self._json({"error": str(err)}, 400)
            return
        if parsed.path.startswith("/api/admin/contributions/") and parsed.path.endswith("/approve"):
            try:
                cid = int(parsed.path.split("/")[-2])
                self._json(eng.approve_pending_contribution(cid, str(body.get("note") or "")))
            except Exception as err:
                self._json({"error": str(err)}, 400)
            return
        if parsed.path.startswith("/api/admin/contributions/") and parsed.path.endswith("/reject"):
            try:
                cid = int(parsed.path.split("/")[-2])
                self._json(eng.reject_pending_contribution(cid, str(body.get("note") or "")))
            except Exception as err:
                self._json({"error": str(err)}, 400)
            return
        if parsed.path == "/api/admin/movies":
            try:
                added = eng.admin_add_movie(body)
                self._json({"ok": True, "movie": added})
            except Exception as err:
                self._json({"error": str(err)}, 400)
            return
        if parsed.path.startswith("/api/admin/movies/") and parsed.path.endswith("/visibility"):
            try:
                target_id = int(parsed.path.split("/")[-2])
                eng.admin_db.set_movie_override(target_id, hidden=bool(body.get("hidden")))
                self._json({"ok": True})
            except Exception as err:
                self._json({"error": str(err)}, 400)
            return
        if parsed.path.startswith("/api/admin/reports/"):
            try:
                rid = int(parsed.path.rsplit("/", 1)[-1])
                updated = eng.admin_db.resolve_report(
                    rid,
                    status=str(body.get("status") or "resolved"),
                    admin_note=str(body.get("note") or ""),
                )
                if not updated:
                    self._json({"error": "Không tìm thấy báo cáo."}, 404)
                    return
                self._json({"ok": True, "report": updated})
            except Exception as err:
                self._json({"error": str(err)}, 400)
            return
        if parsed.path == "/api/fl/submit":
            try:
                since_ver = max(0, int(body.get("sinceVersion", 0) or 0))
                inter_cnt = body.get("interactionsCount")
                fl_rounds = body.get("flRounds")
                payload = eng.submit_client_fl_updates(
                    device_id=str(body.get("deviceId") or "android-device"),
                    device_name=str(body.get("deviceName") or "Thiết bị Android"),
                    platform=str(body.get("platform") or "android"),
                    interactions_count=int(inter_cnt) if inter_cnt is not None else None,
                    fl_rounds=int(fl_rounds) if fl_rounds is not None else None,
                    since_version=since_ver,
                    updates=list(body.get("updates") or []),
                )
                self._json({"ok": True, **payload})
            except Exception as err:
                self._json({"error": str(err)}, 400)
            return
        if parsed.path == "/api/like" and movie:
            if mid in eng.favorites:
                eng.favorites.discard(mid)
                eng.retrain_from_history(f"Đã bỏ yêu thích: {movie['title']}")
            else:
                eng.favorites.add(mid)
                eng.retrain_from_history(f"Đã thêm vào Yêu thích: {movie['title']}")
            eng.sync_web_federated_deltas()
            self._json(eng.snapshot())
            return
        if parsed.path == "/api/watchlist" and movie:
            if mid in eng.watchlist:
                eng.watchlist.discard(mid)
            else:
                eng.watchlist.add(mid)
            eng.status = "Đã cập nhật danh sách Xem sau"
            eng._save_web_state()
            self._json(eng.snapshot())
            return
        if parsed.path == "/api/rate" and movie:
            stars = max(1, min(5, int(body.get("stars", 5) or 5)))
            eng.ratings[mid] = stars
            eng.retrain_from_history(f"Đã lưu đánh giá {stars}★ cho phim {movie['title']}")
            eng.sync_web_federated_deltas()
            self._json(eng.snapshot())
            return
        if parsed.path == "/api/retrain":
            eng.retrain_from_history("Đã cập nhật lại gợi ý phim")
            eng.sync_web_federated_deltas()
            self._json(eng.snapshot())
            return
        if parsed.path == "/api/reload":
            catalog, payload = load_artifacts(prefer_exports=self.prefer_exports)
            eng.reload(catalog, payload)
            self._json(eng.snapshot())
            return
        if parsed.path == "/api/reset":
            assert eng.cold is not None
            eng.user = eng.cold.copy()
            eng.favorites.clear()
            eng.watchlist.clear()
            eng.ratings.clear()
            eng.update_count = 0
            eng.last_loss = 0.0
            eng.status = "Đã đặt lại gợi ý về mặc định"
            if eng.state_file.is_file():
                try:
                    eng.state_file.unlink()
                except Exception:
                    pass
            eng.sync_web_federated_deltas()
            self._json(eng.snapshot())
            return
        self._json({"error": "Yêu cầu không hợp lệ."}, 400)

    def do_PUT(self) -> None:
        parsed = urlparse(self.path)
        body = self._read_json()
        eng = self.engine
        if parsed.path.startswith("/api/admin/movies/"):
            try:
                target_id = int(parsed.path.rsplit("/", 1)[-1])
                updated = eng.admin_edit_movie(target_id, body)
                self._json({"ok": True, "movie": updated})
            except Exception as err:
                self._json({"error": str(err)}, 400)
            return
        if parsed.path.startswith("/api/admin/users/"):
            from urllib.parse import unquote

            dev_id = unquote(parsed.path.rsplit("/", 1)[-1])
            updated = eng.admin_db.update_user(
                dev_id,
                status=body.get("status"),
                device_name=body.get("deviceName"),
            )
            if not updated:
                self._json({"error": "Không tìm thấy thiết bị này."}, 404)
                return
            self._json({"ok": True, "user": updated})
            return
        self._json({"error": "Không tìm thấy đường dẫn."}, 404)

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        eng = self.engine
        if parsed.path.startswith("/api/admin/movies/"):
            try:
                target_id = int(parsed.path.rsplit("/", 1)[-1])
                eng.admin_delete_movie(target_id)
                self._json({"ok": True})
            except Exception as err:
                self._json({"error": str(err)}, 400)
            return
        if parsed.path.startswith("/api/admin/users/"):
            from urllib.parse import unquote

            dev_id = unquote(parsed.path.rsplit("/", 1)[-1])
            if eng.admin_db.delete_user(dev_id):
                self._json({"ok": True})
            else:
                self._json({"error": "Không tìm thấy thiết bị này."}, 404)
            return
        self._json({"error": "Không tìm thấy đường dẫn."}, 404)


class EdgeRecHTTPServer(ThreadingHTTPServer):
    # Prevent Windows SO_REUSEADDR from silently overlapping an already-running serve.py.
    allow_reuse_address = False


def main() -> None:
    cfg = ServeConfig()
    parser = argparse.ArgumentParser(description="Run local EdgeRec web preview server.")
    parser.add_argument("--host", default=cfg.host)
    parser.add_argument("--port", type=int, default=cfg.port)
    args = parser.parse_args()

    catalog, payload = load_artifacts(prefer_exports=cfg.prefer_exports)
    Handler.prefer_exports = cfg.prefer_exports
    Handler.engine = LocalEngine(catalog, payload)
    try:
        httpd = EdgeRecHTTPServer((args.host, args.port), Handler)
    except OSError as err:
        print(
            f"[Lỗi] Không mở được cổng {args.host}:{args.port} ({err}). "
            f"Có thể một tiến trình serve.py cũ đang chạy — hãy tắt tiến trình đó (Ctrl+C) "
            f"hoặc chạy cổng khác: python -m ml.src.serve --port {args.port + 1}",
            flush=True,
        )
        return
    display_host = "127.0.0.1" if args.host == "0.0.0.0" else args.host
    url = f"http://{display_host}:{args.port}"
    print(f"EdgeRec web preview → {url}", flush=True)
    print(f"EdgeRec Admin Dashboard → {url}/admin", flush=True)
    if args.host == "0.0.0.0":
        import socket

        lan_ips: list[str] = []
        try:
            for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
                ip = info[4][0]
                if not ip.startswith("127.") and ip not in lan_ips:
                    lan_ips.append(ip)
        except Exception:
            pass
        for ip in lan_ips:
            print(f"EdgeRec LAN (cho điện thoại thật) → http://{ip}:{args.port} (Admin: /admin)", flush=True)
    print(
        f"Catalog: {len(catalog['movies'])} phim · dim={payload.get('embeddingDim')} · "
        f"{Handler.engine.poster_count}/{len(catalog['movies'])} poster · "
        f"{Handler.engine.vi_overview_count} mô tả tiếng Việt",
        flush=True,
    )
    print("Ctrl+C để dừng. Chưa build APK.", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
        httpd.server_close()


if __name__ == "__main__":
    main()
