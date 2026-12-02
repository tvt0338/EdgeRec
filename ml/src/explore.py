from __future__ import annotations

from ml.src.config import PROCESSED_DIR, RUNS_DIR
from ml.src.dataset import MOVIELENS_MISSING, load_movielens, movielens_available


def run() -> None:
    if not movielens_available():
        print(MOVIELENS_MISSING)
        print("Không vẽ biểu đồ cho đến khi có MovieLens 1M.")
        return

    ratings, movies = load_movielens()
    print("=== MovieLens 1M snapshot ===")
    print(f"ratings: {len(ratings):,}")
    print(f"movies:  {len(movies):,}")
    print(f"users:   {ratings['user_id'].nunique():,}")
    print("rating value counts:")
    print(ratings["rating"].value_counts().sort_index().to_string())
    print("top genres:")
    exploded = movies["genres"].str.split("|").explode()
    print(exploded.value_counts().head(10).to_string())
    print(f"Processed dir: {PROCESSED_DIR}")
    print(f"Runs dir: {RUNS_DIR}")
    print("[TODO] Bạn có thể lưu histogram vào reports/ sau khi train (matplotlib).")


if __name__ == "__main__":
    run()
