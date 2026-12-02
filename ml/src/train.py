from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path

import numpy as np
import pandas as pd
import torch

from ml.src.bpr_mf import BPRMF
from ml.src.config import PROCESSED_DIR, RUNS_DIR, TrainConfig
from ml.src.dataset import user_item_sets
from ml.src.evaluate import ranking_metrics
from ml.src.preprocess import run as preprocess_run


def load_processed() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict]:
    train_path = PROCESSED_DIR / "train.csv"
    maps_path = PROCESSED_DIR / "maps.json"
    if not train_path.is_file() or not maps_path.is_file():
        raise FileNotFoundError(
            "Chưa có dữ liệu đã xử lý. Chạy: python -m ml.src.preprocess\n"
            "Hoặc: python -m ml.src.train --synthetic"
        )
    train = pd.read_csv(train_path)
    val_path = PROCESSED_DIR / "val.csv"
    test_path = PROCESSED_DIR / "test.csv"
    val = pd.read_csv(val_path) if val_path.is_file() else pd.DataFrame()
    test = pd.read_csv(test_path) if test_path.is_file() else pd.DataFrame()
    maps = json.loads(maps_path.read_text(encoding="utf-8"))
    return train, val, test, maps


def sample_negatives(
    users: np.ndarray,
    pos: np.ndarray,
    train_pos: dict[int, set[int]],
    n_items: int,
    rng: np.random.Generator,
    n_neg: int = 1,
) -> np.ndarray:
    """Vectorized uniform negative sampling against train-only positives (no val/test leak)."""
    batch_size = len(users)
    shape = (batch_size,) if n_neg <= 1 else (batch_size, n_neg)
    neg = rng.integers(0, n_items, size=shape, dtype=np.int64)
    if n_neg <= 1:
        for t in range(batch_size):
            seen = train_pos.get(int(users[t]), ())
            j = int(neg[t])
            i = int(pos[t])
            if j != i and j not in seen:
                continue
            tries = 0
            while (j == i or j in seen) and tries < 80:
                j = int(rng.integers(0, n_items))
                tries += 1
            neg[t] = j
        return neg

    for t in range(batch_size):
        seen = train_pos.get(int(users[t]), ())
        i = int(pos[t])
        row = neg[t]
        for k in range(n_neg):
            j = int(row[k])
            if j != i and j not in seen:
                continue
            tries = 0
            while (j == i or j in seen) and tries < 80:
                j = int(rng.integers(0, n_items))
                tries += 1
            row[k] = j
    return neg


def train_loop(synthetic: bool = False) -> Path:
    cfg = TrainConfig()
    if synthetic or not (PROCESSED_DIR / "train.csv").is_file():
        if synthetic:
            preprocess_run(synthetic=True)
        elif not (PROCESSED_DIR / "train.csv").is_file():
            preprocess_run(synthetic=False)
            if not (PROCESSED_DIR / "train.csv").is_file():
                raise SystemExit(1)

    train, val, _, maps = load_processed()
    n_users, n_items = maps["n_users"], maps["n_items"]
    rng = np.random.default_rng(cfg.seed)
    torch.manual_seed(cfg.seed)

    # Only mask train positives during training negative sampling (avoid val/test leakage).
    train_pos = user_item_sets(train)
    users_np = train["u"].to_numpy(dtype=np.int64)
    items_np = train["i"].to_numpy(dtype=np.int64)
    n_pairs = len(users_np)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    freq = torch.zeros(n_items)
    for i in items_np:
        freq[int(i)] += 1
    print(
        f"Training on {device}  pairs={n_pairs}  users={n_users}  items={n_items}  "
        f"opt={cfg.optimizer} lr={cfg.lr} dim={cfg.embedding_dim} "
        f"neg_per_pos={cfg.neg_per_pos} wd={cfg.weight_decay}"
    )
    model = BPRMF(n_users, n_items, cfg.embedding_dim, item_freq=freq).to(device)
    if cfg.optimizer == "sgd":
        opt = torch.optim.SGD(model.parameters(), lr=cfg.lr)
    else:
        opt = torch.optim.Adam(model.parameters(), lr=cfg.lr)
    scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(
        opt, mode="max", factor=0.5, patience=2, min_lr=1e-4
    )

    selection_key = f"recall@{cfg.selection_k}"
    ndcg_key = f"ndcg@{cfg.selection_k}"

    history = []
    best_state = None
    best_epoch = 0
    best_val = -1.0
    stale = 0

    for epoch in range(1, cfg.epochs + 1):
        model.train()
        order = rng.permutation(n_pairs)
        total = 0.0
        n = 0
        for start in range(0, n_pairs, cfg.batch_size):
            idx = order[start : start + cfg.batch_size]
            u_np = users_np[idx]
            i_np = items_np[idx]
            j_np = sample_negatives(
                u_np, i_np, train_pos, n_items, rng, n_neg=cfg.neg_per_pos
            )
            users = torch.from_numpy(u_np).to(device)
            pos = torch.from_numpy(i_np).to(device)
            neg = torch.from_numpy(j_np).to(device)
            opt.zero_grad(set_to_none=True)
            loss = model.bpr_loss(users, pos, neg, cfg.weight_decay)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=5.0)
            opt.step()
            total += float(loss.item()) * len(u_np)
            n += len(u_np)
        avg = total / max(n, 1)

        val_metrics = {"n_eval_users": 0}
        if not val.empty:
            val_metrics = ranking_metrics(model, val, train_pos, n_items, cfg.k_list, device)
            score = float(val_metrics.get(selection_key, 0.0))
            ndcg_val = float(val_metrics.get(ndcg_key, 0.0))
            scheduler.step(score)
        else:
            score = -avg
            ndcg_val = 0.0
            print("[WARN] val.csv empty — falling back to train loss for epoch selection.")

        current_lr = float(opt.param_groups[0]["lr"])
        emb_std = float(model.item_emb.weight.detach().std().cpu())
        history.append(
            {
                "epoch": epoch,
                "train_bpr_loss": avg,
                "val": val_metrics,
                selection_key: score,
                ndcg_key: ndcg_val,
                "lr": current_lr,
                "item_emb_std": emb_std,
            }
        )
        print(
            f"epoch {epoch}/{cfg.epochs}: loss={avg:.4f}  "
            f"val_{selection_key}={score:.4f}  val_{ndcg_key}={ndcg_val:.4f}  "
            f"lr={current_lr:.5f}  item_std={emb_std:.4f}"
        )

        if score > best_val + 1e-6:
            best_val = score
            best_epoch = epoch
            best_state = copy.deepcopy(model.state_dict())
            stale = 0
        else:
            stale += 1
            if stale >= cfg.patience:
                print(f"Early stop at epoch {epoch} (patience={cfg.patience}). Best={best_epoch}.")
                break

    if best_state is not None:
        model.load_state_dict(best_state)
        print(f"Restored best epoch={best_epoch} by val {selection_key}={best_val:.4f} (test unused).")
    else:
        best_epoch = epoch

    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    ckpt = RUNS_DIR / "bpr_mf.pt"
    torch.save(
        {
            "state_dict": model.state_dict(),
            "n_users": n_users,
            "n_items": n_items,
            "dim": cfg.embedding_dim,
            "maps": maps,
            "history": history,
            "best_epoch": best_epoch,
            "best_val_score": best_val,
            "selection_metric": selection_key,
            "train_config": {
                "lr": cfg.lr,
                "optimizer": cfg.optimizer,
                "epochs": cfg.epochs,
                "patience": cfg.patience,
                "batch_size": cfg.batch_size,
                "embedding_dim": cfg.embedding_dim,
                "weight_decay": cfg.weight_decay,
                "neg_per_pos": cfg.neg_per_pos,
            },
        },
        ckpt,
    )
    print(f"Saved checkpoint → {ckpt}")
    try:
        from ml.src.plot_reports import plot_training_curves

        for chart in plot_training_curves(ckpt_path=ckpt):
            print(f"Saved training chart → {chart}")
    except Exception as exc:
        print(f"[WARN] Không xuất được biểu đồ train: {exc}")
    return ckpt


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--synthetic", action="store_true")
    args = parser.parse_args()
    train_loop(synthetic=args.synthetic)


if __name__ == "__main__":
    main()
