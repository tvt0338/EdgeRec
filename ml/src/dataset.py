from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from ml.src.config import RAW_DIR, TrainConfig


MOVIELENS_MISSING = """
[TODO – làm tay] Chưa thấy MovieLens 1M.

1. Tải: https://grouplens.org/datasets/movielens/1m/
2. Giải nén vào: ml/data/raw/ml-1m/
   (cần movies.dat, ratings.dat, users.dat)

Sau đó chạy lại: python -m ml.src.preprocess
""".strip()


def movielens_available(raw_dir: Path = RAW_DIR) -> bool:
    return (raw_dir / "ratings.dat").is_file() and (raw_dir / "movies.dat").is_file()


def load_movielens(raw_dir: Path = RAW_DIR) -> tuple[pd.DataFrame, pd.DataFrame]:
    if not movielens_available(raw_dir):
        raise FileNotFoundError(MOVIELENS_MISSING)

    ratings = pd.read_csv(
        raw_dir / "ratings.dat",
        sep="::",
        engine="python",
        names=["user_id", "movie_id", "rating", "timestamp"],
        encoding="latin-1",
    )
    movies = pd.read_csv(
        raw_dir / "movies.dat",
        sep="::",
        engine="python",
        names=["movie_id", "title", "genres"],
        encoding="latin-1",
    )
    return ratings, movies


def implicit_positives(ratings: pd.DataFrame, min_rating: int) -> pd.DataFrame:
    """Keep implicit likes (rating >= min_rating), sorted by time within each user.

    Sort is deterministic: user_id, then timestamp, then movie_id as a tie-break.
    No RNG is involved — the later train/val/test cut is also time-based, not shuffled.
    """
    pos = ratings[ratings["rating"] >= min_rating].copy()
    pos = pos.sort_values(["user_id", "timestamp", "movie_id"], kind="mergesort")
    return pos[["user_id", "movie_id", "timestamp"]].reset_index(drop=True)


def leave_one_out_train_val_test(
    positives: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict]:
    """Time-ordered leave-one-out. Not random; seed is unused.

    For each user (rows already sorted oldest → newest):
      n >= 3  → last = test, second-last = val, the rest = train
      n == 2  → last = test, first = train (user has no validation row)
      n <= 1  → all rows stay in train (too few interactions to hold out)

    Train is the only split used to learn embeddings.
    Validation is for epoch / hyperparameter selection.
    Test is held out until the final evaluation.
    """
    parts = []
    n_users_ge3 = n_users_eq2 = n_users_le1 = 0
    for _, group in positives.groupby("user_id", sort=False):
        n = len(group)
        if n >= 3:
            n_users_ge3 += 1
            parts.append(group.iloc[:-2].assign(split="train"))
            parts.append(group.iloc[[-2]].assign(split="val"))
            parts.append(group.iloc[[-1]].assign(split="test"))
        elif n == 2:
            n_users_eq2 += 1
            parts.append(group.iloc[[0]].assign(split="train"))
            parts.append(group.iloc[[1]].assign(split="test"))
        else:
            n_users_le1 += 1
            parts.append(group.assign(split="train"))

    tagged = pd.concat(parts, ignore_index=True) if parts else positives.assign(split="train")
    train = tagged[tagged["split"] == "train"].drop(columns=["split"]).reset_index(drop=True)
    val = tagged[tagged["split"] == "val"].drop(columns=["split"]).reset_index(drop=True)
    test = tagged[tagged["split"] == "test"].drop(columns=["split"]).reset_index(drop=True)
    protocol = {
        "name": "leave_one_out_time_ordered",
        "random": False,
        "seed_used_for_split": None,
        "rule": "n>=3: last=test, second-last=val, rest=train; n==2: last=test first=train; n<=1: train only",
        "n_users_ge3": n_users_ge3,
        "n_users_eq2": n_users_eq2,
        "n_users_le1": n_users_le1,
    }
    return train, val, test, protocol


def build_id_maps(train: pd.DataFrame) -> tuple[dict[int, int], dict[int, int]]:
    """Index space is defined by train only — items/users never seen in train have no embedding."""
    users = sorted(train["user_id"].unique())
    items = sorted(train["movie_id"].unique())
    user_to_idx = {u: i for i, u in enumerate(users)}
    item_to_idx = {m: i for i, m in enumerate(items)}
    return user_to_idx, item_to_idx


def map_split(
    df: pd.DataFrame,
    user_to_idx: dict[int, int],
    item_to_idx: dict[int, int],
    name: str,
) -> tuple[pd.DataFrame, dict]:
    """Attach train-defined indices; drop rows whose user or item is unknown in train."""
    out = df.copy()
    out["u"] = out["user_id"].map(user_to_idx)
    out["i"] = out["movie_id"].map(item_to_idx)
    missing_u = out["u"].isna()
    missing_i = out["i"].isna()
    unseen_item_ids = [int(x) for x in out.loc[missing_i, "movie_id"].dropna().unique().tolist()]
    unseen_user_ids = [int(x) for x in out.loc[missing_u, "user_id"].dropna().unique().tolist()]
    kept = out.dropna(subset=["u", "i"]).copy()
    if len(kept):
        kept["u"] = kept["u"].astype(int)
        kept["i"] = kept["i"].astype(int)
    stats = {
        "split": name,
        "n_before": int(len(out)),
        "n_after": int(len(kept)),
        "n_dropped": int(len(out) - len(kept)),
        "n_dropped_unseen_user": int(missing_u.sum()),
        "n_dropped_unseen_item": int(missing_i.sum()),
        "n_dropped_item_only_user_known": int((~missing_u & missing_i).sum()),
        "n_unique_unseen_items": len(unseen_item_ids),
        "n_unique_unseen_users": len(unseen_user_ids),
        "unseen_item_ids_sample": unseen_item_ids[:20],
        "unseen_user_ids_sample": unseen_user_ids[:20],
    }
    return kept.reset_index(drop=True), stats


def user_item_sets(*frames: pd.DataFrame) -> dict[int, set[int]]:
    """Known (user index → item index) positives from any number of mapped splits."""
    seen: dict[int, set[int]] = {}
    for df in frames:
        if df is None or df.empty or "u" not in df.columns:
            continue
        for u, i in zip(df["u"].to_numpy(), df["i"].to_numpy()):
            if pd.isna(u) or pd.isna(i):
                continue
            seen.setdefault(int(u), set()).add(int(i))
    return seen


def synthetic_ratings(cfg: TrainConfig, rng: np.random.Generator) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Tiny fake data so the trainer can be smoke-tested without MovieLens."""
    user_ids = np.arange(1, cfg.synthetic_users + 1)
    movie_ids = np.arange(1, cfg.synthetic_items + 1)
    rows = []
    for _ in range(cfg.synthetic_interactions):
        u = int(rng.choice(user_ids))
        i = int(rng.choice(movie_ids))
        r = int(rng.integers(3, 6))
        t = int(rng.integers(1_000_000_000, 1_200_000_000))
        rows.append((u, i, r, t))
    ratings = pd.DataFrame(rows, columns=["user_id", "movie_id", "rating", "timestamp"])
    ratings = ratings.drop_duplicates(["user_id", "movie_id"])
    movies = pd.DataFrame(
        {
            "movie_id": movie_ids,
            "title": [f"Synthetic Movie {i}" for i in movie_ids],
            "genres": np.where(movie_ids % 2 == 0, "Drama", "Comedy"),
        }
    )
    return ratings, movies
