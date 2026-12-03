"""Request and response shapes for the draft console (v2)."""

from typing import Dict, List, Optional

from pydantic import BaseModel, Field


class DraftState(BaseModel):
    """A draft in progress. Empty lists are valid: an empty draft is a state."""

    blue_picks: List[str] = Field(default_factory=list)
    red_picks: List[str] = Field(default_factory=list)
    blue_bans: List[str] = Field(default_factory=list)
    red_bans: List[str] = Field(default_factory=list)


class SuggestRequest(DraftState):
    team: str = Field(default="blue", pattern="^(blue|red)$")
    kind: str = Field(default="pick", pattern="^(pick|ban)$")
    limit: int = Field(default=40, ge=1, le=200)
    # Which patch window the opening book is drawn from. The owner picks it:
    # three patches is the current meta, twenty is the season, and they
    # disagree about most of the list.
    book_patches: int = Field(default=3, ge=1, le=40)


class StepRequest(DraftState):
    limit: int = Field(default=200, ge=1, le=200)
    book_patches: int = Field(default=3, ge=1, le=40)
    composition_patches: int = Field(default=8, ge=2, le=40)


class EvidenceRequest(BaseModel):
    kind: str = Field(pattern="^(hero|duo|matchup|ban)$")
    a: str
    b: Optional[str] = None


class Term(BaseModel):
    kind: str
    label: str
    points: float
    delta_wp: Optional[float] = None
    team: Optional[str] = None
    games: Optional[float] = None
    n: Optional[int] = None
    ref: Optional[Dict] = None
    detail: Optional[List[Dict]] = None


class GroupSummary(BaseModel):
    points: float
    delta_wp: float


class Evaluation(BaseModel):
    win_probability: float
    rating: float
    groups: Dict[str, GroupSummary]
    terms: List[Term]
    confidence: Dict
    window: Optional[Dict] = None
    phase: Optional[Dict] = None
