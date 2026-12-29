from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal

MAX_QUEUE_SIZE = 3

OUTPUT_DESTINATIONS: list[tuple[str, str]] = [
    ("Blog", "Blog"),
    ("GitHub", "GitHub"),
    ("Local", "Local"),
]

VALID_OUTPUT_TARGETS: frozenset[str] = frozenset(v for _, v in OUTPUT_DESTINATIONS)

OutputTarget = Literal["Blog", "GitHub", "Local"]
TaskStatus = Literal["focus", "queued", "done", "dropped"]


class OneSlotError(Exception):
    """Base domain error for OneSlot business rules."""


class ValidationError(OneSlotError):
    """Raised when input arguments violate field validation rules."""


class TaskNotFoundError(OneSlotError):
    """Raised when a requested task or DoD does not exist."""


class SlotOccupiedError(OneSlotError):
    """Raised when attempting to fill the focus slot while it is already occupied."""


class QueueFullError(OneSlotError):
    """Raised when attempting to queue a task while UP NEXT is at capacity."""


class DoDIncompleteError(OneSlotError):
    """Raised when attempting to complete a task with unchecked DoD items."""


class ImmutableTaskError(OneSlotError):
    """Raised when attempting to modify or drop a closed History task."""


@dataclass
class DoDItem:
    id: int
    text: str
    done: bool = False
    position: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "text": self.text,
            "done": self.done,
            "position": self.position,
        }


@dataclass
class Task:
    id: int
    title: str
    output_target: str
    dods: list[DoDItem] = field(default_factory=list)
    output_url: str = ""
    elapsed_seconds: int = 0
    timer_started_at: str | None = None
    status: TaskStatus = "queued"
    queue_position: int | None = None
    memo: str = ""
    drop_reason: str = ""
    created_at: str | None = None
    updated_at: str | None = None
    closed_at: str | None = None

    @property
    def is_timer_running(self) -> bool:
        return self.timer_started_at is not None

    @property
    def dod_done_count(self) -> int:
        return sum(1 for item in self.dods if item.done)

    @property
    def dod_total_count(self) -> int:
        return len(self.dods)

    @property
    def all_dods_done(self) -> bool:
        return bool(self.dods) and all(item.done for item in self.dods)

    def current_elapsed_seconds(self, now: datetime | None = None) -> int:
        """Compute total elapsed seconds including any currently running timer interval."""
        total = max(0, self.elapsed_seconds)
        if not self.timer_started_at:
            return total
        current_time = now or datetime.now(timezone.utc)
        started = datetime.fromisoformat(self.timer_started_at)
        if started.tzinfo is None:
            started = started.replace(tzinfo=timezone.utc)
        delta = int((current_time - started).total_seconds())
        return total + max(0, delta)

    def to_dict(self, now: datetime | None = None) -> dict[str, Any]:
        elapsed = self.current_elapsed_seconds(now=now)
        return {
            "id": self.id,
            "title": self.title,
            "status": self.status,
            "output_target": self.output_target,
            "output_url": self.output_url,
            "queue_position": self.queue_position,
            "elapsed_seconds": elapsed,
            "duration_formatted": format_stopwatch(elapsed),
            "timer_running": self.is_timer_running,
            "dod_done": self.dod_done_count,
            "dod_total": self.dod_total_count,
            "all_dods_done": self.all_dods_done,
            "dods": [d.to_dict() for d in self.dods],
            "memo": self.memo,
            "drop_reason": self.drop_reason,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "closed_at": self.closed_at,
        }


def format_stopwatch(seconds: int) -> str:
    """Format elapsed seconds as HH:MM:SS."""
    seconds = max(0, seconds)
    hours, rem = divmod(seconds, 3600)
    minutes, secs = divmod(rem, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def format_compact_duration(seconds: int) -> str:
    """Format elapsed seconds compactly like '1h 15m' or '25m'."""
    seconds = max(0, seconds)
    hours, rem = divmod(seconds, 3600)
    minutes = rem // 60
    if hours > 0:
        return f"{hours}h {minutes:02d}m"
    if minutes > 0:
        return f"{minutes}m"
    return f"{seconds}s"
