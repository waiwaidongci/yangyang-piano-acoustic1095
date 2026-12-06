"""Audition scheduling: minimum-reversal orders, unanimity booking, ledger replay."""
import itertools
import random

import pytest

from src.domain import audition


def brute(entries, measurements, bookings=None):
    n = len(entries)
    fixed = audition._bookings(entries, bookings)
    edges, _ = audition._edges(entries, measurements)
    best = None
    orders = []
    for perm in itertools.permutations(range(n)):
        if any(perm[slot] != index for slot, index in fixed.items()):
            continue
        cost = sum(edges[perm[j]][perm[i]] for i in range(n) for j in range(i + 1, n))
        if best is None or cost < best:
            best, orders = cost, [perm]
        elif cost == best:
            orders.append(perm)
    possible = [sorted({entries[perm[pos]] for perm in orders}) for pos in range(n)]
    return best, len(orders), possible


def test_equal_measurements_are_not_counted():
    state = audition.arrange(["a", "b"], [{"first": "a", "second": "b", "outcome": "equal"}])
    assert state["minimum_reversals"] == 0
    assert state["ties"] == 1
    assert all(slot["possible"] == ["a", "b"] for slot in state["slots"])


def test_lower_first_decides_slot_one():
    state = audition.arrange(
        ["a", "b", "c"],
        [
            {"first": "a", "second": "b", "outcome": "first_lower"},
            {"first": "a", "second": "c", "outcome": "first_lower"},
            {"first": "b", "second": "c", "outcome": "equal"},
        ],
    )
    assert state["minimum_reversals"] == 0
    assert state["slots"][0]["decidable"] is True
    assert state["slots"][0]["possible"] == ["a"]
    assert state["slots"][1]["possible"] != ["b"] or state["slots"][1]["decidable"]


def test_cycle_leaves_every_slot_open():
    state = audition.arrange(
        ["a", "b", "c"],
        [
            {"first": "a", "second": "b", "outcome": "first_lower"},
            {"first": "b", "second": "c", "outcome": "first_lower"},
            {"first": "c", "second": "a", "outcome": "first_lower"},
        ],
    )
    assert state["minimum_reversals"] == 1
    assert state["optimal_arrangements"] == 3
    assert all(slot["decidable"] is False for slot in state["slots"])


def test_booking_fixes_slot_and_keeps_measurements():
    state = audition.arrange(
        ["a", "b", "c"],
        [
            {"first": "a", "second": "b", "outcome": "first_lower"},
            {"first": "a", "second": "c", "outcome": "first_lower"},
            {"first": "b", "second": "c", "outcome": "first_lower"},
        ],
        {1: "a"},
    )
    assert state["slots"][0]["recording"] == "a"
    assert state["slots"][0]["fixed"] is True
    assert state["slots"][1]["possible"] == ["b"]
    assert state["minimum_reversals"] == 0


def test_later_slot_can_be_booked_first():
    state = audition.arrange(
        ["a", "b", "c"],
        [
            {"first": "b", "second": "a", "outcome": "second_lower"},
            {"first": "c", "second": "a", "outcome": "second_lower"},
        ],
    )
    # a is first everywhere, but b/c are not ordered relative to each other yet.
    assert audition.can_book(state, 1, "a") is True
    assert audition.can_book(state, 2, "b") is False


def test_cannot_book_a_recording_somewhere_else():
    state = audition.arrange(
        ["a", "b"],
        [{"first": "a", "second": "b", "outcome": "first_lower"}],
    )
    assert audition.can_book(state, 1, "a") is True
    assert audition.can_book(state, 2, "b") is True
    assert audition.can_book(state, 1, "b") is False


def test_late_measurement_rearranges_around_booked_slots():
    recordings = ["a", "b", "c"]
    early = [
        {"first": "a", "second": "b", "outcome": "first_lower"},
        {"first": "a", "second": "c", "outcome": "first_lower"},
    ]
    before = audition.arrange(recordings, early)
    assert audition.can_book(before, 1, "a")
    booked = audition.arrange(recordings, early, {1: "a"})
    assert booked["slots"][1]["possible"] == ["b", "c"]
    late = early + [{"first": "c", "second": "b", "outcome": "first_lower"}]
    after = audition.arrange(recordings, late, {1: "a"})
    assert after["slots"][0]["recording"] == "a"
    assert after["slots"][1]["possible"] == ["c"]


def test_measurement_touching_a_booked_recording_still_counts():
    recordings = ["a", "b", "c"]
    measurements = [
        {"first": "b", "second": "a", "outcome": "first_lower"},
        {"first": "c", "second": "a", "outcome": "first_lower"},
        {"first": "b", "second": "c", "outcome": "first_lower"},
    ]
    state = audition.arrange(recordings, measurements, {2: "a"})
    # a is forced to slot 2, so one of b/c must follow it even though both
    # measured lower than a: exactly one measurement is reversed.
    assert state["minimum_reversals"] == 1
    assert state["slots"][1]["recording"] == "a"


def test_replay_judges_each_booking_at_entry_order():
    recordings = ["a", "b", "c"]
    ledger = [
        {"kind": "measurement", "first": "a", "second": "b", "outcome": "first_lower"},
        {"kind": "measurement", "first": "a", "second": "c", "outcome": "first_lower"},
        {"kind": "booking", "slot": 1, "recording": "a"},
        {"kind": "measurement", "first": "c", "second": "b", "outcome": "first_lower"},
    ]
    state = audition.replay(recordings, ledger)
    assert state["slots"][0]["recording"] == "a"
    assert state["slots"][1]["possible"] == ["c"]


def test_replay_rejects_booking_that_was_not_unanimous_when_entered():
    recordings = ["a", "b", "c"]
    ledger = [
        {"kind": "booking", "slot": 2, "recording": "b"},
        {"kind": "measurement", "first": "a", "second": "b", "outcome": "first_lower"},
        {"kind": "measurement", "first": "a", "second": "c", "outcome": "first_lower"},
    ]
    with pytest.raises(ValueError):
        audition.replay(recordings, ledger)


def test_twelve_recordings_and_brute_force_agreement():
    random.seed(11)
    checked = 0
    for _ in range(150):
        n = random.randint(2, 6)
        entries = [f"r{i}" for i in range(n)]
        measurements = [
            {"first": a, "second": b, "outcome": random.choice(audition.OUTCOMES)}
            for a, b in (random.sample(entries, 2) for _ in range(random.randint(0, 12)))
        ]
        state = audition.arrange(entries, measurements)
        best, ways, possible = brute(entries, measurements)
        assert state["minimum_reversals"] == best
        assert state["optimal_arrangements"] == ways
        assert [slot["possible"] for slot in state["slots"]] == possible
        checked += 1
    assert checked == 150


def test_full_round_has_twelve_slots():
    entries = [f"r{i}" for i in range(audition.MAX_RECORDINGS)]
    state = audition.arrange(entries, [])
    assert len(state["slots"]) == audition.MAX_RECORDINGS
    assert state["optimal_arrangements"] > 1
