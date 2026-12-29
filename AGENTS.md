# AGENTS.md

Guidance for AI agents working on the **OneSlot** repository.

## Project Overview
OneSlot is a strict single-focus learning TODO application for software engineering study, providing:
- A Google Material Design 3–inspired TUI (`oneslot`, built with `Textual`)
- An MCP server (`oneslot mcp`, built with `mcp` v2 `MCPServer` over stdio)
- Shared SQLite (WAL) persistence so TUI and MCP stay synchronized in real time

## Non-Negotiable Domain Rules (Invariants)
Never relax or bypass these rules in either the TUI or MCP layers:
1. **Single Focus Slot**: At most 1 task may have `status = 'focus'` at any time (enforced via SQLite partial unique index `idx_single_focus` and `SlotOccupiedError`).
2. **UP NEXT Capacity (3/3)**: At most `MAX_QUEUE_SIZE = 3` tasks may have `status = 'queued'` (`QueueFullError`).
3. **Strict DoD Gate**: Completing the active focus task requires every Definition of Done item to be checked (`DoDIncompleteError`).
4. **Output Targets**: Allowed `output_target` values are strictly `'Blog'`, `'GitHub'`, and `'Local'`.
5. **Immutable History**: Tasks with `status IN ('done', 'dropped')` are permanently read-only—no edits, no DoD changes, no deletions (`ImmutableTaskError`).
6. **Required Drop Reason**: Dropping a focus or queued task requires a non-empty reason and records the task permanently in History.
7. **Revision Tracking**: Every SQLite write must increment `meta.revision` so an open TUI automatically reloads external MCP changes.

## Repository Layout
- `src/oneslot/models.py` — Dataclasses (`Task`, `DoDItem`), constants (`MAX_QUEUE_SIZE`, `OUTPUT_DESTINATIONS`), duration formatting, domain exceptions
- `src/oneslot/repository.py` — SQLite WAL persistence layer (`OneSlotRepository`) enforcing all invariants
- `src/oneslot/mcp_server.py` — `MCPServer` tools, resources (`oneslot://current`, `oneslot://history/recent`), and prompts (`plan_task`, `verify_dod`, `draft_output`)
- `src/oneslot/app.py`, `modals.py`, `themes.py`, `app.tcss` — Textual TUI, dialogs, Google Dark/Light themes
- `src/oneslot/__init__.py`, `__main__.py` — CLI entrypoint (`oneslot`, `oneslot mcp`, `oneslot db-path`)
- `tests/` — Pytest suites covering repository invariants, MCP protocol tools/resources/prompts, and Textual headless UI interactions

## Development Commands
```powershell
# Run full test suite
uv run pytest -v

# Launch TUI (add --seed to populate sample tasks on an empty DB)
uv run oneslot

# Launch MCP server (stdio)
uv run oneslot mcp

# Check resolved DB path
uv run oneslot db-path
```

## Notes for Changes
- Keep all UI chrome labels in clean English.
- Preserve both `google-dark` and `google-light` theme legibility (avoid hardcoded `white`/`black` text in Rich markup).
- Never write anything to `stdout` in `oneslot mcp` mode; `stdout` is exclusively reserved for MCP JSON-RPC framing.
- When adding or modifying business rules, enforce them in `OneSlotRepository` first, then expose them cleanly in both TUI and MCP (converting `OneSlotError` to `ToolError` in MCP tools).
