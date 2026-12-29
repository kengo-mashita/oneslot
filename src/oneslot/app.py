from __future__ import annotations

from datetime import datetime
from typing import ClassVar

from textual.app import App, ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import (
    Button,
    DataTable,
    Footer,
    Input,
    Label,
    ListItem,
    ListView,
    ProgressBar,
    Select,
    SelectionList,
    Static,
    TabbedContent,
    TabPane,
)
from textual.widgets.selection_list import Selection

from oneslot.modals import AddTaskModal, CompleteTaskModal, DropTaskModal, EditTaskModal
from oneslot.models import (
    MAX_QUEUE_SIZE,
    OUTPUT_DESTINATIONS,
    OneSlotError,
    Task,
    format_compact_duration,
    format_stopwatch,
)
from oneslot.repository import OneSlotRepository
from oneslot.themes import GOOGLE_DARK_THEME, GOOGLE_LIGHT_THEME

ALL_FILTER = "__ALL__"


class QueueTaskItem(ListItem):
    """List item displaying a queued task."""

    def __init__(self, task: Task, index: int) -> None:
        super().__init__()
        self.task_id = task.id
        self.slot_task = task
        self.index = index

    def compose(self) -> ComposeResult:
        dod_count = self.slot_task.dod_total_count
        dod_info = f"{dod_count} DoD" if dod_count == 1 else f"{dod_count} DoDs"
        yield Static(
            f"[bold]{self.index}.[/bold] {self.slot_task.title}\n"
            f"   [#4285F4]Output: {self.slot_task.output_target}[/#4285F4]  "
            f"[dim]• {dod_info}[/dim]"
        )


class OneSlotApp(App[None]):
    """Strict Single-Focus Learning TODO TUI backed by SQLite (WAL)."""

    CSS_PATH = "app.tcss"
    TITLE = "OneSlot"
    SUB_TITLE = "Single-Focus Learning Workspace"

    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("1", "switch_tab('tab-focus')", "Focus"),
        Binding("2", "switch_tab('tab-history')", "History"),
        Binding("a", "add_task", "Add"),
        Binding("e", "edit_task", "Edit"),
        Binding("t", "toggle_timer", "Timer"),
        Binding("c", "complete_task", "Complete"),
        Binding("d", "drop_task", "Drop"),
        Binding("s", "start_selected_queued", "Start"),
        Binding("shift+up", "move_queue_up", "Up", show=False),
        Binding("shift+down", "move_queue_down", "Down", show=False),
        Binding("K", "move_queue_up", "Move Up", show=False),
        Binding("J", "move_queue_down", "Move Down", show=False),
        Binding("m", "toggle_theme", "Theme"),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self, repo: OneSlotRepository | None = None) -> None:
        super().__init__()
        self.register_theme(GOOGLE_DARK_THEME)
        self.register_theme(GOOGLE_LIGHT_THEME)
        self.theme = GOOGLE_DARK_THEME.name

        self.repo = repo or OneSlotRepository()
        self._focus_cache: Task | None = None
        self._queue_cache: list[Task] = []
        self._filtered_history: list[Task] = []
        self._last_revision: int = -1
        self._suppress_dod_events: bool = False

    def compose(self) -> ComposeResult:
        today_str = datetime.now().strftime("%Y-%m-%d")
        with Horizontal(id="app-bar"):
            yield Static(
                "[#4285F4]●[/#4285F4][#EA4335]●[/#EA4335][#FBBC04]●[/#FBBC04][#34A853]●[/#34A853]"
                "  [bold]OneSlot[/bold]",
                id="brand-mark",
            )
            yield Static("Single-Focus Learning Workspace", id="brand-sub")
            yield Static(f"{today_str}  •  ☾ Dark (m)", id="topbar-right")
        with TabbedContent(initial="tab-focus", id="main-tabs"):
            with TabPane("1: Focus", id="tab-focus"):
                with Vertical(id="focus-root"):
                    with Vertical(id="slot-card"):
                        # Active task view
                        with Vertical(id="active-slot-box"):
                            with Horizontal(id="slot-header"):
                                yield Static("★ NOW FOCUSING", id="slot-badge")
                                yield Static("Output: Blog", id="slot-output-badge")
                                yield Static("⏱ 00:00:00  [PAUSED]", id="slot-timer")
                            yield Static("", id="slot-title")
                            yield Static("", id="slot-url")
                            with Horizontal(id="dod-header"):
                                yield Static("Definition of Done [0/0]", id="dod-label")
                                yield ProgressBar(
                                    total=1,
                                    show_eta=False,
                                    show_percentage=True,
                                    id="dod-progress",
                                )
                            yield SelectionList[int](id="dod-list")
                            with Horizontal(id="slot-actions"):
                                yield Button(
                                    "▶ Start (t)",
                                    id="btn-timer",
                                    variant="primary",
                                )
                                yield Button(
                                    "✓ Complete (c)",
                                    id="btn-complete",
                                    variant="default",
                                )
                                yield Button(
                                    "✎ Edit (e)",
                                    id="btn-edit-focus",
                                    variant="default",
                                )
                                yield Button(
                                    "✕ Drop (d)",
                                    id="btn-drop-focus",
                                    variant="error",
                                )

                        # Empty slot view
                        with Vertical(id="empty-slot-box"):
                            yield Static(
                                "Slot is empty — choose one task to focus on",
                                id="empty-slot-title",
                            )
                            yield Static(
                                "Once started, close the task with Complete or Drop to record it in History.",
                                id="empty-slot-hint",
                            )
                            with Horizontal(id="empty-slot-actions"):
                                yield Button(
                                    "+ New Task (a)",
                                    id="btn-empty-add",
                                    variant="primary",
                                )
                                yield Button(
                                    "▶ Start Next (s)",
                                    id="btn-empty-start",
                                    variant="success",
                                )

                    with Horizontal(id="focus-bottom"):
                        with Vertical(id="queue-panel"):
                            with Horizontal(classes="section-header"):
                                yield Label("UP NEXT", classes="section-title")
                                yield Static("", id="queue-count", classes="section-meta")
                            yield ListView(id="queue-list")
                            yield Static(
                                "No queued tasks. Press [a] to add one.",
                                id="queue-empty",
                            )
                            with Horizontal(id="queue-footer-actions"):
                                yield Button(
                                    "+ Add (a)",
                                    id="btn-queue-add",
                                    variant="default",
                                )
                                yield Button(
                                    "▶ Focus (s)",
                                    id="btn-queue-start",
                                    variant="primary",
                                )
                                yield Button(
                                    "↑",
                                    id="btn-queue-up",
                                    variant="default",
                                )
                                yield Button(
                                    "↓",
                                    id="btn-queue-down",
                                    variant="default",
                                )
                                yield Button(
                                    "✎ Edit (e)",
                                    id="btn-queue-edit",
                                    variant="default",
                                )
                                yield Button(
                                    "✕ Drop (d)",
                                    id="btn-queue-drop",
                                    variant="error",
                                )

                        with Vertical(id="today-panel"):
                            with Horizontal(classes="section-header"):
                                yield Label("CLOSED TODAY", classes="section-title")
                                yield Static("", id="today-summary", classes="section-meta")
                            with VerticalScroll(id="today-done-scroll"):
                                yield Static("", id="today-done-content")

            with TabPane("2: History (Read-only)", id="tab-history"):
                with Vertical(id="history-root"):
                    with Horizontal(id="history-toolbar"):
                        yield Input(
                            placeholder="Search title, notes, drop reason, DoD, URL...",
                            id="history-search",
                        )
                        status_options = [
                            ("All Results", ALL_FILTER),
                            ("✓ Done", "done"),
                            ("✕ Dropped", "dropped"),
                        ]
                        yield Select(
                            status_options,
                            value=ALL_FILTER,
                            allow_blank=False,
                            id="history-filter-status",
                        )
                        output_options = [("All Outputs", ALL_FILTER), *OUTPUT_DESTINATIONS]
                        yield Select(
                            output_options,
                            value=ALL_FILTER,
                            allow_blank=False,
                            id="history-filter-output",
                        )
                        yield Static("", id="history-stats")

                    with Horizontal(id="history-split"):
                        with Vertical(id="history-table-panel"):
                            yield DataTable(id="history-table", cursor_type="row")
                        with Vertical(id="history-detail-panel"):
                            yield Static(
                                "🔒 Log Details (Read-only)",
                                id="history-detail-title",
                            )
                            with VerticalScroll(id="history-detail-scroll"):
                                yield Static("", id="history-detail-body")
        yield Footer()

    def on_mount(self) -> None:
        table = self.query_one("#history-table", DataTable)
        table.add_columns("Closed At", "Result", "Task", "Output", "Time")
        self._refresh_all()
        self.set_interval(1.0, self._tick_loop)
        if self._focus_cache is not None:
            self.query_one("#dod-list", SelectionList).focus()

    # ===== State helpers =====

    def _get_selected_queued_task(self) -> Task | None:
        if not self._queue_cache:
            return None
        queue_list = self.query_one("#queue-list", ListView)
        if queue_list.highlighted_child is not None and isinstance(
            queue_list.highlighted_child, QueueTaskItem
        ):
            tid = queue_list.highlighted_child.task_id
            for t in self._queue_cache:
                if t.id == tid:
                    return t
        return self._queue_cache[0]

    def _is_history_tab_active(self) -> bool:
        return self.query_one("#main-tabs", TabbedContent).active == "tab-history"

    def _resolve_target_task_for_action(self) -> Task | None:
        queue_list = self.query_one("#queue-list", ListView)
        if self.focused is queue_list:
            return self._get_selected_queued_task()
        if self._focus_cache is not None:
            return self._focus_cache
        return self._get_selected_queued_task()

    def _update_topbar(self) -> None:
        today_str = datetime.now().strftime("%Y-%m-%d")
        mode_str = "☾ Dark (m)" if self.theme == GOOGLE_DARK_THEME.name else "☀ Light (m)"
        self.query_one("#topbar-right", Static).update(f"{today_str}  •  {mode_str}")

    # ===== Refresh UI from SQLite =====

    def _refresh_all(self, *, keep_queue_task_id: int | None = None) -> None:
        self._last_revision = self.repo.get_revision()
        self._focus_cache = self.repo.get_focus()
        self._queue_cache = self.repo.list_queue()
        self._update_topbar()
        self._refresh_focus_slot()
        self._refresh_queue(keep_task_id=keep_queue_task_id)
        self._refresh_today_closed()
        self._refresh_history()

    def _refresh_focus_slot(self) -> None:
        task = self._focus_cache
        slot_card = self.query_one("#slot-card", Vertical)
        active_box = self.query_one("#active-slot-box", Vertical)
        empty_box = self.query_one("#empty-slot-box", Vertical)

        if task is None:
            active_box.display = False
            empty_box.display = True
            slot_card.add_class("slot-empty")
            slot_card.remove_class("slot-ready")
            self.query_one("#btn-empty-start", Button).disabled = not bool(self._queue_cache)
            return

        active_box.display = True
        empty_box.display = False
        slot_card.remove_class("slot-empty")
        slot_card.set_class(task.all_dods_done, "slot-ready")

        self.query_one("#slot-output-badge", Static).update(f"Output: {task.output_target}")
        self.query_one("#slot-title", Static).update(task.title)

        url_widget = self.query_one("#slot-url", Static)
        if task.output_url:
            url_widget.update(f"🔗 {task.output_url}")
            url_widget.display = True
        else:
            url_widget.display = False

        self._update_timer_display()
        self._update_dod_progress(task)

        dod_list = self.query_one("#dod-list", SelectionList)
        prev_highlight = dod_list.highlighted
        self._suppress_dod_events = True
        try:
            dod_list.clear_options()
            for item in task.dods:
                dod_list.add_option(Selection(item.text, item.id, item.done))
            if task.dods:
                if prev_highlight is not None and 0 <= prev_highlight < len(task.dods):
                    dod_list.highlighted = prev_highlight
                else:
                    dod_list.highlighted = 0
        finally:
            self._suppress_dod_events = False

    def _update_timer_display(self) -> None:
        task = self._focus_cache
        if task is None:
            return
        timer_label = self.query_one("#slot-timer", Static)
        timer_btn = self.query_one("#btn-timer", Button)
        running = task.is_timer_running
        elapsed = task.current_elapsed_seconds()
        status_text = "RUNNING" if running else "PAUSED"
        timer_label.update(f"⏱ {format_stopwatch(elapsed)}  [{status_text}]")
        timer_label.set_class(running, "running")
        if running:
            timer_btn.label = "⏸ Pause (t)"
            timer_btn.variant = "default"
        else:
            timer_btn.label = "▶ Start (t)"
            timer_btn.variant = "primary"

    def _update_dod_progress(self, task: Task) -> None:
        total = max(1, task.dod_total_count)
        self.query_one("#dod-label", Static).update(
            f"Definition of Done [{task.dod_done_count}/{task.dod_total_count}]"
        )
        bar = self.query_one("#dod-progress", ProgressBar)
        bar.update(total=total, progress=task.dod_done_count)

        slot_card = self.query_one("#slot-card", Vertical)
        slot_card.set_class(task.all_dods_done, "slot-ready")

        complete_btn = self.query_one("#btn-complete", Button)
        if task.all_dods_done:
            complete_btn.label = "✓ Complete (c)"
            complete_btn.variant = "success"
        else:
            remaining = task.dod_total_count - task.dod_done_count
            complete_btn.label = f"✓ Complete ({remaining} left)"
            complete_btn.variant = "default"

    def _refresh_queue(self, *, keep_task_id: int | None = None) -> None:
        queued = self._queue_cache
        count = len(queued)
        if count >= MAX_QUEUE_SIZE:
            count_markup = f"[#EA4335 bold]{count}/{MAX_QUEUE_SIZE} FULL[/#EA4335 bold]"
        else:
            count_markup = f"{count}/{MAX_QUEUE_SIZE}"
        self.query_one("#queue-count", Static).update(count_markup)

        queue_list = self.query_one("#queue-list", ListView)
        empty_msg = self.query_one("#queue-empty", Static)

        queue_list.clear()
        target_index = 0
        if not queued:
            queue_list.display = False
            empty_msg.display = True
        else:
            queue_list.display = True
            empty_msg.display = False
            for idx, task in enumerate(queued, start=1):
                queue_list.append(QueueTaskItem(task, idx))
                if keep_task_id is not None and task.id == keep_task_id:
                    target_index = idx - 1
            queue_list.index = target_index

        has_queue = bool(queued)
        can_reorder = len(queued) >= 2
        cannot_add = (self._focus_cache is not None) and (count >= MAX_QUEUE_SIZE)

        self.query_one("#btn-queue-add", Button).disabled = cannot_add
        self.query_one("#btn-queue-start", Button).disabled = (not has_queue) or (
            self._focus_cache is not None
        )
        self.query_one("#btn-queue-up", Button).disabled = not can_reorder
        self.query_one("#btn-queue-down", Button).disabled = not can_reorder
        self.query_one("#btn-queue-edit", Button).disabled = not has_queue
        self.query_one("#btn-queue-drop", Button).disabled = not has_queue

    def _refresh_today_closed(self) -> None:
        closed_today = self.repo.list_closed_today()
        done_count = sum(1 for t in closed_today if t.status == "done")
        dropped_count = sum(1 for t in closed_today if t.status == "dropped")
        total_secs = sum(t.elapsed_seconds for t in closed_today)

        summary_parts = [f"Done {done_count}"]
        if dropped_count:
            summary_parts.append(f"Drop {dropped_count}")
        summary_parts.append(format_compact_duration(total_secs))
        self.query_one("#today-summary", Static).update(" • ".join(summary_parts))

        content = self.query_one("#today-done-content", Static)
        if not closed_today:
            content.update("[dim]No closed tasks today.[/dim]")
            return

        lines: list[str] = []
        for t in closed_today:
            time_part = (t.closed_at or "")[-5:]
            if t.status == "done":
                badge = "[#34A853]✓[/#34A853]"
                suffix = f"[dim]• {format_compact_duration(t.elapsed_seconds)} ({time_part})[/dim]"
            else:
                badge = "[#EA4335]✕[/#EA4335]"
                suffix = f"[#EA4335]Dropped[/#EA4335] [dim]({time_part})[/dim]"
            lines.append(
                f"{badge} [bold]{t.title}[/bold]\n   [#4285F4]{t.output_target}[/#4285F4] {suffix}"
            )
        content.update("\n\n".join(lines))

    def _refresh_history(self) -> None:
        keyword = self.query_one("#history-search", Input).value.strip()
        status_val = self.query_one("#history-filter-status", Select).value
        selected_status = (
            None
            if (status_val is Select.NULL or str(status_val) == ALL_FILTER)
            else str(status_val)
        )
        output_val = self.query_one("#history-filter-output", Select).value
        selected_output = (
            None
            if (output_val is Select.NULL or str(output_val) == ALL_FILTER)
            else str(output_val)
        )

        filtered = self.repo.list_history(
            keyword=keyword,
            status=selected_status,
            output_target=selected_output,
        )
        self._filtered_history = filtered
        done_count = sum(1 for t in filtered if t.status == "done")
        drop_count = sum(1 for t in filtered if t.status == "dropped")
        total_secs = sum(t.elapsed_seconds for t in filtered)
        self.query_one("#history-stats", Static).update(
            f"Done {done_count} / Drop {drop_count}  •  Total {format_compact_duration(total_secs)}"
        )

        table = self.query_one("#history-table", DataTable)
        table.clear()
        for t in filtered:
            status_cell = (
                "[#34A853]✓ Done[/#34A853]"
                if t.status == "done"
                else "[#EA4335]✕ Dropped[/#EA4335]"
            )
            table.add_row(
                t.closed_at or "-",
                status_cell,
                t.title,
                t.output_target,
                format_compact_duration(t.elapsed_seconds),
                key=str(t.id),
            )

        if filtered:
            self._render_history_detail(filtered[0])
        else:
            self.query_one("#history-detail-body", Static).update(
                "[dim]No matching logs found.[/dim]"
            )

    def _render_history_detail(self, task: Task) -> None:
        status_line = (
            "[#34A853 bold]✓ Done[/#34A853 bold]"
            if task.status == "done"
            else "[#EA4335 bold]✕ Dropped[/#EA4335 bold]"
        )
        url_line = task.output_url if task.output_url else "[dim](none)[/dim]"
        dod_lines = "\n".join(
            f"  {'[#34A853][x][/#34A853]' if d.done else '[dim][ ][/dim]'} {d.text}"
            for d in task.dods
        )

        if task.status == "done":
            note_block = (
                f"[#4285F4 bold]Learning Notes[/#4285F4 bold]\n"
                f"{task.memo if task.memo else '[dim](none)[/dim]'}"
            )
        else:
            note_block = (
                f"[#EA4335 bold]Drop Reason[/#EA4335 bold]\n"
                f"{task.drop_reason if task.drop_reason else '[dim](none)[/dim]'}"
            )

        body = (
            f"[bold]{task.title}[/bold]\n\n"
            f"[dim]Result:[/dim] {status_line}\n"
            f"[dim]Closed At:[/dim] {task.closed_at or '-'}\n"
            f"[dim]Duration:[/dim] {format_stopwatch(task.elapsed_seconds)} "
            f"({format_compact_duration(task.elapsed_seconds)})\n"
            f"[dim]Output:[/dim] [#4285F4 bold]{task.output_target}[/#4285F4 bold]\n"
            f"[dim]URL / Path:[/dim] {url_line}\n\n"
            f"[#4285F4 bold]Definition of Done ({task.dod_done_count}/{task.dod_total_count})[/#4285F4 bold]\n"
            f"{dod_lines}\n\n"
            f"{note_block}"
        )
        self.query_one("#history-detail-body", Static).update(body)

    # ===== Live timer & external MCP change sync =====

    def _tick_loop(self) -> None:
        # Detect external writes (e.g. from `oneslot mcp`) when no modal is open
        if len(self.screen_stack) == 1:
            current_rev = self.repo.get_revision()
            if current_rev != self._last_revision:
                selected = self._get_selected_queued_task()
                self._refresh_all(keep_queue_task_id=selected.id if selected else None)
                return

        if self._focus_cache is not None and self._focus_cache.is_timer_running:
            self._update_timer_display()

    # ===== Widget events =====

    def on_selection_list_selected_changed(self, event: SelectionList.SelectedChanged) -> None:
        if self._suppress_dod_events or event.selection_list.id != "dod-list":
            return
        task = self._focus_cache
        if task is None:
            return
        selected_ids = set(event.selection_list.selected)
        try:
            updated = self.repo.sync_focus_dods(task.id, selected_ids)
        except OneSlotError as exc:
            self.notify(str(exc), severity="error")
            self._refresh_all()
            return
        self._last_revision = self.repo.get_revision()
        self._focus_cache = updated
        self._update_dod_progress(updated)
        if updated.all_dods_done:
            self.notify("All DoD items checked! Press [c] to complete.", title="DoD Complete")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        btn_id = event.button.id
        if btn_id == "btn-timer":
            self.action_toggle_timer()
        elif btn_id == "btn-complete":
            self.action_complete_task()
        elif btn_id == "btn-edit-focus":
            if self._focus_cache is not None:
                self._open_edit_modal(self._focus_cache)
        elif btn_id == "btn-drop-focus":
            if self._focus_cache is not None:
                self._open_drop_modal(self._focus_cache)
        elif btn_id in ("btn-empty-add", "btn-queue-add"):
            self.action_add_task()
        elif btn_id in ("btn-empty-start", "btn-queue-start"):
            self.action_start_selected_queued()
        elif btn_id == "btn-queue-up":
            self.action_move_queue_up()
        elif btn_id == "btn-queue-down":
            self.action_move_queue_down()
        elif btn_id == "btn-queue-edit":
            queued_task = self._get_selected_queued_task()
            if queued_task is not None:
                self._open_edit_modal(queued_task)
        elif btn_id == "btn-queue-drop":
            queued_task = self._get_selected_queued_task()
            if queued_task is not None:
                self._open_drop_modal(queued_task)

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if event.list_view.id == "queue-list":
            self.action_start_selected_queued()

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "history-search":
            self._refresh_history()

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id in ("history-filter-output", "history-filter-status"):
            self._refresh_history()

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        if event.data_table.id != "history-table":
            return
        if 0 <= event.cursor_row < len(self._filtered_history):
            self._render_history_detail(self._filtered_history[event.cursor_row])

    # ===== Modal openers =====

    def _open_edit_modal(self, task: Task) -> None:
        if task.status in ("done", "dropped"):
            self.notify("History entries are read-only.", severity="warning")
            return

        def handle_result(result: dict | None) -> None:
            if not result:
                return
            try:
                updated = self.repo.update_task(
                    task.id,
                    title=result["title"],
                    output_target=result["output_target"],
                    output_url=result["output_url"],
                    dods=result["dods"],
                )
            except OneSlotError as exc:
                self.notify(str(exc), severity="error")
                return
            self._refresh_all(keep_queue_task_id=updated.id if updated.status == "queued" else None)
            self.notify(f"Updated: {updated.title}", title="Saved")

        self.push_screen(EditTaskModal(task), handle_result)

    def _open_drop_modal(self, task: Task) -> None:
        if task.status in ("done", "dropped"):
            self.notify("History entries are read-only.", severity="warning")
            return

        was_focus = task.status == "focus"
        was_running = task.is_timer_running
        if was_focus and was_running:
            self._focus_cache = self.repo.toggle_timer(running=False)
            self._last_revision = self.repo.get_revision()
            self._update_timer_display()

        def handle_result(reason: str | None) -> None:
            if reason is None:
                if was_focus and was_running:
                    self._focus_cache = self.repo.toggle_timer(running=True)
                    self._last_revision = self.repo.get_revision()
                    self._update_timer_display()
                return
            try:
                dropped = self.repo.drop_task(task.id, reason)
            except OneSlotError as exc:
                self.notify(str(exc), severity="error")
                return
            self._refresh_all()
            self.notify(
                f"Recorded as dropped in History: {dropped.title}",
                title="Dropped",
                severity="warning",
            )

        self.push_screen(DropTaskModal(task), handle_result)

    # ===== Actions =====

    def action_switch_tab(self, tab_id: str) -> None:
        self.query_one("#main-tabs", TabbedContent).active = tab_id

    def action_toggle_theme(self) -> None:
        if self.theme == GOOGLE_DARK_THEME.name:
            self.theme = GOOGLE_LIGHT_THEME.name
        else:
            self.theme = GOOGLE_DARK_THEME.name
        self._update_topbar()

    def action_toggle_timer(self) -> None:
        if self._focus_cache is None:
            self.notify("No active task in the slot.", severity="warning")
            return
        try:
            self._focus_cache = self.repo.toggle_timer()
            self._last_revision = self.repo.get_revision()
        except OneSlotError as exc:
            self.notify(str(exc), severity="error")
            return
        self._update_timer_display()

    def action_add_task(self) -> None:
        slot_is_empty = self._focus_cache is None
        queue_is_full = len(self._queue_cache) >= MAX_QUEUE_SIZE

        if not slot_is_empty and queue_is_full:
            self.notify(
                f"UP NEXT is full ({MAX_QUEUE_SIZE}/{MAX_QUEUE_SIZE}) and slot is occupied. Complete or drop a task first.",
                title="Queue Full",
                severity="warning",
            )
            return

        def handle_result(result: dict | None) -> None:
            if not result:
                return
            try:
                created = self.repo.add_task(
                    title=result["title"],
                    output_target=result["output_target"],
                    output_url=result["output_url"],
                    dods=result["dods"],
                    start_now=bool(result["start_now"]),
                )
            except OneSlotError as exc:
                self.notify(str(exc), severity="error")
                return

            self._refresh_all(keep_queue_task_id=created.id if created.status == "queued" else None)
            if created.status == "focus":
                self.notify(f"Started focusing: {created.title}", title="Now Focusing")
            else:
                self.notify(f"Added to UP NEXT: {created.title}", title="Queued")

        self.push_screen(
            AddTaskModal(slot_is_empty=slot_is_empty, queue_is_full=queue_is_full),
            handle_result,
        )

    def action_edit_task(self) -> None:
        if self._is_history_tab_active():
            self.notify("History entries are read-only.", severity="warning")
            return
        target = self._resolve_target_task_for_action()
        if target is None:
            self.notify("No editable task available.", severity="warning")
            return
        self._open_edit_modal(target)

    def action_complete_task(self) -> None:
        if self._is_history_tab_active():
            return
        task = self._focus_cache
        if task is None:
            self.notify("No active task to complete.", severity="warning")
            return

        if not task.all_dods_done:
            remaining = task.dod_total_count - task.dod_done_count
            self.notify(
                f"{remaining} DoD item(s) remaining. Complete all DoDs first ([e] Edit or [d] Drop).",
                title="DoD Incomplete",
                severity="warning",
            )
            return

        was_running = task.is_timer_running
        if was_running:
            task = self.repo.toggle_timer(running=False)
            self._focus_cache = task
            self._last_revision = self.repo.get_revision()
            self._update_timer_display()

        def handle_result(result: dict | None) -> None:
            if result is None:
                if was_running:
                    self._focus_cache = self.repo.toggle_timer(running=True)
                    self._last_revision = self.repo.get_revision()
                    self._update_timer_display()
                return
            try:
                completed = self.repo.complete_focus(
                    output_target=result["output_target"],
                    output_url=result["output_url"],
                    memo=result["memo"],
                )
            except OneSlotError as exc:
                self.notify(str(exc), severity="error")
                return
            self._refresh_all()
            self.notify(
                f"Recorded in History (Output: {completed.output_target}).",
                title="Task Completed",
            )

        self.push_screen(CompleteTaskModal(task), handle_result)

    def action_drop_task(self) -> None:
        if self._is_history_tab_active():
            self.notify("History entries are read-only.", severity="warning")
            return
        target = self._resolve_target_task_for_action()
        if target is None:
            self.notify("No task available to drop.", severity="warning")
            return
        self._open_drop_modal(target)

    def action_start_selected_queued(self) -> None:
        if self._is_history_tab_active():
            return
        if self._focus_cache is not None:
            self.notify(
                "One-slot rule: finish the current task with [c] Complete or [d] Drop first.",
                severity="warning",
            )
            return

        selected_task = self._get_selected_queued_task()
        if selected_task is None:
            self.notify("UP NEXT is empty. Press [a] to add a task.", severity="warning")
            return

        try:
            started = self.repo.start_task(selected_task.id)
        except OneSlotError as exc:
            self.notify(str(exc), severity="error")
            return
        self._refresh_all()
        self.notify(f"Started focusing: {started.title}", title="Now Focusing")

    def _move_selected_queue(self, direction: str) -> None:
        if self._is_history_tab_active():
            return
        selected = self._get_selected_queued_task()
        if selected is None:
            return
        if len(self._queue_cache) < 2:
            return
        try:
            self.repo.reorder_queue(selected.id, direction)  # type: ignore[arg-type]
        except OneSlotError as exc:
            self.notify(str(exc), severity="error")
            return
        self._refresh_all(keep_queue_task_id=selected.id)

    def action_move_queue_up(self) -> None:
        self._move_selected_queue("up")

    def action_move_queue_down(self) -> None:
        self._move_selected_queue("down")
