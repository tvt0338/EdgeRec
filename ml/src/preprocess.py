from __future__ import annotations

import argparse
import json

from ml.src.config import PROCESSED_DIR, TrainConfig
from ml.src.dataset import (
    MOVIELENS_MISSING,
    build_id_maps,
    implicit_positives,
    leave_one_out_train_val_test,
    load_movielens,
    map_split,
    movielens_available,
    synthetic_ratings,
)
import numpy as np


def run(synthetic: bool = False) -> None:
    cfg = TrainConfig()
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    if synthetic:
        rng = np.random.default_rng(cfg.seed)
        ratings, movies = synthetic_ratings(cfg, rng)
        print("[WARN] Using synthetic data — do not use metrics in the report.")
    else:
        if not movielens_available():
            print(MOVIELENS_MISSING)
            return
        ratings, movies = load_movielens()

    positives = implicit_positives(ratings, cfg.min_rating)
    train, val, test, protocol = leave_one_out_train_val_test(positives)
    user_to_idx, item_to_idx = build_id_maps(train)

    train["u"] = train["user_id"].map(user_to_idx).astype(int)
    train["i"] = train["movie_id"].map(item_to_idx).astype(int)

    val, val_drop = map_split(val, user_to_idx, item_to_idx, "val")
    test, test_drop = map_split(test, user_to_idx, item_to_idx, "test")

    train_items = set(train["movie_id"].tolist())
    holdout_only_items = sorted(
        (set(positives["movie_id"]) - train_items)
    )

    train.to_csv(PROCESSED_DIR / "train.csv", index=False)
    val.to_csv(PROCESSED_DIR / "val.csv", index=False)
    test.to_csv(PROCESSED_DIR / "test.csv", index=False)
    movies.to_csv(PROCESSED_DIR / "movies.csv", index=False)

    meta = {
        "n_users": len(user_to_idx),
        "n_items": len(item_to_idx),
        "n_train": int(len(train)),
        "n_val": int(len(val)),
        "n_test": int(len(test)),
        "min_rating": cfg.min_rating,
        "synthetic": synthetic,
        "split_protocol": protocol,
        "id_map_source": "train_only",
        "drop_stats": {
            "val": val_drop,
            "test": test_drop,
            "n_items_never_in_train": len(holdout_only_items),
            "items_never_in_train_sample": holdout_only_items[:20],
            "note": (
                "Users/items without a train interaction have no embedding, so hold-out "
                "rows that map to them are dropped. With time-LOO, unseen users in "
                "val/test should be ~0; unseen items are cold movies that only appear "
                "as a hold-out like."
            ),
        },
        "user_to_idx": {str(k): int(v) for k, v in user_to_idx.items()},
        "item_to_idx": {str(k): int(v) for k, v in item_to_idx.items()},
        "idx_to_item": {str(v): int(k) for k, v in item_to_idx.items()},
    }
    (PROCESSED_DIR / "maps.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(
        f"Saved processed data → {PROCESSED_DIR} "
        f"(users={meta['n_users']}, items={meta['n_items']}, "
        f"train={meta['n_train']}, val={meta['n_val']}, test={meta['n_test']})"
    )
    print(
        "Hold-out drop stats "
        f"val: {val_drop['n_before']}→{val_drop['n_after']} "
        f"(unseen item {val_drop['n_dropped_unseen_item']}, "
        f"unseen user {val_drop['n_dropped_unseen_user']}); "
        f"test: {test_drop['n_before']}→{test_drop['n_after']} "
        f"(unseen item {test_drop['n_dropped_unseen_item']}, "
        f"unseen user {test_drop['n_dropped_unseen_user']}); "
        f"items never in train={len(holdout_only_items)}"
    )
    print(
        f"Split protocol: {protocol['rule']} "
        f"(users n>=3={protocol['n_users_ge3']}, n==2={protocol['n_users_eq2']}, "
        f"n<=1={protocol['n_users_le1']}; random={protocol['random']})"
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--synthetic",
        action="store_true",
        help="Smoke-test data only. Real report needs MovieLens 1M.",
    )
    args = parser.parse_args()
    run(synthetic=args.synthetic)


if __name__ == "__main__":
    main()
