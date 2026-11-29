"""
Invariants that must hold, checked without touching the database.

    python -m pipeline.verify

The corpus and the fitted model are both untracked, so continuous integration
cannot run the evaluation suite - it has no games to evaluate on. What it *can*
do is check the properties that hold by construction, on a synthetic draft
corpus built here. Those are the properties whose failure is silent: an
antisymmetry violation does not raise, it just quietly makes the engine prefer
blue.

This is the half of "CI runs the evaluation suite" that CI can actually run.
The other half - has this retrain got worse - needs the corpus, and lives in
pipeline/check_regression.py, which runs locally after training.
"""

import sys
import traceback
from pathlib import Path
from typing import Callable, List, Tuple

import numpy as np
import pandas as pd

BACKEND_DIR = str(Path(__file__).resolve().parent.parent / "backend")
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

CHECKS: List[Tuple[str, Callable[[], None]]] = []


def check(name: str):
    def register(function):
        CHECKS.append((name, function))
        return function
    return register


def synthetic_corpus(n: int = 400, seed: int = 0) -> pd.DataFrame:
    """A draft corpus with no real heroes in it, for structural checks only."""
    rng = np.random.default_rng(seed)
    heroes = [f"H{i:02d}" for i in range(40)]
    rows = []
    for i in range(n):
        picked = rng.choice(heroes, size=10, replace=False)
        banned = rng.choice([h for h in heroes if h not in picked], size=4, replace=False)
        rows.append({
            "blue_picks": list(picked[:5]), "red_picks": list(picked[5:]),
            "blue_bans": list(banned[:2]), "red_bans": list(banned[2:]),
            "winner_side": "blue" if rng.random() < 0.52 else "red",
            "team1_picks": list(picked[:5]), "team2_picks": list(picked[5:]),
            "winner_team": 1 if rng.random() < 0.5 else 2,
            "date": pd.Timestamp("2026-01-01") + pd.Timedelta(days=i % 300),
            "patch": None,
        })
    return pd.DataFrame(rows)


def attributes_for(heroes) -> dict:
    from pipeline.rating.composition import ARCHETYPES
    tiers = ["low", "medium", "high"]
    return {
        hero: {
            "tags": [ARCHETYPES[i % len(ARCHETYPES)],
                     ARCHETYPES[(i + 3) % len(ARCHETYPES)]],
            "magic": (i % 11) / 10.0,
            "mobility": tiers[i % 3],
        }
        for i, hero in enumerate(heroes)
    }


# ------------------------------------------------------------------ checks

@check("elo round-trips")
def _elo():
    from pipeline.rating.elo import rating_to_winrate, winrate_to_rating
    for p in (0.05, 0.3, 0.5, 0.7, 0.95):
        assert abs(rating_to_winrate(winrate_to_rating(p)) - p) < 1e-9, p


@check("engine is antisymmetric once the side term is removed")
def _antisymmetry():
    """
    The side term is deliberately excluded: blue side is blue side whoever
    occupies it, so the draft contribution is what has to be antisymmetric.
    Including it would report the side advantage as a modelling error - and
    excluding it is what catches the real failure, the side prior laundering
    itself into the hero ratings.
    """
    from pipeline.rating.engine import RatingConfig, RatingEngine
    frame = synthetic_corpus()
    engine = RatingEngine(RatingConfig()).fit(frame)
    side = float(engine.side_)
    worst = 0.0
    for row in frame.head(120).itertuples(index=False):
        a = engine.rating(row.blue_picks, row.red_picks, row.blue_bans, row.red_bans) - side
        b = engine.rating(row.red_picks, row.blue_picks, row.red_bans, row.blue_bans) - side
        worst = max(worst, abs(a + b))
    assert worst < 1e-9, f"max violation {worst:.2e}"


@check("cross-composition does not break antisymmetry when added to the engine")
def _antisymmetry_with_cross():
    from pipeline.rating import composition as comp
    from pipeline.rating.engine import RatingConfig, RatingEngine
    frame = synthetic_corpus()
    engine = RatingEngine(RatingConfig()).fit(frame)
    attributes = attributes_for(engine.heroes_)
    engine.attributes_ = attributes
    engine.composition_weights_ = np.linspace(-2, 2, len(comp.FEATURE_NAMES))
    engine.composition_baseline_ = comp.baseline_features(
        list(frame["blue_picks"]) + list(frame["red_picks"]), attributes
    )
    engine.cross_weights_ = np.linspace(-1, 1, len(comp.CROSS_NAMES))
    side = float(engine.side_)
    worst = 0.0
    for row in frame.head(120).itertuples(index=False):
        a = engine.rating(row.blue_picks, row.red_picks, row.blue_bans, row.red_bans) - side
        b = engine.rating(row.red_picks, row.blue_picks, row.red_bans, row.blue_bans) - side
        worst = max(worst, abs(a + b))
    assert worst < 1e-9, f"max violation {worst:.2e}"


@check("composition centring cancels when both sides are complete")
def _composition_centring():
    from pipeline.rating import composition as comp
    from pipeline.rating.engine import RatingConfig, RatingEngine
    frame = synthetic_corpus()
    engine = RatingEngine(RatingConfig()).fit(frame)
    attributes = attributes_for(engine.heroes_)
    weights = np.linspace(-2, 2, len(comp.FEATURE_NAMES))
    engine.attributes_ = attributes
    engine.composition_weights_ = weights
    engine.composition_baseline_ = comp.baseline_features(
        list(frame["blue_picks"]) + list(frame["red_picks"]), attributes
    )
    for row in frame.head(60).itertuples(index=False):
        detail = engine.explain(row.blue_picks, row.red_picks)
        centred = sum(t["points"] for t in detail["terms"] if t["kind"] == "composition")
        fitted = float(np.dot(
            weights, comp.difference(row.blue_picks, row.red_picks, attributes)))
        assert abs(centred - fitted) < 1e-9, f"{centred} vs {fitted}"


@check("cross-composition is antisymmetric and gated below four picks")
def _cross():
    from pipeline.rating import composition as comp
    heroes = [f"H{i:02d}" for i in range(40)]
    attributes = attributes_for(heroes)
    blue, red = heroes[:5], heroes[5:10]
    a = comp.cross_features(blue, red, attributes)
    b = comp.cross_features(red, blue, attributes)
    assert np.allclose(a, -b), "cross features are not antisymmetric"
    weights = np.ones(len(comp.CROSS_NAMES))
    assert comp.cross_points(blue, red, attributes, weights) is not None
    assert comp.cross_points(blue[:4], red[:4], attributes, weights) is not None
    assert comp.cross_points(blue[:3], red[:3], attributes, weights) is None
    assert comp.cross_points(blue, red, attributes, None) is None


@check("role feasibility: matching, not lookup")
def _roles():
    from pipeline.rating.roles import feasible_candidates, is_feasible, open_roles
    table = {
        "Flex1": ["roam", "exp_lane"], "Flex2": ["exp_lane", "roam"],
        "Jung1": ["jungle"], "Jung2": ["jungle"],
        "Jung3": ["jungle"], "Jung4": ["jungle"],
        "Mid": ["mid_lane"], "Gold": ["gold_lane"], "Exp": ["exp_lane"],
    }
    # Two flex heroes that can swap are fine; four jungle-only heroes are not.
    assert is_feasible(["Flex1", "Flex2"], table)
    assert not is_feasible(["Jung1", "Jung2"], table)
    # Absent evidence never disqualifies.
    assert is_feasible(["Unknown1", "Unknown2"], table)
    # An empty option list means "can play nothing", which is not the same.
    assert not is_feasible(["Nobody"], {"Nobody": []})
    assert open_roles(["Exp", "Jung1", "Mid"], table) == ["gold_lane", "roam"]
    assert "Jung2" not in feasible_candidates(["Jung1"], table.keys(), table)
    # No table means no filtering, not empty results.
    assert len(feasible_candidates(["Jung1"], table.keys(), None)) == len(table)


@check("draft spec: sequence validates and counts round-trip")
def _spec():
    from app.services.draft_spec import get_spec
    spec = get_spec()
    counts = {("blue", "pick"): 0, ("red", "pick"): 0,
              ("blue", "ban"): 0, ("red", "ban"): 0}
    for index, (team, kind) in enumerate(spec.sequence):
        got = spec.index_from_counts(
            counts[("blue", "pick")], counts[("red", "pick")],
            counts[("blue", "ban")], counts[("red", "ban")],
        )
        assert got == index, f"index {index} round-tripped to {got}"
        counts[(team, kind)] += 1
    assert spec.phase_at(0) == "ban_1", spec.phase_at(0)
    assert spec.sequence[:6] == [
        ("blue", "ban"), ("blue", "ban"), ("red", "ban"),
        ("red", "ban"), ("blue", "ban"), ("red", "ban"),
    ], spec.sequence[:6]
    assert spec.sequence[12:16] == [
        ("red", "ban"), ("blue", "ban"), ("red", "ban"), ("blue", "ban"),
    ], spec.sequence[12:16]
    assert spec.sequence[16:20] == [
        ("red", "pick"), ("blue", "pick"), ("blue", "pick"), ("red", "pick"),
    ], spec.sequence[16:20]


@check("book move refuses a thin window")
def _book():
    from pipeline.meta import ban_signals, book_move, signaled_threats
    empty = pd.DataFrame({"team1_picks": [], "team2_picks": [], "team1_bans": [],
                          "team2_bans": [], "winner_team": [], "patch": []})
    result = book_move(empty)
    assert result["available"] is False
    assert result["heroes"] == []
    sig_empty = ban_signals(empty)
    assert sig_empty["available"] is False
    assert signaled_threats(["A"], {"B", "C"}, sig_empty) == []
    fake_sig = {
        "available": True,
        "by_ban": {"X": [{"hero": "Y", "lift": 1.8, "diff_pp": 9.0, "rate": 0.25, "baseline": 0.16, "count": 20, "ban_games": 80}]},
    }
    assert [r["hero"] for r in signaled_threats(["X"], {"Y", "Z"}, fake_sig)] == ["Y"]
    assert signaled_threats(["X"], {"Z"}, fake_sig) == []


@check("threat list drops heroes with no window evidence")
def _threat():
    from pipeline.rating.threat import threats
    window = {"A": {"hero": "A", "presence": 0.8}, "B": {"hero": "B", "presence": 0.2}}
    out = threats(["A", "B", "Unseen"], [], window, None)
    assert [row["hero"] for row in out] == ["A", "B"], out
    assert out[0]["rank"] == 1


@check("rating service: book carries pick_rate and cache separates windows")
def _service_suggest():
    from app.services.rating_service import RatingService
    from pipeline.rating.engine import RatingEngine

    eng = RatingEngine().fit(synthetic_corpus(80))
    svc = RatingService(engine=eng)

    h0, h1 = str(eng.heroes_[0]), str(eng.heroes_[1])
    book = {h0: {"hero": h0, "first_ban_rate": 0.72, "pick_rate": 0.19}}
    out = svc.suggest([], [], [], [], team="blue", kind="ban", book=book)
    assert out["suggestions"][0]["pick_rate"] == 0.19, out["suggestions"][0]

    r1 = svc.suggest([], [], [], [], team="blue", kind="pick",
                     role_rates={"exp_lane": {h0: 0.8, h1: 0.1}})
    r2 = svc.suggest([], [], [], [], team="blue", kind="pick",
                     role_rates={"exp_lane": {h0: 0.1, h1: 0.8}})
    assert r1["suggestions"][0]["hero"] == h0
    assert r2["suggestions"][0]["hero"] == h1


@check("rating service: paths enforce role feasibility and ban_2 threat denial")
def _service_paths():
    from app.services.rating_service import RatingService
    from pipeline.rating.engine import RatingEngine

    eng = RatingEngine().fit(synthetic_corpus(80))
    heroes = [str(h) for h in eng.heroes_]
    role_table = {h: ["jungle"] for h in heroes[:-1]}
    role_table[heroes[-1]] = ["exp_lane"]
    svc = RatingService(engine=eng, hero_roles=role_table)

    pick_seq = [{"team": "blue", "kind": "pick", "phase": "pick_1"}]
    out_pick = svc.paths([heroes[0]], [], [], [], sequence=pick_seq, start_index=0, depth=1)
    assert [r["hero"] for r in out_pick["roots"]] == [heroes[-1]], out_pick

    ban2_seq = [{"team": "blue", "kind": "ban", "phase": "ban_2"}]
    window = {
        heroes[1]: {"hero": heroes[1], "presence": 0.95},
        heroes[-1]: {"hero": heroes[-1], "presence": 0.60},
    }
    out_ban2 = svc.paths([], [heroes[0]], [], [], sequence=ban2_seq,
                         start_index=0, depth=1, window=window)
    assert [r["hero"] for r in out_ban2["roots"]] == [heroes[-1]], out_ban2


@check("rating service: manifest verifies artifact digest and reports drift")
def _service_manifest():
    import json
    import tempfile
    import joblib
    from app.services.rating_service import RatingService
    from pipeline.app_manifest import write_rating_manifest
    from pipeline.rating.calibrate import TemperatureCalibrator
    from pipeline.rating.engine import RatingEngine

    with tempfile.TemporaryDirectory() as tmp:
        artifact = Path(tmp) / "rating_engine.joblib"
        eng = RatingEngine().fit(synthetic_corpus(60))
        cal = TemperatureCalibrator()
        cal.temperature_ = 1.0
        joblib.dump({"engine": eng, "calibrator": cal}, artifact)

        unverified = RatingService(artifact=artifact)
        assert unverified.manifest_status["status"] == "unverified"
        assert not unverified.trustworthy

        manifest_path = write_rating_manifest(
            artifact, eng, cal,
            {"timestamp": "2026-09-02T00:00:00", "config": {}, "corpus": {}, "results": []},
        )
        verified = RatingService(artifact=artifact)
        assert verified.manifest_status["status"] == "ok"
        assert verified.trustworthy

        raw = json.loads(manifest_path.read_text())
        raw["model_sha256"] = "0" * 64
        manifest_path.write_text(json.dumps(raw))
        tampered = RatingService(artifact=artifact)
        assert tampered.manifest_status["status"] == "skew"
        assert not tampered.trustworthy


@check("meta service: balance changes return newest patch first")
def _meta_changes_order():
    import sqlite3
    import tempfile
    from app.services.meta_service import MetaService

    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "test.db"
        conn = sqlite3.connect(db)
        conn.execute("CREATE TABLE patch (version TEXT, release TEXT, previous TEXT, next TEXT)")
        conn.execute("CREATE TABLE game (usable INT, patch TEXT)")
        conn.execute("CREATE TABLE hero_change (patch TEXT, hero TEXT, kind TEXT, note TEXT)")
        conn.execute("INSERT INTO patch VALUES ('1.0', '2026-01-01', NULL, '1.1'), ('1.1', '2026-02-01', '1.0', NULL)")
        for _ in range(25):
            conn.execute("INSERT INTO game VALUES (1, '1.0'), (1, '1.1')")
        conn.execute("INSERT INTO hero_change VALUES ('1.0', 'Fanny', 'buff', ''), ('1.1', 'Fanny', 'nerf', '')")
        conn.commit()
        conn.close()

        changes = MetaService(warm=False, db_path=db).changes(8)["changes"]
        assert changes[0]["patch"] == "1.1" and changes[0]["kind"] == "nerf", changes


@check("hero sync bootstraps baseline and registers new wiki heroes idempotently")
def _sync_heroes():
    import json
    import tempfile
    from pipeline.sync_heroes import sync_heroes

    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "mlbb.db"
        aliases = Path(tmp) / "aliases.json"
        aliases.write_text(json.dumps({"aliases": {"newguy": "ZephyrM8", "fanny": "Fanny"}}))

        first = sync_heroes(db_path=db, aliases_path=aliases)
        assert first["total"] == 134, first
        assert first["new_from_wiki"] == ["ZephyrM8"], first
        assert first["missing_roles"] == ["ZephyrM8"], first

        second = sync_heroes(db_path=db, aliases_path=aliases)
        assert second["total"] == 134 and second["seeded"] == 0 and second["new_from_wiki"] == [], second


@check("incremental ingest: stored_revids and fetch_revids normalize titles")
def _incremental_revids():
    import tempfile
    from pipeline.sources.liquipedia_mw import LiquipediaMediaWikiClient
    from pipeline.sources.store import GameStore

    with tempfile.TemporaryDirectory() as tmp:
        store = GameStore(Path(tmp) / "mlbb.db")
        store.conn.execute(
            "INSERT INTO game (game_key, source, source_page, source_revid,"
            " team1_picks, team2_picks, team1_bans, team2_bans, usable, side_known)"
            " VALUES ('s1#G1', 'mw', 'M8/Group', 999, '[]', '[]', '[]', '[]', 1, 1)"
        )
        store.conn.commit()
        assert store.stored_revids() == {"M8/Group": 999}
        store.close()

    class _Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "query": {
                    "normalized": [{"from": "M8/group", "to": "M8/Group"}],
                    "pages": [
                        {"title": "M8/Group", "lastrevid": 1005},
                        {"title": "Missing_Page", "missing": True},
                    ],
                }
            }

    class _Session:
        def get(self, *args, **kwargs):
            return _Resp()

    client = LiquipediaMediaWikiClient(query_delay=0.0, session=_Session())

    revs = client.fetch_revids(["M8/group", "Missing_Page"])
    assert revs["M8/group"] == 1005 and revs["M8/Group"] == 1005
    assert revs["Missing_Page"] is None


def main() -> int:
    failures = 0
    for name, function in CHECKS:
        try:
            function()
        except Exception:
            failures += 1
            print(f"FAIL  {name}")
            traceback.print_exc()
        else:
            print(f"ok    {name}")
    print(f"\n{len(CHECKS) - failures}/{len(CHECKS)} checks passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
