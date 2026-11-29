"""
Probability calibration.

The engine's first evaluation ranked drafts better than the baselines on
accuracy while scoring *worse* on log loss: it predicted 0.84 where the true
rate was 0.58. Summing thirty-five noisy interaction terms produces confident
extremes, and confident extremes are precisely what log loss punishes.

Calibration is not optional polish here. The product displays a percentage to
someone making a decision under a timer, so a number that ranks correctly but
overstates its confidence is a product defect. See
docs/04-ml/Eval-Protocol.md.

Temperature scaling is used rather than isotonic: it has one parameter, cannot
overfit a validation fold of a few thousand rows, and preserves the ranking
exactly - so it fixes the confidence without disturbing which draft the engine
prefers.
"""

from typing import Optional

import numpy as np

from pipeline.rating.elo import SCALE


class TemperatureCalibrator:
    """Divides the rating by a temperature fitted on held-out data."""

    def __init__(self) -> None:
        self.temperature_: float = 1.0

    def fit(self, ratings: np.ndarray, y_true: np.ndarray,
            grid: Optional[np.ndarray] = None) -> "TemperatureCalibrator":
        grid = grid if grid is not None else np.concatenate([
            np.linspace(0.5, 3.0, 51), np.linspace(3.2, 12.0, 45)
        ])
        best, best_loss = 1.0, np.inf
        for t in grid:
            p = 1.0 / (1.0 + np.power(10.0, -(ratings / t) / SCALE))
            p = np.clip(p, 1e-12, 1 - 1e-12)
            loss = -np.mean(y_true * np.log(p) + (1 - y_true) * np.log(1 - p))
            if loss < best_loss:
                best, best_loss = float(t), float(loss)
        self.temperature_ = best
        return self

    def transform(self, ratings: np.ndarray) -> np.ndarray:
        return 1.0 / (1.0 + np.power(10.0, -(np.asarray(ratings) / self.temperature_) / SCALE))
