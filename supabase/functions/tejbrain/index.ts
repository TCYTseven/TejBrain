// TejBrain API — one Edge Function for memory and context.
//
// Routes (all JSON, all require the TejBrain API key):
//   GET    /health
//   POST   /remember            {content, dataset?, metadata?, chunk_size?}
//   POST   /recall              {query, dataset?, top_k?, min_similarity?}
//   POST   /forget              {id? | source_id? | dataset?}
//   GET    /memories            ?dataset=&limit=&offset=
//   GET    /datasets
//   POST   /context/messages    {session_id, role?, content, metadata?}
//   GET    /context/messages    ?session_id=&limit=
//   DELETE /context/messages    ?session_id=
//   GET    /context/sessions
//   POST   /context             {query, session_id?, dataset?, top_k?, history?}
//
// Embeddings come from the Edge Runtime's built-in gte-small model (384 dims),
// so no third-party AI key is needed and nothing leaves Supabase.

import { createClient } from "npm:@supabase/supabase-js@2";
import { chunkText, sha256 } from "./text.ts";

const SUPABASE_URL = Deno.env.get("SUPABASE_URL")!;
const SERVICE_KEY = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY") ?? secretKeyFromEnv();
const API_KEY = Deno.env.get("TEJBRAIN_API_KEY") ?? "";

const db = createClient(SUPABASE_URL, SERVICE_KEY, {
  auth: { persistSession: false, autoRefreshToken: false },
});

// deno-lint-ignore no-explicit-any
const embedder = new (globalThis as any).Supabase.ai.Session("gte-small");

const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, x-tejbrain-key, content-type",
  "Access-Control-Allow-Methods": "GET, POST, DELETE, OPTIONS",
};

function secretKeyFromEnv(): string {
  try {
    const keys = JSON.parse(Deno.env.get("SUPABASE_SECRET_KEYS") ?? "{}");
    return keys.default ?? Object.values(keys)[0] ?? "";
  } catch {
    return "";
  }
}

class HttpError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { ...CORS, "Content-Type": "application/json" },
  });
}

function timingSafeEqual(a: string, b: string): boolean {
  const ea = new TextEncoder().encode(a);
  const eb = new TextEncoder().encode(b);
  let diff = ea.length ^ eb.length;
  for (let i = 0; i < Math.max(ea.length, eb.length); i++) diff |= (ea[i] ?? 0) ^ (eb[i] ?? 0);
  return diff === 0;
}

function authorize(req: Request) {
  if (!API_KEY) throw new HttpError(500, "TEJBRAIN_API_KEY is not set on the function");
  const header = req.headers.get("x-tejbrain-key") ??
    req.headers.get("authorization")?.replace(/^Bearer\s+/i, "") ?? "";
  if (!timingSafeEqual(header, API_KEY)) throw new HttpError(401, "invalid API key");
}

async function embed(text: string): Promise<number[]> {
  const out = await embedder.run(text, { mean_pool: true, normalize: true });
  return Array.from(out as ArrayLike<number>);
}

function str(v: unknown, name: string, { required = false, max = 200 } = {}): string | undefined {
  if (v === undefined || v === null || v === "") {
    if (required) throw new HttpError(400, `${name} is required`);
    return undefined;
  }
  if (typeof v !== "string") throw new HttpError(400, `${name} must be a string`);
  const s = v.trim();
  if (s.length > max) throw new HttpError(400, `${name} is longer than ${max} characters`);
  return s;
}

function int(v: unknown, fallback: number, min: number, max: number): number {
  const n = Number(v ?? fallback);
  if (!Number.isFinite(n)) return fallback;
  return Math.min(max, Math.max(min, Math.trunc(n)));
}

function check<T>(res: { data: T; error: { message: string } | null }): T {
  if (res.error) throw new HttpError(500, res.error.message);
  return res.data;
}

// ---------------------------------------------------------------- memory ---

async function remember(body: Record<string, unknown>) {
  const content = str(body.content, "content", { required: true, max: 1_000_000 })!;
  const dataset = str(body.dataset, "dataset") ?? "main";
  const metadata = (body.metadata && typeof body.metadata === "object") ? body.metadata : {};
  const chunks = chunkText(content, int(body.chunk_size, 1200, 200, 4000));
  const sourceId = crypto.randomUUID();

  const rows = [];
  for (let i = 0; i < chunks.length; i++) {
    rows.push({
      source_id: sourceId,
      dataset,
      chunk_index: i,
      content: chunks[i],
      content_hash: await sha256(chunks[i]),
      metadata,
      embedding: JSON.stringify(await embed(chunks[i])),
    });
  }

  // Identical text in the same dataset is stored once; re-remembering it just
  // refreshes metadata.
  const saved = check(
    await db.from("memories")
      .upsert(rows, { onConflict: "dataset,content_hash" })
      .select("id, source_id, chunk_index"),
  ) as { id: string; source_id: string }[];

  return {
    dataset,
    source_id: saved[0]?.source_id ?? sourceId,
    chunks: saved.length,
    ids: saved.map((r) => r.id),
  };
}

async function recallRows(query: string, dataset: string | undefined, topK: number, minSim: number) {
  const rows = check(
    await db.rpc("recall_memories", {
      query_embedding: JSON.stringify(await embed(query)),
      query_text: query,
      match_count: topK,
      filter_dataset: dataset ?? null,
      min_similarity: minSim,
    }),
  ) as { id: string }[];
  if (rows.length) await db.rpc("mark_recalled", { ids: rows.map((r) => r.id) });
  return rows;
}

async function recall(body: Record<string, unknown>) {
  const query = str(body.query, "query", { required: true, max: 8000 })!;
  const results = await recallRows(
    query,
    str(body.dataset, "dataset"),
    int(body.top_k, 8, 1, 50),
    Number(body.min_similarity ?? 0.75),
  );
  return { query, results };
}

async function forget(body: Record<string, unknown>) {
  const id = str(body.id, "id");
  const sourceId = str(body.source_id, "source_id");
  const dataset = str(body.dataset, "dataset");
  if (!id && !sourceId && !dataset) {
    throw new HttpError(400, "pass one of id, source_id or dataset");
  }
  let q = db.from("memories").delete();
  if (id) q = q.eq("id", id);
  if (sourceId) q = q.eq("source_id", sourceId);
  if (dataset) q = q.eq("dataset", dataset);
  const deleted = check(await q.select("id")) as unknown[];
  return { deleted: deleted.length };
}

async function listMemories(url: URL) {
  let q = db.from("memories")
    .select("id, source_id, dataset, chunk_index, content, metadata, created_at, recall_count", {
      count: "exact",
    })
    .order("created_at", { ascending: false });
  const dataset = url.searchParams.get("dataset");
  if (dataset) q = q.eq("dataset", dataset);
  const limit = int(url.searchParams.get("limit"), 50, 1, 500);
  const offset = int(url.searchParams.get("offset"), 0, 0, 1_000_000);
  const res = await q.range(offset, offset + limit - 1);
  return { total: res.count ?? 0, memories: check(res) };
}

// --------------------------------------------------------------- context ---

async function addMessage(body: Record<string, unknown>) {
  const row = {
    session_id: str(body.session_id, "session_id", { required: true })!,
    role: str(body.role, "role") ?? "user",
    content: str(body.content, "content", { required: true, max: 200_000 })!,
    metadata: (body.metadata && typeof body.metadata === "object") ? body.metadata : {},
  };
  return check(await db.from("context_messages").insert(row).select().single());
}

async function history(sessionId: string, limit: number) {
  const rows = check(
    await db.from("context_messages")
      .select("id, role, content, metadata, created_at")
      .eq("session_id", sessionId)
      .order("id", { ascending: false })
      .limit(limit),
  ) as unknown[];
  return rows.reverse();
}

async function buildContext(body: Record<string, unknown>) {
  const query = str(body.query, "query", { required: true, max: 8000 })!;
  const sessionId = str(body.session_id, "session_id");
  const [memories, messages] = await Promise.all([
    recallRows(query, str(body.dataset, "dataset"), int(body.top_k, 6, 1, 50), Number(body.min_similarity ?? 0.75)),
    sessionId ? history(sessionId, int(body.history, 20, 0, 200)) : Promise.resolve([]),
  ]);

  const parts: string[] = [];
  if (memories.length) {
    parts.push("## Relevant memories");
    for (const m of memories as { content: string; dataset: string }[]) {
      parts.push(`- [${m.dataset}] ${m.content.replace(/\s+/g, " ").trim()}`);
    }
  }
  if (messages.length) {
    parts.push("", "## Recent session context");
    for (const m of messages as { role: string; content: string }[]) {
      parts.push(`${m.role}: ${m.content}`);
    }
  }
  return { query, session_id: sessionId ?? null, memories, messages, prompt: parts.join("\n").trim() };
}

// ---------------------------------------------------------------- router ---

async function route(req: Request): Promise<Response> {
  const url = new URL(req.url);
  const path = url.pathname.replace(/^.*?\/tejbrain/, "").replace(/\/+$/, "") || "/";
  const method = req.method;

  if (method === "OPTIONS") return new Response("ok", { headers: CORS });
  if (method === "GET" && path === "/health") return json({ ok: true, service: "tejbrain" });

  authorize(req);
  const body = method === "POST"
    ? await req.json().catch(() => { throw new HttpError(400, "body must be JSON"); })
    : {};

  switch (`${method} ${path}`) {
    case "POST /remember": return json(await remember(body), 201);
    case "POST /recall": return json(await recall(body));
    case "POST /forget": return json(await forget(body));
    case "GET /memories": return json(await listMemories(url));
    case "GET /datasets": return json({ datasets: check(await db.rpc("memory_datasets")) });
    case "POST /context": return json(await buildContext(body));
    case "POST /context/messages": return json(await addMessage(body), 201);
    case "GET /context/messages": {
      const sid = str(url.searchParams.get("session_id"), "session_id", { required: true })!;
      return json({ session_id: sid, messages: await history(sid, int(url.searchParams.get("limit"), 50, 1, 500)) });
    }
    case "DELETE /context/messages": {
      const sid = str(url.searchParams.get("session_id"), "session_id", { required: true })!;
      const rows = check(await db.from("context_messages").delete().eq("session_id", sid).select("id")) as unknown[];
      return json({ deleted: rows.length });
    }
    case "GET /context/sessions":
      return json({ sessions: check(await db.rpc("context_sessions", { max_rows: 100 })) });
  }
  throw new HttpError(404, `no route for ${method} ${path}`);
}

Deno.serve(async (req) => {
  try {
    return await route(req);
  } catch (err) {
    const status = err instanceof HttpError ? err.status : 500;
    if (status >= 500) console.error(err);
    return json({ error: err instanceof Error ? err.message : String(err) }, status);
  }
});
