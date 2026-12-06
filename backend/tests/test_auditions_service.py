"""Service-layer behaviour of audition rounds against an in-memory store."""
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from src.domain import audition
from src.errors import Problem
from src.services import auditions


class FakeCursor:
    def __init__(self, store):
        self.store = store

    def fetchone(self):
        return self._one


class FakeConnection:
    def __init__(self, store):
        self.store = store

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    @contextmanager
    def transaction(self):
        yield self


class FakePool:
    def __init__(self, store):
        self.store = store

    @contextmanager
    def connection(self):
        yield FakeConnection(self.store)


@pytest.fixture
def store(monkeypatch):
    rounds = {}

    def retrieve(_conn, round_id, lock=False):
        return rounds.get(str(round_id))

    def events(_conn, round_id):
        return list(rounds[str(round_id)]["ledger"])

    def append(_conn, round_id, kind, payload, _actor):
        rounds[str(round_id)]["ledger"].append({"kind": kind, "payload": payload})

    class Audit:
        def record(self, *_args, **_kwargs):
            return None

    fake = SimpleNamespace(
        retrieve=retrieve, events=events, append=append,
    )
    monkeypatch.setattr(auditions, "auditions", fake)
    monkeypatch.setattr(auditions, "audit", Audit())
    monkeypatch.setattr(auditions, "pool", FakePool(rounds))
    rounds["r1"] = {"id": "r1", "run_id": "run-1", "recordings": ["a", "b", "c"], "ledger": []}
    return rounds


def test_measure_then_read(store):
    state = auditions.measurement(
        "r1", {"first": "a", "second": "b", "outcome": "first_lower"}, "analyst",
    )
    assert state["measurements"] == 1
    assert state["slots"][0]["possible"] == ["a", "b", "c"] or "a" in state["slots"][0]["possible"]


def test_book_requires_unanimity(store):
    auditions.measurement("r1", {"first": "a", "second": "b", "outcome": "first_lower"}, "analyst")
    auditions.measurement("r1", {"first": "a", "second": "c", "outcome": "first_lower"}, "analyst")
    state = auditions.reading("r1")
    assert audition.can_book(state, 1, "a")
    with pytest.raises(Problem) as error:
        auditions.book("r1", {"slot": 2, "recording": "c"}, "analyst")
    assert error.value.code == "slot_not_unanimous"


def test_book_later_slot_before_earlier(store):
    auditions.measurement("r1", {"first": "a", "second": "b", "outcome": "first_lower"}, "analyst")
    auditions.measurement("r1", {"first": "a", "second": "c", "outcome": "first_lower"}, "analyst")
    auditions.measurement("r1", {"first": "c", "second": "b", "outcome": "first_lower"}, "analyst")
    state = auditions.book("r1", {"slot": 3, "recording": "b"}, "analyst")
    assert state["booked"] == [{"position": 3, "recording": "b"}]
    assert state["minimum_reversals"] == 0


def test_duplicate_booking_is_rejected(store):
    auditions.measurement("r1", {"first": "a", "second": "b", "outcome": "first_lower"}, "analyst")
    auditions.measurement("r1", {"first": "a", "second": "c", "outcome": "first_lower"}, "analyst")
    auditions.book("r1", {"slot": 1, "recording": "a"}, "analyst")
    with pytest.raises(Problem) as error:
        auditions.book("r1", {"slot": 1, "recording": "a"}, "analyst")
    assert error.value.code == "slot_already_booked"


def test_replay_rejects_booking_that_was_not_valid_then(store):
    auditions.measurement("r1", {"first": "a", "second": "b", "outcome": "first_lower"}, "analyst")
    with pytest.raises(Problem) as error:
        auditions.book("r1", {"slot": 2, "recording": "b"}, "analyst")
    assert error.value.code == "slot_not_unanimous"


def test_late_measurement_fixes_booked_slot(store):
    auditions.measurement("r1", {"first": "a", "second": "b", "outcome": "first_lower"}, "analyst")
    auditions.measurement("r1", {"first": "a", "second": "c", "outcome": "first_lower"}, "analyst")
    auditions.book("r1", {"slot": 1, "recording": "a"}, "analyst")
    state = auditions.measurement("r1", {"first": "c", "second": "b", "outcome": "first_lower"}, "analyst")
    assert state["booked"] == [{"position": 1, "recording": "a"}]
    assert state["slots"][1]["possible"] == ["c"]


def test_replay_endpoint_applies_extra_events_in_order(store):
    auditions.measurement("r1", {"first": "a", "second": "b", "outcome": "first_lower"}, "analyst")
    state = auditions.replay("r1", [
        {"kind": "measurement", "first": "a", "second": "c", "outcome": "first_lower"},
        {"kind": "booking", "slot": 1, "recording": "a"},
    ])
    assert state["booked"] == [{"position": 1, "recording": "a"}]


def test_measurement_for_unknown_recording_is_rejected(store):
    with pytest.raises(Problem) as error:
        auditions.measurement("r1", {"first": "a", "second": "z", "outcome": "first_lower"}, "analyst")
    assert error.value.code == "invalid_measurement"
