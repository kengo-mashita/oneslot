from __future__ import annotations

import json
from pathlib import Path

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from oneslot.mcp_server import create_mcp_server
from oneslot.repository import OneSlotRepository


@pytest.mark.asyncio
async def test_mcp_tools_resources_and_prompts_full_flow(tmp_path: Path) -> None:
    repo = OneSlotRepository(tmp_path / "mcp.db")
    server = create_mcp_server(repo=repo)

    tools = await server.list_tools()
    tool_names = {t.name for t in tools}
    assert {
        "get_status",
        "get_focus",
        "list_queue",
        "add_task",
        "update_task",
        "reorder_queue",
        "start_task",
        "check_dod",
        "toggle_timer",
        "complete_focus",
        "drop_task",
        "search_history",
    }.issubset(tool_names)

    # Add a focus task via MCP
    add_res = await server.call_tool(
        "add_task",
        {
            "title": "Understand MCP stdio transport",
            "output_target": "Blog",
            "dods": ["Explain JSON-RPC framing", "Test with MCPServer"],
            "start_now": True,
        },
    )
    assert add_res.structured_content is not None
    focus_task = add_res.structured_content["task"]
    assert focus_task["status"] == "focus"
    assert focus_task["output_target"] == "Blog"
    dod_ids = [d["id"] for d in focus_task["dods"]]

    # Check both DoDs via MCP
    await server.call_tool("check_dod", {"dod_id": dod_ids[0], "done": True})
    await server.call_tool("check_dod", {"dod_id": dod_ids[1], "done": True})

    # Complete via MCP
    complete_res = await server.call_tool(
        "complete_focus",
        {
            "output_url": "https://blog.example.com/mcp-stdio",
            "memo": "Clean separation between TUI and MCP via SQLite WAL.",
        },
    )
    assert complete_res.structured_content is not None
    assert complete_res.structured_content["task"]["status"] == "done"

    # Search history via MCP
    hist_res = await server.call_tool(
        "search_history",
        {"keyword": "stdio", "status": "done", "output_target": "Blog"},
    )
    assert hist_res.structured_content is not None
    assert hist_res.structured_content["count"] == 1
    assert hist_res.structured_content["tasks"][0]["title"] == "Understand MCP stdio transport"

    # Resources readable
    resources = await server.list_resources()
    uris = {str(r.uri) for r in resources}
    assert "oneslot://current" in uris
    assert "oneslot://history/recent" in uris

    current_contents = await server.read_resource("oneslot://current")
    current_json = json.loads(current_contents[0].content)
    assert current_json["focus"] is None
    assert current_json["queue_max_size"] == 3

    recent_contents = await server.read_resource("oneslot://history/recent")
    recent_json = json.loads(recent_contents[0].content)
    assert recent_json["count"] == 1

    # Prompts available
    prompts = await server.list_prompts()
    prompt_names = {p.name for p in prompts}
    assert {"plan_task", "verify_dod", "draft_output"}.issubset(prompt_names)
    prompt_res = await server.get_prompt("plan_task", {"topic": "HTTP/3"})
    assert "HTTP/3" in str(prompt_res.messages[0].content)


@pytest.mark.asyncio
async def test_mcp_enforces_immutable_history_and_queue_cap(tmp_path: Path) -> None:
    repo = OneSlotRepository(tmp_path / "mcp_rules.db")
    server = create_mcp_server(repo=repo)

    # Queue 3 tasks (max)
    for i in range(1, 4):
        await server.call_tool(
            "add_task",
            {"title": f"Q{i}", "output_target": "Local", "dods": [f"DoD {i}"]},
        )

    # 4th queued task fails with descriptive ToolError
    with pytest.raises(ToolError, match="full"):
        await server.call_tool(
            "add_task",
            {"title": "Q4", "output_target": "Local", "dods": ["DoD 4"]},
        )

    # Drop Q1 and confirm History cannot be edited via MCP
    q1 = repo.list_queue()[0]
    await server.call_tool("drop_task", {"task_id": q1.id, "reason": "Defer"})
    with pytest.raises(ToolError, match="immutable"):
        await server.call_tool("update_task", {"task_id": q1.id, "title": "Edited"})
