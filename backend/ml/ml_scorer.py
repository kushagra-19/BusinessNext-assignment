"""ML-backed Scorer — loads model.pkl and emits the SAME factor shape.

Contributions are ``coefficient × standardized-feature`` so the UI/agent get
interpretable, signed factors identical in structure to the heuristic's.
"""
from __future__ import annotations

from typing import Any

import joblib
import numpy as np

from config import config
from logging_config import get_logger
from ml.features import EXPLAIN, build_features, vectorize
from services.product_service import check_eligibility

log = get_logger("ml")


def _band(score: float) -> str:
    if score >= 66:
        return "High"
    if score >= 40:
        return "Medium"
    return "Low"


class MLScorer:
    method = "ml"

    def __init__(self) -> None:
        self.available = False
        self._pipeline = None
        self._feature_names: list[str] = []
        if config.ML_MODEL_PATH.exists():
            try:
                blob = joblib.load(config.ML_MODEL_PATH)
                self._pipeline = blob["pipeline"]
                self._feature_names = blob["feature_names"]
                self.available = True
                log.info("Loaded the trained machine-learning model from disk.")
            except Exception as e:  # noqa: BLE001
                log.warning(f"Found a saved ML model but could not load it ({e}); "
                            f"the rule-based scorer will be used instead.")
                self.available = False
        else:
            log.debug("No trained ML model found on disk (run 'python -m ml.train' to create one).")

    def score(self, customer: dict, product: dict, txn_agg: dict) -> dict[str, Any]:
        # Same hard eligibility gate as the heuristic.
        elig = check_eligibility(customer, product)
        if not elig["eligible"]:
            return {
                "score": 0, "band": "Low", "eligible": False, "method": self.method,
                "factors": [{"name": "eligibility", "contribution": -100, "direction": "negative",
                             "explanation": "Fails eligibility: " + "; ".join(elig["reasons"])}],
            }

        feats = build_features(customer, product, txn_agg)
        x = np.array([vectorize(feats)], dtype=float)

        scaler = self._pipeline.named_steps["scaler"]
        clf = self._pipeline.named_steps["clf"]
        x_std = scaler.transform(x)[0]
        coefs = clf.coef_[0]

        proba = float(self._pipeline.predict_proba(x)[0, 1])
        score = round(proba * 100, 1)

        contributions = coefs * x_std  # signed, in logit space
        factors: list[dict[str, Any]] = []
        for name, contrib in zip(self._feature_names, contributions):
            if abs(contrib) < 1e-6:
                continue
            explain = EXPLAIN.get(name, lambda v: name)(feats[name])
            factors.append({
                "name": name,
                "contribution": round(float(contrib) * 10, 2),  # scaled for readability
                "direction": "positive" if contrib >= 0 else "negative",
                "explanation": explain,
            })
        factors.sort(key=lambda f: abs(f["contribution"]), reverse=True)

        return {
            "score": score, "band": _band(score), "eligible": True,
            "method": self.method, "factors": factors[:6],
        }
