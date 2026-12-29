# OneSlot

English | [日本語](README.ja.md)

[![CI](https://github.com/kengo-mashita/oneslot/actions/workflows/ci.yml/badge.svg)](https://github.com/kengo-mashita/oneslot/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.14+](https://img.shields.io/badge/python-3.14%2B-3776AB.svg)](https://www.python.org/)

Strict single-focus learning TODO TUI & MCP server for software engineering study.

![OneSlot TUI (Google Dark Theme)](docs/screenshot-dark.png)

<details>
<summary>Preview: Google Light Theme (toggle with <code>m</code>)</summary>

![OneSlot TUI (Google Light Theme)](docs/screenshot-light.png)

</details>

## Core Rules
- **One Focus Slot**: Only 1 task can be active at a time (enforced at the SQLite level).
- **UP NEXT Cap (3/3)**: Maximum 3 queued tasks. To add more when full, finish the active slot or drop a queued task.
- **Definition of Done (DoD)**: Every task requires concrete DoD items; all DoDs must be checked before completing.
- **Output Target**: Every learning task specifies `Blog`, `GitHub`, or `Local`.
- **Immutable History**: Completed (`done`) and withdrawn (`dropped`) tasks are permanently read-only across both TUI and MCP.

## Usage

```powershell
# Launch TUI (starts with an empty database on first run)
uv run oneslot

# Launch TUI and seed sample tasks if the database is empty
uv run oneslot --seed

# Show resolved SQLite database path
uv run oneslot db-path

# Launch MCP server (stdio transport)
uv run oneslot mcp
```

> Override database location via `--db <path>` or the `ONESLOT_DB_PATH` environment variable.

## Keybindings
- `1` / `2`: Switch between **Focus** and **History**
- `a`: Add task
- `e`: Edit active or queued task (disabled on History)
- `t`: Start / pause stopwatch
- `c`: Complete active task (requires all DoDs checked)
- `d`: Drop active or queued task (requires reason, moves to History)
- `s`: Start selected UP NEXT task (when slot is empty)
- `Shift+Up` / `Shift+Down` (or `K` / `J`): Reorder UP NEXT queue
- `m`: Toggle Google Dark / Google Light theme
- `q`: Quit

## MCP Client Configuration Example

```json
{
  "mcpServers": {
    "oneslot": {
      "command": "uv",
      "args": ["run", "--directory", "c:/workspaces/oneslot", "oneslot", "mcp"]
    }
  }
}
```

### MCP Capabilities
- **Tools (12)**: `get_status`, `get_focus`, `list_queue`, `add_task`, `update_task`, `reorder_queue`, `start_task`, `check_dod`, `toggle_timer`, `complete_focus`, `drop_task`, `search_history`
- **Resources (2)**: `oneslot://current`, `oneslot://history/recent`
- **Prompts (3)**: `plan_task`, `verify_dod`, `draft_output`
