"""
Can composition weights be held out after all?

    python -m pipeline.experiments.composition_fit

Answer: no.

They are currently fitted on train+val because twelve features on a 175-game
validation fold cost -0.0095 nats. The untried option was a regularised,
standardised fit on validation alone: standardised because the features range
from counts of 0-5 to means in [0,1], and unscaled L2 penalises them
incoherently.

Result, rolling origin over six folds, paired bootstrap against no composition:

    train + val (shipped)   +0.00107   p 0.990
    val only, C = 1         -0.01253   p 0.000
    val only, C = 0.1       -0.01029   p 0.000
    val only, C = 0.01      -0.00362   p 0.047

All three held-out variants are worse than dropping the term entirely. A
175-game fold cannot carry twelve features at any penalty that still leaves
them free to move.
"""
import numpy as np, pandas as pd, logging
logging.basicConfig(level=logging.ERROR)
from sklearn.linear_model import LogisticRegression
from pipeline.corpus import (load_games, hero_change_ordinals,
                             hero_attribute_table, rolling_origin_splits)
from pipeline.rating import composition as comp
from pipeline.rating import evaluate as ev
from pipeline.rating.calibrate import TemperatureCalibrator
from pipeline.rating.engine import RatingEngine
from pipeline.experiments.rolling_eval import _ratings_of
from pipeline.experiments.archetype_prior import paired_bootstrap, config_for

def fit_scaled(ratings, features, y, C):
    """Standardise the composition block, fit, then map weights back."""
    ratings = np.asarray(ratings).reshape(-1, 1)
    features = np.asarray(features, dtype=float)
    mu, sd = features.mean(0), features.std(0)
    sd = np.where(sd < 1e-9, 1.0, sd)
    design = np.hstack([ratings, (features - mu) / sd])
    m = LogisticRegression(max_iter=5000, C=C).fit(design, y)
    a = float(m.coef_[0][0])
    if abs(a) < 1e-9:
        return None
    return (np.asarray(m.coef_[0][1:]) / sd) / a

frame = load_games(require_side=True, max_tier=3)
folds = rolling_origin_splits(frame, n_folds=6)
changes = hero_change_ordinals(); attrs = hero_attribute_table()
config = config_for(1500.0, None)

VARIANTS = ["none", "train+val (shipped)", "val C=1", "val C=0.1", "val C=0.01"]
preds = {k: [] for k in VARIANTS}; truth = []

for i, (train, val, test) in enumerate(folds, 1):
    print(f"  fold {i}", flush=True)
    e = RatingEngine(config); e.changes_ = changes; e.fit(train)
    tv = pd.concat([train, val])
    X_tv = np.array([comp.difference(b, r, attrs)
                     for b, r in zip(tv["blue_picks"], tv["red_picks"])])
    X_v = np.array([comp.difference(b, r, attrs)
                    for b, r in zip(val["blue_picks"], val["red_picks"])])
    r_tv, r_v = _ratings_of(e, tv), _ratings_of(e, val)
    y_tv, y_v = ev.labels(tv), ev.labels(val)

    weights = {
        "none": None,
        "train+val (shipped)": comp.fit_weights(r_tv, X_tv, y_tv),
        "val C=1": fit_scaled(r_v, X_v, y_v, 1.0),
        "val C=0.1": fit_scaled(r_v, X_v, y_v, 0.1),
        "val C=0.01": fit_scaled(r_v, X_v, y_v, 0.01),
    }
    for name, w in weights.items():
        e.attributes_ = None if w is None else attrs
        e.composition_weights_ = w
        e.composition_baseline_ = None if w is None else comp.baseline_features(
            list(tv["blue_picks"]) + list(tv["red_picks"]), attrs)
        cal = TemperatureCalibrator().fit(_ratings_of(e, val), y_v)
        preds[name].append(cal.transform(_ratings_of(e, test)))
    truth.append(ev.labels(test))

y = np.concatenate(truth); p = {k: np.concatenate(v) for k, v in preds.items()}
print()
print(pd.DataFrame([ev.evaluate(k, y, p[k], 0.5) for k in VARIANTS]
                   ).to_string(index=False, float_format=lambda v: f"{v:.4f}"))
print("\npaired bootstrap vs no composition:")
for k in VARIANTS[1:]:
    r = paired_bootstrap(y, p["none"], p[k], draws=4000)
    print(f"  {k:22s} {r['delta_nats']:+.5f}  "
          f"CI [{r['ci_low']:+.5f}, {r['ci_high']:+.5f}]  p {r['p_better']:.3f}")
