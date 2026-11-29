"""
Has this retrain got worse?

    python -m pipeline.train_rating --save
    python -m pipeline.check_regression            # compare against the baseline
    python -m pipeline.check_regression --accept   # adopt current as the baseline

The evaluation discipline existed - rolling origin, held-out folds, the
manifest contract - but nothing ran it and nothing would have noticed a
regression. Two things made that concrete on 2026-09-01 and 2026-09-02: the
deployed engine was found ranking picks below chance and no reported number had
moved, and a tie-break bug quietly cost 0.0015 nats by choosing a prior nothing
was measuring.

This is the gate. It compares metrics/rating_metrics.json against a committed
baseline and fails on a regression beyond tolerance. It lives here rather than
in CI because it needs the corpus, which is untracked - see pipeline/verify.py
for the half CI can run.

**Pick agreement is checked too, not only log loss.** They come apart: every
interaction prior from 300 to 12000 sits within 0.0005 nats while top-5
agreement moves 15%. A gate on loss alone would have waved through exactly the
regression that motivated it.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from pipeline.config import METRICS_DIR

BASELINE = METRICS_DIR / "baseline.json"
CURRENT = METRICS_DIR / "rating_metrics.json"

# How much worse a metric may get before it counts as a regression. Log loss
# differences below ~0.001 are noise on 4,200 pooled games; agreement is
# noisier, so it gets a wider band.
TOLERANCE = {
    "rolling_log_loss": 0.0015,
    "rolling_accuracy": 0.010,
    "pick_top5_over_chance": 0.015,
}


def extract(payload: Dict) -> Dict[str, Optional[float]]:
    """The three numbers worth gating on, or None where absent."""
    rolling = {
        row["model"]: row for row in payload.get("rolling_origin", []) or []
    }.get("rating_engine", {})
    agreement = payload.get("pick_agreement") or {}
    top5 = agreement.get("top5_rate")
    chance = agreement.get("random_top5_rate")
    return {
        "rolling_log_loss": rolling.get("log_loss"),
        "rolling_accuracy": rolling.get("accuracy"),
        "pick_top5_over_chance": (
            None if top5 is None or chance is None else top5 - chance
        ),
    }


# True when *lower* is better.
LOWER_IS_BETTER = {"rolling_log_loss"}


def compare(baseline: Dict, current: Dict) -> Tuple[List[str], List[str]]:
    regressions, notes = [], []
    for metric, allowed in TOLERANCE.items():
        was, now = baseline.get(metric), current.get(metric)
        if was is None or now is None:
            notes.append(f"{metric}: not comparable (missing on one side)")
            continue
        delta = now - was
        worse = delta > allowed if metric in LOWER_IS_BETTER else delta < -allowed
        if abs(delta) < 5e-5:
            # Otherwise an unchanged metric is labelled "worse" or "better" on
            # the sign of a rounding error.
            arrow = "unchanged"
        else:
            arrow = "worse" if (delta > 0) == (metric in LOWER_IS_BETTER) else "better"
        line = f"{metric}: {was:.4f} -> {now:.4f} ({delta:+.4f}, {arrow})"
        (regressions if worse else notes).append(line)
    return regressions, notes


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--accept", action="store_true",
                        help="write the current metrics as the new baseline")
    args = parser.parse_args()

    if not CURRENT.exists():
        print(f"no metrics at {CURRENT}; run pipeline.train_rating first")
        return 1
    current = extract(json.loads(CURRENT.read_text()))

    if args.accept:
        BASELINE.parent.mkdir(parents=True, exist_ok=True)
        BASELINE.write_text(json.dumps(current, indent=2) + "\n")
        print(f"baseline written to {BASELINE}")
        for metric, value in current.items():
            print(f"  {metric}: {value}")
        return 0

    if not BASELINE.exists():
        print(f"no baseline at {BASELINE}.")
        print("Record one with: python -m pipeline.check_regression --accept")
        return 1

    baseline = json.loads(BASELINE.read_text())
    regressions, notes = compare(baseline, current)

    for line in notes:
        print(f"  ok    {line}")
    for line in regressions:
        print(f"  FAIL  {line}")

    if regressions:
        print(f"\n{len(regressions)} regression(s) beyond tolerance.")
        print("If the trade is deliberate, say so and re-baseline with --accept.")
        return 1
    print("\nNo regression beyond tolerance.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
