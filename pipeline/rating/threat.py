"""
What the opponent can still do, and therefore what is worth denying.

The second ban phase (sequence indices 12-15) lands after six picks, and the
rating engine cannot order it: `ban_delta_` adds the same constant to every
candidate, so it cancels out of any ranking. Measured over 300 drafts, the
post-ban top five was exactly the pre-ban list with the banned heroes removed,
300 out of 300.

The opening book does not apply here either. Those bans answer "what is
dangerous in this patch"; these answer "what is dangerous *given what is
already on the board*", which is a different question and the reason the phase
exists at all.

**What replaces it.** A denial ban is worth what it takes away from the
opponent, so rank candidates by their value to the *opponent*:

  1. the hero is still available;
  2. the opponent could still field it - role feasibility against *their*
     lineup, not ours, since a hero they have no slot for is no threat;
  3. it is strong in the current patch window, measured as presence.

Nothing here is modelled. It is the meta window, the role matcher and the draft
spec, all of which already ship, arranged to answer a question the rating
engine provably cannot.
"""

from typing import Dict, List, Optional, Sequence

from pipeline.rating import roles as role_rules


def threats(
    available: Sequence[str],
    opponent_picks: Sequence[str],
    window: Dict[str, Dict],
    role_table: Optional[Dict[str, List[str]]] = None,
) -> List[Dict]:
    """
    Heroes the opponent could still field, strongest in this patch first.

    A hero absent from the window is dropped rather than ranked last: no games
    in the window is no evidence, and ordering it against heroes that do have
    evidence would be inventing a comparison. It stays draftable - this list
    ranks threats, it does not restrict anyone's choices.
    """
    pool = list(available)
    if role_table:
        pool = role_rules.feasible_candidates(opponent_picks, pool, role_table)

    rows = [dict(window[hero]) for hero in pool if hero in window]
    rows.sort(key=lambda row: -row["presence"])
    for rank, row in enumerate(rows, start=1):
        row["rank"] = rank
    return rows
