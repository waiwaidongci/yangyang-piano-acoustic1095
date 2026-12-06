"""Audition-round ordering, booking and reading on top of a finished run."""
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from src.domain.audition import MAX_RECORDINGS
from src.enums import Role
from src.principal import current_user, require
from src.schemas.audition import (
    BookingInput, Measurement, Proposal, Reading, ReplayInput, RoundCreated, RoundInput,
)
from src.services import auditions


router = APIRouter(prefix="/runs/{run_id}/audition", tags=["Audition rounds"])


@router.get("/proposal", response_model=Proposal)
def proposal(
    run_id: UUID,
    exclude: Annotated[list[str], Query()] = [],
    limit: Annotated[int, Query(ge=1, le=MAX_RECORDINGS)] = MAX_RECORDINGS,
    _user=Depends(current_user),
):
    return auditions.proposal(run_id, excluded=exclude, limit=limit)


@router.get("", response_model=list[RoundCreated])
def list_rounds(
    run_id: UUID,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
    _user=Depends(current_user),
):
    return auditions.rounds(run_id, limit, offset)


@router.post("", response_model=RoundCreated, status_code=201)
def open_round(run_id: UUID, data: RoundInput, user=Depends(require(Role.REVIEWER))):
    return auditions.create_round(run_id, data.recordings, user["id"])


@router.get("/{round_id}", response_model=Reading)
def read_round(round_id: UUID, _user=Depends(current_user)):
    return auditions.reading(round_id)


@router.post("/{round_id}/measurements", response_model=Reading, status_code=201)
def add_measurement(
    round_id: UUID,
    data: Measurement,
    user=Depends(require(Role.REVIEWER)),
):
    return auditions.measurement(round_id, data.model_dump(), user["id"])


@router.post("/{round_id}/book", response_model=Reading, status_code=201)
def book(round_id: UUID, data: BookingInput, user=Depends(require(Role.REVIEWER))):
    return auditions.book(round_id, data.model_dump(), user["id"])


@router.post("/{round_id}/replay", response_model=Reading)
def replay(round_id: UUID, data: ReplayInput, _user=Depends(current_user)):
    return auditions.replay(round_id, [event.model_dump() for event in data.events])
