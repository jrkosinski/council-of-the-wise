"""The judge in an open moot: read on a count of the seats' turns, on a thread of its own."""

from __future__ import annotations

import itertools
import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pytest
from agent_commons import AgentSpec, Message

from council_of_the_wise import Record, StopRequested, Transcript, open_order
from council_of_the_wise.judge import note
from council_of_the_wise.open_order import Door
from test_open import WAIT, Brains, Reply, _open, _run, always, draft_in, looking_again

LINE = "Back to the question."


@pytest.fixture(autouse=True)
def _retry_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """A failed call tried again at once."""
    monkeypatch.setattr(open_order, "RETRY_AFTER", 0.0)


def _judged(names: Sequence[str] = ("ann", "bob"), *, every: int = 2, **more: Any) -> Any:
    return _open(names, judge={"agent": "/seats/jude.yaml", "every": every}, **more)


def _seats(spec: AgentSpec, messages: Sequence[Message]) -> str:
    """Each seat speaks first once, and after the judge's line once; otherwise it keeps quiet."""
    if looking_again(spec):
        return draft_in(spec)
    speakers = [m.speaker for m in messages]
    if spec.name not in speakers:
        return f"{spec.name} here"
    if "judge" in speakers:
        since = speakers[len(speakers) - speakers[::-1].index("judge") :]
        if spec.name not in since:
            return f"{spec.name} back"
    return "PASS"


def _with_judge(judge: Reply, seats: Reply = _seats) -> Reply:
    def reply(spec: AgentSpec, messages: Sequence[Message]) -> str:
        return (judge if spec.name == "judge" else seats)(spec, messages)

    return reply


def _lines(*lines: str) -> Reply:
    """The judge's reads, one line each, and quiet after them."""
    left = list(lines)

    def judge(spec: AgentSpec, messages: Sequence[Message]) -> str:
        del spec, messages
        return left.pop(0) if left else "PASS"

    return judge


def test_the_judge_reads_after_so_many_turns_and_its_line_wakes_quiet_seats(
    tmp_path: Path,
) -> None:
    brains = Brains(_with_judge(_lines(LINE)))
    outcome, records = _run(_judged(), brains, tmp_path)
    assert sorted(r.text for r in records[:2]) == ["ann here", "bob here"]
    assert (records[2].speaker, records[2].text, records[2].judge) == ("judge", LINE, True)
    assert records[2].read == 2
    assert sorted(r.text for r in records[3:]) == ["ann back", "bob back"]
    assert [r.turn for r in records] == [1, 2, 3, 4, 5]
    assert not any(r.judge for r in records if r.speaker != "judge")
    assert outcome.stopped_by == "quiet"
    first, second = brains.of("judge")  # its own line isn't counted for its next read
    assert (len(first.messages), len(second.messages)) == (3, 6)


def test_the_judge_is_told_its_job_and_the_seats_are_not(tmp_path: Path) -> None:
    spec = _judged()
    brains = Brains(_with_judge(_lines()))
    _run(spec, brains, tmp_path)
    assert all(note(spec) in c.instructions for c in brains.of("judge"))
    assert not any(note(spec) in c.instructions for c in brains.of("ann") + brains.of("bob"))


def test_a_pass_writes_nothing_and_the_moot_ends_quiet(tmp_path: Path) -> None:
    brains = Brains(_with_judge(_lines()))
    outcome, records = _run(_judged(), brains, tmp_path)
    assert sorted(r.speaker for r in records) == ["ann", "bob"]
    assert len(brains.of("judge")) == 1
    assert outcome.stopped_by == "quiet"


def test_a_quiet_moot_waits_for_the_judge_that_is_reading(tmp_path: Path) -> None:
    quiet = threading.Event()  # the first seat's; the last to post has nothing new to read
    lines = _lines(LINE)

    def doing(name: str, what: str) -> None:
        if name != "judge" and what == "quiet":
            quiet.set()

    def judge(spec: AgentSpec, messages: Sequence[Message]) -> str:
        assert quiet.wait(WAIT)
        time.sleep(open_order.TICK * 2)  # long enough for the moot to have ended
        return lines(spec, messages)

    _, records = _run(_judged(), Brains(_with_judge(judge)), tmp_path, doing=doing)
    assert [r.speaker for r in records][2] == "judge"
    assert len(records) == 5


def test_a_reply_in_progress_sees_the_judges_line_on_its_second_look(tmp_path: Path) -> None:
    writing, judged = threading.Event(), threading.Event()

    def seats(spec: AgentSpec, messages: Sequence[Message]) -> str:
        if spec.name != "cy":
            assert writing.wait(WAIT)
        elif not writing.is_set():
            writing.set()
            assert judged.wait(WAIT)
        return _seats(spec, messages)

    def watch(record: Record) -> None:
        if record.judge:
            judged.set()

    brains = Brains(_with_judge(_lines(LINE), seats))
    _run(_judged(("ann", "bob", "cy")), brains, tmp_path, watch=watch)
    looks = [c for c in brains.of("cy") if "Your reply:" in c.instructions]
    assert LINE in [m.content for m in looks[0].messages]


def test_a_failed_read_is_written_and_the_moot_goes_on(tmp_path: Path) -> None:
    def judge(spec: AgentSpec, messages: Sequence[Message]) -> str:
        del spec, messages
        raise RuntimeError("no model")

    spec = _judged()  # on_error: stop, the default
    outcome, records = _run(spec, Brains(_with_judge(judge)), tmp_path)
    assert [(r.speaker, r.ok, r.judge) for r in records][2:] == [("judge", False, True)]
    assert not records[2].unseated
    assert outcome.failed == 1
    assert outcome.stopped_by == "quiet"


def test_the_judge_cannot_close_an_open_moot(tmp_path: Path) -> None:
    brains = Brains(_with_judge(_lines("Say Goodbye and we're done.")))
    outcome, records = _run(_judged(stop={"phrase": "Goodbye"}), brains, tmp_path)
    assert len(records) == 5
    assert outcome.stopped_by == "quiet"


def test_the_judge_does_not_read_with_no_seats_turn_left(tmp_path: Path) -> None:
    brains = Brains(_with_judge(_lines(LINE)))
    outcome, records = _run(_judged(turns=3), brains, tmp_path)
    assert len(records) == 2
    assert brains.of("judge") == []
    assert outcome.stopped_by == "quiet"


def test_a_line_that_would_take_the_last_turn_is_dropped(tmp_path: Path) -> None:
    reading, cy_in = threading.Event(), threading.Event()

    def seats(spec: AgentSpec, messages: Sequence[Message]) -> str:
        if spec.name == "cy":
            assert reading.wait(WAIT)
        return _seats(spec, messages)

    def judge(spec: AgentSpec, messages: Sequence[Message]) -> str:
        del spec, messages
        reading.set()
        assert cy_in.wait(WAIT)
        return LINE

    def watch(record: Record) -> None:
        if record.speaker == "cy":
            cy_in.set()

    doing: list[tuple[str, str]] = []
    _, records = _run(
        _judged(("ann", "bob", "cy"), turns=4),
        Brains(_with_judge(judge, seats)),
        tmp_path,
        watch=watch,
        doing=lambda n, w: doing.append((n, w)),
    )
    assert sorted(r.speaker for r in records) == ["ann", "bob", "cy"]
    assert [w for n, w in doing if n == "judge"] == ["reading", "dropped"]


def _at_the_read(then: Callable[[Door], None]) -> tuple[Reply, Door]:
    """A judge that has `then` done to the door while it reads, and a door."""
    door = Door()

    def judge(spec: AgentSpec, messages: Sequence[Message]) -> str:
        del spec, messages
        then(door)
        return LINE

    return judge, door


def test_stop_during_a_read_drops_its_line(tmp_path: Path) -> None:
    judge, door = _at_the_read(Door.stop)
    outcome, records = _run(_judged(), Brains(_with_judge(judge)), tmp_path, door=door)
    assert not any(r.judge for r in records)
    assert outcome.stopped_by == "request"


def test_a_backend_asking_to_stop_in_a_read_stops_the_moot(tmp_path: Path) -> None:
    def judge(spec: AgentSpec, messages: Sequence[Message]) -> str:
        del spec, messages
        raise StopRequested

    outcome, records = _run(_judged(), Brains(_with_judge(judge)), tmp_path)
    assert not any(r.judge for r in records)
    assert outcome.stopped_by == "request"


def test_finishing_writes_the_line_being_written_and_starts_no_read(tmp_path: Path) -> None:
    judge, door = _at_the_read(Door.finish)
    brains = Brains(_with_judge(judge))
    outcome, records = _run(_judged(), brains, tmp_path, door=door)
    assert [r.speaker for r in records][2:] == ["judge"]
    assert len(brains.of("judge")) == 1
    assert outcome.stopped_by == "request"


def test_a_moot_gone_on_from_a_read_it_missed_reads_first(tmp_path: Path) -> None:
    transcript = Transcript(tmp_path / "m.jsonl")
    brains = Brains(_with_judge(_lines(LINE)))
    _run(_judged(turns=2), brains, tmp_path, transcript=transcript)
    assert brains.of("judge") == []
    _, records = _run(_judged(), brains, tmp_path, transcript=transcript)
    assert records[2].judge
    assert len(brains.of("judge")[0].messages) == 3


def test_a_moot_gone_on_after_a_judges_line_does_not_read_again(tmp_path: Path) -> None:
    transcript = Transcript(tmp_path / "m.jsonl")
    for turn, who in enumerate(("ann", "bob", "judge"), 1):
        transcript.append(
            Record(moot="m", turn=turn, at="t", speaker=who, text="x", judge=who == "judge")
        )

    def seats(spec: AgentSpec, messages: Sequence[Message]) -> str:
        del spec, messages
        return "PASS"

    brains = Brains(_with_judge(_lines(LINE), seats))
    _, records = _run(_judged(), brains, tmp_path, transcript=transcript)
    assert len(records) == 3
    assert brains.of("judge") == []


@pytest.mark.parametrize(
    ("before", "reads"),
    [
        (("ann", "bob", "ann"), 1),  # a read dropped at a stop, and a turn taken since
        (("ann", "bob", "judge", "ann"), 0),
        (("ann", "bob", "judge", "ann", "bob", "ann"), 1),
    ],
)
def test_a_moot_gone_on_reads_first_when_turns_enough_went_in_since_the_judges_last(
    tmp_path: Path, before: tuple[str, ...], reads: int
) -> None:
    transcript = Transcript(tmp_path / "m.jsonl")
    for turn, who in enumerate(before, 1):
        transcript.append(
            Record(moot="m", turn=turn, at="t", speaker=who, text="x", judge=who == "judge")
        )
    brains = Brains(_with_judge(_lines(), always("PASS")))
    _run(_judged(), brains, tmp_path, transcript=transcript)
    assert len(brains.of("judge")) == reads


def test_the_judge_waits_for_the_seats_to_answer_its_line_before_it_reads_again(
    tmp_path: Path,
) -> None:
    reading, late_in, again = threading.Event(), threading.Event(), threading.Event()
    late, lines = {"cy", "dee"}, _lines(LINE, LINE)

    def seats(spec: AgentSpec, messages: Sequence[Message]) -> str:
        if spec.name in ("cy", "dee"):
            assert reading.wait(WAIT)  # their first turns go in while the judge reads
        if any(m.speaker == "judge" for m in messages):
            again.wait(open_order.TICK)  # time for a read started at the judge's own line
        return _seats(spec, messages)

    def judge(spec: AgentSpec, messages: Sequence[Message]) -> str:
        if reading.is_set():
            again.set()
        else:
            reading.set()
            assert late_in.wait(WAIT)
        return lines(spec, messages)

    def watch(record: Record) -> None:
        late.discard(record.speaker)
        if not late:
            late_in.set()

    brains = Brains(_with_judge(judge, seats))
    _, records = _run(_judged(("ann", "bob", "cy", "dee")), brains, tmp_path, watch=watch)
    assert [r.speaker for r in records][4] == "judge"  # four turns in, twice what a read takes
    assert brains.of("judge")[1].messages[-1].speaker != "judge"
    judged = [r.judge for r in records]
    assert not any(one and next_ for one, next_ in itertools.pairwise(judged))


def test_failed_turns_alone_give_the_judge_nothing_to_read(tmp_path: Path) -> None:
    ann_in, read = threading.Event(), threading.Event()
    failed = threading.Event()

    def seats(spec: AgentSpec, messages: Sequence[Message]) -> str:
        if spec.name == "ann":
            return _seats(spec, messages)
        assert ann_in.wait(WAIT)
        if failed.is_set():
            assert read.wait(WAIT)  # the turns after the read are bob's failures alone
        failed.set()
        raise RuntimeError("bob is out of order")

    def judge(spec: AgentSpec, messages: Sequence[Message]) -> str:
        del spec, messages
        read.set()
        return "PASS"

    def watch(record: Record) -> None:
        if record.speaker == "ann":
            ann_in.set()

    spec = _judged(on_error="continue", failures_in_a_row=3)
    brains = Brains(_with_judge(judge, seats))
    outcome, records = _run(spec, brains, tmp_path, watch=watch)
    assert [r.ok for r in records if r.speaker == "bob"] == [False, False, False]
    assert len(brains.of("judge")) == 1
    assert outcome.stopped_by == "quiet"


def test_a_pass_leaves_the_folders_changes_to_the_next_turn(tmp_path: Path) -> None:
    shared = tmp_path / "shared"
    shared.mkdir()

    def judge(spec: AgentSpec, messages: Sequence[Message]) -> str:
        del spec, messages
        (shared / "plan.md").write_text("x", encoding="utf-8")  # anyone's, for all it can tell
        return "PASS"

    _, records = _run(_judged(shared=str(shared)), Brains(_with_judge(judge)), tmp_path)
    assert not any(r.judge for r in records)


def test_a_seat_still_blind_does_not_see_the_judges_line(tmp_path: Path) -> None:
    judged = threading.Event()

    def seats(spec: AgentSpec, messages: Sequence[Message]) -> str:
        if spec.name == "cy" and len(messages) == 1:
            assert judged.wait(WAIT)
        return _seats(spec, messages)

    def watch(record: Record) -> None:
        if record.judge:
            judged.set()

    brains = Brains(_with_judge(_lines(LINE), seats))
    _, records = _run(
        _judged(("ann", "bob", "cy"), blind_first_round=True), brains, tmp_path, watch=watch
    )
    (first,) = [r for r in records if r.speaker == "cy" and r.blind]
    assert first.text == "cy here"
    assert len(brains.of("cy")[0].messages) == 1
    assert not any(r.blind for r in records if r.judge)
