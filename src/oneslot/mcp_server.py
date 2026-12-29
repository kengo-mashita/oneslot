from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from oneslot.models import MAX_QUEUE_SIZE, OneSlotError, OutputTarget
from oneslot.repository import OneSlotRepository

SERVER_INSTRUCTIONS = """
OneSlot is a strict single-focus learning TODO app for software engineering study.

Core rules (enforced by the database):
1. Focus Slot: Only ONE task can be in 'focus' status at a time.
2. UP NEXT Queue: Maximum 3 tasks. If the queue is full (3/3), the user must finish the focus slot or drop a queued task before adding another.
3. Definition of Done (DoD): Every task has explicit DoD items. A focus task can ONLY be completed when ALL DoD items are checked.
4. Output Target: Every learning task has an output destination: 'Blog', 'GitHub', or 'Local'.
5. Immutable History: Closed tasks ('done' or 'dropped') are permanently read-only and cannot be edited or deleted.
""".strip()


def create_mcp_server(repo: OneSlotRepository | None = None) -> MCPServer:
    """Create and configure the OneSlot MCP server backed by SQLite."""
    repository = repo or OneSlotRepository()

    mcp = MCPServer(
        name="oneslot",
        title="OneSlot Learning Focus",
        description="Strict single-focus learning TODO app with DoD, output tracking, and immutable history.",
        instructions=SERVER_INSTRUCTIONS,
        version="1.0.0",
    )

    def _run_tool(fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except OneSlotError as exc:
            raise ToolError(str(exc)) from exc

    # ===== Tools =====

    @mcp.tool(
        description=(
            "Get the complete current OneSlot status: active focus task (with live elapsed time and DoDs), "
            "UP NEXT queue (with capacity out of 3), and today's closed summary."
        )
    )
    def get_status() -> dict[str, Any]:
        focus = repository.get_focus()
        queue = repository.list_queue()
        today = repository.list_closed_today()
        return {
            "focus": focus.to_dict() if focus else None,
            "queue": {
                "count": len(queue),
                "max_size": MAX_QUEUE_SIZE,
                "remaining_slots": max(0, MAX_QUEUE_SIZE - len(queue)),
                "tasks": [t.to_dict() for t in queue],
            },
            "closed_today": {
                "done_count": sum(1 for t in today if t.status == "done"),
                "dropped_count": sum(1 for t in today if t.status == "dropped"),
                "total_elapsed_seconds": sum(t.elapsed_seconds for t in today),
                "tasks": [t.to_dict() for t in today],
            },
        }

    @mcp.tool(description="Get the currently active focus task, or null if the slot is empty.")
    def get_focus() -> dict[str, Any]:
        focus = repository.get_focus()
        return {"focus": focus.to_dict() if focus else None}

    @mcp.tool(description="List queued tasks in UP NEXT priority order (max 3 tasks).")
    def list_queue() -> dict[str, Any]:
        queue = repository.list_queue()
        return {
            "count": len(queue),
            "max_size": MAX_QUEUE_SIZE,
            "remaining_slots": max(0, MAX_QUEUE_SIZE - len(queue)),
            "tasks": [t.to_dict() for t in queue],
        }

    @mcp.tool(
        description=(
            "Add a new learning task with explicit Definition of Done (DoD) items and an output target "
            "('Blog', 'GitHub', or 'Local'). Fails if start_now=True while slot is occupied, or if UP NEXT is full (3/3)."
        )
    )
    def add_task(
        title: str,
        output_target: OutputTarget,
        dods: list[str],
        output_url: str = "",
        start_now: bool = False,
    ) -> dict[str, Any]:
        task = _run_tool(
            repository.add_task,
            title=title,
            output_target=output_target,
            dods=dods,
            output_url=output_url,
            start_now=start_now,
        )
        return {"task": task.to_dict()}

    @mcp.tool(
        description=(
            "Edit a focus or queued task (title, output_target, output_url, or DoD list). "
            "History tasks ('done' or 'dropped') are immutable and will be rejected."
        )
    )
    def update_task(
        task_id: int,
        title: str | None = None,
        output_target: OutputTarget | None = None,
        output_url: str | None = None,
        dods: list[str] | None = None,
    ) -> dict[str, Any]:
        task = _run_tool(
            repository.update_task,
            task_id,
            title=title,
            output_target=output_target,
            output_url=output_url,
            dods=dods,
        )
        return {"task": task.to_dict()}

    @mcp.tool(description="Move a queued task up or down in UP NEXT priority order.")
    def reorder_queue(
        task_id: int, direction: Literal["up", "down"]
    ) -> dict[str, Any]:
        queue = _run_tool(repository.reorder_queue, task_id, direction)
        return {
            "count": len(queue),
            "max_size": MAX_QUEUE_SIZE,
            "tasks": [t.to_dict() for t in queue],
        }

    @mcp.tool(
        description=(
            "Start focusing on a queued task (defaults to the top UP NEXT task) and start the stopwatch. "
            "Fails if the focus slot is already occupied."
        )
    )
    def start_task(task_id: int | None = None) -> dict[str, Any]:
        task = _run_tool(repository.start_task, task_id=task_id)
        return {"task": task.to_dict()}

    @mcp.tool(
        description=(
            "Check or uncheck a Definition of Done (DoD) item by its dod_id. "
            "Useful after verifying the learner understands a DoD item."
        )
    )
    def check_dod(dod_id: int, done: bool = True) -> dict[str, Any]:
        task = _run_tool(repository.set_dod_done, dod_id=dod_id, done=done)
        return {"task": task.to_dict()}

    @mcp.tool(
        description=(
            "Start, pause, or toggle the stopwatch for the active focus task. "
            "Pass running=True to start, running=False to pause, or omit to toggle."
        )
    )
    def toggle_timer(running: bool | None = None) -> dict[str, Any]:
        task = _run_tool(repository.toggle_timer, running=running)
        return {"task": task.to_dict()}

    @mcp.tool(
        description=(
            "Complete the active focus task and permanently record it in read-only History. "
            "Requires ALL Definition of Done items to be checked first."
        )
    )
    def complete_focus(
        output_url: str | None = None,
        memo: str = "",
        output_target: OutputTarget | None = None,
    ) -> dict[str, Any]:
        task = _run_tool(
            repository.complete_focus,
            output_url=output_url,
            memo=memo,
            output_target=output_target,
        )
        return {"task": task.to_dict()}

    @mcp.tool(
        description=(
            "Drop (withdraw) a focus or queued task with a required reason and permanently record it in History. "
            "History tasks cannot be dropped."
        )
    )
    def drop_task(task_id: int, reason: str) -> dict[str, Any]:
        task = _run_tool(repository.drop_task, task_id=task_id, reason=reason)
        return {"task": task.to_dict()}

    @mcp.tool(
        description=(
            "Search read-only History logs (completed and dropped tasks) by keyword, result status, or output target."
        )
    )
    def search_history(
        keyword: str = "",
        status: Literal["done", "dropped"] | None = None,
        output_target: OutputTarget | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        items = repository.list_history(
            keyword=keyword,
            status=status,
            output_target=output_target,
            limit=limit,
        )
        return {
            "count": len(items),
            "tasks": [t.to_dict() for t in items],
        }

    # ===== Resources =====

    @mcp.resource(
        "oneslot://current",
        name="Current OneSlot State",
        description="Live snapshot of the active focus slot and UP NEXT queue.",
        mime_type="application/json",
    )
    def resource_current() -> str:
        focus = repository.get_focus()
        queue = repository.list_queue()
        payload = {
            "focus": focus.to_dict() if focus else None,
            "queue_count": len(queue),
            "queue_max_size": MAX_QUEUE_SIZE,
            "queue": [t.to_dict() for t in queue],
        }
        return json.dumps(payload, ensure_ascii=False, indent=2)

    @mcp.resource(
        "oneslot://history/recent",
        name="Recent Learning History",
        description="Most recent 10 closed (done or dropped) learning tasks.",
        mime_type="application/json",
    )
    def resource_recent_history() -> str:
        items = repository.list_history(limit=10)
        return json.dumps(
            {"count": len(items), "tasks": [t.to_dict() for t in items]},
            ensure_ascii=False,
            indent=2,
        )

    # ===== Prompts =====

    @mcp.prompt(
        name="plan_task",
        description="Collaborate with the learner to define a sharp learning task with concrete DoDs and an output target.",
    )
    def prompt_plan_task(topic: str) -> str:
        return (
            f"The user wants to learn about: '{topic}'.\n"
            "1. First call `get_status` to check whether the focus slot is empty and how many UP NEXT slots remain (max 3).\n"
            "2. Help the user narrow the scope to a single focused session (30-90 min).\n"
            "3. Propose an Output Target ('Blog', 'GitHub', or 'Local') and 2-4 concrete, verifiable Definition of Done (DoD) items.\n"
            "4. Once the user agrees, register the task with `add_task` (or if UP NEXT is 3/3, ask which queued task to drop)."
        )

    @mcp.prompt(
        name="verify_dod",
        description="Act as a software engineering mentor: quiz the learner on unchecked DoDs and check them off when mastered.",
    )
    def prompt_verify_dod() -> str:
        return (
            "1. Call `get_focus` to inspect the active task and its Definition of Done items.\n"
            "2. Pick the next unchecked DoD item and ask the user 1-2 focused questions (or ask for a brief explanation / example) to verify genuine understanding.\n"
            "3. If the explanation is solid, call `check_dod(dod_id=..., done=True)` and summarize what was mastered.\n"
            "4. If all DoDs are now complete, remind the user they can finalize the task with their output URL and learning notes via `complete_focus`."
        )

    @mcp.prompt(
        name="draft_output",
        description="Create an outline for a Blog post, GitHub README, or Local note based on the active or specified task.",
    )
    def prompt_draft_output(task_id: int | None = None) -> str:
        target_hint = (
            f"Call `search_history` or inspect task #{task_id}"
            if task_id is not None
            else "Call `get_focus` to inspect the active task"
        )
        return (
            f"1. {target_hint} along with its DoD items, output_target, and notes.\n"
            "2. Generate a crisp, practical outline tailored to the task's output_target (Blog article, GitHub README, or concise Local study note).\n"
            "3. Highlight concrete code snippets, diagrams, or verification commands that match the DoD items."
        )

    return mcp


def run_mcp_server(db_path: Path | str | None = None) -> None:
    """Run the OneSlot MCP server over stdio."""
    repo = OneSlotRepository(db_path=db_path)
    server = create_mcp_server(repo=repo)
    server.run(transport="stdio")
