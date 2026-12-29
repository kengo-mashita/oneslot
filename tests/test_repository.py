from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from oneslot.models import (
    MAX_QUEUE_SIZE,
    DoDIncompleteError,
    ImmutableTaskError,
    QueueFullError,
    SlotOccupiedError,
    ValidationError,
)
from oneslot.repository import OneSlotRepository


def test_single_focus_and_queue_limit_three(tmp_path: Path) -> None:
    repo = OneSlotRepository(tmp_path / "test.db")

    # Fill the single focus slot
    focus = repo.add_task(
        title="Focus Task",
        output_target="Blog",
        dods=["DoD 1"],
        start_now=True,
    )
    assert focus.status == "focus"
    assert focus.is_timer_running is True

    # Cannot add another task with start_now=True
    with pytest.raises(SlotOccupiedError):
        repo.add_task(
            title="Second Focus",
            output_target="GitHub",
            dods=["DoD 1"],
            start_now=True,
        )

    # Fill UP NEXT up to MAX_QUEUE_SIZE (3)
    queued_ids: list[int] = []
    for i in range(1, MAX_QUEUE_SIZE + 1):
        t = repo.add_task(
            title=f"Queued {i}",
            output_target="Local",
            dods=[f"Check {i}"],
            start_now=False,
        )
        assert t.queue_position == i
        queued_ids.append(t.id)

    # 4th queued task must be rejected
    with pytest.raises(QueueFullError):
        repo.add_task(
            title="Queued 4 (overflow)",
            output_target="Blog",
            dods=["Check 4"],
            start_now=False,
        )

    # Drop one queued task -> slot opens up -> can queue another
    dropped = repo.drop_task(queued_ids[1], "Lower priority right now")
    assert dropped.status == "dropped"
    assert len(repo.list_queue()) == 2

    added_after = repo.add_task(
        title="Queued Replacement",
        output_target="GitHub",
        dods=["Write PoC"],
    )
    assert added_after.queue_position == 3
    assert len(repo.list_queue()) == 3


def test_queue_reorder_persistence(tmp_path: Path) -> None:
    repo = OneSlotRepository(tmp_path / "test.db")
    t1 = repo.add_task(title="First", output_target="Blog", dods=["d1"])
    t2 = repo.add_task(title="Second", output_target="GitHub", dods=["d2"])
    t3 = repo.add_task(title="Third", output_target="Local", dods=["d3"])

    # Move Third up twice -> becomes #1
    repo.reorder_queue(t3.id, "up")
    repo.reorder_queue(t3.id, "up")
    order = [t.id for t in repo.list_queue()]
    assert order == [t3.id, t1.id, t2.id]

    # Move Third down once -> becomes #2
    repo.reorder_queue(t3.id, "down")
    # Reopen fresh repository instance to verify persistence
    repo2 = OneSlotRepository(tmp_path / "test.db")
    assert [t.id for t in repo2.list_queue()] == [t1.id, t3.id, t2.id]


def test_dod_gate_and_immutable_history(tmp_path: Path) -> None:
    repo = OneSlotRepository(tmp_path / "test.db")
    focus = repo.add_task(
        title="Learn SQLite WAL",
        output_target="GitHub",
        dods=["Explain WAL", "Write PoC"],
        start_now=True,
    )

    # Cannot complete while DoDs are unchecked
    with pytest.raises(DoDIncompleteError):
        repo.complete_focus(memo="tried early")

    # Check both DoDs
    repo.set_dod_done(focus.dods[0].id, True)
    repo.set_dod_done(focus.dods[1].id, True)

    done = repo.complete_focus(
        output_url="https://github.com/example/wal",
        memo="WAL allows concurrent readers while writing.",
    )
    assert done.status == "done"
    assert done.is_timer_running is False
    assert repo.get_focus() is None

    # History task is strictly immutable
    with pytest.raises(ImmutableTaskError):
        repo.update_task(done.id, title="Tampered")
    with pytest.raises(ImmutableTaskError):
        repo.drop_task(done.id, "Try dropping done")
    with pytest.raises(ImmutableTaskError):
        repo.set_dod_done(done.dods[0].id, False)

    # Validation check: invalid output_target & empty drop reason
    q = repo.add_task(title="Valid", output_target="Local", dods=["x"])
    with pytest.raises(ValidationError):
        repo.update_task(q.id, output_target="Twitter")
    with pytest.raises(ValidationError):
        repo.drop_task(q.id, "   ")


def test_stopwatch_persists_across_timer_toggle(tmp_path: Path) -> None:
    repo = OneSlotRepository(tmp_path / "test.db")
    focus = repo.add_task(
        title="Timer Test",
        output_target="Local",
        dods=["Done"],
        start_now=True,
    )
    assert focus.is_timer_running is True

    # Simulate timer started 120 seconds ago
    past_iso = (datetime.now(timezone.utc) - timedelta(seconds=120)).isoformat()
    with repo._connect() as conn:
        conn.execute(
            "UPDATE tasks SET timer_started_at = ? WHERE id = ?",
            (past_iso, focus.id),
        )

    reloaded = repo.get_focus()
    assert reloaded is not None
    assert reloaded.current_elapsed_seconds() >= 119

    paused = repo.toggle_timer(running=False)
    assert paused.is_timer_running is False
    assert paused.elapsed_seconds >= 119
