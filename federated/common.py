from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch

from ml.src.bpr_mf import BPRMF
from ml.src.config import PROCESSED_DIR, REPORTS_DIR, RUNS_DIR, TrainConfig
from ml.src.dataset import user_item_sets
from ml.src.evaluate import ranking_metrics
from ml.src.plot_reports import plot_fl_convergence


def load_base_checkpoint(ckpt_path: Path = RUNS_DIR / "bpr_mf.pt") -> dict[str, Any]:
    if not ckpt_path.is_file():
        raise FileNotFoundError(
            f"[TODO] Chưa thấy checkpoint {ckpt_path}. Chạy trước: python -m ml.src.train"
        )
    return torch.load(ckpt_path, map_location="cpu", weights_only=False)


def extract_item_ndarrays(state_dict: dict[str, torch.Tensor]) -> list[np.ndarray]:
    return [
        state_dict["item_emb.weight"].detach().cpu().numpy().copy(),
        state_dict["item_bias.weight"].detach().cpu().numpy().copy(),
    ]


def apply_item_ndarrays(model: BPRMF, parameters: list[np.ndarray]) -> None:
    with torch.no_grad():
        model.item_emb.weight.copy_(torch.as_tensor(parameters[0], dtype=model.item_emb.weight.dtype))
        model.item_bias.weight.copy_(torch.as_tensor(parameters[1], dtype=model.item_bias.weight.dtype))


def fedavg_aggregate(updates: list[tuple[list[np.ndarray], int]]) -> list[np.ndarray]:
    """Weighted FedAvg across client item-factor updates."""
    total_examples = sum(n for _, n in updates)
    if total_examples <= 0:
        raise ValueError("Tổng số mẫu client bằng 0, không thể tổng hợp FedAvg.")
    n_arrays = len(updates[0][0])
    aggregated: list[np.ndarray] = []
    for k in range(n_arrays):
        acc = np.zeros_like(updates[0][0][k], dtype=np.float64)
        for params, n in updates:
            acc += params[k].astype(np.float64) * (n / total_examples)
        aggregated.append(acc.astype(updates[0][0][k].dtype))
    return aggregated


class GlobalFlEvaluator:
    """Evaluates aggregated global item factors on val/test without touching client data."""

    def __init__(self, base_blob: dict[str, Any]) -> None:
        self.base_blob = base_blob
        self.cfg = TrainConfig()
        self.model = BPRMF(base_blob["n_users"], base_blob["n_items"], base_blob["dim"])
        self.model.load_state_dict(base_blob["state_dict"])
        train_path = PROCESSED_DIR / "train.csv"
        val_path = PROCESSED_DIR / "val.csv"
        test_path = PROCESSED_DIR / "test.csv"
        self.train_df = pd.read_csv(train_path) if train_path.is_file() else pd.DataFrame()
        self.val_df = pd.read_csv(val_path) if val_path.is_file() else pd.DataFrame()
        self.test_df = pd.read_csv(test_path) if test_path.is_file() else pd.DataFrame()
        self.val_seen = user_item_sets(self.train_df)
        self.test_seen = user_item_sets(self.train_df, self.val_df)

    def evaluate_split(self, item_params: list[np.ndarray], split: str = "val") -> dict[str, float]:
        apply_item_ndarrays(self.model, item_params)
        df = self.val_df if split == "val" else self.test_df
        seen = self.val_seen if split == "val" else self.test_seen
        return ranking_metrics(
            self.model,
            df,
            seen,
            int(self.base_blob["n_items"]),
            self.cfg.k_list,
            torch.device("cpu"),
        )


def save_federated_artifacts(
    base_blob: dict[str, Any],
    final_item_params: list[np.ndarray],
    rounds_history: list[dict[str, Any]],
    n_clients: int,
    final_test_metrics: dict[str, float] | None = None,
) -> Path:
    """Save aggregated federated checkpoint, metrics JSON, and convergence plot."""
    fed_state = copy.deepcopy(base_blob["state_dict"])
    fed_state["item_emb.weight"] = torch.as_tensor(final_item_params[0]).clone()
    fed_state["item_bias.weight"] = torch.as_tensor(final_item_params[1]).clone()

    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    fed_ckpt = RUNS_DIR / "bpr_mf_fed.pt"
    torch.save(
        {
            **base_blob,
            "state_dict": fed_state,
            "federated": {
                "strategy": "FedAvg",
                "n_clients": n_clients,
                "rounds": len(rounds_history),
                "history": rounds_history,
                "shared_layers": ["item_emb.weight", "item_bias.weight"],
                "local_only_layers": ["user_emb.weight"],
            },
        },
        fed_ckpt,
    )

    payload = {
        "strategy": "FedAvg",
        "n_clients": n_clients,
        "rounds": rounds_history,
        "final_test": final_test_metrics or {},
        "privacy": "Only item_emb and item_bias are aggregated; user_emb stays strictly on client.",
    }
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2)
    (REPORTS_DIR / "fl_metrics.json").write_text(text, encoding="utf-8")
    (RUNS_DIR / "fl_metrics.json").write_text(text, encoding="utf-8")
    try:
        plot_fl_convergence()
    except Exception as exc:
        print(f"[WARN] Không xuất được biểu đồ FL: {exc}")
    return fed_ckpt
