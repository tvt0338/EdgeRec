from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import torch

from ml.src.config import REPORTS_DIR, RUNS_DIR


def _import_plt():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    return plt


def _load_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def plot_training_curves(
    ckpt_path: Path = RUNS_DIR / "bpr_mf.pt",
    metrics_path: Path = REPORTS_DIR / "metrics.json",
    out_paths: tuple[Path, ...] = (
        REPORTS_DIR / "training_curves.pdf",
        RUNS_DIR / "training_curves.pdf",
    ),
) -> list[Path]:
    """Export 4-panel training history and test comparison charts from bpr_mf.pt."""
    if not ckpt_path.is_file():
        print(f"[plot] Không tìm thấy checkpoint {ckpt_path} — bỏ qua.")
        return []

    blob = torch.load(ckpt_path, map_location="cpu", weights_only=False)
    history = blob.get("history") or []
    if not history:
        print("[plot] Checkpoint chưa có history — bỏ qua.")
        return []

    plt = _import_plt()
    epochs = [int(h["epoch"]) for h in history]
    losses = [float(h["train_bpr_loss"]) for h in history]
    val_r5 = [float((h.get("val") or {}).get("recall@5", 0.0)) for h in history]
    val_r10 = [float((h.get("val") or {}).get("recall@10", h.get("recall@10", 0.0))) for h in history]
    val_r20 = [float((h.get("val") or {}).get("recall@20", 0.0)) for h in history]
    val_ndcg10 = [float((h.get("val") or {}).get("ndcg@10", h.get("ndcg@10", 0.0))) for h in history]
    lrs = [float(h.get("lr", 0.0)) for h in history]
    emb_stds = [float(h.get("item_emb_std", 0.0)) for h in history]
    best_epoch = int(blob.get("best_epoch") or epochs[-1])

    fig, axes = plt.subplots(2, 2, figsize=(13.5, 9.2), dpi=180)
    fig.patch.set_facecolor("#FFFFFF")

    # 1. Training BPR Loss
    ax = axes[0, 0]
    ax.plot(epochs, losses, marker="o", markersize=4, linewidth=2.2, color="#2563EB", label="Train BPR Loss")
    ax.axvline(best_epoch, color="#D97706", linestyle="--", linewidth=1.4, label=f"Best epoch ({best_epoch})")
    ax.set_title("Quá trình giảm BPR Loss theo Epoch", fontsize=12, fontweight="bold", pad=10)
    ax.set_xlabel("Epoch")
    ax.set_ylabel("BPR Loss")
    ax.grid(True, linestyle=":", alpha=0.55)
    ax.legend(frameon=True)

    # 2. Validation Ranking Metrics
    ax = axes[0, 1]
    ax.plot(epochs, val_r10, marker="o", markersize=4, linewidth=2.2, color="#E11D48", label="Val Recall@10")
    ax.plot(epochs, val_r20, marker="s", markersize=3.5, linewidth=1.8, color="#0D9488", label="Val Recall@20")
    ax.plot(epochs, val_ndcg10, marker="^", markersize=3.5, linewidth=1.8, color="#7C3AED", label="Val NDCG@10")
    ax.axvline(best_epoch, color="#D97706", linestyle="--", linewidth=1.4)
    if best_epoch in epochs:
        b_idx = epochs.index(best_epoch)
        ax.scatter([best_epoch], [val_r10[b_idx]], color="#D97706", s=75, zorder=5)
        ax.annotate(
            f"Best: {val_r10[b_idx]:.4f}",
            xy=(best_epoch, val_r10[b_idx]),
            xytext=(8, -14),
            textcoords="offset points",
            fontsize=9,
            fontweight="bold",
            color="#B45309",
        )
    ax.set_title("Validation Recall@K & NDCG@10", fontsize=12, fontweight="bold", pad=10)
    ax.set_xlabel("Epoch")
    ax.set_ylabel("Score")
    ax.grid(True, linestyle=":", alpha=0.55)
    ax.legend(frameon=True)

    # 3. Learning Rate Schedule & Item Embedding Std
    ax = axes[1, 0]
    color_std = "#0F766E"
    ax.plot(epochs, emb_stds, marker="o", markersize=3.5, linewidth=2.0, color=color_std, label="Item Emb Std")
    ax.set_title("Độ phân tán Embedding & Learning Rate", fontsize=12, fontweight="bold", pad=10)
    ax.set_xlabel("Epoch")
    ax.set_ylabel("Item Embedding Std", color=color_std)
    ax.tick_params(axis="y", labelcolor=color_std)
    ax.grid(True, linestyle=":", alpha=0.55)
    if any(x > 0 for x in lrs):
        ax2 = ax.twinx()
        color_lr = "#DC2626"
        ax2.step(epochs, lrs, where="post", linewidth=1.8, linestyle="-.", color=color_lr, label="Learning Rate")
        ax2.set_ylabel("Learning Rate", color=color_lr)
        ax2.tick_params(axis="y", labelcolor=color_lr)
        lines1, labels1 = ax.get_legend_handles_labels()
        lines2, labels2 = ax2.get_legend_handles_labels()
        ax.legend(lines1 + lines2, labels1 + labels2, loc="center right", frameon=True)
    else:
        ax.legend(frameon=True)

    # 4. Test Comparison (or Val Snapshot if metrics.json missing)
    ax = axes[1, 1]
    metrics = _load_json(metrics_path) or _load_json(RUNS_DIR / "metrics.json")
    if metrics and metrics.get("popularity"):
        keys = ["recall@5", "recall@10", "recall@20", "ndcg@5", "ndcg@10", "ndcg@20"]
        labels = ["R@5", "R@10", "R@20", "N@5", "N@10", "N@20"]
        bpr_vals = [float(metrics.get(k, 0.0)) for k in keys]
        pop_vals = [float(metrics["popularity"].get(k, 0.0)) for k in keys]
        x = list(range(len(keys)))
        w = 0.36
        bars1 = ax.bar([i - w / 2 for i in x], bpr_vals, width=w, color="#D97706", label="BPR-MF (Test)")
        bars2 = ax.bar([i + w / 2 for i in x], pop_vals, width=w, color="#64748B", label="Popularity Baseline")
        ax.set_xticks(x)
        ax.set_xticklabels(labels)
        ax.set_title("Đánh giá tập Test: BPR-MF vs Popularity", fontsize=12, fontweight="bold", pad=10)
        ax.set_ylabel("Score")
        ax.grid(True, axis="y", linestyle=":", alpha=0.55)
        ax.legend(frameon=True)
        for bar in list(bars1) + list(bars2):
            h = bar.get_height()
            ax.annotate(
                f"{h:.3f}",
                xy=(bar.get_x() + bar.get_width() / 2, h),
                xytext=(0, 3),
                textcoords="offset points",
                ha="center",
                va="bottom",
                fontsize=7.5,
            )
    else:
        b_idx = epochs.index(best_epoch) if best_epoch in epochs else -1
        vals = [val_r5[b_idx], val_r10[b_idx], val_r20[b_idx], val_ndcg10[b_idx]]
        names = ["Val R@5", "Val R@10", "Val R@20", "Val NDCG@10"]
        bars = ax.bar(names, vals, color=["#2563EB", "#E11D48", "#0D9488", "#7C3AED"], width=0.5)
        ax.set_title(f"Chỉ số Validation tại Best Epoch ({best_epoch})", fontsize=12, fontweight="bold", pad=10)
        ax.set_ylabel("Score")
        ax.grid(True, axis="y", linestyle=":", alpha=0.55)
        for bar in bars:
            h = bar.get_height()
            ax.annotate(f"{h:.4f}", xy=(bar.get_x() + bar.get_width() / 2, h), xytext=(0, 3), textcoords="offset points", ha="center", fontsize=8.5)

    cfg = blob.get("train_config") or {}
    subtitle = (
        f"EdgeRec BPR-MF · dim={blob.get('dim')} · neg={cfg.get('neg_per_pos', 1)} · "
        f"lr={cfg.get('lr')} · wd={cfg.get('weight_decay')} · best_epoch={best_epoch}"
    )
    fig.suptitle(subtitle, fontsize=13.5, fontweight="bold", y=0.98)
    fig.tight_layout(rect=[0, 0.01, 1, 0.95])

    saved: list[Path] = []
    for p in out_paths:
        p.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(p, dpi=180)
        saved.append(p)
    plt.close(fig)
    return saved


def plot_eval_comparison(
    metrics_path: Path = REPORTS_DIR / "metrics.json",
    out_paths: tuple[Path, ...] = (
        REPORTS_DIR / "eval_comparison.pdf",
        RUNS_DIR / "eval_comparison.pdf",
    ),
) -> list[Path]:
    """Export detailed BPR-MF vs Popularity comparison bar chart."""
    metrics = _load_json(metrics_path) or _load_json(RUNS_DIR / "metrics.json")
    if not metrics or not metrics.get("popularity"):
        return []

    plt = _import_plt()
    keys = ["recall@5", "recall@10", "recall@20", "ndcg@5", "ndcg@10", "ndcg@20"]
    labels = ["Recall@5", "Recall@10", "Recall@20", "NDCG@5", "NDCG@10", "NDCG@20"]
    bpr_vals = [float(metrics.get(k, 0.0)) for k in keys]
    pop_vals = [float(metrics["popularity"].get(k, 0.0)) for k in keys]

    fig, ax = plt.subplots(figsize=(10.5, 5.4), dpi=180)
    x = list(range(len(keys)))
    w = 0.36
    bars1 = ax.bar([i - w / 2 for i in x], bpr_vals, width=w, color="#D97706", label="BPR-MF")
    bars2 = ax.bar([i + w / 2 for i in x], pop_vals, width=w, color="#64748B", label="Popularity Baseline")
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylabel("Score")
    ax.set_title(
        f"MovieLens 1M Test Evaluation (n={metrics.get('n_test_users', 0)} users, best_epoch={metrics.get('best_epoch')})",
        fontsize=12.5,
        fontweight="bold",
        pad=12,
    )
    ax.grid(True, axis="y", linestyle=":", alpha=0.55)
    ax.legend(frameon=True)

    for b1, b2 in zip(bars1, bars2):
        h1, h2 = b1.get_height(), b2.get_height()
        lift = ((h1 - h2) / h2 * 100.0) if h2 > 0 else 0.0
        ax.annotate(
            f"{h1:.4f}\n(+{lift:.0f}%)",
            xy=(b1.get_x() + b1.get_width() / 2, h1),
            xytext=(0, 3),
            textcoords="offset points",
            ha="center",
            va="bottom",
            fontsize=8,
            fontweight="bold",
            color="#92400E",
        )
        ax.annotate(
            f"{h2:.4f}",
            xy=(b2.get_x() + b2.get_width() / 2, h2),
            xytext=(0, 3),
            textcoords="offset points",
            ha="center",
            va="bottom",
            fontsize=8,
            color="#475569",
        )

    ax.set_ylim(0, max(bpr_vals + pop_vals) * 1.24)
    fig.tight_layout()
    saved: list[Path] = []
    for p in out_paths:
        p.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(p, dpi=180)
        saved.append(p)
    plt.close(fig)
    return saved


def plot_fl_convergence(
    fl_metrics_path: Path = REPORTS_DIR / "fl_metrics.json",
    out_paths: tuple[Path, ...] = (
        REPORTS_DIR / "fl_convergence.png",
        RUNS_DIR / "fl_convergence.png",
    ),
) -> list[Path]:
    """Export Federated Learning FedAvg round-by-round convergence chart."""
    data = _load_json(fl_metrics_path)
    rounds_data = (data or {}).get("rounds") or []
    if not rounds_data:
        return []

    plt = _import_plt()
    rounds = [int(r["round"]) for r in rounds_data]
    fit_losses = [r.get("fit_loss") for r in rounds_data]
    val_losses = [r.get("eval_loss") for r in rounds_data]
    r10 = [r.get("global_recall@10") for r in rounds_data]
    n10 = [r.get("global_ndcg@10") for r in rounds_data]

    fig, axes = plt.subplots(1, 2, figsize=(12.2, 4.8), dpi=180)

    ax = axes[0]
    fit_pts = [(rd, v) for rd, v in zip(rounds, fit_losses) if v is not None]
    eval_pts = [(rd, v) for rd, v in zip(rounds, val_losses) if v is not None]
    if fit_pts:
        ax.plot([x for x, _ in fit_pts], [y for _, y in fit_pts], marker="o", linewidth=2.2, color="#2563EB", label="FedAvg Train Loss")
    if eval_pts:
        ax.plot([x for x, _ in eval_pts], [y for _, y in eval_pts], marker="s", linewidth=2.0, color="#0D9488", label="Client Val Loss")
    ax.set_title("Federated Learning — BPR Loss theo Round", fontsize=11.5, fontweight="bold")
    ax.set_xlabel("Communication Round")
    ax.set_ylabel("BPR Loss")
    ax.set_xticks(rounds)
    ax.grid(True, linestyle=":", alpha=0.55)
    ax.legend(frameon=True)

    ax = axes[1]
    r10_pts = [(rd, v) for rd, v in zip(rounds, r10) if v is not None]
    n10_pts = [(rd, v) for rd, v in zip(rounds, n10) if v is not None]
    if r10_pts:
        ax.plot([x for x, _ in r10_pts], [y for _, y in r10_pts], marker="o", linewidth=2.2, color="#E11D48", label="Global Recall@10")
    if n10_pts:
        ax.plot([x for x, _ in n10_pts], [y for _, y in n10_pts], marker="^", linewidth=2.0, color="#7C3AED", label="Global NDCG@10")
    ax.set_title("Global Item Factors — Ranking theo Round", fontsize=11.5, fontweight="bold")
    ax.set_xlabel("Communication Round")
    ax.set_ylabel("Validation Metric")
    ax.set_xticks(rounds)
    ax.grid(True, linestyle=":", alpha=0.55)
    ax.legend(frameon=True)

    fig.suptitle(
        f"EdgeRec Federated FedAvg (clients={data.get('n_clients', '?')}, item factors shared only)",
        fontsize=12.5,
        fontweight="bold",
        y=0.98,
    )
    fig.tight_layout(rect=[0, 0, 1, 0.93])
    saved: list[Path] = []
    for p in out_paths:
        p.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(p, dpi=180)
        saved.append(p)
    plt.close(fig)
    return saved


def main() -> None:
    parser = argparse.ArgumentParser(description="Export training, evaluation, and FL charts to reports/.")
    parser.add_argument("--fl-only", action="store_true", help="Chỉ xuất biểu đồ Federated Learning.")
    args = parser.parse_args()

    generated: list[Path] = []
    if not args.fl_only:
        generated.extend(plot_training_curves())
        generated.extend(plot_eval_comparison())
    generated.extend(plot_fl_convergence())

    if generated:
        for p in generated:
            print(f"Saved chart → {p}")
    else:
        print("[plot] Chưa có dữ liệu checkpoint/metrics để vẽ biểu đồ.")


if __name__ == "__main__":
    main()
