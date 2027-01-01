"""The judge: an agent out of the order that reads the moot every few turns and steers it back.

A long conversation drifts: off its question, into circles, onto a side track it can't leave. The
president is a seat with views of its own, and notices late if at all. `judge:` in the moot file
names an agent that takes no turn in the order. After every `every` turns of the seats, it reads
the conversation so far against the opening, and either keeps quiet (`PASS`, which isn't written)
or writes one line steering the moot back. That line is a turn: it goes in the transcript, marked
`judge`, and into what every seat reads next, and it counts toward `stop.turns`. The judge reads
only when a seat's turn is left to hear its line.

A read that fails is written as a failed turn, and the moot goes on whatever `on_error` says: the
judge holds no seat to lose. Its line can't end the moot at the phrase. What it changes in the
shared folder is its turn's; a pass that changed something is a turn with no text. The reads are
counted from the transcript, so a moot that goes on reads after the same turns it would have run
whole. A person can't judge: nothing asks them out of the order.

In an open moot the judge reads on a thread of its own while the seats go on writing, once `every`
of their turns have gone in since it last read or wrote: see `open_order`. A moot that goes on in
the open order, or in round-robin from turns taken in the open order, reads first when that many
have gone in since the judge's last turn in the transcript (`owed`).
"""

from __future__ import annotations

from collections.abc import Collection, Sequence

from .draft import name_of
from .spec import Judge, MootSpec
from .transcript import Record

__all__ = ["Judge", "due", "note", "open_tail", "owed", "passes", "read_at", "seat_turns"]

QUIET = "PASS"


def note(spec: MootSpec) -> str:
    """What the judge is told of its job, after its own instructions, at each read."""
    draft = (
        f" The draft, {name_of(spec.draft, spec.shared)} in the shared folder, holds the"
        " conversation's current answer; read it against the question too."
        if spec.draft is not None and spec.shared is not None
        else ""
    )
    return (
        "You're the judge of this conversation. You take no turn in it: every few turns you read"
        f" it against the question it was opened with:\n\n{spec.opening}\n\n"
        "If it has drifted from that question, gone in circles, or lost itself on a side track,"
        " write one line, addressed to everyone, that steers it back. Name what to drop and what"
        " to take up. Don't add views of your own on the question. If it's on course, reply with"
        f" the single word {QUIET}.{draft}"
    )


def passes(text: str) -> bool:
    """Whether a read keeps quiet: nothing, or the quiet word alone, as an open moot's seat does."""
    from .open_order import keeps_quiet  # it builds on the scheduler, which builds on this

    return keeps_quiet(text)


def seat_turns(records: Sequence[Record]) -> int:
    """How many of these turns were the seats', counted for when the judge reads."""
    return sum(1 for r in records if not r.judge)


def due(judge: Judge | None, records: Sequence[Record]) -> bool:
    """Whether the judge reads before the next seat's turn, after these turns.

    It reads after every `every` turns of the seats, and not again once it has written: a moot
    stopped between a seat's turn and the read reads first when it goes on.
    """
    if judge is None or not records or records[-1].judge:
        return False
    count = seat_turns(records)
    return count > 0 and count % judge.every == 0


def read_at(records: Sequence[Record]) -> int:
    """How many of the seats' turns had gone in at the judge's last turn; 0 when it has none."""
    for index in range(len(records) - 1, -1, -1):
        if records[index].judge:
            return seat_turns(records[:index])
    return 0


def owed(judge: Judge | None, records: Sequence[Record]) -> bool:
    """Whether a read is owed by the count alone: `every` turns of the seats since the judge's last.

    What the open order goes on from. A pass leaves no record, which makes this one read more than
    a run held whole would have made, when the judge last passed.
    """
    return judge is not None and seat_turns(records) - read_at(records) >= judge.every


def open_tail(records: Sequence[Record], people: Collection[str] = ()) -> bool:
    """Whether the last turn an agent's seat took was in the open order: it says how far it read."""
    for record in reversed(records):
        if not record.judge and record.speaker not in people:
            return record.read is not None
    return False
