"""Request and response shapes for audition rounds."""
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from src.domain.audition import MAX_RECORDINGS


Recording = Annotated[str, Field(min_length=1, max_length=48, pattern=r"^[A-Za-z0-9._-]+$")]
Outcome = Literal["first_lower", "second_lower", "equal"]
Position = Annotated[int, Field(ge=1, le=MAX_RECORDINGS)]


class Measurement(BaseModel):
    """One paired comparison: which recording is heard first (lower masked level)."""

    model_config = ConfigDict(extra="forbid")
    first: Recording
    second: Recording
    outcome: Outcome


class MeasurementEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["measurement"]
    first: Recording
    second: Recording
    outcome: Outcome


class BookingEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["booking"]
    slot: Position
    recording: Recording


class RoundInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    recordings: list[Recording] = Field(min_length=1, max_length=MAX_RECORDINGS)


class BookingInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    slot: Position
    recording: Recording


class ReplayInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    events: list[MeasurementEvent | BookingEvent] = Field(default_factory=list)


class Slot(BaseModel):
    position: int
    recording: str | None
    fixed: bool
    possible: list[str]
    decidable: bool


class Reading(BaseModel):
    slots: list[Slot]
    minimum_reversals: int
    optimal_arrangements: int
    measurements: int
    ties: int
    booked: list[dict[str, Any]]
    open: list[dict[str, Any]]


class RoundCreated(BaseModel):
    """A freshly opened round: its recordings and the initial reading."""

    id: UUID
    run_id: UUID
    recordings: list[str]
    created_at: datetime


class ProposalItem(BaseModel):
    recording: str
    reconstruction_error: float


class Proposal(BaseModel):
    run_id: str
    limit: int
    excluded: list[str]
    total_over_line: int
    recordings: list[ProposalItem]
