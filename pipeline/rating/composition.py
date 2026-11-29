"""
Lineup composition as a rating term.

A draft is more than five independent heroes, and the parts of "more" that
this corpus can actually measure are damage-type balance and mobility. An
all-physical lineup is answerable with armour; a lineup with no mobility is
answerable with engage. Neither is visible to a model that only sums per-hero
and per-pair strength.

**What is measured, and what is not.** Twelve features are computed - eight
archetype counts, mean magic share, magic spread, mean mobility, and the
number of heroes recognised. Only the last four carry the signal:

    counts only (additive)   +0.00026 nats   p = 0.70
    full composition         +0.00177 nats   p = 0.994

The archetype counts do essentially nothing on top of hero ratings, which is
consistent with the archetype-pair prior failing outright
([[Hero-Attributes-Evaluation]] §4). What works is the balance features, and
they are lineup properties rather than hero properties.

**This is a complete-lineup term.** Because it is built from means and a
spread, it needs a lineup to mean anything - the standard deviation of one
hero's damage type is zero, which is indistinguishable from a perfectly
balanced five. Fitted on complete drafts and applied to lineups with picks
removed at random, the term decays and then reverses:

    5 picks   +0.00177   p = 0.994
    4 picks   +0.00092   p = 0.854
    3 picks   +0.00065   p = 0.715
    2 picks   -0.00099   p = 0.261

So the engine applies it only to a side holding all five picks and contributes
zero otherwise, rather than showing a number that the evaluation says is not
there yet. This costs nothing that was ever earned: the corpus stores picks by
role slot and carries no draft order at all, so no partial-draft behaviour can
be validated against real drafting in the first place.

The term decomposes by side exactly - w.(Xb - Xr) = w.Xb - w.Xr - which is why
one side can contribute while the other does not.
"""

from typing import Dict, List, Optional, Sequence

import numpy as np

ARCHETYPES = ["burst", "cc", "dps", "sustain", "poke", "tank", "assassin", "support"]

FEATURE_NAMES = ARCHETYPES + ["mean_magic", "magic_spread", "mean_mobility", "known"]

MOBILITY = {"low": 0.0, "medium": 0.5, "high": 1.0}

# Below this many picks a side's composition is not assessed. Five, because
# five is where the evaluation supports it; see the module docstring.
COMPLETE_LINEUP = 5


def side_features(
    picks: Optional[Sequence[str]], attributes: Dict[str, Dict]
) -> np.ndarray:
    """
    One side's composition vector.

    Unknown heroes are skipped rather than defaulted, and a missing damage
    type or mobility tier drops out of its mean rather than being filled in -
    the neutral values below apply only when a side has no usable value at
    all, where they mean "no information" rather than "measured as average".
    """
    counts = {tag: 0 for tag in ARCHETYPES}
    magic: List[float] = []
    mobility: List[float] = []
    known = 0

    for hero in picks or []:
        row = attributes.get(hero)
        if row is None:
            continue
        known += 1
        for tag in row.get("tags") or ():
            if tag in counts:
                counts[tag] += 1
        if row.get("magic") is not None:
            magic.append(float(row["magic"]))
        tier = row.get("mobility")
        if tier in MOBILITY:
            mobility.append(MOBILITY[tier])

    return np.array(
        [counts[tag] for tag in ARCHETYPES]
        + [
            float(np.mean(magic)) if magic else 0.5,
            float(np.std(magic)) if len(magic) > 1 else 0.0,
            float(np.mean(mobility)) if mobility else 0.5,
            float(known),
        ],
        dtype=float,
    )


def difference(
    blue_picks: Optional[Sequence[str]],
    red_picks: Optional[Sequence[str]],
    attributes: Dict[str, Dict],
) -> np.ndarray:
    """Blue's composition minus red's, the form the weights are fitted on."""
    return side_features(blue_picks, attributes) - side_features(red_picks, attributes)


def is_complete(picks: Optional[Sequence[str]]) -> bool:
    return len(picks or []) >= COMPLETE_LINEUP


def baseline_features(
    lineups: Sequence[Optional[Sequence[str]]], attributes: Dict[str, Dict]
) -> np.ndarray:
    """The average lineup, which is what a side's points are measured against."""
    rows = [side_features(picks, attributes) for picks in lineups]
    return np.mean(rows, axis=0) if rows else np.zeros(len(FEATURE_NAMES))


def side_points(
    picks: Optional[Sequence[str]],
    attributes: Optional[Dict[str, Dict]],
    weights: Optional[np.ndarray],
    baseline: Optional[np.ndarray] = None,
) -> Optional[float]:
    """
    One side's composition contribution in rating points, or None.

    Measured against `baseline`, the average lineup, so the number reads as
    "this lineup versus a typical one". Centring is not presentation: the
    weights are fitted on the *difference* between two sides, where any
    constant cancels, and a lone finished side would otherwise contribute that
    constant - tens of rating points of pure offset - to a draft where only
    one team has five picks. With both sides complete the centring cancels
    exactly and the total is identical to the fitted model.

    None means "not assessed" and is the honest answer for an unfinished
    lineup, for a model fitted without composition, and for a corpus with no
    attribute table. Callers render an empty state rather than a zero, since a
    zero here reads as "measured, and it came out neutral".
    """
    if weights is None or not attributes or not is_complete(picks):
        return None
    features = side_features(picks, attributes)
    if baseline is not None:
        features = features - baseline
    return float(np.dot(weights, features))


def side_detail(
    picks: Optional[Sequence[str]],
    attributes: Optional[Dict[str, Dict]],
    weights: Optional[np.ndarray],
    baseline: Optional[np.ndarray] = None,
) -> Optional[List[Dict]]:
    """
    Per-feature breakdown of one side's composition points.

    Carried on the term itself rather than fetched, because composition is a
    property of a lineup rather than of a hero and there is no hero name to
    look it up by. Sorted by contribution so the interface can show the part
    that is doing the work.
    """
    if weights is None or not attributes or not is_complete(picks):
        return None
    features = side_features(picks, attributes)
    reference = baseline if baseline is not None else np.zeros_like(features)
    rows = [
        {
            "feature": name,
            "value": float(features[k]),
            "baseline": float(reference[k]),
            "weight": float(weights[k]),
            "points": float(weights[k] * (features[k] - reference[k])),
        }
        for k, name in enumerate(FEATURE_NAMES)
    ]
    return sorted(rows, key=lambda row: -abs(row["points"]))


def fit_weights(
    ratings: np.ndarray, features: np.ndarray, outcomes: np.ndarray
) -> Optional[np.ndarray]:
    """
    Composition weights in rating points, fitted on held-out games.

    A logistic on [engine rating, composition] gives logit(p) = a.R + c.X,
    which is a.(R + (c/a).X). Dividing through by the rating coefficient puts
    the composition weights in the engine's own units, so the terms can simply
    be added to the rating and the temperature calibrator scales the sum the
    way it always has. Fitting the two jointly is what makes the ratio right;
    fitting composition alone would not know how much a rating point is worth.

    Returns None when the rating coefficient is too small to divide by, which
    would otherwise turn a degenerate fit into enormous weights.
    """
    from sklearn.linear_model import LogisticRegression

    design = np.hstack([np.asarray(ratings).reshape(-1, 1), np.asarray(features)])
    model = LogisticRegression(max_iter=2000).fit(design, np.asarray(outcomes))
    scale = float(model.coef_[0][0])
    if abs(scale) < 1e-9:
        return None
    return np.asarray(model.coef_[0][1:], dtype=float) / scale


# --------------------------------------------------------------- cross-team

# Below this many picks a side the cross terms measure nothing: fitted on
# complete drafts and applied to smaller lineups they are worth +0.00060 nats
# at four picks (p = 0.998) and -0.00009 at three (p = 0.297).
CROSS_MIN_PICKS = 4

CROSS_PAIRS = [
    (i, j)
    for i in range(len(ARCHETYPES))
    for j in range(i + 1, len(ARCHETYPES))
]

CROSS_NAMES = [f"{ARCHETYPES[i]} vs {ARCHETYPES[j]}" for i, j in CROSS_PAIRS]


def cross_features(
    blue_picks: Optional[Sequence[str]],
    red_picks: Optional[Sequence[str]],
    attributes: Dict[str, Dict],
) -> np.ndarray:
    """
    How the two lineups' shapes stand against each other.

    The shipped composition term is linear in the difference between the sides,
    w.(Xb - Xr), which can say "more crowd control is good" but not "crowd
    control is good *against mobility*" - and the second is the claim a drafter
    makes when answering an opponent.

    For archetype counts i and j:

        C_ij = Cb_i * Cr_j - Cr_i * Cb_j

    Antisymmetric by construction, so swapping the sides negates it and
    f(A,B) == 1 - f(B,A) stays exactly true - the invariant train_rating
    asserts. The diagonal is identically zero and is not included.

    Built from **counts**, not from the means the per-side term uses. Counts are
    additive and defined at any lineup size, so these terms are live while the
    draft is still being made rather than only after it ends.
    """
    blue = side_features(blue_picks, attributes)[:len(ARCHETYPES)]
    red = side_features(red_picks, attributes)[:len(ARCHETYPES)]
    return np.array(
        [blue[i] * red[j] - red[i] * blue[j] for i, j in CROSS_PAIRS],
        dtype=float,
    )


def cross_points(
    blue_picks: Optional[Sequence[str]],
    red_picks: Optional[Sequence[str]],
    attributes: Optional[Dict[str, Dict]],
    weights: Optional[np.ndarray],
) -> Optional[float]:
    """
    The cross-composition term in rating points, from blue's side, or None.

    None means "not assessed", which is the honest answer until both lineups
    are large enough for the shape comparison to mean anything. No centring is
    needed or wanted: the features are antisymmetric, so two identical lineups
    already score exactly zero.
    """
    if weights is None or not attributes:
        return None
    if len(blue_picks or []) < CROSS_MIN_PICKS or len(red_picks or []) < CROSS_MIN_PICKS:
        return None
    return float(np.dot(weights, cross_features(blue_picks, red_picks, attributes)))


def cross_detail(
    blue_picks: Optional[Sequence[str]],
    red_picks: Optional[Sequence[str]],
    attributes: Optional[Dict[str, Dict]],
    weights: Optional[np.ndarray],
) -> Optional[List[Dict]]:
    """Per-pair breakdown of the cross term, largest contribution first."""
    if cross_points(blue_picks, red_picks, attributes, weights) is None:
        return None
    values = cross_features(blue_picks, red_picks, attributes)
    rows = [
        {
            "feature": CROSS_NAMES[k],
            "value": float(values[k]),
            "weight": float(weights[k]),
            "points": float(weights[k] * values[k]),
        }
        for k in range(len(CROSS_NAMES))
    ]
    return sorted(rows, key=lambda row: -abs(row["points"]))
