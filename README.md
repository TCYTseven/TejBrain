# TejBrain

Personal long-term memory and session context for AI agents, running on your own
Supabase project.

- **Memory**: `remember` text, `recall` it later by meaning or keywords, `forget` it.
- **Context**: keep a running log per session and pull back "relevant memories + recent
  session messages" as one prompt-ready block.
- **No tracking.** No telemetry, analytics or third-party AI calls. Embeddings are computed
  inside Supabase Edge Functions with the built-in `gte-small` model.

## How it works

```
Python client / CLI / MCP server
            │  HTTPS + x-tejbrain-key
            ▼
Supabase Edge Function `tejbrain`  ──  gte-small embeddings (built in)
            │  service role
            ▼
Postgres + pgvector
  memories          chunks, 384-d embeddings (HNSW), full-text index
  context_messages  per-session message log
  recall_memories() hybrid search: vector + full text, fused with RRF
```

Tables have Row Level Security on and no grants for `anon`/`authenticated`, so the public
Supabase keys can't read anything. Only the Edge Function (service role) touches data, and
callers authenticate with your TejBrain API key.

## Install

```bash
pip install "tejbrain[mcp] @ git+https://github.com/TCYTseven/TejBrain"
# or, for development
uv venv && uv pip install -e ".[dev]"
```

Configure (env vars, or `~/.config/tejbrain/env`):

```bash
TEJBRAIN_URL=https://osimlafuyozgkawlykgc.supabase.co/functions/v1/tejbrain
TEJBRAIN_API_KEY=tb_...
TEJBRAIN_DATASET=main        # optional default dataset
```

## Use

### Python

```python
from tejbrain import TejBrain

with TejBrain() as brain:
    brain.remember("I prefer pnpm over npm", dataset="prefs", metadata={"source": "chat"})
    brain.recall("which package manager do I like?")
    brain.add_message("sess-1", "We're migrating the auth service today.")
    print(brain.context("what are we working on?", session_id="sess-1")["prompt"])
    brain.forget(dataset="prefs")
```

`AsyncTejBrain` has the same methods for `asyncio` code.

### CLI

```bash
tejbrain remember "Deploys go out on Tuesdays" -d team
cat notes.md | tejbrain remember - -d notes
tejbrain recall "when do we deploy?"
tejbrain note sess-1 "Working on the billing bug"
tejbrain context "billing" -s sess-1
tejbrain list | datasets | sessions | history sess-1 | clear sess-1
tejbrain forget --id <uuid> | --source-id <uuid> | --dataset team
```

### MCP (Claude Code, Cursor, etc.)

```bash
claude mcp add tejbrain -- uvx --from "git+https://github.com/TCYTseven/TejBrain[mcp]" tejbrain-mcp
```

Tools: `remember`, `recall`, `forget`, `list_memories`, `add_context`, `get_context`.

## HTTP API

All routes take/return JSON and need `x-tejbrain-key: <key>` (or `Authorization: Bearer <key>`),
except `GET /health`.

| Route | Body / query |
| --- | --- |
| `POST /remember` | `{content, dataset?, metadata?, chunk_size?}` |
| `POST /recall` | `{query, dataset?, top_k?, min_similarity?}` (default similarity floor 0.75) |
| `POST /forget` | `{id}` or `{source_id}` or `{dataset}` |
| `GET /memories` | `?dataset=&limit=&offset=` |
| `GET /datasets` | |
| `POST /context/messages` | `{session_id, content, role?, metadata?}` |
| `GET /context/messages` | `?session_id=&limit=` |
| `DELETE /context/messages` | `?session_id=` |
| `GET /context/sessions` | |
| `POST /context` | `{query, session_id?, dataset?, top_k?, history?}` → `{memories, messages, prompt}` |

## Deploying changes to Supabase

```bash
supabase link --project-ref osimlafuyozgkawlykgc
supabase db push                                   # schema in supabase/migrations
supabase functions deploy tejbrain --use-api --no-verify-jwt
supabase secrets set TEJBRAIN_API_KEY=tb_$(openssl rand -hex 24)   # rotate the key
```

## Tests

```bash
pytest                       # unit tests, offline
TEJBRAIN_LIVE=1 pytest       # plus a round trip against the deployed function
```

## License

Apache-2.0
