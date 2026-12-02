from __future__ import annotations

import argparse
import sys

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import numpy as np
import pandas as pd
import torch

from federated.common import apply_item_ndarrays, extract_item_ndarrays, load_base_checkpoint
from ml.src.bpr_mf import BPRMF
from ml.src.config import PROCESSED_DIR, RUNS_DIR, TrainConfig
from ml.src.dataset import user_item_sets
from ml.src.train import sample_negatives

try:
    import flwr as fl
except ImportError:
    fl = None


def load_local_pairs(client_id: int, n_clients: int) -> tuple[np.ndarray, np.ndarray, set[int]] | None:
    train_path = PROCESSED_DIR / "train.csv"
    if not train_path.is_file():
        print("[TODO] Chưa có train.csv. Preprocess MovieLens rồi mới chạy FL.")
        return None
    df = pd.read_csv(train_path)
    users = sorted(df["u"].unique())
    shard = {u for i, u in enumerate(users) if i % n_clients == client_id}
    part = df[df["u"].isin(shard)]
    if part.empty:
        print(f"[TODO] Client {client_id} không có user trong shard.")
        return None
    return part["u"].to_numpy(dtype=np.int64), part["i"].to_numpy(dtype=np.int64), shard


class BprClient:
    """Federated BPR-MF client: keeps user_emb strictly local and shares only item factors."""

    def __init__(
        self,
        client_id: int,
        n_clients: int,
        *,
        max_batches: int = 16,
        local_lr: float | None = None,
    ) -> None:
        blob = load_base_checkpoint(RUNS_DIR / "bpr_mf.pt")
        self.model = BPRMF(blob["n_users"], blob["n_items"], blob["dim"])
        self.model.load_state_dict(blob["state_dict"])
        loaded = load_local_pairs(client_id, n_clients)
        if loaded is None:
            raise SystemExit(1)
        self.client_id = client_id
        self.users, self.items, self.shard_users = loaded
        self.n_items = int(blob["n_items"])
        self.cfg = TrainConfig()
        self.local_lr = float(local_lr if local_lr is not None else self.cfg.lr * 0.5)
        self.max_batches = max(1, max_batches)
        self.rng = np.random.default_rng(self.cfg.seed + client_id)

        train_df = pd.read_csv(PROCESSED_DIR / "train.csv")
        self.train_seen = user_item_sets(train_df)

        val_path = PROCESSED_DIR / "val.csv"
        if val_path.is_file():
            val_df = pd.read_csv(val_path)
            val_df = val_df[val_df["u"].isin(self.shard_users)]
            self.val_users = val_df["u"].to_numpy(dtype=np.int64)
            self.val_items = val_df["i"].to_numpy(dtype=np.int64)
        else:
            self.val_users = np.empty(0, dtype=np.int64)
            self.val_items = np.empty(0, dtype=np.int64)

    def get_parameters(self, config):
        return extract_item_ndarrays(self.model.state_dict())

    def set_parameters(self, parameters):
        apply_item_ndarrays(self.model, parameters)

    def fit(self, parameters, config):
        self.set_parameters(parameters)
        self.model.train()
        opt = torch.optim.Adam(self.model.parameters(), lr=self.local_lr)
        n_pairs = len(self.users)
        order = self.rng.permutation(n_pairs)
        batch_size = min(self.cfg.batch_size, n_pairs)
        total_loss = 0.0
        seen_count = 0

        for step_idx, start in enumerate(range(0, n_pairs, batch_size)):
            if step_idx >= self.max_batches:
                break
            idx = order[start : start + batch_size]
            u_np = self.users[idx]
            i_np = self.items[idx]
            j_np = sample_negatives(
                u_np, i_np, self.train_seen, self.n_items, self.rng, n_neg=self.cfg.neg_per_pos
            )
            users_t = torch.from_numpy(u_np)
            pos_t = torch.from_numpy(i_np)
            neg_t = torch.from_numpy(j_np)
            opt.zero_grad(set_to_none=True)
            loss = self.model.bpr_loss(users_t, pos_t, neg_t, self.cfg.weight_decay)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(self.model.parameters(), max_norm=5.0)
            opt.step()
            total_loss += float(loss.item()) * len(u_np)
            seen_count += len(u_np)

        avg_loss = total_loss / max(seen_count, 1)
        return self.get_parameters(config), n_pairs, {"loss": avg_loss, "client_id": self.client_id}

    def evaluate(self, parameters, config):
        self.set_parameters(parameters)
        self.model.eval()
        u_eval = self.val_users if len(self.val_users) > 0 else self.users[:512]
        i_eval = self.val_items if len(self.val_items) > 0 else self.items[:512]
        j_eval = sample_negatives(u_eval, i_eval, self.train_seen, self.n_items, self.rng, n_neg=1)
        with torch.no_grad():
            loss = self.model.bpr_loss(
                torch.from_numpy(u_eval),
                torch.from_numpy(i_eval),
                torch.from_numpy(j_eval),
                self.cfg.weight_decay,
            )
        val_loss = float(loss.item())
        return val_loss, len(u_eval), {"val_bpr_loss": val_loss}


def main() -> None:
    parser = argparse.ArgumentParser(description="Run EdgeRec Flower FL client.")
    parser.add_argument("--client-id", type=int, default=0)
    parser.add_argument("--n-clients", type=int, default=2)
    parser.add_argument("--server", default="127.0.0.1:8080")
    parser.add_argument("--max-batches", type=int, default=16)
    args = parser.parse_args()
    if fl is None:
        print("[TODO] pip install -r federated/requirements.txt")
        return
    try:
        core = BprClient(args.client_id, args.n_clients, max_batches=args.max_batches)
    except FileNotFoundError as e:
        print(e)
        return

    class FlowerClient(fl.client.NumPyClient):
        def get_parameters(self, config):
            return core.get_parameters(config)

        def fit(self, parameters, config):
            return core.fit(parameters, config)

        def evaluate(self, parameters, config):
            return core.evaluate(parameters, config)

    client = FlowerClient()
    if hasattr(fl.client, "start_client") and hasattr(client, "to_client"):
        fl.client.start_client(server_address=args.server, client=client.to_client())
    else:
        fl.client.start_numpy_client(server_address=args.server, client=client)


if __name__ == "__main__":
    main()
