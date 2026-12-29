from __future__ import annotations

import argparse
import sys
from pathlib import Path

from oneslot.repository import OneSlotRepository, default_db_path


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="oneslot",
        description="OneSlot — Strict Single-Focus Learning TODO TUI & MCP Server",
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=None,
        help="Path to SQLite database file (default: OS user data dir or ONESLOT_DB_PATH)",
    )
    parser.add_argument(
        "--seed",
        action="store_true",
        help="Seed sample SE learning tasks if the database is empty",
    )
    subparsers = parser.add_subparsers(dest="command")

    mcp_parser = subparsers.add_parser(
        "mcp",
        help="Start the OneSlot MCP server (stdio transport)",
    )
    mcp_parser.add_argument(
        "--db",
        type=Path,
        default=None,
        dest="mcp_db",
        help="Path to SQLite database file",
    )

    subparsers.add_parser(
        "db-path",
        help="Print the resolved SQLite database file path",
    )
    return parser


def main(argv: list[str] | None = None) -> None:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "db-path":
        resolved = args.db if args.db is not None else default_db_path()
        print(resolved)
        return

    if args.command == "mcp":
        from oneslot.mcp_server import run_mcp_server

        db_path = args.mcp_db if args.mcp_db is not None else args.db
        run_mcp_server(db_path=db_path)
        return

    from oneslot.app import OneSlotApp

    repo = OneSlotRepository(db_path=args.db)
    if args.seed:
        repo.seed_sample_data()

    app = OneSlotApp(repo=repo)
    app.run()


if __name__ == "__main__":
    main(sys.argv[1:])
