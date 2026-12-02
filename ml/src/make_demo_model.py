from __future__ import annotations

import json

import numpy as np

from ml.src.config import ANDROID_ASSETS, EXPORTS_DIR


def run() -> None:
    """Tiny random factors so the APK boots before MovieLens is downloaded."""
    rng = np.random.default_rng(0)
    dim, n = 8, 8
    item = rng.normal(0, 0.05, size=(n, dim)).astype(float)
    bias = rng.normal(0, 0.01, size=(n,)).astype(float)
    user = item.mean(axis=0)
    payload = {
        "embeddingDim": dim,
        "nItems": n,
        "itemEmbeddings": item.tolist(),
        "itemBiases": bias.tolist(),
        "coldStartUserEmbedding": user.tolist(),
        "learningRate": 0.05,
        "weightDecay": 1.0e-4,
        "notes": "DEMO factors — replace by python -m ml.src.export_model after MovieLens training.",
    }
    ANDROID_ASSETS.mkdir(parents=True, exist_ok=True)
    (ANDROID_ASSETS / "model").mkdir(parents=True, exist_ok=True)
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload)
    (ANDROID_ASSETS / "model" / "bpr_mf.json").write_text(text, encoding="utf-8")
    (EXPORTS_DIR / "bpr_mf_demo.json").write_text(text, encoding="utf-8")
    print("Wrote demo bpr_mf.json for Android assets.")


if __name__ == "__main__":
    run()
