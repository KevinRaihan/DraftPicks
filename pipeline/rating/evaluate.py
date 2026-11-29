"""
Evaluation harness.

Encodes docs/04-ml/Eval-Protocol.md so the protocol is enforced by code rather
than by discipline. The v1.x metrics were not wrong because anyone decided to
cheat; they were wrong because nothing stopped a random split and a leaked
statistic from looking like an 84% model.

Reports log loss first. Accuracy is included but never alone: with a 50.9%
baseline, accuracy moves slowly and hides calibration failure entirely.
"""

import logging
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


def log_loss(y_true: np.ndarray, p: np.ndarray, epsilon: float = 1e-12) -> float:
    p = np.clip(p, epsilon, 1 - epsilon)
    return float(-np.mean(y_true * np.log(p) + (1 - y_true) * np.log(1 - p)))


def brier(y_true: np.ndarray, p: np.ndarray) -> float:
    return float(np.mean((p - y_true) ** 2))


def accuracy(y_true: np.ndarray, p: np.ndarray) -> float:
    return float(np.mean((p >= 0.5).astype(int) == y_true))


def calibration_table(y_true: np.ndarray, p: np.ndarray, bins: int = 10) -> pd.DataFrame:
    """Predicted probability against observed frequency, per bin."""
    edges = np.linspace(0.0, 1.0, bins + 1)
    index = np.clip(np.digitize(p, edges) - 1, 0, bins - 1)
    rows = []
    for b in range(bins):
        mask = index == b
        if not mask.any():
            continue
        rows.append({
            "bin": f"{edges[b]:.1f}-{edges[b + 1]:.1f}",
            "n": int(mask.sum()),
            "predicted": float(p[mask].mean()),
            "observed": float(y_true[mask].mean()),
        })
    table = pd.DataFrame(rows)
    if not table.empty:
        table["gap"] = table["predicted"] - table["observed"]
    return table


def expected_calibration_error(y_true: np.ndarray, p: np.ndarray, bins: int = 10) -> float:
    table = calibration_table(y_true, p, bins)
    if table.empty:
        return float("nan")
    weights = table["n"] / table["n"].sum()
    return float((weights * table["gap"].abs()).sum())


def labels(frame: pd.DataFrame) -> np.ndarray:
    return (frame["winner_side"] == "blue").astype(int).to_numpy()


def evaluate(
    name: str,
    y_true: np.ndarray,
    p: np.ndarray,
    baseline_accuracy: Optional[float] = None,
) -> Dict:
    result = {
        "model": name,
        "n": int(len(y_true)),
        "log_loss": log_loss(y_true, p),
        "brier": brier(y_true, p),
        "accuracy": accuracy(y_true, p),
        "ece": expected_calibration_error(y_true, p),
    }
    if baseline_accuracy is not None:
        result["accuracy_over_baseline"] = result["accuracy"] - baseline_accuracy
    return result


def evaluate_by_draft_stage(
    predict_partial,
    frame: pd.DataFrame,
    stages: Optional[List[int]] = None,
) -> pd.DataFrame:
    """
    Metrics bucketed by how many heroes are on the board.

    The model is asked about partial drafts far more often than complete ones,
    so a model strong only at ten picks is useless in a live draft - which is
    exactly what the v1.x model was, having only ever trained on complete
    drafts. `predict_partial(frame, n_blue, n_red)` supplies the truncated
    prediction.
    """
    stages = stages or [0, 1, 2, 3, 4, 5]
    y_true = labels(frame)
    rows = []
    for stage in stages:
        p = predict_partial(frame, stage, stage)
        rows.append({
            "picks_per_side": stage,
            **{k: v for k, v in evaluate(f"stage_{stage}", y_true, p).items()
               if k not in ("model",)},
        })
    return pd.DataFrame(rows)


def check_antisymmetry(model, frame: pd.DataFrame, sample: int = 2000) -> Dict:
    """
    Assert the draft contribution is antisymmetric under swapping teams.

    The side term is deliberately excluded: blue side is blue side regardless
    of who occupies it, so f(A,B) + f(B,A) equals 1 only once that constant is
    removed. Comparing raw probabilities would report the side advantage as a
    modelling error.

    Without this property the model launders the side prior into hero ratings
    and cannot evaluate the same draft from the other bench.
    """
    subset = frame.head(sample).copy()
    side = float(getattr(model, "side_", 0.0))

    def draft_rating(rows):
        return np.array([
            model.rating(b, r, bb, rb) - side
            for b, r, bb, rb in zip(
                rows["blue_picks"], rows["red_picks"],
                rows.get("blue_bans", [None] * len(rows)),
                rows.get("red_bans", [None] * len(rows)),
            )
        ])

    forward = draft_rating(subset)

    mirrored = subset.copy()
    mirrored["blue_picks"], mirrored["red_picks"] = (
        subset["red_picks"].copy(), subset["blue_picks"].copy()
    )
    mirrored["blue_bans"], mirrored["red_bans"] = (
        subset["red_bans"].copy(), subset["blue_bans"].copy()
    )
    reverse = draft_rating(mirrored)

    # Antisymmetry in rating space: R(A,B) == -R(B,A).
    residual = np.abs(forward + reverse)
    return {
        "max_violation": float(residual.max()),
        "mean_violation": float(residual.mean()),
        "n": int(len(subset)),
    }


def report(results: List[Dict]) -> str:
    frame = pd.DataFrame(results)
    ordered = ["model", "n", "log_loss", "brier", "accuracy", "ece"]
    columns = [c for c in ordered if c in frame.columns] + [
        c for c in frame.columns if c not in ordered
    ]
    return frame[columns].to_string(index=False, float_format=lambda v: f"{v:.4f}")
