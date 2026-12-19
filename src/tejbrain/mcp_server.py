"""TejBrain MCP server (stdio). Gives any MCP client remember / recall / forget /
context tools backed by your Supabase project.

    claude mcp add tejbrain -- uvx --from "git+https://github.com/TCYTseven/TejBrain[mcp]" tejbrain-mcp
"""

from __future__ import annotations

import json

try:  # mcp >= 2
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Server

from tejbrain.client import AsyncTejBrain

mcp = _Server("tejbrain")
_brain: AsyncTejBrain | None = None


def brain() -> AsyncTejBrain:
    global _brain
    if _brain is None:
        _brain = AsyncTejBrain()
    return _brain


def _dump(data) -> str:
    return json.dumps(data, indent=2, default=str)


@mcp.tool()
async def remember(content: str, dataset: str | None = None, metadata: dict | None = None) -> str:
    """Save a fact, preference, decision or document to long-term memory.
    Long text is chunked automatically. Identical text is stored once."""
    return _dump(await brain().remember(content, dataset, metadata))


@mcp.tool()
async def recall(query: str, dataset: str | None = None, top_k: int = 8) -> str:
    """Search long-term memory (semantic + keyword). Returns the best matching memories."""
    results = await brain().recall(query, dataset, top_k)
    if not results:
        return "No matching memories."
    return "\n".join(
        f"- ({r['similarity']:.2f}) [{r['dataset']}] {r['content']}  id={r['id']}" for r in results
    )


@mcp.tool()
async def forget(id: str | None = None, source_id: str | None = None,
                 dataset: str | None = None) -> str:
    """Delete memories by memory id, by source_id (all chunks of one item) or a whole dataset."""
    return f"Deleted {await brain().forget(id, source_id, dataset)} memories."


@mcp.tool()
async def list_memories(dataset: str | None = None, limit: int = 20) -> str:
    """List the most recent memories, optionally in one dataset."""
    return _dump((await brain().memories(dataset, limit))["memories"])


@mcp.tool()
async def add_context(session_id: str, content: str, role: str = "note") -> str:
    """Append a message or note to a session's short-term context."""
    await brain().add_message(session_id, content, role)
    return "Saved to session context."


@mcp.tool()
async def get_context(query: str, session_id: str | None = None,
                      dataset: str | None = None, top_k: int = 6) -> str:
    """Build context for a task: relevant memories plus the session's recent messages."""
    ctx = await brain().context(query, session_id, dataset, top_k)
    return ctx["prompt"] or "No relevant context found."


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
