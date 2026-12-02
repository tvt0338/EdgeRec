from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from ml.src.config import ADMIN_DB_FILE, PROCESSED_DIR


class AdminDatabase:
    """Persistent SQLite storage for EdgeRec devices/users, pending contributions, reports, and catalog overrides."""

    def __init__(self, db_path: Path = ADMIN_DB_FILE) -> None:
        self.db_path = db_path
        self._lock = threading.RLock()
        PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    device_id TEXT PRIMARY KEY,
                    device_name TEXT NOT NULL,
                    platform TEXT NOT NULL DEFAULT 'android',
                    status TEXT NOT NULL DEFAULT 'active',
                    interactions_count INTEGER NOT NULL DEFAULT 0,
                    contributions_count INTEGER NOT NULL DEFAULT 0,
                    fl_rounds INTEGER NOT NULL DEFAULT 0,
                    last_seen INTEGER NOT NULL,
                    created_at INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS contributions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    device_id TEXT NOT NULL,
                    device_name TEXT NOT NULL,
                    tmdb_id INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    original_title TEXT NOT NULL DEFAULT '',
                    local_title TEXT NOT NULL DEFAULT '',
                    year INTEGER,
                    genres_json TEXT NOT NULL DEFAULT '[]',
                    overview TEXT NOT NULL DEFAULT '',
                    overview_lang TEXT NOT NULL DEFAULT '',
                    poster_url TEXT NOT NULL DEFAULT '',
                    vote_average REAL NOT NULL DEFAULT 0.0,
                    trailer_key TEXT NOT NULL DEFAULT '',
                    trailer_url TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'pending',
                    duplicate_warning TEXT NOT NULL DEFAULT '',
                    admin_note TEXT NOT NULL DEFAULT '',
                    approved_movie_id INTEGER,
                    created_at INTEGER NOT NULL,
                    reviewed_at INTEGER
                );

                CREATE TABLE IF NOT EXISTS reports (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    movie_id INTEGER NOT NULL,
                    movie_title TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    device_name TEXT NOT NULL,
                    report_type TEXT NOT NULL DEFAULT 'wrong_info',
                    description TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'open',
                    admin_note TEXT NOT NULL DEFAULT '',
                    created_at INTEGER NOT NULL,
                    resolved_at INTEGER
                );

                CREATE TABLE IF NOT EXISTS movie_overrides (
                    movie_id INTEGER PRIMARY KEY,
                    hidden INTEGER NOT NULL DEFAULT 0,
                    deleted INTEGER NOT NULL DEFAULT 0,
                    updated_at INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS fl_client_item_deltas (
                    device_id TEXT NOT NULL,
                    movie_id INTEGER NOT NULL,
                    delta_emb_json TEXT NOT NULL,
                    delta_bias REAL NOT NULL DEFAULT 0.0,
                    weight REAL NOT NULL DEFAULT 1.0,
                    updated_at INTEGER NOT NULL,
                    PRIMARY KEY (device_id, movie_id)
                );

                CREATE TABLE IF NOT EXISTS fl_item_versions (
                    movie_id INTEGER PRIMARY KEY,
                    version INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS fl_global_state (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    version INTEGER NOT NULL DEFAULT 0,
                    total_rounds INTEGER NOT NULL DEFAULT 0,
                    updated_at INTEGER NOT NULL DEFAULT 0
                );

                INSERT OR IGNORE INTO fl_global_state (id, version, total_rounds, updated_at)
                VALUES (1, 0, 0, 0);
                """
            )

    # ── Device Users ──────────────────────────────────────────────────────────

    def upsert_user(
        self,
        device_id: str,
        device_name: str,
        platform: str = "android",
        interactions_count: int | None = None,
        fl_rounds: int | None = None,
    ) -> dict[str, Any]:
        now = int(time.time() * 1000)
        clean_id = (device_id or "unknown-device").strip()[:120]
        clean_name = (device_name or "Thiết bị chưa đặt tên").strip()[:120]
        clean_plat = (platform or "android").strip()[:32]

        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE device_id = ?", (clean_id,)).fetchone()
            if row is None:
                conn.execute(
                    """
                    INSERT INTO users (
                        device_id, device_name, platform, status,
                        interactions_count, contributions_count, fl_rounds, last_seen, created_at
                    ) VALUES (?, ?, ?, 'active', ?, 0, ?, ?, ?)
                    """,
                    (
                        clean_id,
                        clean_name,
                        clean_plat,
                        max(0, int(interactions_count or 0)),
                        max(0, int(fl_rounds or 0)),
                        now,
                        now,
                    ),
                )
            else:
                next_inter = (
                    max(int(row["interactions_count"]), int(interactions_count))
                    if interactions_count is not None
                    else int(row["interactions_count"])
                )
                next_fl = (
                    max(int(row["fl_rounds"]), int(fl_rounds))
                    if fl_rounds is not None
                    else int(row["fl_rounds"])
                )
                conn.execute(
                    """
                    UPDATE users
                    SET device_name = ?, platform = ?, interactions_count = ?, fl_rounds = ?, last_seen = ?
                    WHERE device_id = ?
                    """,
                    (clean_name, clean_plat, next_inter, next_fl, now, clean_id),
                )
            updated = conn.execute("SELECT * FROM users WHERE device_id = ?", (clean_id,)).fetchone()
            return dict(updated) if updated else {}

    def is_user_blocked(self, device_id: str) -> bool:
        clean_id = (device_id or "").strip()
        if not clean_id:
            return False
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT status FROM users WHERE device_id = ?", (clean_id,)).fetchone()
            return bool(row and row["status"] == "blocked")

    def list_users(self, query: str = "", status: str = "") -> list[dict[str, Any]]:
        q = query.strip().lower()
        st = status.strip().lower()
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM users ORDER BY last_seen DESC").fetchall()
        out = [dict(r) for r in rows]
        if st:
            out = [u for u in out if str(u.get("status", "")).lower() == st]
        if q:
            out = [
                u
                for u in out
                if q in str(u.get("device_name", "")).lower()
                or q in str(u.get("device_id", "")).lower()
                or q in str(u.get("platform", "")).lower()
            ]
        return out

    def update_user(
        self,
        device_id: str,
        *,
        status: str | None = None,
        device_name: str | None = None,
    ) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE device_id = ?", (device_id,)).fetchone()
            if row is None:
                return None
            next_status = status if status in {"active", "blocked"} else row["status"]
            next_name = device_name.strip()[:120] if device_name and device_name.strip() else row["device_name"]
            conn.execute(
                "UPDATE users SET status = ?, device_name = ? WHERE device_id = ?",
                (next_status, next_name, device_id),
            )
            updated = conn.execute("SELECT * FROM users WHERE device_id = ?", (device_id,)).fetchone()
            return dict(updated) if updated else None

    def delete_user(self, device_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM users WHERE device_id = ?", (device_id,))
            return cur.rowcount > 0

    # ── Pending Contributions ─────────────────────────────────────────────────

    def submit_contribution(
        self,
        *,
        device_id: str,
        device_name: str,
        platform: str,
        meta: dict[str, Any],
        duplicate_warning: str = "",
    ) -> dict[str, Any]:
        self.upsert_user(device_id, device_name, platform=platform)
        now = int(time.time() * 1000)
        tmdb_id = int(meta["tmdbId"])

        with self._lock, self._connect() as conn:
            existing_pending = conn.execute(
                "SELECT * FROM contributions WHERE tmdb_id = ? AND status = 'pending'",
                (tmdb_id,),
            ).fetchone()
            if existing_pending is not None:
                item = self._contrib_row_to_dict(existing_pending)
                item["alreadyPending"] = True
                return item

            cur = conn.execute(
                """
                INSERT INTO contributions (
                    device_id, device_name, tmdb_id, title, original_title, local_title,
                    year, genres_json, overview, overview_lang, poster_url, vote_average,
                    trailer_key, trailer_url, status, duplicate_warning, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)
                """,
                (
                    device_id.strip()[:120],
                    device_name.strip()[:120],
                    tmdb_id,
                    str(meta.get("title") or "").strip(),
                    str(meta.get("originalTitle") or "").strip(),
                    str(meta.get("localTitle") or "").strip(),
                    meta.get("year"),
                    json.dumps(meta.get("genres") or ["Drama"], ensure_ascii=False),
                    str(meta.get("overview") or "").strip(),
                    str(meta.get("overviewLang") or "").strip(),
                    str(meta.get("posterUrl") or "").strip(),
                    float(meta.get("voteAverage") or 0.0),
                    str(meta.get("trailerKey") or "").strip(),
                    str(meta.get("trailerUrl") or "").strip(),
                    duplicate_warning,
                    now,
                ),
            )
            conn.execute(
                "UPDATE users SET contributions_count = contributions_count + 1, last_seen = ? WHERE device_id = ?",
                (now, device_id.strip()[:120]),
            )
            created = conn.execute("SELECT * FROM contributions WHERE id = ?", (cur.lastrowid,)).fetchone()
            item = self._contrib_row_to_dict(created)
            item["alreadyPending"] = False
            return item

    def list_contributions(self, status: str = "") -> list[dict[str, Any]]:
        st = status.strip().lower()
        with self._lock, self._connect() as conn:
            if st in {"pending", "approved", "rejected"}:
                rows = conn.execute(
                    "SELECT * FROM contributions WHERE status = ? ORDER BY created_at DESC",
                    (st,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM contributions ORDER BY created_at DESC").fetchall()
        return [self._contrib_row_to_dict(r) for r in rows]

    def get_contribution(self, contrib_id: int) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM contributions WHERE id = ?", (int(contrib_id),)).fetchone()
        return self._contrib_row_to_dict(row) if row else None

    def mark_contribution(
        self,
        contrib_id: int,
        *,
        status: str,
        admin_note: str = "",
        approved_movie_id: int | None = None,
    ) -> dict[str, Any] | None:
        now = int(time.time() * 1000)
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM contributions WHERE id = ?", (int(contrib_id),)).fetchone()
            if row is None:
                return None
            conn.execute(
                """
                UPDATE contributions
                SET status = ?, admin_note = ?, approved_movie_id = ?, reviewed_at = ?
                WHERE id = ?
                """,
                (status, admin_note.strip(), approved_movie_id, now, int(contrib_id)),
            )
            updated = conn.execute("SELECT * FROM contributions WHERE id = ?", (int(contrib_id),)).fetchone()
            return self._contrib_row_to_dict(updated) if updated else None

    @staticmethod
    def _contrib_row_to_dict(row: sqlite3.Row | None) -> dict[str, Any]:
        if row is None:
            return {}
        d = dict(row)
        try:
            d["genres"] = json.loads(d.pop("genres_json", "[]"))
        except Exception:
            d["genres"] = ["Drama"]
        return d

    # ── Reports ───────────────────────────────────────────────────────────────

    def submit_report(
        self,
        *,
        movie_id: int,
        movie_title: str,
        device_id: str,
        device_name: str,
        platform: str,
        report_type: str,
        description: str,
    ) -> dict[str, Any]:
        self.upsert_user(device_id, device_name, platform=platform)
        now = int(time.time() * 1000)
        rtype = report_type if report_type in {"wrong_info", "duplicate", "broken_media", "other"} else "other"
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO reports (
                    movie_id, movie_title, device_id, device_name,
                    report_type, description, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'open', ?)
                """,
                (
                    int(movie_id),
                    movie_title.strip()[:200],
                    device_id.strip()[:120],
                    device_name.strip()[:120],
                    rtype,
                    description.strip()[:600],
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM reports WHERE id = ?", (cur.lastrowid,)).fetchone()
            return dict(row) if row else {}

    def list_reports(self, status: str = "") -> list[dict[str, Any]]:
        st = status.strip().lower()
        with self._lock, self._connect() as conn:
            if st in {"open", "resolved", "dismissed"}:
                rows = conn.execute(
                    "SELECT * FROM reports WHERE status = ? ORDER BY created_at DESC",
                    (st,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM reports ORDER BY created_at DESC").fetchall()
        return [dict(r) for r in rows]

    def resolve_report(
        self,
        report_id: int,
        *,
        status: str,
        admin_note: str = "",
    ) -> dict[str, Any] | None:
        if status not in {"open", "resolved", "dismissed"}:
            status = "resolved"
        now = int(time.time() * 1000)
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM reports WHERE id = ?", (int(report_id),)).fetchone()
            if row is None:
                return None
            conn.execute(
                "UPDATE reports SET status = ?, admin_note = ?, resolved_at = ? WHERE id = ?",
                (status, admin_note.strip(), now if status != "open" else None, int(report_id)),
            )
            updated = conn.execute("SELECT * FROM reports WHERE id = ?", (int(report_id),)).fetchone()
            return dict(updated) if updated else None

    # ── Movie Overrides (Hide / Delete) ───────────────────────────────────────

    def set_movie_override(self, movie_id: int, *, hidden: bool | None = None, deleted: bool | None = None) -> None:
        now = int(time.time() * 1000)
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM movie_overrides WHERE movie_id = ?", (int(movie_id),)).fetchone()
            cur_h = bool(row["hidden"]) if row else False
            cur_d = bool(row["deleted"]) if row else False
            next_h = int(cur_h if hidden is None else hidden)
            next_d = int(cur_d if deleted is None else deleted)
            conn.execute(
                """
                INSERT INTO movie_overrides (movie_id, hidden, deleted, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(movie_id) DO UPDATE SET hidden = excluded.hidden, deleted = excluded.deleted, updated_at = excluded.updated_at
                """,
                (int(movie_id), next_h, next_d, now),
            )

    def get_movie_overrides(self) -> dict[int, dict[str, bool]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM movie_overrides").fetchall()
        return {
            int(r["movie_id"]): {"hidden": bool(r["hidden"]), "deleted": bool(r["deleted"])}
            for r in rows
        }

    # ── Dashboard Summary ─────────────────────────────────────────────────────

    def summary(self) -> dict[str, Any]:
        with self._lock, self._connect() as conn:
            total_users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            active_users = conn.execute("SELECT COUNT(*) FROM users WHERE status = 'active'").fetchone()[0]
            blocked_users = conn.execute("SELECT COUNT(*) FROM users WHERE status = 'blocked'").fetchone()[0]
            total_contrib = conn.execute("SELECT COUNT(*) FROM contributions").fetchone()[0]
            pending_contrib = conn.execute("SELECT COUNT(*) FROM contributions WHERE status = 'pending'").fetchone()[0]
            approved_contrib = conn.execute("SELECT COUNT(*) FROM contributions WHERE status = 'approved'").fetchone()[0]
            rejected_contrib = conn.execute("SELECT COUNT(*) FROM contributions WHERE status = 'rejected'").fetchone()[0]
            open_reports = conn.execute("SELECT COUNT(*) FROM reports WHERE status = 'open'").fetchone()[0]
            total_reports = conn.execute("SELECT COUNT(*) FROM reports").fetchone()[0]
        return {
            "totalUsers": int(total_users),
            "activeUsers": int(active_users),
            "blockedUsers": int(blocked_users),
            "totalContributions": int(total_contrib),
            "pendingContributions": int(pending_contrib),
            "approvedContributions": int(approved_contrib),
            "rejectedContributions": int(rejected_contrib),
            "openReports": int(open_reports),
            "totalReports": int(total_reports),
        }

    # ── Live Cross-Device Federated Learning (Sparse FedAvg) ──────────────────

    def get_fl_state(self) -> dict[str, int]:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT version, total_rounds, updated_at FROM fl_global_state WHERE id = 1").fetchone()
            if row is None:
                return {"version": 0, "totalRounds": 0, "updatedAt": 0}
            return {
                "version": int(row["version"]),
                "totalRounds": int(row["total_rounds"]),
                "updatedAt": int(row["updated_at"]),
            }

    def replace_device_fl_deltas(
        self,
        *,
        device_id: str,
        device_name: str,
        platform: str,
        interactions_count: int | None,
        fl_rounds: int | None,
        updates: list[dict[str, Any]],
    ) -> tuple[int, list[int]]:
        """Replace a device's sparse item deltas idempotently and bump global FL version."""
        clean_id = (device_id or "unknown-device").strip()[:120]
        self.upsert_user(
            clean_id,
            device_name,
            platform=platform,
            interactions_count=interactions_count,
            fl_rounds=fl_rounds,
        )
        now = int(time.time() * 1000)

        with self._lock, self._connect() as conn:
            old_rows = conn.execute(
                "SELECT movie_id FROM fl_client_item_deltas WHERE device_id = ?",
                (clean_id,),
            ).fetchall()
            affected: set[int] = {int(r["movie_id"]) for r in old_rows}

            conn.execute("DELETE FROM fl_client_item_deltas WHERE device_id = ?", (clean_id,))

            for item in updates:
                mid = int(item["movieId"])
                d_emb = [float(x) for x in (item.get("deltaEmb") or [])]
                d_bias = float(item.get("deltaBias", 0.0))
                weight = max(0.1, min(10.0, float(item.get("weight", 1.0))))
                affected.add(mid)
                conn.execute(
                    """
                    INSERT INTO fl_client_item_deltas (
                        device_id, movie_id, delta_emb_json, delta_bias, weight, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (clean_id, mid, json.dumps(d_emb), d_bias, weight, now),
                )

            state_row = conn.execute("SELECT version, total_rounds FROM fl_global_state WHERE id = 1").fetchone()
            cur_ver = int(state_row["version"]) if state_row else 0
            cur_rounds = int(state_row["total_rounds"]) if state_row else 0

            if affected:
                next_ver = cur_ver + 1
                next_rounds = cur_rounds + 1
                conn.execute(
                    "UPDATE fl_global_state SET version = ?, total_rounds = ?, updated_at = ? WHERE id = 1",
                    (next_ver, next_rounds, now),
                )
                for mid in affected:
                    conn.execute(
                        """
                        INSERT INTO fl_item_versions (movie_id, version) VALUES (?, ?)
                        ON CONFLICT(movie_id) DO UPDATE SET version = excluded.version
                        """,
                        (mid, next_ver),
                    )
            else:
                next_ver = cur_ver

        return next_ver, sorted(affected)

    def get_changed_fl_movie_ids(self, since_version: int) -> list[int]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT movie_id FROM fl_item_versions WHERE version > ? ORDER BY movie_id ASC",
                (int(since_version),),
            ).fetchall()
        return [int(r["movie_id"]) for r in rows]

    def get_aggregated_fl_deltas(
        self,
        movie_ids: list[int] | None = None,
        *,
        prior_weight: float = 1.0,
    ) -> dict[int, tuple[list[float], float]]:
        """Compute FedAvg aggregated item deltas per movie across all contributing devices."""
        with self._lock, self._connect() as conn:
            if movie_ids is not None:
                if not movie_ids:
                    return {}
                placeholders = ",".join("?" for _ in movie_ids)
                rows = conn.execute(
                    f"SELECT movie_id, delta_emb_json, delta_bias, weight FROM fl_client_item_deltas WHERE movie_id IN ({placeholders})",
                    [int(x) for x in movie_ids],
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT movie_id, delta_emb_json, delta_bias, weight FROM fl_client_item_deltas"
                ).fetchall()

        acc_emb: dict[int, list[float]] = {}
        acc_bias: dict[int, float] = {}
        acc_weight: dict[int, float] = {}

        for row in rows:
            mid = int(row["movie_id"])
            w = max(0.1, float(row["weight"]))
            try:
                emb = [float(x) for x in json.loads(row["delta_emb_json"])]
            except Exception:
                continue
            bias = float(row["delta_bias"])
            if mid not in acc_emb:
                acc_emb[mid] = [v * w for v in emb]
                acc_bias[mid] = bias * w
                acc_weight[mid] = w
            else:
                cur = acc_emb[mid]
                if len(cur) == len(emb):
                    for idx, val in enumerate(emb):
                        cur[idx] += val * w
                    acc_bias[mid] += bias * w
                    acc_weight[mid] += w

        out: dict[int, tuple[list[float], float]] = {}
        for mid, sum_emb in acc_emb.items():
            denom = max(1e-6, float(prior_weight) + acc_weight[mid])
            out[mid] = ([v / denom for v in sum_emb], acc_bias[mid] / denom)
        return out
