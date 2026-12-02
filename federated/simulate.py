from __future__ import annotations

import argparse
import sys

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from federated.client import BprClient
from federated.common import (
    GlobalFlEvaluator,
    extract_item_ndarrays,
    fedavg_aggregate,
    load_base_checkpoint,
    save_federated_artifacts,
)
from ml.src.config import RUNS_DIR


def run_simulation(n_clients: int = 4, rounds: int = 5, max_batches: int = 16) -> None:
    """Single-command multi-client FedAvg simulation sharing only item factors."""
    base_blob = load_base_checkpoint(RUNS_DIR / "bpr_mf.pt")
    global_params = extract_item_ndarrays(base_blob["state_dict"])
    evaluator = GlobalFlEvaluator(base_blob)
    clients = [BprClient(cid, n_clients, max_batches=max_batches) for cid in range(n_clients)]

    print(
        f"EdgeRec Federated FedAvg Simulation · clients={n_clients} · rounds={rounds} · "
        f"max_batches={max_batches} (user_emb stays local)",
        flush=True,
    )

    val0 = evaluator.evaluate_split(global_params, split="val")
    rounds_history: list[dict] = [
        {
            "round": 0,
            "fit_loss": None,
            "eval_loss": None,
            "global_recall@10": float(val0.get("recall@10", 0.0)),
            "global_ndcg@10": float(val0.get("ndcg@10", 0.0)),
        }
    ]
    print(
        f"round 0/{rounds} (init): val_recall@10={rounds_history[0]['global_recall@10']:.4f}  "
        f"val_ndcg@10={rounds_history[0]['global_ndcg@10']:.4f}",
        flush=True,
    )

    for rnd in range(1, rounds + 1):
        updates = []
        fit_losses = []
        for client in clients:
            params_i, n_i, metrics_i = client.fit(global_params, {"round": rnd})
            updates.append((params_i, n_i))
            fit_losses.append((float(metrics_i["loss"]), n_i))

        global_params = fedavg_aggregate(updates)

        eval_losses = []
        for client in clients:
            loss_i, n_eval_i, _ = client.evaluate(global_params, {"round": rnd})
            eval_losses.append((float(loss_i), n_eval_i))

        avg_fit = sum(v * n for v, n in fit_losses) / max(sum(n for _, n in fit_losses), 1)
        avg_eval = sum(v * n for v, n in eval_losses) / max(sum(n for _, n in eval_losses), 1)
        val_m = evaluator.evaluate_split(global_params, split="val")
        r10 = float(val_m.get("recall@10", 0.0))
        n10 = float(val_m.get("ndcg@10", 0.0))

        rounds_history.append(
            {
                "round": rnd,
                "fit_loss": avg_fit,
                "eval_loss": avg_eval,
                "global_recall@10": r10,
                "global_ndcg@10": n10,
            }
        )
        print(
            f"round {rnd}/{rounds}: fit_loss={avg_fit:.4f}  eval_loss={avg_eval:.4f}  "
            f"val_recall@10={r10:.4f}  val_ndcg@10={n10:.4f}",
            flush=True,
        )

    test_m = evaluator.evaluate_split(global_params, split="test")
    fed_ckpt = save_federated_artifacts(
        base_blob,
        global_params,
        rounds_history,
        n_clients=n_clients,
        final_test_metrics=test_m,
    )
    print(f"Saved federated checkpoint → {fed_ckpt}", flush=True)
    print(
        f"Federated TEST: recall@5={test_m.get('recall@5', 0.0):.4f}  "
        f"recall@10={test_m.get('recall@10', 0.0):.4f}  "
        f"recall@20={test_m.get('recall@20', 0.0):.4f}  "
        f"ndcg@10={test_m.get('ndcg@10', 0.0):.4f}",
        flush=True,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Simulate multi-client FedAvg for EdgeRec.")
    parser.add_argument("--n-clients", type=int, default=4)
    parser.add_argument("--rounds", type=int, default=5)
    parser.add_argument("--max-batches", type=int, default=16)
    args = parser.parse_args()
    run_simulation(n_clients=args.n_clients, rounds=args.rounds, max_batches=args.max_batches)


if __name__ == "__main__":
    main()
