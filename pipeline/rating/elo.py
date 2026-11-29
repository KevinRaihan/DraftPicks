"""
Elo-space arithmetic.

Win rates do not add; ratings do. Working in the logit lets independent effects
- a hero's own strength, a duo bonus, a matchup edge, the side - be summed and
converted back to a probability exactly once, at the end. This is what makes
the model decomposable, and decomposability is the product: every point of the
final number traces to a named term.

Scaled by 400/ln(10) so the units read like Elo, following DraftGap.
"""

import numpy as np

SCALE = 400.0


def rating_to_winrate(rating):
    """Logistic on the 400-point scale. Vectorised."""
    return 1.0 / (1.0 + np.power(10.0, -np.asarray(rating, dtype=float) / SCALE))


def winrate_to_rating(winrate, epsilon: float = 1e-9):
    """
    Inverse of rating_to_winrate.

    Clipped away from 0 and 1: an unshrunk 100% win rate is infinitely strong in
    rating space, which would poison every sum it enters. Shrinkage normally
    prevents that, but clipping makes it impossible rather than unlikely.
    """
    w = np.clip(np.asarray(winrate, dtype=float), epsilon, 1.0 - epsilon)
    return -SCALE * np.log10(1.0 / w - 1.0)
