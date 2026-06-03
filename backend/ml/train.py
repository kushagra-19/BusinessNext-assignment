"""Train the optional propensity model.

Run with ``python -m ml.train`` from ``backend/``. Builds a feature frame from
the DB (using the hidden ``converted`` label), trains a standardized
LogisticRegression, and saves ``ml/model.pkl``. The heuristic never reads the
label — this is a pure extensibility showcase that swaps in behind the same
``Scorer`` interface.
"""
from __future__ import annotations

import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from config import config
from db.database import session_scope
from logging_config import get_logger
from ml.features import FEATURE_NAMES, build_features, vectorize

log = get_logger("ml")
from models import Customer
from services.customer_service import get_customer_record
from services.product_service import resolve_product
from services.transaction_service import get_transactions

# We train a single "propensity to take a Personal Loan"-style model; the
# product features generalize it across categories.
TARGET_PRODUCT = "Personal Loan"


def build_frame() -> tuple[np.ndarray, np.ndarray]:
    product = resolve_product(TARGET_PRODUCT)
    X: list[list[float]] = []
    y: list[int] = []
    with session_scope() as s:
        ids = [c.id for c in s.query(Customer).all()]
        labels = {c.id: c.converted for c in s.query(Customer).all()}
    for cid in ids:
        customer = get_customer_record(cid)
        if customer is None:
            continue
        agg = get_transactions(cid, months=6, include_list=False)["aggregates"]
        feats = build_features(customer, product, agg)
        X.append(vectorize(feats))
        y.append(int(labels.get(cid, 0)))
    return np.array(X, dtype=float), np.array(y, dtype=int)


def train() -> dict:
    log.info("Teaching the machine-learning model. Step 1: gathering examples from the database...")
    X, y = build_frame()
    log.info(f"  Gathered {len(y)} customer examples, of whom {int(y.sum())} actually converted. "
             f"Each example uses {len(FEATURE_NAMES)} pieces of information.")

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.25, random_state=42, stratify=y if y.sum() > 1 else None)

    pipe = Pipeline([
        ("scaler", StandardScaler()),
        ("clf", LogisticRegression(max_iter=1000, class_weight="balanced")),
    ])
    pipe.fit(X_train, y_train)

    log.info("Step 2: training the model on most of the examples...")
    proba = pipe.predict_proba(X_test)[:, 1]
    auc = roc_auc_score(y_test, proba) if len(set(y_test)) > 1 else float("nan")
    log.info(f"Step 3: tested the model on unseen examples. Accuracy score (ROC-AUC): {auc:.3f} "
             f"(1.0 is perfect, 0.5 is a coin flip).")

    config.ML_MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"pipeline": pipe, "feature_names": FEATURE_NAMES}, config.ML_MODEL_PATH)
    log.info(f"Saved the trained model to: {config.ML_MODEL_PATH}. "
             f"Set SCORER=ml in .env to use it.")
    return {"auc": auc, "samples": int(len(y)), "positives": int(y.sum())}


if __name__ == "__main__":
    from logging_config import setup_logging
    setup_logging()
    train()
