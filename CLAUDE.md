# TejBrain

Personal memory + session context on Supabase project `TejBrain` (ref `osimlafuyozgkawlykgc`).

- `supabase/migrations/` — schema (memories, context_messages, recall_memories RPC). Apply with `supabase db push`.
- `supabase/functions/tejbrain/` — the only API. Deploy: `supabase functions deploy tejbrain --use-api --no-verify-jwt`.
- `src/tejbrain/` — Python client (`client.py`), CLI (`cli.py`), MCP server (`mcp_server.py`).
- Tests: `pytest`; live round trip with `TEJBRAIN_LIVE=1 pytest`.
- No telemetry or third-party calls. Keep it that way.
- Supabase tooling: the global `supabase` MCP points at a different project. In this repo use the
  `supabase-tejbrain` MCP (see `.mcp.json`) or the `supabase` CLI linked to `osimlafuyozgkawlykgc`.
