-- TejBrain core schema: long-term memories + short-term session context.
--
-- Everything is reached through the `tejbrain` Edge Function, which runs with
-- the service role. Row Level Security is on and the anon / authenticated
-- roles get no grants, so the Data API exposes nothing to client keys.

create extension if not exists vector with schema extensions;
create extension if not exists pg_trgm with schema extensions;

-- ---------------------------------------------------------------------------
-- Long-term memory. One row per chunk; chunks of one remembered item share a
-- source_id so they can be listed or forgotten together.
-- ---------------------------------------------------------------------------
create table public.memories (
  id            uuid primary key default gen_random_uuid(),
  source_id     uuid not null default gen_random_uuid(),
  dataset       text not null default 'main',
  chunk_index   int  not null default 0,
  content       text not null check (length(content) > 0),
  content_hash  text not null,
  metadata      jsonb not null default '{}'::jsonb,
  embedding     extensions.vector(384),
  fts           tsvector generated always as (to_tsvector('english', content)) stored,
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now(),
  last_recalled_at timestamptz,
  recall_count  int not null default 0,
  unique (dataset, content_hash)
);

create index memories_embedding_idx on public.memories
  using hnsw (embedding extensions.vector_cosine_ops);
create index memories_fts_idx on public.memories using gin (fts);
create index memories_dataset_created_idx on public.memories (dataset, created_at desc);
create index memories_source_idx on public.memories (source_id);
create index memories_metadata_idx on public.memories using gin (metadata jsonb_path_ops);

-- ---------------------------------------------------------------------------
-- Session context: the running conversation / working memory of one session.
-- ---------------------------------------------------------------------------
create table public.context_messages (
  id          bigint generated always as identity primary key,
  session_id  text not null check (length(session_id) between 1 and 200),
  role        text not null default 'user' check (role in ('user','assistant','system','tool','note')),
  content     text not null check (length(content) > 0),
  metadata    jsonb not null default '{}'::jsonb,
  created_at  timestamptz not null default now()
);

create index context_messages_session_idx on public.context_messages (session_id, id desc);

-- ---------------------------------------------------------------------------
-- Lock down: service role only.
-- ---------------------------------------------------------------------------
alter table public.memories enable row level security;
alter table public.context_messages enable row level security;
revoke all on public.memories from anon, authenticated;
revoke all on public.context_messages from anon, authenticated;

create or replace function public.touch_updated_at() returns trigger
language plpgsql set search_path = '' as $$
begin
  new.updated_at := now();
  return new;
end $$;

create trigger memories_touch before update on public.memories
  for each row execute function public.touch_updated_at();

-- ---------------------------------------------------------------------------
-- Hybrid recall: vector similarity + full-text rank, fused with Reciprocal
-- Rank Fusion. `score` is the cosine similarity (0..1) for display/filtering.
-- ---------------------------------------------------------------------------
create or replace function public.recall_memories(
  query_embedding extensions.vector(384),
  query_text      text,
  match_count     int     default 8,
  filter_dataset  text    default null,
  min_similarity  float   default 0.0,
  full_text_weight float  default 1.0,
  semantic_weight  float  default 1.0,
  rrf_k           int     default 50
)
returns table (
  id uuid, source_id uuid, dataset text, chunk_index int, content text,
  metadata jsonb, created_at timestamptz, similarity float, score float
)
language sql stable set search_path = '' as $$
with semantic as (
  select m.id,
         1 - (m.embedding operator(extensions.<=>) query_embedding) as similarity,
         row_number() over (order by m.embedding operator(extensions.<=>) query_embedding) as rank_ix
  from public.memories m
  where (filter_dataset is null or m.dataset = filter_dataset)
    and m.embedding is not null
  order by m.embedding operator(extensions.<=>) query_embedding
  limit least(match_count, 50) * 4
),
full_text as (
  select m.id,
         row_number() over (order by ts_rank_cd(m.fts, websearch_to_tsquery('english', query_text)) desc) as rank_ix
  from public.memories m
  where (filter_dataset is null or m.dataset = filter_dataset)
    and coalesce(query_text, '') <> ''
    and m.fts @@ websearch_to_tsquery('english', query_text)
  order by ts_rank_cd(m.fts, websearch_to_tsquery('english', query_text)) desc
  limit least(match_count, 50) * 4
),
fused as (
  select coalesce(s.id, f.id) as id,
         coalesce(1.0 / (rrf_k + f.rank_ix), 0.0) * full_text_weight
       + coalesce(1.0 / (rrf_k + s.rank_ix), 0.0) * semantic_weight as rrf
  from semantic s full outer join full_text f on s.id = f.id
)
select m.id, m.source_id, m.dataset, m.chunk_index, m.content, m.metadata, m.created_at,
       (1 - (m.embedding operator(extensions.<=>) query_embedding))::float as similarity,
       fused.rrf::float as score
from fused
join public.memories m on m.id = fused.id
where (1 - (m.embedding operator(extensions.<=>) query_embedding)) >= min_similarity
order by fused.rrf desc
limit least(match_count, 50);
$$;

-- Bump recall stats for returned rows (cheap usage signal, no external tracking).
create or replace function public.mark_recalled(ids uuid[]) returns void
language sql volatile set search_path = '' as $$
  update public.memories
     set recall_count = recall_count + 1, last_recalled_at = now()
   where id = any(ids);
$$;

create or replace function public.memory_datasets()
returns table (dataset text, memories bigint, sources bigint, last_updated timestamptz)
language sql stable set search_path = '' as $$
  select dataset, count(*), count(distinct source_id), max(updated_at)
  from public.memories group by dataset order by dataset;
$$;

create or replace function public.context_sessions(max_rows int default 50)
returns table (session_id text, messages bigint, last_message_at timestamptz)
language sql stable set search_path = '' as $$
  select session_id, count(*), max(created_at)
  from public.context_messages group by session_id
  order by max(created_at) desc limit max_rows;
$$;

revoke execute on function public.recall_memories, public.mark_recalled,
  public.memory_datasets, public.context_sessions, public.touch_updated_at
  from public, anon, authenticated;
grant execute on function public.recall_memories, public.mark_recalled,
  public.memory_datasets, public.context_sessions to service_role;
