"""
Full local E2E test suite covering every user story and draft permutations.

    python -m pipeline.e2e_suite [--games 1200] [--seed 42]

Seeds an isolated synthetic corpus and model in a temporary directory, starts a
live uvicorn FastAPI server on a free localhost port, runs all 10 user stories
over real HTTP, and runs a hero-draft permutation suite to detect illegal or
stale recommendation repetition.
"""

import argparse
import itertools
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Dict, List, Sequence, Set, Tuple

import requests

from pipeline.config import PROJECT_ROOT
from pipeline.corpus import hero_roles
from pipeline.rating import roles as role_rules
from pipeline.seed_demo import fit_demo_model, seed_database

ROLES = role_rules.ROLES


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_ready(base_url: str, timeout: float = 20.0) -> None:
    deadline = time.time() + timeout
    last_err = None
    while time.time() < deadline:
        try:
            resp = requests.get(f"{base_url}/health", timeout=1.0)
            if resp.status_code == 200:
                return
        except requests.RequestException as exc:
            last_err = exc
        time.sleep(0.15)
    raise RuntimeError(f"uvicorn did not become ready at {base_url}: {last_err}")


def _jaccard(a: Sequence[str], b: Sequence[str]) -> float:
    sa, sb = set(a), set(b)
    if not sa and not sb:
        return 1.0
    return len(sa & sb) / len(sa | sb)


def _mean_pairwise_jaccard(lists: List[List[str]]) -> float:
    pairs = list(itertools.combinations(lists, 2))
    if not pairs:
        return 0.0
    return sum(_jaccard(a, b) for a, b in pairs) / len(pairs)


def _assert_no_taken_or_dups(
    heroes: Sequence[str], taken: Set[str], context: str
) -> None:
    seen: Set[str] = set()
    for hero in heroes:
        assert hero not in taken, f"{context}: already-taken hero {hero!r} repeated"
        assert hero not in seen, f"{context}: duplicate hero {hero!r} in list"
        seen.add(hero)


def _pick_single_role_heroes(
    role_table: Dict[str, List[str]]
) -> Dict[str, List[str]]:
    by_role: Dict[str, List[str]] = {r: [] for r in ROLES}
    for hero, hero_r in sorted(role_table.items()):
        if len(hero_r) == 1 and hero_r[0] in by_role:
            by_role[hero_r[0]].append(hero)
    return by_role


class ApiClient:
    def __init__(self, base_url: str):
        self.base = base_url
        self.v2 = f"{base_url}/api/v2"
        self.session = requests.Session()

    def get(self, path: str, expect: int = 200) -> Dict:
        url = f"{self.base}{path}" if path.startswith("/health") or path == "/" else f"{self.v2}{path}"
        resp = self.session.get(url, timeout=15)
        assert resp.status_code == expect, f"GET {url} -> {resp.status_code}: {resp.text[:300]}"
        return resp.json()

    def post(self, path: str, payload: Dict, expect: int = 200) -> Dict:
        url = f"{self.v2}{path}"
        resp = self.session.post(url, json=payload, timeout=15)
        assert resp.status_code == expect, f"POST {url} -> {resp.status_code}: {resp.text[:300]}"
        return resp.json()


def run_user_stories(api: ApiClient, role_table: Dict[str, List[str]]) -> Dict:
    report: Dict[str, str] = {}

    # US-01: Health, manifest trustworthiness, spec, and hero catalog
    root = api.get("/")
    assert "MLBB Draft Recommender" in root["message"]
    health = api.get("/health")
    assert health["status"] == "ok" and health["model_status"] == "ok"
    assert health["model_trustworthy"] is True

    mhealth = api.get("/health/model")
    assert mhealth["status"] == "ok" and mhealth["trustworthy"] is True
    assert mhealth["trained_at"] is not None
    assert mhealth["env_drift"] == []
    assert mhealth["heroes"] >= 120 and mhealth["roles_known"] >= 120
    assert {"side", "hero", "duo", "matchup", "ban", "composition", "cross"} <= set(mhealth["terms"])

    spec = api.get("/spec")
    assert spec["total_actions"] == 20
    assert spec["picks_per_team"] == 5 and spec["bans_per_team"] == 5
    heroes_resp = api.get("/heroes")
    assert heroes_resp["count"] == mhealth["heroes"]
    assert heroes_resp["with_role"] == mhealth["roles_known"]
    report["US-01 Health, Manifest, Spec, Heroes"] = f"PASS ({heroes_resp['count']} heroes, manifest ok)"

    # US-02: Full 20-action tournament draft lifecycle (Exec mode)
    state = {"blue_picks": [], "red_picks": [], "blue_bans": [], "red_bans": []}
    prev_half_width = 1.0
    for step in spec["sequence"]:
        ev = api.post("/draft/evaluate", state)
        assert ev["phase"]["index"] == step["index"]
        assert ev["phase"]["team"] == step["team"]
        assert ev["phase"]["kind"] == step["kind"]
        assert ev["phase"]["phase"] == step["phase"]
        assert 0.0 < ev["win_probability"] < 1.0

        hw = ev["confidence"]["half_width"]
        assert hw <= prev_half_width + 1e-12
        prev_half_width = hw

        term_kinds = {t["kind"] for t in ev["terms"]}
        if len(state["blue_picks"]) < 5 and len(state["red_picks"]) < 5:
            assert "composition" not in term_kinds
        if len(state["blue_picks"]) < 4 or len(state["red_picks"]) < 4:
            assert "cross" not in term_kinds

        sug = api.post("/draft/suggest", {
            **state, "team": step["team"], "kind": step["kind"], "limit": 200, "book_patches": 3,
        })
        expected_source = (
            "book" if step["phase"] == "ban_1"
            else "threat" if step["phase"] == "ban_2"
            else "role"
        )
        assert sug["source"] == expected_source, f"index {step['index']}: got {sug['source']}"
        taken = set(state["blue_picks"] + state["red_picks"] + state["blue_bans"] + state["red_bans"])
        cand_heroes = [r["hero"] for r in sug["suggestions"]]
        assert len(cand_heroes) > 0
        _assert_no_taken_or_dups(cand_heroes, taken, f"US-02 step {step['index']}")

        chosen = cand_heroes[0]
        if step["index"] in (0, 6, 12, 16):
            step_resp = api.post("/draft/step", {**state, "limit": 200, "book_patches": 3})
            assert step_resp["evaluation"] == ev, f"US-02 step {step['index']}: /draft/step evaluation diverged"
            assert step_resp["suggestions"] == sug, f"US-02 step {step['index']}: /draft/step suggestions diverged"
            if len(state["blue_picks"]) + len(state["red_picks"]) == 0:
                assert step_resp["composition"] is None, "US-02: /draft/step returned composition with 0 picks"
            else:
                assert step_resp["composition"] is not None, "US-02: /draft/step missing composition with picks"
        state[f"{step['team']}_{step['kind']}s"].append(chosen)

    final_ev = api.post("/draft/evaluate", state)
    final_step = api.post("/draft/step", {**state, "limit": 200, "book_patches": 3})
    assert final_step["evaluation"] == final_ev
    assert final_step["suggestions"] is None
    assert final_step["composition"]["blue"]["of"] == 5 and final_step["composition"]["red"]["of"] == 5
    assert final_ev["phase"]["complete"] is True and final_ev["phase"]["index"] == 20
    assert abs(final_ev["confidence"]["half_width"] - 0.05) < 1e-9
    final_kinds = {t["kind"] for t in final_ev["terms"]}
    assert "composition" in final_kinds and "cross" in final_kinds
    comp = api.post("/composition?patches=8", state)
    assert comp["blue"]["of"] == 5 and comp["red"]["of"] == 5
    assert comp["window_games"] > 0
    report["US-02 Full 20-Action Draft Lifecycle"] = (
        f"PASS (wp={final_ev['win_probability']:.3f}, comp+cross active at 5v5)"
    )

    # US-03: Opening Ban Book & Patch Window Switching
    empty = {"blue_picks": [], "red_picks": [], "blue_bans": [], "red_bans": []}
    book3 = api.get("/book?patches=3")
    book8 = api.get("/book?patches=8")
    assert book3["available"] and book8["available"]
    assert book3["games"] < book8["games"]

    s_b3 = api.post("/draft/suggest", {**empty, "team": "blue", "kind": "ban", "limit": 40, "book_patches": 3})
    s_b8 = api.post("/draft/suggest", {**empty, "team": "blue", "kind": "ban", "limit": 40, "book_patches": 8})
    assert s_b3["source"] == "book" and s_b8["source"] == "book"
    for row in s_b3["suggestions"]:
        assert row["book_rate"] is not None and row["pick_rate"] is not None
    rates_b3 = [r["book_rate"] for r in s_b3["suggestions"]]
    assert rates_b3 == sorted(rates_b3, reverse=True)
    top5_b3 = [(r["hero"], round(r["book_rate"], 4)) for r in s_b3["suggestions"][:5]]
    top5_b8 = [(r["hero"], round(r["book_rate"], 4)) for r in s_b8["suggestions"][:5]]
    assert top5_b3 != top5_b8, f"book_patches 3 and 8 returned identical book: {top5_b3}"
    sigs_resp = api.get("/book/signals?patches=8")
    assert "available" in sigs_resp and "by_ban" in sigs_resp
    assert "signals" in s_b3 and isinstance(s_b3["signals"]["opponent_threats"], list)
    if sigs_resp["available"] and sigs_resp["by_ban"]:
        sig_ban = next(iter(sigs_resp["by_ban"]))
        sig_target = sigs_resp["by_ban"][sig_ban][0]["hero"]
        st_sig = {
            "blue_picks": [], "red_picks": [],
            "blue_bans": [r["hero"] for r in s_b3["suggestions"][:2] if r["hero"] not in (sig_ban, sig_target)][:2],
            "red_bans": [sig_ban],
        }
        s_after_opp = api.post("/draft/suggest", {**st_sig, "team": "blue", "kind": "ban", "limit": 40, "book_patches": 3})
        threat_heroes = [t["hero"] for t in s_after_opp["signals"]["opponent_threats"]]
        assert sig_target in threat_heroes, f"US-03: {sig_ban} ban did not signal {sig_target}: {threat_heroes}"
    report["US-03 Opening Book & Window Switch"] = (
        f"PASS (pick_rate present on {len(s_b3['suggestions'])} rows; 3p vs 8p differ; ban signals verified)"
    )

    # US-04: Role-Grouped Picks & Window Switching
    ban6 = {
        "blue_picks": [], "red_picks": [],
        "blue_bans": [r["hero"] for r in s_b3["suggestions"][0:6:2]],
        "red_bans": [r["hero"] for r in s_b3["suggestions"][1:6:2]],
    }
    p3 = api.post("/draft/suggest", {**ban6, "team": "blue", "kind": "pick", "limit": 200, "book_patches": 3})
    p8 = api.post("/draft/suggest", {**ban6, "team": "blue", "kind": "pick", "limit": 200, "book_patches": 8})
    assert p3["source"] == "role" and p8["source"] == "role"
    assert set(p3["open_roles"]) == set(ROLES)
    p3_top = [(r["hero"], round(r["role_pick_rate"], 4)) for r in p3["suggestions"][:5]]
    p8_top = [(r["hero"], round(r["role_pick_rate"], 4)) for r in p8["suggestions"][:5]]
    assert p3_top != p8_top, f"role_rates cache collision between 3p and 8p: {p3_top}"
    report["US-04 Role-Grouped Picks & Window Switch"] = "PASS (5 open roles, 3p vs 8p differ)"

    # US-05: Second-Phase Threat Denial
    solo_by_role = _pick_single_role_heroes(role_table)
    red_three = [solo_by_role["exp_lane"][0], solo_by_role["jungle"][0], solo_by_role["mid_lane"][0]]
    blue_three = [solo_by_role["exp_lane"][1], solo_by_role["jungle"][1], solo_by_role["mid_lane"][1]]
    ban2_state = {
        "blue_picks": blue_three,
        "red_picks": red_three,
        "blue_bans": [solo_by_role["gold_lane"][0], solo_by_role["roam"][0], solo_by_role["exp_lane"][2]],
        "red_bans": [solo_by_role["gold_lane"][1], solo_by_role["roam"][1], solo_by_role["mid_lane"][2]],
    }
    threats_resp = api.post("/threats?team=red&patches=3", ban2_state)
    s_ban2 = api.post("/draft/suggest", {**ban2_state, "team": "red", "kind": "ban", "limit": 40, "book_patches": 3})
    assert s_ban2["source"] == "threat"
    assert [r["hero"] for r in s_ban2["suggestions"][:10]] == [r["hero"] for r in threats_resp["threats"][:10]]
    for row in s_ban2["suggestions"]:
        assert role_rules.is_feasible(blue_three + [row["hero"]], role_table), (
            f"US-05: ban_2 threat {row['hero']} cannot fit blue's open roles"
        )
        assert row["presence"] is not None and "window_win_rate" in row
    report["US-05 Ban-2 Threat Denial"] = (
        f"PASS ({len(s_ban2['suggestions'])} opponent-legal threats)"
    )

    # US-06: Expert Mode Sequence Tree across all 4 phases
    for label, st in (("ban_1", empty), ("pick_1", ban6), ("ban_2", ban2_state)):
        paths = api.post("/draft/paths?depth=3&book_patches=3", st)
        assert len(paths["roots"]) >= 1 and len(paths["lines"]) == len(paths["roots"])
        base_taken = set(st["blue_picks"] + st["red_picks"] + st["blue_bans"] + st["red_bans"])
        for line in paths["lines"]:
            seen_line = set(base_taken)
            b_p = list(st["blue_picks"])
            r_p = list(st["red_picks"])
            for step in line["steps"]:
                hero = step["hero"]
                assert hero not in seen_line, f"US-06 {label}: repeated hero {hero} in line"
                seen_line.add(hero)
                if step["kind"] == "pick":
                    target = b_p if step["team"] == "blue" else r_p
                    assert role_rules.is_feasible(target + [hero], role_table), (
                        f"US-06 {label}: illegal projected pick {hero} for {step['team']}"
                    )
                    target.append(hero)
    report["US-06 Expert Sequence Tree (all phases)"] = "PASS (no duplicates, all picks role-legal)"

    # US-07: Evidence Sheet Drill-Down
    refs_checked = set()
    for term in final_ev["terms"]:
        ref = term.get("ref")
        if not ref or ref["kind"] in ("composition", "cross") or ref["kind"] in refs_checked:
            continue
        evid = api.post("/evidence", ref)
        assert evid["kind"] == ref["kind"]
        assert 0.0 <= evid["shrinkage"] <= 1.0
        if evid["n"] > 0:
            low, high = evid["interval"]
            assert low <= evid["observed"] + 1e-6 and evid["observed"] <= high + 1e-6
        refs_checked.add(ref["kind"])
    assert refs_checked == {"hero", "duo", "matchup", "ban"}, refs_checked
    api.post("/evidence", {"kind": "hero", "a": "NonExistentHeroXYZ"}, expect=404)
    report["US-07 Evidence Sheet Drill-Down"] = "PASS (hero/duo/matchup/ban + 404 on unknown)"

    # US-08: Meta, Trend, Tempo & Balance Changes
    meta = api.get("/meta?patches=8")
    assert len(meta["heroes"]) > 0
    pres = [h["presence"] for h in meta["heroes"]]
    assert pres == sorted(pres, reverse=True)
    top3 = [h["hero"] for h in meta["heroes"][:3]]
    trend = api.get(f"/meta/trend?heroes={','.join(top3)}&patches=8")
    assert len(trend["patches"]) == 8
    for hero in top3:
        assert len(trend["series"][hero]) == 8
    api.get("/meta/trend?heroes=&patches=8", expect=400)
    tempo = api.get("/meta/tempo?patches=8")
    assert len(tempo["heroes"]) > 0 and tempo["short_max"] < tempo["long_min"]
    changes = api.get("/meta/changes?patches=8")["changes"]
    assert len(changes) > 0
    releases = [c["release"] for c in changes]
    assert releases == sorted(releases, reverse=True), "US-08: balance changes not newest-first"
    report["US-08 Meta, Trend, Tempo, Changes"] = f"PASS ({len(changes)} changes newest-first)"

    # US-09: Off-Sequence States & Reset
    off_seq = {"blue_picks": [blue_three[0], blue_three[1]], "red_picks": [], "blue_bans": [], "red_bans": []}
    ev_off = api.post("/draft/evaluate", off_seq)
    assert ev_off["phase"]["index"] is None and "error" in ev_off["phase"]
    step_off = api.post("/draft/step", off_seq)
    assert step_off["evaluation"] == ev_off and step_off["suggestions"] is None
    api.post("/draft/paths?depth=3", off_seq, expect=400)
    ev_reset = api.post("/draft/evaluate", empty)
    assert ev_reset["phase"]["index"] == 0 and ev_reset["phase"]["phase"] == "ban_1"
    report["US-09 Off-Sequence Handling & Reset"] = "PASS (explicit phase.error + 400 on paths)"

    # US-10: Side Antisymmetry & Validation
    side_points = next(t["points"] for t in final_ev["terms"] if t["kind"] == "side")
    swapped = {
        "blue_picks": state["red_picks"], "red_picks": state["blue_picks"],
        "blue_bans": state["red_bans"], "red_bans": state["blue_bans"],
    }
    swap_ev = api.post("/draft/evaluate", swapped)
    violation = abs((final_ev["rating"] - side_points) + (swap_ev["rating"] - side_points))
    assert violation < 1e-9, f"antisymmetry violation {violation}"
    api.post("/draft/suggest", {**empty, "team": "green", "kind": "pick"}, expect=422)
    report["US-10 Side Antisymmetry & Validation"] = f"PASS (max violation {violation:.2e})"

    return report


def run_permutation_repetition_audit(
    api: ApiClient, role_table: Dict[str, List[str]]
) -> Dict:
    solo = _pick_single_role_heroes(role_table)
    book3 = api.get("/book?patches=3")["heroes"]
    top_book_heroes = [r["hero"] for r in book3[:12]]
    findings: Dict[str, Dict] = {}

    # PERM-01: ban_1 sequential depletion across 4 distinct ban paths
    ban1_top5s = []
    ban_paths = [
        (top_book_heroes[0:2], top_book_heroes[2:4]),
        (top_book_heroes[4:6], top_book_heroes[6:8]),
        ([solo["exp_lane"][0], solo["jungle"][0]], [solo["mid_lane"][0], solo["gold_lane"][0]]),
        (top_book_heroes[0:1] + [solo["roam"][0]], top_book_heroes[1:2] + [solo["roam"][1]]),
    ]
    for bb, rb in ban_paths:
        st = {"blue_picks": [], "red_picks": [], "blue_bans": bb, "red_bans": rb}
        sug = api.post("/draft/suggest", {**st, "team": "blue", "kind": "ban", "limit": 20, "book_patches": 3})
        taken = set(bb + rb)
        cands = [r["hero"] for r in sug["suggestions"]]
        _assert_no_taken_or_dups(cands, taken, "PERM-01 ban_1")
        ban1_top5s.append(cands[:5])
    findings["PERM-01 ban_1 across 4 ban paths"] = {
        "unique_top1": len({t[0] for t in ban1_top5s}),
        "unique_top5_pool": len({h for t in ban1_top5s for h in t}),
        "mean_top5_jaccard": round(_mean_pairwise_jaccard(ban1_top5s), 3),
        "sample_top3": [t[:3] for t in ban1_top5s],
    }

    # PERM-02: ban_2 (index 12, Red acts first) across all C(5,3)=10 opponent (Blue) 3-pick role subsets
    ban2_suggest_top5: List[List[str]] = []
    ban2_paths_top3: List[List[str]] = []
    ban2_by_open: Dict[Tuple[str, ...], List[str]] = {}
    base_bb = [solo["exp_lane"][4], solo["jungle"][4], solo["mid_lane"][4]]
    base_rb = [solo["gold_lane"][4], solo["roam"][4], solo["exp_lane"][5]]
    fixed_red_ban2 = [solo["exp_lane"][0], solo["jungle"][0], solo["mid_lane"][0]]

    for filled_roles in itertools.combinations(ROLES, 3):
        blue_picks = [solo[r][1] for r in filled_roles]
        open_opp = tuple(r for r in ROLES if r not in filled_roles)
        st = {
            "blue_picks": blue_picks, "red_picks": fixed_red_ban2,
            "blue_bans": base_bb, "red_bans": base_rb,
        }
        taken = set(blue_picks + fixed_red_ban2 + base_bb + base_rb)
        sug = api.post("/draft/suggest", {**st, "team": "red", "kind": "ban", "limit": 40, "book_patches": 3})
        cands = [r["hero"] for r in sug["suggestions"]]
        _assert_no_taken_or_dups(cands, taken, f"PERM-02 ban_2 {filled_roles}")
        for h in cands:
            assert role_rules.is_feasible(blue_picks + [h], role_table), (
                f"PERM-02: {h} repeated despite opponent filling {filled_roles}"
            )
        ban2_suggest_top5.append(cands[:5])
        ban2_by_open[open_opp] = cands[:5]

        paths = api.post("/draft/paths?depth=3&book_patches=3", st)
        roots = [r["hero"] for r in paths["roots"]]
        _assert_no_taken_or_dups(roots, taken, f"PERM-02 paths {filled_roles}")
        assert roots[:3] == cands[:3], f"PERM-02: paths roots {roots} != suggest top3 {cands[:3]}"
        ban2_paths_top3.append(roots[:3])

    # Complementary opponent open-role pairs must have 0 single-role overlap
    comp_a = ban2_by_open[("gold_lane", "roam")]
    comp_b = ban2_by_open[("exp_lane", "jungle")]
    comp_single_overlap = [
        h for h in set(comp_a) & set(comp_b)
        if len(role_table.get(h, [])) == 1
    ]
    assert not comp_single_overlap, f"PERM-02: single-role overlap on disjoint open roles: {comp_single_overlap}"

    findings["PERM-02 ban_2 across all 10 opponent role subsets"] = {
        "unique_top1": len({t[0] for t in ban2_suggest_top5}),
        "unique_top5_pool": len({h for t in ban2_suggest_top5 for h in t}),
        "mean_top5_jaccard": round(_mean_pairwise_jaccard(ban2_suggest_top5), 3),
        "paths_match_suggest_top3": True,
        "disjoint_open_overlap": sorted(set(comp_a) & set(comp_b)),
    }

    # PERM-03: pick_2 (index 16, red 4th pick) across all C(5,3)=10 ally 3-pick role subsets
    pick_role_top5: List[List[str]] = []
    pick_delta_top5: List[List[str]] = []
    pick_paths_top3: List[List[str]] = []
    fixed_blue = [solo["exp_lane"][0], solo["jungle"][0], solo["mid_lane"][0]]
    fixed_red = [solo["exp_lane"][1], solo["jungle"][1], solo["mid_lane"][1]]
    ban5_bb = base_bb + [solo["gold_lane"][5], solo["exp_lane"][6]]
    ban5_rb = base_rb + [solo["roam"][5], solo["mid_lane"][6]]

    for filled_roles in itertools.combinations(ROLES, 3):
        red_picks = [solo[r][1] for r in filled_roles]
        expected_open = sorted(r for r in ROLES if r not in filled_roles)
        st = {
            "blue_picks": fixed_blue, "red_picks": red_picks,
            "blue_bans": ban5_bb, "red_bans": ban5_rb,
        }
        ev = api.post("/draft/evaluate", st)
        assert ev["phase"]["phase"] == "pick_2" and ev["phase"]["team"] == "red", ev["phase"]
        taken = set(fixed_blue + red_picks + ban5_bb + ban5_rb)
        sug = api.post("/draft/suggest", {**st, "team": "red", "kind": "pick", "limit": 200, "book_patches": 3})
        assert sorted(sug["open_roles"]) == expected_open
        rows = sug["suggestions"]
        cands = [r["hero"] for r in rows]
        _assert_no_taken_or_dups(cands, taken, f"PERM-03 pick_2 {filled_roles}")
        for h in cands:
            assert role_rules.is_feasible(red_picks + [h], role_table)
        pick_role_top5.append(cands[:5])
        by_delta = sorted(rows, key=lambda r: -r["delta"])
        pick_delta_top5.append([r["hero"] for r in by_delta[:5]])

        paths = api.post("/draft/paths?depth=3&book_patches=3", st)
        roots = [r["hero"] for r in paths["roots"]]
        _assert_no_taken_or_dups(roots, taken, f"PERM-03 paths {filled_roles}")
        for h in roots:
            assert role_rules.is_feasible(red_picks + [h], role_table), (
                f"PERM-03 paths: {h} illegal for red {filled_roles}"
            )
        pick_paths_top3.append(roots[:3])

    findings["PERM-03 pick_2 across all 10 ally role subsets"] = {
        "role_grouped_unique_top1": len({t[0] for t in pick_role_top5}),
        "role_grouped_unique_top5_pool": len({h for t in pick_role_top5 for h in t}),
        "role_grouped_mean_jaccard": round(_mean_pairwise_jaccard(pick_role_top5), 3),
        "model_delta_unique_top1": len({t[0] for t in pick_delta_top5}),
        "model_delta_unique_top5_pool": len({h for t in pick_delta_top5 for h in t}),
        "model_delta_mean_jaccard": round(_mean_pairwise_jaccard(pick_delta_top5), 3),
        "paths_unique_top1": len({t[0] for t in pick_paths_top3}),
        "paths_unique_top3_pool": len({h for t in pick_paths_top3 for h in t}),
        "paths_mean_jaccard": round(_mean_pairwise_jaccard(pick_paths_top3), 3),
    }

    # PERM-04: SAME ally picks (red holds exp+jungle+mid, open gold+roam)
    # against 8 COMPLETELY DIFFERENT enemy (blue) 3-pick lineups at index 16 (pick_2 red).
    enemy_lineups = [
        [solo["exp_lane"][0], solo["jungle"][0], solo["mid_lane"][0]],
        [solo["exp_lane"][2], solo["jungle"][2], solo["mid_lane"][2]],
        [solo["exp_lane"][3], solo["jungle"][3], solo["mid_lane"][3]],
        [solo["gold_lane"][0], solo["roam"][0], solo["mid_lane"][0]],
        [solo["gold_lane"][2], solo["roam"][2], solo["exp_lane"][2]],
        [solo["gold_lane"][3], solo["roam"][3], solo["jungle"][3]],
        [solo["exp_lane"][0], solo["gold_lane"][2], solo["roam"][3]],
        [solo["jungle"][2], solo["mid_lane"][3], solo["roam"][0]],
    ]
    e_role_top5: List[List[str]] = []
    e_delta_top5: List[List[str]] = []
    e_paths_top3: List[List[str]] = []
    e_wps: List[float] = []

    for blue_picks in enemy_lineups:
        st = {
            "blue_picks": blue_picks, "red_picks": fixed_red,
            "blue_bans": ban5_bb, "red_bans": ban5_rb,
        }
        ev = api.post("/draft/evaluate", st)
        assert ev["phase"]["phase"] == "pick_2" and ev["phase"]["team"] == "red", ev["phase"]
        e_wps.append(round(ev["win_probability"], 4))
        sug = api.post("/draft/suggest", {**st, "team": "red", "kind": "pick", "limit": 200, "book_patches": 3})
        rows = sug["suggestions"]
        e_role_top5.append([r["hero"] for r in rows[:5]])
        by_delta = sorted(rows, key=lambda r: -r["delta"])
        e_delta_top5.append([r["hero"] for r in by_delta[:5]])
        paths = api.post("/draft/paths?depth=3&book_patches=3", st)
        e_paths_top3.append([r["hero"] for r in paths["roots"][:3]])

    findings["PERM-04 pick_2 fixed ally vs 8 different enemy lineups"] = {
        "distinct_win_probs": len(set(e_wps)),
        "role_grouped_unique_top1": len({t[0] for t in e_role_top5}),
        "role_grouped_mean_jaccard": round(_mean_pairwise_jaccard(e_role_top5), 3),
        "model_delta_unique_top1": len({t[0] for t in e_delta_top5}),
        "model_delta_unique_top5_pool": len({h for t in e_delta_top5 for h in t}),
        "model_delta_mean_jaccard": round(_mean_pairwise_jaccard(e_delta_top5), 3),
        "paths_unique_top1": len({t[0] for t in e_paths_top3}),
        "paths_unique_top3_pool": len({h for t in e_paths_top3 for h in t}),
        "paths_mean_jaccard": round(_mean_pairwise_jaccard(e_paths_top3), 3),
        "sample_paths_top3": e_paths_top3[:4],
        "sample_delta_top3": [t[:3] for t in e_delta_top5[:4]],
    }

    # PERM-05: Red 5th/final counter-pick (index 19, last open role = roam) vs 6 different
    # complete Blue 5-pick lineups. Both composition and cross-composition are active.
    fixed_red4 = [solo["exp_lane"][1], solo["jungle"][1], solo["mid_lane"][1], solo["gold_lane"][1]]
    enemy5_lineups = [
        [solo["exp_lane"][0], solo["jungle"][0], solo["mid_lane"][0], solo["gold_lane"][0], solo["roam"][0]],
        [solo["exp_lane"][2], solo["jungle"][2], solo["mid_lane"][2], solo["gold_lane"][2], solo["roam"][2]],
        [solo["exp_lane"][3], solo["jungle"][3], solo["mid_lane"][3], solo["gold_lane"][3], solo["roam"][3]],
        [solo["exp_lane"][0], solo["jungle"][2], solo["mid_lane"][3], solo["gold_lane"][0], solo["roam"][2]],
        [solo["exp_lane"][2], solo["jungle"][3], solo["mid_lane"][0], solo["gold_lane"][2], solo["roam"][3]],
        [solo["exp_lane"][3], solo["jungle"][0], solo["mid_lane"][2], solo["gold_lane"][3], solo["roam"][0]],
    ]
    p5_role_top5: List[List[str]] = []
    p5_delta_top5: List[List[str]] = []
    p5_paths_top3: List[List[str]] = []
    for blue5 in enemy5_lineups:
        st = {
            "blue_picks": blue5, "red_picks": fixed_red4,
            "blue_bans": ban5_bb, "red_bans": ban5_rb,
        }
        ev = api.post("/draft/evaluate", st)
        assert ev["phase"]["index"] == 19 and ev["phase"]["team"] == "red", ev["phase"]
        sug = api.post("/draft/suggest", {**st, "team": "red", "kind": "pick", "limit": 200, "book_patches": 3})
        assert sug["open_roles"] == ["roam"], sug["open_roles"]
        rows = sug["suggestions"]
        p5_role_top5.append([r["hero"] for r in rows[:5]])
        by_delta = sorted(rows, key=lambda r: -r["delta"])
        p5_delta_top5.append([r["hero"] for r in by_delta[:5]])
        paths = api.post("/draft/paths?depth=3&book_patches=3", st)
        p5_paths_top3.append([r["hero"] for r in paths["roots"][:3]])

    findings["PERM-05 5th pick (open=roam) vs 6 different enemy 5-pick lineups"] = {
        "role_grouped_unique_top1": len({t[0] for t in p5_role_top5}),
        "role_grouped_mean_jaccard": round(_mean_pairwise_jaccard(p5_role_top5), 3),
        "model_delta_unique_top1": len({t[0] for t in p5_delta_top5}),
        "model_delta_unique_top5_pool": len({h for t in p5_delta_top5 for h in t}),
        "model_delta_mean_jaccard": round(_mean_pairwise_jaccard(p5_delta_top5), 3),
        "paths_unique_top1": len({t[0] for t in p5_paths_top3}),
        "paths_unique_top3_pool": len({h for t in p5_paths_top3 for h in t}),
        "paths_mean_jaccard": round(_mean_pairwise_jaccard(p5_paths_top3), 3),
        "sample_delta_top3": [t[:3] for t in p5_delta_top5[:4]],
    }

    return findings


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=1200)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix="draftpicks-e2e-") as tmpdir:
        tmp = Path(tmpdir)
        data_dir = tmp / "data"
        models_dir = tmp / "models"
        db_path = data_dir / "mlbb.db"

        t0 = time.time()
        seed_database(db_path, n_games=args.games, seed=args.seed)
        fit_demo_model(db_path, models_dir)
        role_table = hero_roles(db_path)
        print(f"Seeded {args.games} games + fitted model in {time.time() - t0:.2f}s")

        port = _free_port()
        env = os.environ.copy()
        env["DRAFTPICKS_DATA_DIR"] = str(data_dir)
        env["DRAFTPICKS_MODELS_DIR"] = str(models_dir)

        proc = subprocess.Popen(
            [
                sys.executable, "-m", "uvicorn", "app.main:app",
                "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning",
            ],
            cwd=str(PROJECT_ROOT / "backend"),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            base_url = f"http://127.0.0.1:{port}"
            _wait_ready(base_url)
            api = ApiClient(base_url)

            print("\n=== USER STORIES (LIVE HTTP) ===")
            story_results = run_user_stories(api, role_table)
            for name, outcome in story_results.items():
                print(f"  ok  {name}: {outcome}")

            print("\n=== PERMUTATION & REPETITION AUDIT ===")
            perm_results = run_permutation_repetition_audit(api, role_table)
            for name, metrics in perm_results.items():
                print(f"\n  [{name}]")
                for key, val in metrics.items():
                    print(f"    {key}: {val}")

            print(f"\nALL {len(story_results)} USER STORIES + {len(perm_results)} PERMUTATION AUDITS PASSED")
            return 0
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    sys.exit(main())
