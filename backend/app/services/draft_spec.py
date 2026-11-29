"""
Canonical draft sequence, loaded from shared/draft_spec.json.

The v1.x system had three mutually inconsistent draft sequences live at once:
two in the frontend and one in the backend, the latter with only four picks per
team because a pick-count field in its phase table was never read. On top of
that, the backend derived its position in the sequence by summing how many
heroes had been drafted, which is not an index into a sequence whose phases
interleave bans and picks. Once the two ends disagreed, MCTS produced
recommendations for the wrong team.

Both ends now import this one file. See docs/06-decisions/ADR-0006-Draft-Sequence.md.
"""

import json
import os
from typing import Dict, List, Optional, Tuple

SPEC_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))),
    "shared", "draft_spec.json",
)

# (team, action) pairs, e.g. ("blue", "ban")
Action = Tuple[str, str]


class DraftSpec:
    """One draft mode's action sequence."""

    def __init__(self, mode_name: str, mode: Dict):
        self.mode = mode_name
        self.label: str = mode["label"]
        self.picks_per_team: int = mode["picks_per_team"]
        self.bans_per_team: int = mode["bans_per_team"]
        self.blind_bans: bool = mode["blind_bans"]

        self.sequence: List[Action] = [
            (team, phase["kind"])
            for phase in mode["phases"]
            for team in phase["order"]
        ]
        self.phase_of_action: List[str] = [
            phase["name"]
            for phase in mode["phases"]
            for _ in phase["order"]
        ]

        self._validate()

    def _validate(self) -> None:
        expected = 2 * (self.picks_per_team + self.bans_per_team)
        if len(self.sequence) != expected:
            raise ValueError(
                f"draft_spec[{self.mode}]: {len(self.sequence)} actions but "
                f"picks_per_team + bans_per_team implies {expected}"
            )
        for team in ("blue", "red"):
            for kind, per_team in (
                ("pick", self.picks_per_team),
                ("ban", self.bans_per_team),
            ):
                got = sum(1 for t, k in self.sequence if t == team and k == kind)
                if got != per_team:
                    raise ValueError(
                        f"draft_spec[{self.mode}]: {team} has {got} {kind}s, "
                        f"expected {per_team}"
                    )

    def __len__(self) -> int:
        return len(self.sequence)

    def action_at(self, index: int) -> Optional[Action]:
        """(team, action) at this point in the draft, or None if complete."""
        if 0 <= index < len(self.sequence):
            return self.sequence[index]
        return None

    def phase_at(self, index: int) -> Optional[str]:
        if 0 <= index < len(self.phase_of_action):
            return self.phase_of_action[index]
        return None

    def index_from_counts(
        self,
        blue_picks: int,
        red_picks: int,
        blue_bans: int,
        red_bans: int,
    ) -> int:
        """
        Position in the sequence implied by what each side has drafted.

        The sequence is deterministic, so a set of counts identifies exactly one
        position. Summing the counts - what the old code did - does not, because
        the phases interleave bans and picks unevenly.

        Raises ValueError if the counts cannot occur in this sequence, which
        means the caller's draft state is malformed.
        """
        target = {
            ("blue", "pick"): blue_picks,
            ("red", "pick"): red_picks,
            ("blue", "ban"): blue_bans,
            ("red", "ban"): red_bans,
        }
        seen = {key: 0 for key in target}

        for index, action in enumerate(self.sequence):
            if seen == target:
                return index
            seen[action] += 1

        if seen == target:
            return len(self.sequence)

        raise ValueError(
            f"draft state is not reachable in mode '{self.mode}': "
            f"blue {blue_picks}p/{blue_bans}b, red {red_picks}p/{red_bans}b"
        )


def _load() -> Tuple[Dict[str, DraftSpec], str]:
    with open(SPEC_PATH, "r", encoding="utf-8") as handle:
        raw = json.load(handle)
    specs = {
        name: DraftSpec(name, mode)
        for name, mode in raw["modes"].items()
        if mode.get("supported", False)
    }
    return specs, raw["default_mode"]


SPECS, DEFAULT_MODE = _load()


def get_spec(mode: Optional[str] = None) -> DraftSpec:
    """Look up a supported draft mode."""
    name = mode or DEFAULT_MODE
    if name not in SPECS:
        raise ValueError(
            f"unsupported draft mode '{name}'; supported: {sorted(SPECS)}"
        )
    return SPECS[name]
