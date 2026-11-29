"""
MLBB Draft System - Rating engine training and evaluation.

Fits the baselines and the rating engine on a chronological split and reports
them side by side under docs/04-ml/Eval-Protocol.md.

Usage:
    python -m pipeline.train_rating
    python -m pipeline.train_rating --max-tier 2
"""

import argparse
import json
import logging
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline.config import METRICS_DIR, MODELS_DIR
from pipeline.corpus import (
    hero_attribute_table, hero_change_ordinals, hero_roles, load_games,
    rolling_origin_splits, side_baseline, temporal_split,
)
from pipeline.experiments.rolling_eval import rolling_scores
from pipeline.rating.baselines import SideOnlyBaseline, SoloRatingBaseline
from pipeline.rating import composition as comp
from pipeline.rating.calibrate import TemperatureCalibrator
from pipeline.rating.engine import RatingConfig, RatingEngine
from pipeline.rating.pick_agreement import evaluate_pick_agreement
from pipeline.rating.tune import tune_priors
from pipeline.rating import evaluate as ev

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


def main() -> dict:
    ap = argparse.ArgumentParser()
    # Defaults chosen on validation by sweeping tier and half-life. Tier 4-5
    # amateur play is a different meta and hurt; a 365-day half-life was too
    # slow for how fast MLBB's meta moves.
    ap.add_argument("--max-tier", type=int, default=3,
                    help="restrict to tier <= N (1 is S-Tier); 0 for no limit")
    ap.add_argument("--half-life", type=float, default=180.0,
                    help="recency half-life in days; 0 disables weighting")
    ap.add_argument("--calendar-decay", action="store_true",
                    help="age evidence by days instead of patches (the P3 model)")
    ap.add_argument("--half-life-patches", type=float, default=40.0,
                    help="recency half-life in patches for the interaction terms")
    ap.add_argument("--change-decay", type=float, default=0.7,
                    help="per-balance-change discount on a hero's interaction "
                         "evidence; 1.0 disables")
    ap.add_argument("--hero-half-life-patches", type=float, default=20.0,
                    help="recency half-life in patches for the hero terms; "
                         "0 keeps all hero history (best outcome loss, worst "
                         "pick ranking)")
    ap.add_argument("--save", action="store_true",
                    help="persist the fitted engine and calibrator")
    ap.add_argument("--no-bans", action="store_true", help="drop the ban term")
    ap.add_argument("--no-composition", action="store_true",
                    help="drop the lineup composition term")
    ap.add_argument("--agreement-games", type=int, default=200,
                    help="games to score pick agreement on; 0 skips it")
    ap.add_argument("--no-tune", action="store_true",
                    help="skip the validation grid search and use defaults")
    args = ap.parse_args()

    print("=" * 78)
    print("RATING ENGINE - TRAIN AND EVALUATE")
    print("=" * 78)

    frame = load_games(require_side=True, max_tier=args.max_tier or None)
    changes = None if args.calendar_decay else hero_change_ordinals()
    train, val, test = temporal_split(frame)
    print(f"\ncorpus  {len(frame)} games, {frame['date'].min()} -> {frame['date'].max()}")
    print(f"split   train {len(train)}  val {len(val)}  test {len(test)}")
    print(f"        train ends {train['date'].max()}, test starts {test['date'].min()}")

    base = side_baseline(test)
    print(f"\ntest side baseline: blue {base['blue_rate']:.4f}, "
          f"accuracy floor {base['baseline_accuracy']:.4f}")

    y_val, y_test = ev.labels(val), ev.labels(test)
    results = []

    # -- baselines, fitted on train only
    side = SideOnlyBaseline().fit(train)
    results.append(ev.evaluate(side.name, y_test, side.predict_proba(test),
                               base["baseline_accuracy"]))

    solo = SoloRatingBaseline().fit(train)
    results.append(ev.evaluate(solo.name, y_test, solo.predict_proba(test),
                               base["baseline_accuracy"]))

    # -- rating engine. Priors are chosen on validation and the calibrator is
    # fitted on validation; the test fold is touched exactly once, at the end.
    # Evidence weighting. Hero strength is persistent, so hero terms see every
    # game undecayed; synergy and matchup evidence goes stale when a kit
    # changes, so it is aged by patches and discounted across each hero's own
    # balance changes. Both chosen on validation, confirmed on test at five
    # split sizes - see docs/04-ml/Patch-Aware-Weighting.md.
    if args.calendar_decay:
        weighting = RatingConfig(recency_half_life_days=args.half_life or None)
    else:
        weighting = RatingConfig(
            recency_half_life_days=None,
            recency_half_life_patches=args.half_life_patches,
            change_decay=args.change_decay,
            hero_recency_half_life_days=0,
            hero_recency_half_life_patches=args.hero_half_life_patches or None,
            hero_change_decay=1.0,
        )

    trace = []
    if args.no_tune:
        config = weighting
    else:
        print("\ntuning priors on validation...")
        config, trace = tune_priors(
            train, val, half_life=args.half_life or None,
            base_config=weighting, changes=changes,
            # Ties on log loss are broken on how well the config ranks real
            # picks. Scored on validation, which the loss already used.
            agreement_frame=val, role_table=hero_roles(),
        )
        print(f"  chosen: hero={config.hero_prior:.0f} "
              f"interaction={config.duo_prior:.0f} ban={config.ban_prior:.0f}")
    config.ban_weight = 0.0 if args.no_bans else 1.0

    engine = RatingEngine(config)
    engine.changes_ = changes
    engine.fit(train)

    uncalibrated_test = engine.predict_proba(test)
    results.append(ev.evaluate("rating_engine_raw", y_test, uncalibrated_test,
                               base["baseline_accuracy"]))

    def ratings_of(rows):
        return np.array([
            engine.rating(b, r, bb, rb) for b, r, bb, rb in zip(
                rows["blue_picks"], rows["red_picks"],
                rows["blue_bans"], rows["red_bans"])
        ])

    # Composition weights, fitted on train + validation and NOT on validation
    # alone. Twelve features need more rows than a validation fold has - the
    # smallest rolling fold carries 175 games - and fitting them there instead
    # produced weights an order of magnitude too large and cost -0.0095 nats
    # against the plain engine. The same fit over train + validation earns
    # +0.0011 (95% CI [+0.0002, +0.0020], p = 0.990). Both were measured on
    # test folds neither fit ever saw.
    #
    # This is a deliberate departure from how the temperature is fitted. The
    # temperature is one parameter correcting the engine's overconfidence on
    # data it memorised, so it has to be held out or it measures that memory.
    # These weights sit beside the rating rather than rescaling it, and the
    # variance from a small fold hurts more here than the bias from a large
    # one. Fitted before the calibrator so the temperature is fitted against
    # the rating the engine will actually serve, composition included.
    attributes = None if args.no_composition else hero_attribute_table()
    if attributes:
        engine.attributes_ = attributes
        fit_rows = pd.concat([train, val])
        weights = comp.fit_weights(
            ratings_of(fit_rows),
            np.array([
                comp.difference(b, r, attributes)
                for b, r in zip(fit_rows["blue_picks"], fit_rows["red_picks"])
            ]),
            ev.labels(fit_rows),
        )
        engine.composition_weights_ = weights
        engine.composition_baseline_ = comp.baseline_features(
            list(fit_rows["blue_picks"]) + list(fit_rows["red_picks"]), attributes
        )
        # Cross-team composition, fitted on the same rows for the same reason.
        # 28 antisymmetric archetype pairs: worth +0.00052 nats at five picks
        # a side (p = 0.983) and +0.00060 at four (p = 0.998), which is what
        # makes it usable while the draft is still being made.
        engine.cross_weights_ = comp.fit_weights(
            ratings_of(fit_rows),
            np.array([
                comp.cross_features(b, r, attributes)
                for b, r in zip(fit_rows["blue_picks"], fit_rows["red_picks"])
            ]),
            ev.labels(fit_rows),
        )
        if engine.cross_weights_ is not None:
            top = sorted(zip(comp.CROSS_NAMES, engine.cross_weights_),
                         key=lambda kv: -abs(kv[1]))[:3]
            print("cross-composition weights (top 3): "
                  + ", ".join(f"{name} {value:+.1f}" for name, value in top))
        if weights is None:
            print("\ncomposition: rating coefficient too small to scale by; term dropped")
        else:
            named = sorted(zip(comp.FEATURE_NAMES, weights),
                           key=lambda kv: -abs(kv[1]))[:4]
            print("\ncomposition weights (rating points per unit, top 4): "
                  + ", ".join(f"{name} {value:+.1f}" for name, value in named))

    calibrator = TemperatureCalibrator().fit(ratings_of(val), y_val)
    print(f"\ncalibration temperature: {calibrator.temperature_:.2f} "
          f"(fitted on validation)")

    p_test = calibrator.transform(ratings_of(test))
    results.append(ev.evaluate(engine.name, y_test, p_test,
                               base["baseline_accuracy"]))

    print("\n" + "=" * 78)
    print("TEST RESULTS (lower log_loss is better)")
    print("=" * 78)
    print(ev.report(results))

    print("\nantisymmetry  f(A,B) == 1 - f(B,A)")
    anti = ev.check_antisymmetry(engine, test)
    print(f"  max violation {anti['max_violation']:.2e} over {anti['n']} drafts")

    # Composition invariant: the per-side terms are centred on the average
    # lineup, and with both sides complete that centring has to cancel exactly
    # against the difference the weights were fitted on. If it ever stops
    # cancelling, the term is silently adding a constant to every draft.
    composition_check = None
    if getattr(engine, "composition_weights_", None) is not None:
        worst = 0.0
        for row in test.head(2000).itertuples(index=False):
            detail = engine.explain(row.blue_picks, row.red_picks,
                                    row.blue_bans, row.red_bans)
            centred = sum(t["points"] for t in detail["terms"]
                          if t["kind"] == "composition")
            fitted = float(np.dot(
                engine.composition_weights_,
                comp.difference(row.blue_picks, row.red_picks, attributes),
            ))
            worst = max(worst, abs(centred - fitted))
        composition_check = {"max_violation": worst, "n": min(len(test), 2000)}
        print("\ncomposition  centred sides == fitted difference")
        print(f"  max violation {worst:.2e} over {composition_check['n']} drafts")

    # Pick agreement, beside log loss rather than instead of it.
    #
    # The product ranks candidate picks; log loss scores predicted outcomes.
    # Those come apart: every prior from 300 to 12000 scores within noise on
    # log loss while the top-5 agreement moves by 15%, so a retrain can get
    # materially worse at the job without a single reported number moving.
    # See docs/04-ml/Role-Feasibility.md.
    agreement = None
    if args.agreement_games:
        role_table = hero_roles()
        agreement = evaluate_pick_agreement(
            engine, test, max_games=args.agreement_games, role_table=role_table
        )
        print("\npick agreement (role-filtered, held-out)")
        print(f"  top-1  {agreement['top1_rate']:.4f}  "
              f"(chance {agreement['random_top1_rate']:.4f})")
        print(f"  top-5  {agreement['top5_rate']:.4f}  "
              f"(chance {agreement['random_top5_rate']:.4f})")
        print(f"  top-10 {agreement['top10_rate']:.4f}  "
              f"(chance {agreement['random_top10_rate']:.4f})")
        print(f"  {agreement['decisions']} decisions, "
              f"{agreement['mean_candidates']:.0f} candidates each; "
              f"{agreement['pick_rejected_by_filter']:.1%} of real picks "
              f"fall outside their recorded roles")
        if agreement["top5_rate"] <= agreement["random_top5_rate"]:
            print("  WARNING: top-5 is at or below chance - the ranking is not "
                  "carrying information")

    print("\ncalibration (rating engine, test)")
    print(ev.calibration_table(y_test, p_test).to_string(index=False,
                                                         float_format=lambda v: f"{v:.4f}"))

    print("\nby draft stage (picks revealed per side, calibrated)")

    def partial_calibrated(rows, n_blue, n_red):
        truncated = rows.copy()
        truncated["blue_picks"] = [(p or [])[:n_blue] for p in rows["blue_picks"]]
        truncated["red_picks"] = [(p or [])[:n_red] for p in rows["red_picks"]]
        return calibrator.transform(ratings_of(truncated))

    stage = ev.evaluate_by_draft_stage(partial_calibrated, test)
    print(stage.to_string(index=False, float_format=lambda v: f"{v:.4f}"))

    # Rolling-origin: the deployment condition. The single split above trains
    # up to one point and predicts eight months later, over which the meta
    # turns over almost entirely; it measures staleness, not whether the model
    # works. Both are reported so neither can be quoted alone.
    print("\n" + "=" * 78)
    print("ROLLING-ORIGIN (fit up to T, predict the next 45 days; pooled)")
    print("=" * 78)
    folds = rolling_origin_splits(frame)
    rolling = [
        rolling_scores("side_only", folds, model_factory=SideOnlyBaseline),
        rolling_scores("solo_rating", folds, model_factory=SoloRatingBaseline),
        rolling_scores(engine.name, folds, changes=changes, config=config,
                       attributes=attributes),
    ]
    print(ev.report(rolling))

    payload = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "stage": "train_rating",
        "corpus": {
            "games": len(frame),
            "train": len(train), "val": len(val), "test": len(test),
            "train_end": str(train["date"].max()),
            "test_start": str(test["date"].min()),
            "max_tier": args.max_tier,
        },
        "config": vars(config),
        "calibration_temperature": calibrator.temperature_,
        "tuning_trace": trace,
        "test_side_baseline": base,
        "results": results,
        "antisymmetry": anti,
        "composition_invariant": composition_check,
        "pick_agreement": agreement,
        "by_stage": stage.to_dict(orient="records"),
        "rolling_origin": rolling,
        "validation": ev.evaluate(
            engine.name, y_val, calibrator.transform(ratings_of(val))
        ),
    }
    METRICS_DIR.mkdir(parents=True, exist_ok=True)
    path = METRICS_DIR / "rating_metrics.json"
    with path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)
    print(f"\nmetrics -> {path}")

    if args.save:
        import joblib
        from pipeline.app_manifest import write_rating_manifest
        # Refit on the whole corpus before saving.
        #
        # Everything above is measurement, and measurement needs a held-out
        # fold. Deployment does not: a model shipped from the train fold has
        # never seen the most recent 30% of games, which over that span is
        # most of the current meta. The evaluated model and the served model
        # are deliberately different objects fitted the same way.
        #
        # The calibrator is kept from the validation fit rather than refitted,
        # because a temperature fitted on data the engine trained on would be
        # measuring the engine's memory, not its confidence.
        print("\nrefitting on the full corpus for deployment...")
        deployed = RatingEngine(config)
        deployed.changes_ = changes
        deployed.fit(frame)
        # Attributes and composition weights come from the evaluated fit: the
        # weights are held-out quantities and refitting them on the full
        # corpus would undo exactly the separation they were fitted under.
        deployed.attributes_ = getattr(engine, "attributes_", None)
        deployed.composition_weights_ = getattr(engine, "composition_weights_", None)
        deployed.composition_baseline_ = getattr(engine, "composition_baseline_", None)
        deployed.cross_weights_ = getattr(engine, "cross_weights_", None)
        print(f"  fitted on {deployed.window_['games']} games, "
              f"{deployed.window_['date_from']} -> {deployed.window_['date_to']} "
              f"({deployed.window_['patches']} patches)")

        MODELS_DIR.mkdir(parents=True, exist_ok=True)
        artifact = MODELS_DIR / "rating_engine.joblib"
        joblib.dump({"engine": deployed, "calibrator": calibrator}, artifact)
        write_rating_manifest(artifact, deployed, calibrator, payload)
        payload["deployed_window"] = deployed.window_
        print(f"model   -> {artifact}")

    print("=" * 78)
    return payload


if __name__ == "__main__":
    main()
