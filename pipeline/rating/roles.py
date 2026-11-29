"""
Which heroes can still legally join a lineup.

A draft fields five distinct roles. The rating engine has never known that: it
scores every unpicked hero by the rating the draft would have after taking it,
and most of the heroes it ranks highest cannot play the position being filled.
Measured over 400 recent games, the share of the model's top five that can
actually fill the slot being drafted:

    exp lane     5.8%          jungle      16.1%
    mid lane    47.5%          gold lane   25.0%
    roam         9.7%

against 78-99% for the pick the professionals actually made. The model was not
ranking badly so much as answering a different question - which is most of why
top-5 pick agreement sits at 0.080.

**The rule.** A candidate is legal for a side if the resulting lineup still
admits a complete assignment of its heroes to *distinct* roles. That is a
bipartite matching, and it is the honest form of the constraint: it does not
ask "is this hero a roamer", it asks "can everyone still have a job". A team
holding four heroes who all play jungle is already impossible; a team holding
Chou (roam/exp) and Arlott (exp/roam) is fine, because the two can swap.

**Absent evidence never disqualifies.** A hero with no recorded role is
treated as able to play anywhere, so a gap in the table costs a suggestion
nothing. See ADR-0007.
"""

from typing import Dict, Iterable, List, Optional, Sequence

ROLES = ("exp_lane", "jungle", "mid_lane", "gold_lane", "roam")
LINEUP_SIZE = 5


def _options(hero: str, table: Dict[str, List[str]]) -> List[str]:
    """
    The roles a hero may fill.

    A hero *absent* from the table may fill any - absent evidence must not
    disqualify. A hero present with an empty list may fill none, which is what
    open_roles() relies on when it asks whether a lineup survives without a
    given role. The two cases mean opposite things and must not be conflated,
    so hero_roles() omits heroes it knows nothing about rather than mapping
    them to [].
    """
    roles = table.get(hero)
    return list(ROLES) if roles is None else list(roles)


def max_assignment(
    heroes: Sequence[str], table: Dict[str, List[str]]
) -> int:
    """
    Size of the largest assignment of these heroes to distinct roles.

    Kuhn's augmenting-path matching. The problem is at most five heroes over
    five roles, so the simple algorithm is exact and the cost is irrelevant.
    """
    assigned: Dict[str, str] = {}          # role -> hero

    def augment(hero: str, seen: set) -> bool:
        for role in _options(hero, table):
            if role in seen:
                continue
            seen.add(role)
            holder = assigned.get(role)
            if holder is None or augment(holder, seen):
                assigned[role] = hero
                return True
        return False

    matched = 0
    for hero in heroes:
        if augment(hero, set()):
            matched += 1
    return matched


def is_feasible(heroes: Sequence[str], table: Dict[str, List[str]]) -> bool:
    """Can every hero in this lineup be given a distinct role?"""
    heroes = list(heroes)
    if len(heroes) > LINEUP_SIZE:
        return False
    return max_assignment(heroes, table) == len(heroes)


def open_roles(heroes: Sequence[str], table: Dict[str, List[str]]) -> List[str]:
    """
    Roles no assignment of the current lineup can leave covered.

    Reported for the interface, which says which positions a side still needs.
    A role is listed as open when some complete assignment leaves it free, so a
    flex pair that could cover either way leaves both open rather than
    pretending the ambiguity is resolved.
    """
    if not is_feasible(heroes, table):
        return []
    free = []
    for role in ROLES:
        # Free if the lineup can be assigned without using this role at all.
        restricted = {
            hero: [r for r in _options(hero, table) if r != role]
            for hero in heroes
        }
        if max_assignment(heroes, restricted) == len(list(heroes)):
            free.append(role)
    return free


def feasible_candidates(
    picks: Sequence[str],
    candidates: Iterable[str],
    table: Optional[Dict[str, List[str]]],
) -> List[str]:
    """
    The candidates a side could actually add to this lineup.

    With no role table every candidate is returned unchanged, so the filter is
    a refinement of the old behaviour rather than a dependency of it.
    """
    if not table:
        return list(candidates)
    picks = list(picks)
    if len(picks) >= LINEUP_SIZE:
        return []
    return [h for h in candidates if is_feasible(picks + [h], table)]
