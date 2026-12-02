from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import torch

from ml.src.bpr_mf import BPRMF
from ml.src.config import PROCESSED_DIR, ROOT, RUNS_DIR, TrainConfig
from ml.src.dataset import user_item_sets


def recall_at_k(ranked: np.ndarray, truth: int, k: int) -> float:
    return 1.0 if truth in ranked[:k] else 0.0


def ndcg_at_k(ranked: np.ndarray, truth: int, k: int) -> float:
    pos = np.where(ranked[:k] == truth)[0]
    if len(pos) == 0:
        return 0.0
    return 1.0 / np.log2(pos[0] + 2)


def _fair_rank(scores: np.ndarray, truth: int, n_items: int) -> int:
    """Compute 0-based rank with midpoint tie-breaking and non-finite score guard."""
    truth_score = scores[truth]
    if not np.isfinite(truth_score):
        return n_items - 1
    strictly_higher = int(np.count_nonzero(scores > truth_score))
    tied_other = max(0, int(np.count_nonzero(scores == truth_score)) - 1)
    return strictly_higher + tied_other // 2


def ranking_metrics(
    model: BPRMF,
    eval_df: pd.DataFrame,
    seen: dict[int, set[int]],
    n_items: int,
    k_list: tuple[int, ...],
    device: torch.device,
) -> dict[str, float]:
    """Leave-one-out ranking for each (user, held-out item). Does not train."""
    if eval_df is None or eval_df.empty:
        out = {f"recall@{k}": 0.0 for k in k_list}
        out.update({f"ndcg@{k}": 0.0 for k in k_list})
        out["n_eval_users"] = 0
        return out

    users = eval_df["u"].to_numpy().astype(int)
    truths = eval_df["i"].to_numpy().astype(int)
    metrics = {f"recall@{k}": [] for k in k_list}
    metrics.update({f"ndcg@{k}": [] for k in k_list})

    model.eval()
    with torch.no_grad():
        u_idx = torch.tensor(users, device=device, dtype=torch.long)
        pu = model.user_emb(u_idx)
        scores = pu @ model.item_emb.weight.T + model.item_bias.weight.squeeze(-1)
        scores = scores.detach().cpu().numpy()

    for row, u, truth in zip(range(len(users)), users, truths):
        if not (0 <= truth < n_items):
            continue
        for i in seen.get(int(u), ()):
            if 0 <= i < n_items and i != truth:
                scores[row, i] = -np.inf
        rank = _fair_rank(scores[row], truth, n_items)
        for k in k_list:
            hit = 1.0 if rank < k else 0.0
            metrics[f"recall@{k}"].append(hit)
            metrics[f"ndcg@{k}"].append((1.0 / np.log2(rank + 2)) if hit else 0.0)

    summary = {k: float(np.mean(v)) if v else 0.0 for k, v in metrics.items()}
    summary["n_eval_users"] = int(len(next(iter(metrics.values()), [])))
    return summary


def popularity_metrics(
    train: pd.DataFrame,
    eval_df: pd.DataFrame,
    seen: dict[int, set[int]],
    n_items: int,
    k_list: tuple[int, ...],
) -> dict[str, float]:
    """Rank by global train frequency — sanity baseline for BPR."""
    counts = np.zeros(n_items, dtype=np.float64)
    if not train.empty:
        for i in train["i"].to_numpy():
            ii = int(i)
            if 0 <= ii < n_items:
                counts[ii] += 1.0
    if eval_df is None or eval_df.empty:
        out = {f"recall@{k}": 0.0 for k in k_list}
        out.update({f"ndcg@{k}": 0.0 for k in k_list})
        out["n_eval_users"] = 0
        return out

    metrics = {f"recall@{k}": [] for k in k_list}
    metrics.update({f"ndcg@{k}": [] for k in k_list})
    for u, truth in zip(eval_df["u"].to_numpy(), eval_df["i"].to_numpy()):
        truth = int(truth)
        if not (0 <= truth < n_items):
            continue
        scores = counts.copy()
        for i in seen.get(int(u), ()):
            if 0 <= i < n_items and i != truth:
                scores[i] = -np.inf
        rank = _fair_rank(scores, truth, n_items)
        for k in k_list:
            hit = 1.0 if rank < k else 0.0
            metrics[f"recall@{k}"].append(hit)
            metrics[f"ndcg@{k}"].append((1.0 / np.log2(rank + 2)) if hit else 0.0)
    summary = {k: float(np.mean(v)) if v else 0.0 for k, v in metrics.items()}
    summary["n_eval_users"] = int(len(next(iter(metrics.values()), [])))
    return summary


def _read_csv_if_exists(path: Path) -> pd.DataFrame:
    if not path.is_file():
        return pd.DataFrame()
    return pd.read_csv(path)


def run() -> None:
    cfg = TrainConfig()
    ckpt_path = RUNS_DIR / "bpr_mf.pt"
    test_path = PROCESSED_DIR / "test.csv"
    train_path = PROCESSED_DIR / "train.csv"
    val_path = PROCESSED_DIR / "val.csv"
    if not ckpt_path.is_file():
        print("[TODO] Chưa có checkpoint. Chạy python -m ml.src.train (sau khi có MovieLens hoặc --synthetic).")
        return
    if not test_path.is_file():
        print("[TODO] Chưa có test split. Chạy python -m ml.src.preprocess")
        return

    blob = torch.load(ckpt_path, map_location="cpu", weights_only=False)
    maps = blob["maps"]
    device = torch.device("cpu")
    model = BPRMF(blob["n_users"], blob["n_items"], blob["dim"]).to(device)
    model.load_state_dict(blob["state_dict"])

    train = _read_csv_if_exists(train_path)
    val = _read_csv_if_exists(val_path)
    test = pd.read_csv(test_path)
    # At test time the user has already "seen" train + val likes.
    seen = user_item_sets(train, val)

    test_metrics = ranking_metrics(model, test, seen, blob["n_items"], cfg.k_list, device)
    pop_metrics = popularity_metrics(train, test, seen, blob["n_items"], cfg.k_list)
    summary = {k: v for k, v in test_metrics.items() if k != "n_eval_users"}
    summary["n_test_users"] = test_metrics["n_eval_users"]
    summary["split"] = "test"
    summary["best_epoch"] = blob.get("best_epoch")
    summary["selection_metric"] = blob.get("selection_metric")
    summary["selection_value"] = blob.get("best_val_score")
    summary["popularity"] = {k: v for k, v in pop_metrics.items() if k != "n_eval_users"}
    summary["beats_popularity_recall@10"] = bool(
        summary.get("recall@10", 0) > pop_metrics.get("recall@10", 0)
    )
    summary["synthetic"] = bool(maps.get("synthetic", False))
    if maps.get("drop_stats"):
        summary["drop_stats"] = maps["drop_stats"]
        summary["split_protocol"] = maps.get("split_protocol")

    out = RUNS_DIR / "metrics.json"
    payload = json.dumps(summary, indent=2)
    out.write_text(payload, encoding="utf-8")
    reports = ROOT / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    (reports / "metrics.json").write_text(payload, encoding="utf-8")
    print("Evaluation (TEST only — not used for epoch selection):")
    for k, v in summary.items():
        if k in {"drop_stats", "split_protocol"}:
            continue
        print(f"  {k}: {v}")
    pop = summary.get("popularity") or {}
    print(
        f"  vs popularity recall@10: bpr={summary.get('recall@10')} "
        f"pop={pop.get('recall@10')} beats={summary.get('beats_popularity_recall@10')}"
    )
    if summary["synthetic"]:
        print("[WARN] Metrics are from synthetic data — replace with MovieLens for the report.")
    try:
        from ml.src.plot_reports import plot_eval_comparison, plot_training_curves

        for chart in plot_training_curves() + plot_eval_comparison():
            print(f"Saved chart → {chart}")
    except Exception as exc:
        print(f"[WARN] Không xuất được biểu đồ evaluate: {exc}")


if __name__ == "__main__":
    run()
