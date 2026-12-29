from __future__ import annotations

from pathlib import Path

import pytest
from textual.widgets import (
    DataTable,
    Input,
    Select,
    SelectionList,
    TabbedContent,
    TextArea,
)

from oneslot.app import OneSlotApp
from oneslot.modals import AddTaskModal, CompleteTaskModal, EditTaskModal
from oneslot.repository import OneSlotRepository


def _seeded_repo(tmp_path: Path) -> OneSlotRepository:
    repo = OneSlotRepository(tmp_path / "ui.db")
    repo.seed_sample_data()
    return repo


@pytest.mark.asyncio
async def test_strict_dod_gate_and_complete_persists(tmp_path: Path) -> None:
    repo = _seeded_repo(tmp_path)
    app = OneSlotApp(repo=repo)
    async with app.run_test(size=(120, 38)) as pilot:
        await pilot.pause()

        focus = repo.get_focus()
        assert focus is not None
        assert focus.dod_done_count == 1
        assert focus.dod_total_count == 3

        # Cannot complete while DoDs remain incomplete
        await pilot.press("c")
        await pilot.pause()
        assert not isinstance(app.screen, CompleteTaskModal)

        # Check remaining two DoDs
        dod_list = app.query_one("#dod-list", SelectionList)
        dod_list.focus()
        await pilot.press("down", "space", "down", "space")
        await pilot.pause()
        assert repo.get_focus().all_dods_done is True

        initial_history = len(repo.list_history())
        await pilot.press("c")
        await pilot.pause()
        assert isinstance(app.screen, CompleteTaskModal)

        app.screen.query_one("#select-complete-output", Select).value = "Blog"
        app.screen.query_one("#input-complete-url", Input).value = "https://zenn.dev/example/tcp"
        app.screen.query_one("#textarea-complete-memo", TextArea).text = "状態遷移図が腹落ちした"
        await pilot.click("#btn-complete-confirm")
        await pilot.pause()

        assert repo.get_focus() is None
        assert len(repo.list_history()) == initial_history + 1


@pytest.mark.asyncio
async def test_queue_limit_three_and_reorder_in_tui(tmp_path: Path) -> None:
    repo = _seeded_repo(tmp_path)
    # Seed has 1 focus + 2 queued; add 3rd queued to hit 3/3 full
    repo.add_task(title="Third Queued", output_target="Local", dods=["DoD 3"])
    app = OneSlotApp(repo=repo)

    async with app.run_test(size=(120, 38)) as pilot:
        await pilot.pause()

        # Slot occupied + UP NEXT 3/3 -> 'a' must NOT open AddTaskModal
        await pilot.press("a")
        await pilot.pause()
        assert not isinstance(app.screen, AddTaskModal)

        # Reorder queue: move top task down using button
        before_ids = [t.id for t in repo.list_queue()]
        await pilot.click("#btn-queue-down")
        await pilot.pause()
        after_ids = [t.id for t in repo.list_queue()]
        assert after_ids == [before_ids[1], before_ids[0], before_ids[2]]

        # Move same selected task back up using Shift+Up
        await pilot.press("shift+up")
        await pilot.pause()
        assert [t.id for t in repo.list_queue()] == before_ids


@pytest.mark.asyncio
async def test_external_mcp_write_auto_syncs_to_tui(tmp_path: Path) -> None:
    db_file = tmp_path / "sync.db"
    repo_tui = OneSlotRepository(db_file)
    repo_tui.seed_sample_data()
    repo_mcp = OneSlotRepository(db_file)

    app = OneSlotApp(repo=repo_tui)
    async with app.run_test(size=(120, 38)) as pilot:
        await pilot.pause()
        assert len(app._queue_cache) == 2

        # External process (MCP server) adds a task to UP NEXT
        repo_mcp.add_task(
            title="Added by AI via MCP",
            output_target="GitHub",
            dods=["Verify live sync"],
        )

        # TUI's periodic tick detects revision bump and refreshes UI automatically
        app._tick_loop()
        await pilot.pause()
        assert len(app._queue_cache) == 3
        assert any(t.title == "Added by AI via MCP" for t in app._queue_cache)


@pytest.mark.asyncio
async def test_edit_drop_readonly_history_and_theme(tmp_path: Path) -> None:
    repo = _seeded_repo(tmp_path)
    app = OneSlotApp(repo=repo)
    async with app.run_test(size=(120, 38)) as pilot:
        await pilot.pause()

        # Edit focus task
        await pilot.press("e")
        await pilot.pause()
        assert isinstance(app.screen, EditTaskModal)
        app.screen.query_one("#input-edit-title", Input).value = "TCP深掘り"
        app.screen.query_one("#select-edit-output", Select).value = "Local"
        await pilot.click("#btn-edit-save")
        await pilot.pause()
        assert repo.get_focus().title == "TCP深掘り"
        assert repo.get_focus().output_target == "Local"

        # Drop focus task -> moves to History
        await pilot.press("d")
        await pilot.pause()
        app.screen.query_one("#input-drop-reason", Input).value = "別テーマを優先"
        await pilot.click("#btn-drop-confirm")
        await pilot.pause()
        assert repo.get_focus() is None

        # Switch to History tab: read-only & filterable
        await pilot.press("2")
        await pilot.pause()
        assert app.query_one("#main-tabs", TabbedContent).active == "tab-history"
        await pilot.press("e")
        await pilot.pause()
        assert not isinstance(app.screen, EditTaskModal)

        table = app.query_one("#history-table", DataTable)
        app.query_one("#history-filter-status", Select).value = "dropped"
        await pilot.pause()
        assert table.row_count == 2  # 1 sample + 1 just dropped

        # Toggle Google Dark / Light theme
        assert app.theme == "google-dark"
        await pilot.press("m")
        await pilot.pause()
        assert app.theme == "google-light"
