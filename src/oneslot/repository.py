from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from platformdirs import user_data_dir

from oneslot.models import (
    MAX_QUEUE_SIZE,
    VALID_OUTPUT_TARGETS,
    DoDItem,
    DoDIncompleteError,
    ImmutableTaskError,
    QueueFullError,
    SlotOccupiedError,
    Task,
    TaskNotFoundError,
    ValidationError,
)


def default_db_path() -> Path:
    """Return default SQLite database path (overridable via ONESLOT_DB_PATH)."""
    override = os.environ.get("ONESLOT_DB_PATH")
    if override:
        return Path(override).expanduser()
    return Path(user_data_dir("oneslot", appauthor=False)) / "oneslot.db"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _local_now_display() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _today_prefix() -> str:
    return datetime.now().strftime("%Y-%m-%d")


class OneSlotRepository:
    """SQLite (WAL) persistence layer enforcing OneSlot's strict focus rules."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else default_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=5000")
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    output_target TEXT NOT NULL CHECK (output_target IN ('Blog', 'GitHub', 'Local')),
                    output_url TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL CHECK (status IN ('focus', 'queued', 'done', 'dropped')),
                    queue_position INTEGER,
                    elapsed_seconds INTEGER NOT NULL DEFAULT 0,
                    timer_started_at TEXT,
                    memo TEXT NOT NULL DEFAULT '',
                    drop_reason TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    closed_at TEXT
                );

                CREATE UNIQUE INDEX IF NOT EXISTS idx_single_focus
                    ON tasks(status)
                    WHERE status = 'focus';

                CREATE INDEX IF NOT EXISTS idx_tasks_status_pos
                    ON tasks(status, queue_position, id);

                CREATE INDEX IF NOT EXISTS idx_tasks_closed_at
                    ON tasks(closed_at DESC);

                CREATE TABLE IF NOT EXISTS dods (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
                    position INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    done INTEGER NOT NULL DEFAULT 0 CHECK (done IN (0, 1))
                );

                CREATE INDEX IF NOT EXISTS idx_dods_task_pos
                    ON dods(task_id, position, id);

                INSERT OR IGNORE INTO meta (key, value) VALUES ('revision', '0');
                """
            )

    def _bump_revision(self, conn: sqlite3.Connection) -> None:
        conn.execute(
            "UPDATE meta SET value = CAST(CAST(value AS INTEGER) + 1 AS TEXT) WHERE key = 'revision'"
        )

    def _hydrate_tasks(
        self, conn: sqlite3.Connection, rows: list[sqlite3.Row]
    ) -> list[Task]:
        if not rows:
            return []
        task_ids = [int(r["id"]) for r in rows]
        placeholders = ",".join("?" for _ in task_ids)
        dod_rows = conn.execute(
            f"""
            SELECT id, task_id, position, text, done
            FROM dods
            WHERE task_id IN ({placeholders})
            ORDER BY task_id ASC, position ASC, id ASC
            """,
            task_ids,
        ).fetchall()

        dods_by_task: dict[int, list[DoDItem]] = {tid: [] for tid in task_ids}
        for dr in dod_rows:
            dods_by_task[int(dr["task_id"])].append(
                DoDItem(
                    id=int(dr["id"]),
                    text=str(dr["text"]),
                    done=bool(dr["done"]),
                    position=int(dr["position"]),
                )
            )

        result: list[Task] = []
        for r in rows:
            tid = int(r["id"])
            result.append(
                Task(
                    id=tid,
                    title=str(r["title"]),
                    output_target=str(r["output_target"]),
                    output_url=str(r["output_url"]),
                    status=r["status"],
                    queue_position=int(r["queue_position"])
                    if r["queue_position"] is not None
                    else None,
                    elapsed_seconds=int(r["elapsed_seconds"]),
                    timer_started_at=str(r["timer_started_at"])
                    if r["timer_started_at"] is not None
                    else None,
                    memo=str(r["memo"]),
                    drop_reason=str(r["drop_reason"]),
                    created_at=str(r["created_at"]) if r["created_at"] else None,
                    updated_at=str(r["updated_at"]) if r["updated_at"] else None,
                    closed_at=str(r["closed_at"]) if r["closed_at"] else None,
                    dods=dods_by_task[tid],
                )
            )
        return result

    def _get_task_in_conn(self, conn: sqlite3.Connection, task_id: int) -> Task:
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if row is None:
            raise TaskNotFoundError(f"Task #{task_id} not found.")
        return self._hydrate_tasks(conn, [row])[0]

    def _normalize_queue_positions(self, conn: sqlite3.Connection) -> None:
        rows = conn.execute(
            """
            SELECT id FROM tasks
            WHERE status = 'queued'
            ORDER BY COALESCE(queue_position, 999999) ASC, id ASC
            """
        ).fetchall()
        for pos, row in enumerate(rows, start=1):
            conn.execute(
                "UPDATE tasks SET queue_position = ? WHERE id = ?",
                (pos, int(row["id"])),
            )

    @staticmethod
    def _validate_output_target(output_target: str) -> str:
        cleaned = output_target.strip()
        if cleaned not in VALID_OUTPUT_TARGETS:
            allowed = ", ".join(sorted(VALID_OUTPUT_TARGETS))
            raise ValidationError(
                f"Invalid output_target '{output_target}'. Must be one of: {allowed}."
            )
        return cleaned

    @staticmethod
    def _clean_dods(dods: list[str]) -> list[str]:
        cleaned = [line.strip().lstrip("-*・ ") for line in dods if line and line.strip()]
        if not cleaned:
            raise ValidationError("At least one Definition of Done (DoD) item is required.")
        return cleaned

    # ===== Read APIs =====

    def get_revision(self) -> int:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT value FROM meta WHERE key = 'revision'"
            ).fetchone()
            return int(row["value"]) if row else 0

    def get_focus(self) -> Task | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM tasks WHERE status = 'focus' LIMIT 1"
            ).fetchone()
            if row is None:
                return None
            return self._hydrate_tasks(conn, [row])[0]

    def get_task(self, task_id: int) -> Task:
        with self._connect() as conn:
            return self._get_task_in_conn(conn, task_id)

    def list_queue(self) -> list[Task]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM tasks
                WHERE status = 'queued'
                ORDER BY COALESCE(queue_position, 999999) ASC, id ASC
                """
            ).fetchall()
            return self._hydrate_tasks(conn, rows)

    def list_history(
        self,
        *,
        keyword: str = "",
        status: str | None = None,
        output_target: str | None = None,
        limit: int | None = None,
    ) -> list[Task]:
        with self._connect() as conn:
            clauses = ["status IN ('done', 'dropped')"]
            params: list[object] = []

            if status in ("done", "dropped"):
                clauses.append("status = ?")
                params.append(status)
            if output_target and output_target in VALID_OUTPUT_TARGETS:
                clauses.append("output_target = ?")
                params.append(output_target)

            where_sql = " AND ".join(clauses)
            rows = conn.execute(
                f"""
                SELECT * FROM tasks
                WHERE {where_sql}
                ORDER BY COALESCE(closed_at, '') DESC, id DESC
                """,
                params,
            ).fetchall()
            tasks = self._hydrate_tasks(conn, rows)

        kw = keyword.strip().lower()
        if kw:
            tasks = [
                t
                for t in tasks
                if kw
                in " ".join(
                    [t.title, t.output_target, t.output_url, t.memo, t.drop_reason]
                    + [d.text for d in t.dods]
                ).lower()
            ]

        if limit is not None and limit > 0:
            tasks = tasks[:limit]
        return tasks

    def list_closed_today(self, today_prefix: str | None = None) -> list[Task]:
        prefix = today_prefix or _today_prefix()
        return [
            t
            for t in self.list_history()
            if (t.closed_at or "").startswith(prefix)
        ]

    # ===== Write APIs =====

    def add_task(
        self,
        *,
        title: str,
        output_target: str,
        dods: list[str],
        output_url: str = "",
        start_now: bool = False,
    ) -> Task:
        clean_title = title.strip()
        if not clean_title:
            raise ValidationError("Task title cannot be empty.")
        clean_target = self._validate_output_target(output_target)
        clean_dods = self._clean_dods(dods)
        clean_url = output_url.strip()
        now_iso = _utc_now_iso()

        with self._connect() as conn:
            has_focus = (
                conn.execute(
                    "SELECT 1 FROM tasks WHERE status = 'focus' LIMIT 1"
                ).fetchone()
                is not None
            )

            if start_now:
                if has_focus:
                    raise SlotOccupiedError(
                        "Focus slot is already occupied. Finish it with Complete or Drop first."
                    )
                status = "focus"
                queue_position = None
                timer_started_at: str | None = now_iso
            else:
                queue_count = int(
                    conn.execute(
                        "SELECT COUNT(*) AS cnt FROM tasks WHERE status = 'queued'"
                    ).fetchone()["cnt"]
                )
                if queue_count >= MAX_QUEUE_SIZE:
                    raise QueueFullError(
                        f"UP NEXT is full ({queue_count}/{MAX_QUEUE_SIZE}). Drop a queued task or finish the current slot first."
                    )
                status = "queued"
                queue_position = queue_count + 1
                timer_started_at = None

            try:
                cursor = conn.execute(
                    """
                    INSERT INTO tasks (
                        title, output_target, output_url, status,
                        queue_position, elapsed_seconds, timer_started_at,
                        memo, drop_reason, created_at, updated_at, closed_at
                    )
                    VALUES (?, ?, ?, ?, ?, 0, ?, '', '', ?, ?, NULL)
                    """,
                    (
                        clean_title,
                        clean_target,
                        clean_url,
                        status,
                        queue_position,
                        timer_started_at,
                        now_iso,
                        now_iso,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise SlotOccupiedError(
                    "Focus slot is already occupied (enforced by database constraint)."
                ) from exc

            task_id = int(cursor.lastrowid)
            for idx, text in enumerate(clean_dods, start=1):
                conn.execute(
                    "INSERT INTO dods (task_id, position, text, done) VALUES (?, ?, ?, 0)",
                    (task_id, idx, text),
                )
            self._bump_revision(conn)
            return self._get_task_in_conn(conn, task_id)

    def update_task(
        self,
        task_id: int,
        *,
        title: str | None = None,
        output_target: str | None = None,
        output_url: str | None = None,
        dods: list[str] | None = None,
    ) -> Task:
        now_iso = _utc_now_iso()
        with self._connect() as conn:
            task = self._get_task_in_conn(conn, task_id)
            if task.status in ("done", "dropped"):
                raise ImmutableTaskError("History entries are immutable and cannot be edited.")

            new_title = task.title if title is None else title.strip()
            if not new_title:
                raise ValidationError("Task title cannot be empty.")

            new_target = (
                task.output_target
                if output_target is None
                else self._validate_output_target(output_target)
            )
            new_url = task.output_url if output_url is None else output_url.strip()

            conn.execute(
                """
                UPDATE tasks
                SET title = ?, output_target = ?, output_url = ?, updated_at = ?
                WHERE id = ?
                """,
                (new_title, new_target, new_url, now_iso, task_id),
            )

            if dods is not None:
                clean_dods = self._clean_dods(dods)
                done_by_text = {d.text: d.done for d in task.dods}
                conn.execute("DELETE FROM dods WHERE task_id = ?", (task_id,))
                for idx, text in enumerate(clean_dods, start=1):
                    done_int = 1 if done_by_text.get(text, False) else 0
                    conn.execute(
                        "INSERT INTO dods (task_id, position, text, done) VALUES (?, ?, ?, ?)",
                        (task_id, idx, text, done_int),
                    )

            self._bump_revision(conn)
            return self._get_task_in_conn(conn, task_id)

    def reorder_queue(
        self, task_id: int, direction: Literal["up", "down"]
    ) -> list[Task]:
        if direction not in ("up", "down"):
            raise ValidationError("direction must be 'up' or 'down'.")

        now_iso = _utc_now_iso()
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id FROM tasks
                WHERE status = 'queued'
                ORDER BY COALESCE(queue_position, 999999) ASC, id ASC
                """
            ).fetchall()
            ids = [int(r["id"]) for r in rows]
            if task_id not in ids:
                raise TaskNotFoundError(
                    f"Task #{task_id} is not in UP NEXT."
                )

            idx = ids.index(task_id)
            target_idx = idx - 1 if direction == "up" else idx + 1
            if 0 <= target_idx < len(ids):
                ids[idx], ids[target_idx] = ids[target_idx], ids[idx]
                for pos, tid in enumerate(ids, start=1):
                    conn.execute(
                        "UPDATE tasks SET queue_position = ?, updated_at = ? WHERE id = ?",
                        (pos, now_iso, tid),
                    )
                self._bump_revision(conn)

            reordered_rows = conn.execute(
                """
                SELECT * FROM tasks
                WHERE status = 'queued'
                ORDER BY COALESCE(queue_position, 999999) ASC, id ASC
                """
            ).fetchall()
            return self._hydrate_tasks(conn, reordered_rows)

    def start_task(self, task_id: int | None = None) -> Task:
        now_iso = _utc_now_iso()
        with self._connect() as conn:
            has_focus = (
                conn.execute(
                    "SELECT 1 FROM tasks WHERE status = 'focus' LIMIT 1"
                ).fetchone()
                is not None
            )
            if has_focus:
                raise SlotOccupiedError(
                    "One-slot rule: finish the current task with Complete or Drop first."
                )

            if task_id is None:
                row = conn.execute(
                    """
                    SELECT * FROM tasks
                    WHERE status = 'queued'
                    ORDER BY COALESCE(queue_position, 999999) ASC, id ASC
                    LIMIT 1
                    """
                ).fetchone()
                if row is None:
                    raise TaskNotFoundError("UP NEXT is empty.")
                target_id = int(row["id"])
            else:
                task = self._get_task_in_conn(conn, task_id)
                if task.status != "queued":
                    raise ValidationError(
                        f"Task #{task_id} has status '{task.status}' and cannot be started from UP NEXT."
                    )
                target_id = task_id

            try:
                conn.execute(
                    """
                    UPDATE tasks
                    SET status = 'focus',
                        queue_position = NULL,
                        timer_started_at = ?,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (now_iso, now_iso, target_id),
                )
            except sqlite3.IntegrityError as exc:
                raise SlotOccupiedError(
                    "Focus slot is already occupied."
                ) from exc

            self._normalize_queue_positions(conn)
            self._bump_revision(conn)
            return self._get_task_in_conn(conn, target_id)

    def set_dod_done(self, dod_id: int, done: bool) -> Task:
        now_iso = _utc_now_iso()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT task_id FROM dods WHERE id = ?", (dod_id,)
            ).fetchone()
            if row is None:
                raise TaskNotFoundError(f"DoD #{dod_id} not found.")
            task_id = int(row["task_id"])
            task = self._get_task_in_conn(conn, task_id)
            if task.status in ("done", "dropped"):
                raise ImmutableTaskError("Cannot modify DoD on a closed History task.")

            conn.execute(
                "UPDATE dods SET done = ? WHERE id = ?",
                (1 if done else 0, dod_id),
            )
            conn.execute(
                "UPDATE tasks SET updated_at = ? WHERE id = ?",
                (now_iso, task_id),
            )
            self._bump_revision(conn)
            return self._get_task_in_conn(conn, task_id)

    def sync_focus_dods(self, task_id: int, checked_dod_ids: set[int]) -> Task:
        now_iso = _utc_now_iso()
        with self._connect() as conn:
            task = self._get_task_in_conn(conn, task_id)
            if task.status != "focus":
                raise ImmutableTaskError("Only the active focus task's DoDs can be toggled.")
            for item in task.dods:
                new_done = 1 if item.id in checked_dod_ids else 0
                conn.execute(
                    "UPDATE dods SET done = ? WHERE id = ?",
                    (new_done, item.id),
                )
            conn.execute(
                "UPDATE tasks SET updated_at = ? WHERE id = ?",
                (now_iso, task_id),
            )
            self._bump_revision(conn)
            return self._get_task_in_conn(conn, task_id)

    def toggle_timer(self, running: bool | None = None) -> Task:
        now = datetime.now(timezone.utc)
        now_iso = now.isoformat()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM tasks WHERE status = 'focus' LIMIT 1"
            ).fetchone()
            if row is None:
                raise TaskNotFoundError("No active task in the focus slot.")
            task = self._hydrate_tasks(conn, [row])[0]

            want_running = (not task.is_timer_running) if running is None else running
            if want_running == task.is_timer_running:
                return task

            if want_running:
                conn.execute(
                    "UPDATE tasks SET timer_started_at = ?, updated_at = ? WHERE id = ?",
                    (now_iso, now_iso, task.id),
                )
            else:
                final_elapsed = task.current_elapsed_seconds(now=now)
                conn.execute(
                    """
                    UPDATE tasks
                    SET elapsed_seconds = ?, timer_started_at = NULL, updated_at = ?
                    WHERE id = ?
                    """,
                    (final_elapsed, now_iso, task.id),
                )

            self._bump_revision(conn)
            return self._get_task_in_conn(conn, task.id)

    def complete_focus(
        self,
        *,
        output_url: str | None = None,
        memo: str = "",
        output_target: str | None = None,
    ) -> Task:
        now = datetime.now(timezone.utc)
        now_iso = now.isoformat()
        closed_at = _local_now_display()

        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM tasks WHERE status = 'focus' LIMIT 1"
            ).fetchone()
            if row is None:
                raise TaskNotFoundError("No active task in the focus slot.")
            task = self._hydrate_tasks(conn, [row])[0]

            if not task.all_dods_done:
                remaining = task.dod_total_count - task.dod_done_count
                raise DoDIncompleteError(
                    f"{remaining} DoD item(s) remaining. Complete all DoDs before closing."
                )

            final_target = (
                task.output_target
                if output_target is None
                else self._validate_output_target(output_target)
            )
            final_url = task.output_url if output_url is None else output_url.strip()
            final_elapsed = task.current_elapsed_seconds(now=now)

            conn.execute(
                """
                UPDATE tasks
                SET status = 'done',
                    output_target = ?,
                    output_url = ?,
                    memo = ?,
                    elapsed_seconds = ?,
                    timer_started_at = NULL,
                    closed_at = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    final_target,
                    final_url,
                    memo.strip(),
                    final_elapsed,
                    closed_at,
                    now_iso,
                    task.id,
                ),
            )
            self._bump_revision(conn)
            return self._get_task_in_conn(conn, task.id)

    def drop_task(self, task_id: int, reason: str) -> Task:
        clean_reason = reason.strip()
        if not clean_reason:
            raise ValidationError("Drop reason is required.")

        now = datetime.now(timezone.utc)
        now_iso = now.isoformat()
        closed_at = _local_now_display()

        with self._connect() as conn:
            task = self._get_task_in_conn(conn, task_id)
            if task.status in ("done", "dropped"):
                raise ImmutableTaskError("History entries are immutable and cannot be dropped.")

            final_elapsed = task.current_elapsed_seconds(now=now)
            was_queued = task.status == "queued"

            conn.execute(
                """
                UPDATE tasks
                SET status = 'dropped',
                    queue_position = NULL,
                    drop_reason = ?,
                    elapsed_seconds = ?,
                    timer_started_at = NULL,
                    closed_at = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (clean_reason, final_elapsed, closed_at, now_iso, task.id),
            )
            if was_queued:
                self._normalize_queue_positions(conn)
            self._bump_revision(conn)
            return self._get_task_in_conn(conn, task.id)

    def seed_sample_data(self) -> bool:
        """Seed sample SE learning tasks if the database is completely empty."""
        with self._connect() as conn:
            count = int(conn.execute("SELECT COUNT(*) AS cnt FROM tasks").fetchone()["cnt"])
            if count > 0:
                return False

            now_iso = _utc_now_iso()
            today = datetime.now()
            today_str = today.strftime("%Y-%m-%d")
            d1 = (today - timedelta(days=1)).strftime("%Y-%m-%d")
            d2 = (today - timedelta(days=2)).strftime("%Y-%m-%d")
            d3 = (today - timedelta(days=3)).strftime("%Y-%m-%d")

            samples = [
                {
                    "title": "TCP 3ウェイハンドシェイクと状態遷移を理解する",
                    "output_target": "Blog",
                    "output_url": "https://zenn.dev/drafts/tcp-3way-handshake",
                    "status": "focus",
                    "queue_position": None,
                    "elapsed_seconds": 18 * 60 + 40,
                    "timer_started_at": None,
                    "memo": "",
                    "drop_reason": "",
                    "closed_at": None,
                    "dods": [
                        ("SYN / SYN-ACK / ACK の流れとシーケンス番号を説明できる", 1),
                        ("ローカル通信をキャプチャして実際のパケットを確認する", 0),
                        ("Blogの下書きに図解付きで要点をまとめる", 0),
                    ],
                },
                {
                    "title": "HTTPキャッシュ（Cache-Control / ETag）を検証する",
                    "output_target": "Blog",
                    "output_url": "",
                    "status": "queued",
                    "queue_position": 1,
                    "elapsed_seconds": 0,
                    "timer_started_at": None,
                    "memo": "",
                    "drop_reason": "",
                    "closed_at": None,
                    "dods": [
                        ("max-age / no-cache / no-store の違いを整理する", 0),
                        ("ローカルサーバで 304 Not Modified を再現する", 0),
                        ("Blog記事のアウトラインを作成する", 0),
                    ],
                },
                {
                    "title": "SQLite の WAL モードと同時書き込みロックを実験する",
                    "output_target": "GitHub",
                    "output_url": "",
                    "status": "queued",
                    "queue_position": 2,
                    "elapsed_seconds": 0,
                    "timer_started_at": None,
                    "memo": "",
                    "drop_reason": "",
                    "closed_at": None,
                    "dods": [
                        ("Rollback Journal と WAL の違いを図で比較する", 0),
                        ("Pythonから2プロセス同時アクセスする検証コードを書く", 0),
                    ],
                },
                {
                    "title": "プロセスとスレッド・イベントループの違いを図解する",
                    "output_target": "Blog",
                    "output_url": "https://zenn.dev/example/articles/process-thread-eventloop",
                    "status": "done",
                    "queue_position": None,
                    "elapsed_seconds": 35 * 60,
                    "timer_started_at": None,
                    "memo": "I/Oバウンドならシングルスレッドのイベントループ（asyncio）で十分スケールする理由が腹落ちした。",
                    "drop_reason": "",
                    "closed_at": f"{today_str} 14:20",
                    "dods": [
                        ("メモリ空間の共有有無とコンテキストスイッチのコストを説明できる", 1),
                        ("CPUバウンド vs I/Oバウンドの使い分け表を作る", 1),
                        ("Blog記事を公開する", 1),
                    ],
                },
                {
                    "title": "DNS名前解決のステップを dig で追いかける",
                    "output_target": "Local",
                    "output_url": "~/notes/network/dns-trace.md",
                    "status": "done",
                    "queue_position": None,
                    "elapsed_seconds": 25 * 60,
                    "timer_started_at": None,
                    "memo": "dig +trace でルートDNS -> TLD -> 権威DNSの流れを生で見ると理解が一気に深まった。",
                    "drop_reason": "",
                    "closed_at": f"{today_str} 11:05",
                    "dods": [
                        ("フルサービスリゾルバと権威DNSサーバの役割を区別できる", 1),
                        ("dig +trace の出力を1行ずつ解説できる", 1),
                    ],
                },
                {
                    "title": "Docker コンテナの Namespace と cgroups をハンズオン",
                    "output_target": "GitHub",
                    "output_url": "https://github.com/example/linux-container-lab",
                    "status": "done",
                    "queue_position": None,
                    "elapsed_seconds": 75 * 60,
                    "timer_started_at": None,
                    "memo": "コンテナは魔法ではなくLinuxカーネルの隔離機能の組み合わせ。unshareコマンドが面白かった。",
                    "drop_reason": "",
                    "closed_at": f"{d1} 21:30",
                    "dods": [
                        ("PID / NET / MNT Namespace の役割を説明できる", 1),
                        ("unshare コマンドで簡易コンテナ環境を再現する", 1),
                        ("実験手順を GitHub README にまとめる", 1),
                    ],
                },
                {
                    "title": "Linux カーネルの eBPF を C 言語で書いてパケットフィルタを作る",
                    "output_target": "Blog",
                    "output_url": "",
                    "status": "dropped",
                    "queue_position": None,
                    "elapsed_seconds": 12 * 60,
                    "timer_started_at": None,
                    "memo": "",
                    "drop_reason": "スコープが大きすぎた。先にTCP/IPの基礎とLinuxシステムコールを固めてから再挑戦する。",
                    "closed_at": f"{d2} 16:45",
                    "dods": [
                        ("eBPF プログラムのロード手順を整理する", 1),
                        ("XDP で特定ポートのパケットをドロップする実装を書く", 0),
                        ("Blogに検証記事を公開する", 0),
                    ],
                },
                {
                    "title": "Git の内部オブジェクト（blob / tree / commit）を手動生成する",
                    "output_target": "Blog",
                    "output_url": "https://zenn.dev/example/articles/git-plumbing-objects",
                    "status": "done",
                    "queue_position": None,
                    "elapsed_seconds": 50 * 60,
                    "timer_started_at": None,
                    "memo": "git hash-object / mktree / commit-tree を使うと、Gitがコンテンツアドレス可能なKVSであることがよくわかった。",
                    "drop_reason": "",
                    "closed_at": f"{d3} 19:15",
                    "dods": [
                        (".git/objects 配下のファイル構造を説明できる", 1),
                        ("plumbingコマンドだけでコミットを1つ作成する", 1),
                        ("Blogにハンズオン記事を投稿する", 1),
                    ],
                },
            ]

            for item in samples:
                cur = conn.execute(
                    """
                    INSERT INTO tasks (
                        title, output_target, output_url, status,
                        queue_position, elapsed_seconds, timer_started_at,
                        memo, drop_reason, created_at, updated_at, closed_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item["title"],
                        item["output_target"],
                        item["output_url"],
                        item["status"],
                        item["queue_position"],
                        item["elapsed_seconds"],
                        item["timer_started_at"],
                        item["memo"],
                        item["drop_reason"],
                        now_iso,
                        now_iso,
                        item["closed_at"],
                    ),
                )
                tid = int(cur.lastrowid)
                for idx, (dod_text, done_flag) in enumerate(item["dods"], start=1):
                    conn.execute(
                        "INSERT INTO dods (task_id, position, text, done) VALUES (?, ?, ?, ?)",
                        (tid, idx, dod_text, done_flag),
                    )

            self._bump_revision(conn)
            return True
