from __future__ import annotations

import argparse
import sys
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

try:
    import flwr as fl
except ImportError:
    fl = None

from federated.common import (
    GlobalFlEvaluator,
    extract_item_ndarrays,
    load_base_checkpoint,
    save_federated_artifacts,
)
from ml.src.config import RUNS_DIR


def _weighted_avg(metrics: list[tuple[int, dict[str, Any]]], key: str) -> float | None:
    vals = [(n, float(m[key])) for n, m in metrics if key in m]
    total = sum(n for n, _ in vals)
    if total <= 0:
        return None
    return sum(n * v for n, v in vals) / total


def main() -> None:
    parser = argparse.ArgumentParser(description="Run EdgeRec Flower FedAvg server.")
    parser.add_argument("--rounds", type=int, default=5, help="Số vòng FedAvg (mặc định 5).")
    parser.add_argument("--min-clients", type=int, default=2, help="Số client tối thiểu mỗi vòng.")
    parser.add_argument("--address", default="0.0.0.0:8080", help="Địa chỉ lắng nghe gRPC.")
    args = parser.parse_args()

    if fl is None:
        print("[TODO] Chưa cài Flower. Chạy: pip install -r federated/requirements.txt")
        return

    try:
        base_blob = load_base_checkpoint(RUNS_DIR / "bpr_mf.pt")
    except FileNotFoundError as exc:
        print(exc)
        return

    init_params = extract_item_ndarrays(base_blob["state_dict"])
    evaluator = GlobalFlEvaluator(base_blob)
    rounds_map: dict[int, dict[str, Any]] = {}
    latest_params: list[Any] = init_params

    def _entry(rnd: int) -> dict[str, Any]:
        return rounds_map.setdefault(
            rnd,
            {
                "round": rnd,
                "fit_loss": None,
                "eval_loss": None,
                "global_recall@10": None,
                "global_ndcg@10": None,
            },
        )

    def fit_metrics_agg(metrics: list[tuple[int, dict[str, Any]]]) -> dict[str, float]:
        avg = _weighted_avg(metrics, "loss")
        return {"loss": avg} if avg is not None else {}

    def eval_metrics_agg(metrics: list[tuple[int, dict[str, Any]]]) -> dict[str, float]:
        avg = _weighted_avg(metrics, "val_bpr_loss")
        return {"val_bpr_loss": avg} if avg is not None else {}

    class EdgeRecFedAvg(fl.server.strategy.FedAvg):
        def aggregate_fit(self, server_round, results, failures):
            agg_params, agg_metrics = super().aggregate_fit(server_round, results, failures)
            if agg_params is not None:
                ndarrays = fl.common.parameters_to_ndarrays(agg_params)
                nonlocal latest_params
                latest_params = ndarrays
                entry = _entry(int(server_round))
                entry["fit_loss"] = agg_metrics.get("loss")
            return agg_params, agg_metrics

        def aggregate_evaluate(self, server_round, results, failures):
            agg_loss, agg_metrics = super().aggregate_evaluate(server_round, results, failures)
            if agg_loss is not None:
                _entry(int(server_round))["eval_loss"] = float(agg_loss)
            return agg_loss, agg_metrics

    def server_evaluate(server_round: int, parameters, config):
        val_m = evaluator.evaluate_split(parameters, split="val")
        entry = _entry(int(server_round))
        entry["global_recall@10"] = float(val_m.get("recall@10", 0.0))
        entry["global_ndcg@10"] = float(val_m.get("ndcg@10", 0.0))
        print(
            f"[FL round {server_round}] global val_recall@10={entry['global_recall@10']:.4f}  "
            f"val_ndcg@10={entry['global_ndcg@10']:.4f}",
            flush=True,
        )
        return 0.0, {
            "global_recall@10": entry["global_recall@10"],
            "global_ndcg@10": entry["global_ndcg@10"],
        }

    strategy = EdgeRecFedAvg(
        min_available_clients=args.min_clients,
        min_fit_clients=args.min_clients,
        min_evaluate_clients=args.min_clients,
        initial_parameters=fl.common.ndarrays_to_parameters(init_params),
        fit_metrics_aggregation_fn=fit_metrics_agg,
        evaluate_metrics_aggregation_fn=eval_metrics_agg,
        evaluate_fn=server_evaluate,
    )

    print(
        f"EdgeRec Flower server (FedAvg) → {args.address} · rounds={args.rounds} · min_clients={args.min_clients}",
        flush=True,
    )
    fl.server.start_server(
        server_address=args.address,
        config=fl.server.ServerConfig(num_rounds=args.rounds),
        strategy=strategy,
    )

    history = [rounds_map[k] for k in sorted(rounds_map)]
    test_m = evaluator.evaluate_split(latest_params, split="test")
    fed_ckpt = save_federated_artifacts(
        base_blob,
        latest_params,
        history,
        n_clients=args.min_clients,
        final_test_metrics=test_m,
    )
    print(f"Saved federated checkpoint → {fed_ckpt}", flush=True)
    print(f"Final federated TEST recall@10={test_m.get('recall@10', 0.0):.4f}", flush=True)


if __name__ == "__main__":
    main()
