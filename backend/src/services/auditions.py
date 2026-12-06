"""Audition rounds built on the residual-over-line recordings of a finished run.

A round is persisted with one append-only ledger.  Measurements and bookings
may arrive in any order; a booking is always judged against the ledger prefix
that existed when it was entered, so a later measurement can never silently
invalidate it.  A late measurement is still taken into account when the open
slots are re-arranged around the booked ones.  Reading and replaying re-apply
the whole ledger in entry order.
"""
from src.database import pool
from src.domain import audition
from src.errors import Problem
from src.models import audit, auditions
from src.services import runs


def _flagged(run_id):
    run = runs.detail(run_id)
    if run["state"] != "succeeded" or not run["report"]:
        raise Problem(409, "triage_not_ready", "Triage requires a successful run.")
    return [record for record in run["report"]["artifact"]["records"] if record["review"]]


def _measurements(ledger):
    return [row["payload"] for row in ledger if row["kind"] == "measurement"]


def _bookings(ledger):
    return {row["payload"]["slot"]: row["payload"]["recording"] for row in ledger if row["kind"] == "booking"}


def _events(ledger):
    return [{"kind": row["kind"], **row["payload"]} for row in ledger]


def _reading(state):
    return {
        **state,
        "booked": [
            {"position": slot["position"], "recording": slot["recording"]}
            for slot in state["slots"] if slot["fixed"]
        ],
        "open": [
            {"position": slot["position"], "possible": slot["possible"], "decidable": slot["decidable"]}
            for slot in state["slots"] if not slot["fixed"]
        ],
    }


def _validate(recordings, ledger):
    try:
        return audition.replay(recordings, _events(ledger))
    except ValueError as error:
        raise Problem(422, "invalid_ledger", str(error)) from None


def _load(round_id):
    with pool.connection() as conn:
        row = auditions.retrieve(conn, round_id)
        if row is None:
            raise Problem(404, "round_missing", "Audition round was not found.")
        ledger = auditions.events(conn, round_id)
    return row["recordings"], ledger


def proposal(run_id, excluded=(), limit=audition.MAX_RECORDINGS):
    """Pick the next round: worst residual-over-line recordings, highest error first."""
    flagged = sorted(_flagged(run_id), key=lambda row: (-float(row["reconstruction_error"]), row["id"]))
    selected = audition.select_recordings(flagged, excluded=excluded, limit=limit)
    return {
        "run_id": str(run_id),
        "limit": limit,
        "excluded": list(excluded),
        "total_over_line": len(flagged),
        "recordings": [
            {"recording": record["id"], "reconstruction_error": record["reconstruction_error"]}
            for record in flagged if record["id"] in selected
        ],
    }


def require_over_line(run_id, recordings):
    flagged = {record["id"] for record in _flagged(run_id)}
    unknown = [recording for recording in recordings if recording not in flagged]
    if unknown:
        raise Problem(
            422, "unknown_recording",
            f"Not a residual-over-line recording of this run: {', '.join(unknown)}.",
        )


def create_round(run_id, recordings, actor):
    if not recordings:
        raise Problem(422, "empty_round", "An audition round needs at least one recording.")
    require_over_line(run_id, recordings)
    if len(set(recordings)) != len(recordings):
        raise Problem(422, "duplicate_recording", "Recordings in a round must be distinct.")
    with pool.connection() as conn:
        item = auditions.create(conn, run_id, recordings, actor)
        audit.record(conn, actor, "audition.round", str(item["id"]), {"recordings": len(recordings)})
    return item


def rounds(run_id, limit, offset):
    with pool.connection() as conn:
        return auditions.latest(conn, run_id, limit, offset)


def reading(round_id):
    recordings, ledger = _load(round_id)
    return _reading(_validate(recordings, ledger))


def measurement(round_id, data, actor):
    with pool.connection() as conn, conn.transaction():
        # Serialise against bookings so entries are judged strictly by ledger order.
        row = auditions.retrieve(conn, round_id, lock=True)
        if row is None:
            raise Problem(404, "round_missing", "Audition round was not found.")
        recordings = row["recordings"]
        ledger = auditions.events(conn, round_id)
        _validate(recordings, ledger)
        try:
            audition.replay(recordings, [*_events(ledger), {"kind": "measurement", **data}])
        except ValueError as error:
            raise Problem(422, "invalid_measurement", str(error)) from None
        auditions.append(conn, round_id, "measurement", data, actor)
        audit.record(conn, actor, "audition.measurement", str(round_id), data)
    return reading(round_id)


def book(round_id, data, actor):
    slot = data["slot"]
    recording = data["recording"]
    with pool.connection() as conn, conn.transaction():
        # The row lock serialises concurrent bookings and measurements so the
        # prefix that this booking is judged against matches the ledger it lands in.
        row = auditions.retrieve(conn, round_id, lock=True)
        if row is None:
            raise Problem(404, "round_missing", "Audition round was not found.")
        recordings = row["recordings"]
        ledger = auditions.events(conn, round_id)
        state = _validate(recordings, ledger)
        if slot in _bookings(ledger):
            raise Problem(409, "slot_already_booked", "That slot is already booked.")
        if not audition.can_book(state, slot, recording):
            raise Problem(409, "slot_not_unanimous", "Every optimal order must put that recording in that slot.")
        auditions.append(conn, round_id, "booking", {"slot": slot, "recording": recording}, actor)
        audit.record(conn, actor, "audition.booking", str(round_id), {"slot": slot, "recording": recording})
    return reading(round_id)


def replay(round_id, extra):
    recordings, ledger = _load(round_id)
    try:
        state = audition.replay(recordings, [*_events(ledger), *extra])
    except ValueError as error:
        raise Problem(422, "invalid_ledger", str(error)) from None
    return _reading(state)
