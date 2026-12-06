"""Order audition recordings and decide which slots are safe to book.

A round places at most :data:`MAX_RECORDINGS` recordings into one slot each.  A
paired measurement says which of two recordings has the lower noise-masked
level, i.e. which one is listened to first.  Equal levels are recorded but do
not count against any arrangement.

An arrangement reverses a measurement when the recording that should come
first is placed later.  The round minimises the total number of reversed
measurements.  A slot may be booked only when *every* minimum-reversal
arrangement puts the same recording there.

Booked slots stay fixed while the remaining slots are re-arranged, and
measurements touching booked recordings still count.  :func:`replay` applies a
round ledger in entry order, so a booking is judged against exactly the
measurements that had been entered before it.

All recordings in one round must be distinct and identified by their
observation id from the run's residual triage.
"""
MAX_RECORDINGS = 12
OUTCOMES = ("first_lower", "second_lower", "equal")
_INF = float("inf")


def select_recordings(records, excluded=(), limit=MAX_RECORDINGS):
    """Pick the worst residual-over-line recordings, highest error first.

    Ties fall back to the recording id so repeated rounds are deterministic.
    """
    excluded = set(excluded)
    candidates = [
        record for record in records
        if record.get("review") and record["id"] not in excluded
    ]
    candidates.sort(key=lambda record: (-float(record["reconstruction_error"]), record["id"]))
    return [record["id"] for record in candidates[:limit]]


def _edges(entries, measurements):
    order = {recording: index for index, recording in enumerate(entries)}
    size = len(entries)
    edges = [[0] * size for _ in range(size)]
    ties = 0
    for item in measurements:
        first = item["first"]
        second = item["second"]
        outcome = item["outcome"]
        if first not in order or second not in order:
            raise ValueError("A measurement may only reference recordings in this round.")
        if outcome not in OUTCOMES:
            raise ValueError("A measurement outcome must be first_lower, second_lower or equal.")
        if first == second:
            raise ValueError("A paired measurement needs two different recordings.")
        if outcome == "equal":
            ties += 1
            continue
        lower, higher = (first, second) if outcome == "first_lower" else (second, first)
        edges[order[lower]][order[higher]] += 1
    return edges, ties


def _bookings(entries, bookings):
    size = len(entries)
    order = {recording: index for index, recording in enumerate(entries)}
    fixed = {}
    occupied = set()
    for raw_position, recording in (bookings or {}).items():
        if not isinstance(raw_position, int) or isinstance(raw_position, bool):
            raise ValueError("A booked slot must be an integer position.")
        if not 1 <= raw_position <= size:
            raise ValueError("A booked slot is outside the round.")
        if recording not in order:
            raise ValueError("A booking must reference a recording in this round.")
        index = order[recording]
        if raw_position - 1 in fixed or index in occupied:
            raise ValueError("A slot or recording may be booked only once.")
        fixed[raw_position - 1] = index
        occupied.add(index)
    return fixed


def arrange(recordings, measurements=(), bookings=None):
    """Return the minimum-reversal orders and the possible recording per slot.

    ``bookings`` maps a one-based slot position to the recording booked there.
    The returned ``slots`` carry, for every position, the booked recording or
    the list of recordings that can occupy it in some optimal arrangement.
    """
    entries = list(recordings)
    size = len(entries)
    if not 1 <= size <= MAX_RECORDINGS:
        raise ValueError(f"An audition round holds between 1 and {MAX_RECORDINGS} recordings.")
    if len(set(entries)) != size:
        raise ValueError("Recordings in a round must be distinct.")

    fixed = _bookings(entries, bookings)
    edges, ties = _edges(entries, measurements)
    booked = list(fixed.values())
    slot_of = [-1] * size
    for position, index in fixed.items():
        slot_of[index] = position

    def booked_cost(index, position):
        """Cost of pairing a pending recording at ``position`` with booked ones."""
        total = 0
        for other in booked:
            if slot_of[other] < position:
                total += edges[index][other]
            else:
                total += edges[other][index]
        return total

    constant = 0
    for later in booked:
        for earlier in booked:
            if slot_of[earlier] < slot_of[later]:
                constant += edges[later][earlier]

    pending_slots = [position for position in range(size) if position not in fixed]
    pending = [index for index in range(size) if index not in set(booked)]
    width = len(pending)
    full = (1 << width) - 1

    # f[mask]: cheapest placement of ``mask`` into the earliest |mask| free slots.
    cost = [_INF] * (1 << width)
    ways = [0] * (1 << width)
    cost[0], ways[0] = 0, 1
    for mask in range(1 << width):
        if cost[mask] == _INF:
            continue
        placed = mask.bit_count()
        if placed == width:
            continue
        position = pending_slots[placed]
        for j in range(width):
            if mask >> j & 1:
                continue
            index = pending[j]
            extra = booked_cost(index, position)
            bits = mask
            while bits:
                low = bits & -bits
                bits ^= low
                extra += edges[index][pending[low.bit_length() - 1]]
            candidate = mask | 1 << j
            value = cost[mask] + extra
            if value < cost[candidate]:
                cost[candidate], ways[candidate] = value, ways[mask]
            elif value == cost[candidate]:
                ways[candidate] += ways[mask]

    # g[mask]: cheapest placement of ``mask`` into the latest |mask| free slots,
    # counting pairs inside the set and with booked recordings.
    suffix = [_INF] * (1 << width)
    suffix[0] = 0
    for mask in range(1, 1 << width):
        placed = mask.bit_count()
        position = pending_slots[width - placed]
        for j in range(width):
            if not mask >> j & 1:
                continue
            index = pending[j]
            rest = mask ^ 1 << j
            extra = booked_cost(index, position)
            bits = rest
            while bits:
                low = bits & -bits
                bits ^= low
                extra += edges[pending[low.bit_length() - 1]][index]
            value = suffix[rest] + extra
            if value < suffix[mask]:
                suffix[mask] = value

    # For a set placed after every recording outside it, the reversed
    # measurements are exactly the edges pointing out of the set into an
    # earlier recording.  ``internal`` is the directed sum inside the set.
    internal = [0] * (1 << width)
    outgoing = [0] * (1 << width)
    for mask in range(1, 1 << width):
        low = mask & -mask
        bit = low.bit_length() - 1
        rest = mask ^ low
        outgoing[mask] = outgoing[rest] + sum(edges[pending[bit]][pending[other]] for other in range(width))
        extra = 0
        bits = rest
        while bits:
            other = (bits & -bits).bit_length() - 1
            bits &= bits - 1
            extra += edges[pending[other]][pending[bit]] + edges[pending[bit]][pending[other]]
        internal[mask] = internal[mask ^ low] + extra

    def cross(prefix, remainder):
        # ``remainder`` sits after ``prefix``: reversed edges point into prefix.
        return outgoing[remainder] - internal[remainder]

    optimum = cost[full] + constant

    possible = [set() for _ in range(width)]
    for mask in range(1, 1 << width):
        placed = mask.bit_count()
        position = pending_slots[placed - 1]
        remainder = full ^ mask
        tail = suffix[remainder] + cross(mask, remainder)
        bits = mask
        while bits:
            low = bits & -bits
            bits ^= low
            j = low.bit_length() - 1
            index = pending[j]
            rest = mask ^ low
            last = booked_cost(index, position)
            inner = rest
            while inner:
                inner_low = inner & -inner
                inner ^= inner_low
                last += edges[index][pending[inner_low.bit_length() - 1]]
            if cost[rest] + last + tail == optimum:
                possible[placed - 1].add(index)

    free_slot_of = {position: number for number, position in enumerate(pending_slots)}
    slots = []
    for position in range(size):
        if position in fixed:
            recording = entries[fixed[position]]
            slots.append({
                "position": position + 1,
                "recording": recording,
                "fixed": True,
                "possible": [recording],
                "decidable": True,
            })
        else:
            number = free_slot_of[position]
            candidates = [entries[index] for index in range(size) if index in possible[number]]
            slots.append({
                "position": position + 1,
                "recording": None,
                "fixed": False,
                "possible": candidates,
                "decidable": len(candidates) == 1,
            })

    return {
        "slots": slots,
        "minimum_reversals": optimum,
        "optimal_arrangements": ways[full],
        "measurements": len(measurements),
        "ties": ties,
    }


def can_book(state, slot, recording):
    """True when ``slot`` is still open and every optimal order puts ``recording`` there."""
    if not isinstance(slot, int) or isinstance(slot, bool):
        return False
    if not 1 <= slot <= len(state["slots"]):
        return False
    entry = state["slots"][slot - 1]
    return entry["fixed"] is False and entry["possible"] == [recording]


def replay(recordings, events):
    """Apply a round ledger in entry order and return the current round state."""
    entries = list(recordings)
    measurements = []
    bookings = {}
    for event in events:
        kind = event["kind"]
        if kind == "measurement":
            measurements.append({
                "first": event["first"],
                "second": event["second"],
                "outcome": event["outcome"],
            })
            continue
        if kind != "booking":
            raise ValueError("A round ledger holds only measurements and bookings.")
        slot = event["slot"]
        recording = event["recording"]
        if not isinstance(slot, int) or isinstance(slot, bool) or not 1 <= slot <= len(entries):
            raise ValueError("A booked slot is outside the round.")
        if recording not in entries:
            raise ValueError("A booking must reference a recording in this round.")
        current = arrange(entries, measurements, bookings)
        if not can_book(current, slot, recording):
            raise ValueError(
                "A booking was recorded for a slot that was not unanimous at that moment."
            )
        bookings[slot] = recording
    return arrange(entries, measurements, bookings)
