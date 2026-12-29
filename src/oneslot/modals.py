from __future__ import annotations

from typing import ClassVar

from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Checkbox, Input, Label, Select, Static, TextArea

from oneslot.models import OUTPUT_DESTINATIONS, Task, format_stopwatch


class AddTaskModal(ModalScreen[dict | None]):
    """Modal dialog for adding a new learning task with Output Target & DoD."""

    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("escape", "cancel", "Cancel"),
    ]

    def __init__(self, slot_is_empty: bool, queue_is_full: bool = False) -> None:
        super().__init__()
        self.slot_is_empty = slot_is_empty
        self.queue_is_full = queue_is_full

    def compose(self) -> ComposeResult:
        with Vertical(id="modal-dialog", classes="modal-card"):
            yield Static("+ New Task", classes="modal-title")
            with VerticalScroll(classes="modal-body"):
                yield Label("Title *", classes="field-label")
                yield Input(
                    placeholder="e.g. Understand HTTP caching (Cache-Control / ETag)",
                    id="input-title",
                )

                yield Label("Output Target *", classes="field-label")
                yield Select(
                    OUTPUT_DESTINATIONS,
                    value="Blog",
                    allow_blank=False,
                    id="select-output",
                )

                yield Label("Planned Output URL / Path (optional)", classes="field-label")
                yield Input(
                    placeholder="e.g. https://zenn.dev/drafts/... or ~/notes/...",
                    id="input-url",
                )

                yield Label("Definition of Done (DoD) * — one item per line", classes="field-label")
                yield TextArea(
                    "",
                    id="textarea-dod",
                    show_line_numbers=False,
                )
                yield Static(
                    "Tip: All DoD items must be checked before completing this task.",
                    classes="field-hint",
                )

                if self.slot_is_empty and self.queue_is_full:
                    yield Static(
                        "UP NEXT is full (3/3). This task will fill the empty focus slot immediately.",
                        classes="field-notice",
                    )
                elif self.slot_is_empty:
                    yield Checkbox(
                        "Start focusing immediately (fill empty slot)",
                        value=True,
                        id="check-start-now",
                    )
                else:
                    yield Static(
                        "Slot is occupied. This task will be added to UP NEXT.",
                        classes="field-notice",
                    )

                yield Static("", id="modal-error", classes="modal-error")

            with Horizontal(classes="modal-actions"):
                yield Button("Cancel (Esc)", id="btn-cancel", variant="default")
                yield Button("Add Task", id="btn-submit", variant="primary")

    def on_mount(self) -> None:
        self.query_one("#input-title", Input).focus()

    def action_cancel(self) -> None:
        self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-cancel":
            self.dismiss(None)
            return
        if event.button.id == "btn-submit":
            self._submit()

    def _submit(self) -> None:
        title = self.query_one("#input-title", Input).value.strip()
        output_val = self.query_one("#select-output", Select).value
        output_target = str(output_val) if output_val is not Select.NULL else "Blog"
        output_url = self.query_one("#input-url", Input).value.strip()
        dod_raw = self.query_one("#textarea-dod", TextArea).text
        dods = [line.strip().lstrip("-*・ ") for line in dod_raw.splitlines() if line.strip()]

        error_label = self.query_one("#modal-error", Static)
        if not title:
            error_label.update("Please enter a task title.")
            self.query_one("#input-title", Input).focus()
            return
        if not dods:
            error_label.update("Please enter at least one Definition of Done item.")
            self.query_one("#textarea-dod", TextArea).focus()
            return

        start_now = False
        if self.slot_is_empty:
            if self.queue_is_full:
                start_now = True
            else:
                start_now = self.query_one("#check-start-now", Checkbox).value

        self.dismiss(
            {
                "title": title,
                "output_target": output_target,
                "output_url": output_url,
                "dods": dods,
                "start_now": start_now,
            }
        )


class EditTaskModal(ModalScreen[dict | None]):
    """Modal dialog for editing an active (focus) or queued task."""

    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("escape", "cancel", "Cancel"),
    ]

    def __init__(self, task: Task) -> None:
        super().__init__()
        self.slot_task = task

    def compose(self) -> ComposeResult:
        scope_label = "NOW FOCUSING" if self.slot_task.status == "focus" else "UP NEXT"
        valid_values = {v for _, v in OUTPUT_DESTINATIONS}
        initial_target = (
            self.slot_task.output_target if self.slot_task.output_target in valid_values else "Blog"
        )
        dod_initial_text = "\n".join(item.text for item in self.slot_task.dods)

        with Vertical(id="modal-dialog", classes="modal-card"):
            yield Static(f"✎ Edit Task ({scope_label})", classes="modal-title")
            with VerticalScroll(classes="modal-body"):
                yield Label("Title *", classes="field-label")
                yield Input(
                    value=self.slot_task.title,
                    placeholder="Enter task title",
                    id="input-edit-title",
                )

                yield Label("Output Target *", classes="field-label")
                yield Select(
                    OUTPUT_DESTINATIONS,
                    value=initial_target,
                    allow_blank=False,
                    id="select-edit-output",
                )

                yield Label("Output URL / Path (optional)", classes="field-label")
                yield Input(
                    value=self.slot_task.output_url,
                    placeholder="e.g. https://zenn.dev/drafts/... or ~/notes/...",
                    id="input-edit-url",
                )

                yield Label("Definition of Done (DoD) * — one item per line", classes="field-label")
                yield TextArea(
                    dod_initial_text,
                    id="textarea-edit-dod",
                    show_line_numbers=False,
                )
                yield Static(
                    "Unchanged DoD items keep their current checked state.",
                    classes="field-hint",
                )
                yield Static("", id="modal-error", classes="modal-error")

            with Horizontal(classes="modal-actions"):
                yield Button("Cancel (Esc)", id="btn-cancel", variant="default")
                yield Button("Save Changes", id="btn-edit-save", variant="primary")

    def on_mount(self) -> None:
        self.query_one("#input-edit-title", Input).focus()

    def action_cancel(self) -> None:
        self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-cancel":
            self.dismiss(None)
            return
        if event.button.id == "btn-edit-save":
            self._submit()

    def _submit(self) -> None:
        title = self.query_one("#input-edit-title", Input).value.strip()
        output_val = self.query_one("#select-edit-output", Select).value
        output_target = (
            str(output_val) if output_val is not Select.NULL else self.slot_task.output_target
        )
        output_url = self.query_one("#input-edit-url", Input).value.strip()
        dod_raw = self.query_one("#textarea-edit-dod", TextArea).text
        dods = [line.strip().lstrip("-*・ ") for line in dod_raw.splitlines() if line.strip()]

        error_label = self.query_one("#modal-error", Static)
        if not title:
            error_label.update("Please enter a task title.")
            self.query_one("#input-edit-title", Input).focus()
            return
        if not dods:
            error_label.update("Please enter at least one Definition of Done item.")
            self.query_one("#textarea-edit-dod", TextArea).focus()
            return

        self.dismiss(
            {
                "title": title,
                "output_target": output_target,
                "output_url": output_url,
                "dods": dods,
            }
        )


class CompleteTaskModal(ModalScreen[dict | None]):
    """Modal dialog for completing the active slot task and recording output/memo."""

    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("escape", "cancel", "Cancel"),
    ]

    def __init__(self, task: Task) -> None:
        super().__init__()
        self.slot_task = task

    def compose(self) -> ComposeResult:
        with Vertical(id="modal-dialog", classes="modal-card"):
            yield Static("✓ Complete Task", classes="modal-title")
            with VerticalScroll(classes="modal-body"):
                yield Static(
                    f"[bold]{self.slot_task.title}[/bold]\n"
                    f"Duration: [#4285F4]{format_stopwatch(self.slot_task.current_elapsed_seconds())}[/#4285F4]  "
                    f"•  DoD: [#34A853 bold]{self.slot_task.dod_done_count}/{self.slot_task.dod_total_count} (ALL DONE)[/#34A853 bold]",
                    classes="complete-summary",
                )
                yield Static(
                    "🔒 Once recorded, History entries are immutable (read-only).",
                    classes="field-notice",
                )

                yield Label("Output Target", classes="field-label")
                valid_values = {v for _, v in OUTPUT_DESTINATIONS}
                initial_target = (
                    self.slot_task.output_target
                    if self.slot_task.output_target in valid_values
                    else "Other"
                )
                yield Select(
                    OUTPUT_DESTINATIONS,
                    value=initial_target,
                    allow_blank=False,
                    id="select-complete-output",
                )

                yield Label("Output URL / Path", classes="field-label")
                yield Input(
                    value=self.slot_task.output_url,
                    placeholder="e.g. https://zenn.dev/... or ~/notes/...",
                    id="input-complete-url",
                )

                yield Label("Learning Notes", classes="field-label")
                yield TextArea(
                    self.slot_task.memo,
                    id="textarea-complete-memo",
                    show_line_numbers=False,
                )

            with Horizontal(classes="modal-actions"):
                yield Button("Back (Esc)", id="btn-cancel", variant="default")
                yield Button("Confirm Complete", id="btn-complete-confirm", variant="success")

    def on_mount(self) -> None:
        self.query_one("#input-complete-url", Input).focus()

    def action_cancel(self) -> None:
        self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-cancel":
            self.dismiss(None)
            return
        if event.button.id == "btn-complete-confirm":
            output_val = self.query_one("#select-complete-output", Select).value
            output_target = (
                str(output_val) if output_val is not Select.NULL else self.slot_task.output_target
            )
            output_url = self.query_one("#input-complete-url", Input).value.strip()
            memo = self.query_one("#textarea-complete-memo", TextArea).text.strip()
            self.dismiss(
                {
                    "output_target": output_target,
                    "output_url": output_url,
                    "memo": memo,
                }
            )


class DropTaskModal(ModalScreen[str | None]):
    """Modal dialog for dropping (withdrawing) a focus or queued task into History."""

    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("escape", "cancel", "Cancel"),
    ]

    def __init__(self, task: Task) -> None:
        super().__init__()
        self.slot_task = task

    def compose(self) -> ComposeResult:
        is_focus = self.slot_task.status == "focus"
        scope_text = "NOW FOCUSING" if is_focus else "UP NEXT"
        extra = (
            f"Duration: [#4285F4]{format_stopwatch(self.slot_task.current_elapsed_seconds())}[/#4285F4]  "
            f"•  DoD: {self.slot_task.dod_done_count}/{self.slot_task.dod_total_count}\n"
            if is_focus
            else ""
        )
        with Vertical(id="modal-dialog-small", classes="modal-card"):
            yield Static(f"✕ Drop Task — {scope_text}", classes="modal-title-danger")
            with Vertical(classes="modal-body"):
                yield Static(
                    f"Target: [bold]{self.slot_task.title}[/bold]\n"
                    f"{extra}"
                    "Dropped tasks are permanently recorded in [bold]History (read-only)[/bold].",
                    classes="complete-summary",
                )
                yield Label("Drop Reason * (required)", classes="field-label")
                yield Input(
                    value="",
                    placeholder="e.g. Scope too large — need to split into smaller tasks",
                    id="input-drop-reason",
                )
                yield Static("", id="modal-error", classes="modal-error")
            with Horizontal(classes="modal-actions"):
                yield Button("Cancel (Esc)", id="btn-cancel", variant="default")
                yield Button("Confirm Drop", id="btn-drop-confirm", variant="error")

    def on_mount(self) -> None:
        self.query_one("#input-drop-reason", Input).focus()

    def action_cancel(self) -> None:
        self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-cancel":
            self.dismiss(None)
            return
        if event.button.id == "btn-drop-confirm":
            reason = self.query_one("#input-drop-reason", Input).value.strip()
            if not reason:
                self.query_one("#modal-error", Static).update("Please enter a drop reason.")
                self.query_one("#input-drop-reason", Input).focus()
                return
            self.dismiss(reason)
