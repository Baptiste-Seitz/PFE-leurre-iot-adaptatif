"""Option CPU de l'expérience : XGBoost natif, sans sklearn ni paquet shap."""

from __future__ import annotations

import numpy as np
import xgboost as xgb

from lab.brain import FEATURE_NAMES, MODEL_SCHEMA, PROFILES


ROUNDS = 40
PARAMS = {
    "objective": "multi:softprob",
    "num_class": len(PROFILES),
    "eval_metric": "mlogloss",
    "tree_method": "hist",
    "device": "cpu",
    "nthread": 1,
    "max_depth": 3,
    "eta": 0.10,
    "subsample": 1.0,
    "colsample_bytree": 1.0,
}


def matrix(rows, y=None):
    return xgb.DMatrix(
        np.asarray(rows, dtype=np.float32),
        label=y,
        feature_names=list(FEATURE_NAMES),
        nthread=1,
    )


def train(rows, labels, seed: int):
    booster = xgb.train(
        {**PARAMS, "seed": seed},
        matrix(rows, np.asarray(labels, dtype=np.int32)),
        num_boost_round=ROUNDS,
    )
    booster.set_attr(lab_schema=MODEL_SCHEMA, lab_profiles=",".join(PROFILES))
    return booster


def predict(booster, rows):
    return booster.predict(matrix(rows), strict_shape=True)


def explain(booster, rows: list) -> dict:
    """TreeSHAP exact sur la marge multiclasse, avec contrôle d'additivité."""
    data = matrix(rows)
    scores = booster.predict(data, strict_shape=True)
    margins = booster.predict(data, output_margin=True, strict_shape=True)
    phi = booster.predict(data, pred_contribs=True, approx_contribs=False, strict_shape=True)
    expected = (len(rows), len(PROFILES), len(FEATURE_NAMES) + 1)
    if phi.shape != expected:
        raise ValueError(f"Forme TreeSHAP inattendue : {phi.shape}, attendu {expected}.")
    residual = float(np.max(np.abs(phi.sum(axis=2, dtype=np.float64) - margins)))
    if not np.isfinite(residual) or residual > 1e-4:
        raise ValueError(f"Les contributions ne reconstituent pas les marges ({residual}).")

    examples = []
    for i, row in enumerate(rows):
        best, other = sorted(range(len(PROFILES)), key=lambda c: -scores[i, c])[:2]
        target = phi[i, best]
        contrast = target - phi[i, other]
        examples.append({
            "predicted": PROFILES[best], "runner_up": PROFILES[other],
            "score": float(scores[i, best]), "margin": float(margins[i, best]),
            "bias": float(target[-1]),
            "margin_gap": float(margins[i, best] - margins[i, other]),
            "bias_gap": float(contrast[-1]),
            "features": [
                {
                    "name": FEATURE_NAMES[j], "value": int(row[j]),
                    "delta_margin": float(target[j]), "delta_gap": float(contrast[j]),
                }
                for j in sorted(range(len(row)), key=lambda k: -abs(contrast[k]))
            ],
        })
    return {"max_abs_additivity_error": residual, "examples": examples}
