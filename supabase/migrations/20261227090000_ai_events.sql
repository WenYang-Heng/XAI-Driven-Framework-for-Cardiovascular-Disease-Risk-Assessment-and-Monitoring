begin;

-- Counts for the admin's AI Assistant page (docs/ai-assistant-monitoring.md). One row per chat message or action plan
-- request. It has no user, message or health column on purpose: a row must never lead back to a person.
create table public.ai_events (
    event_id bigint generated always as identity primary key,
    created_at timestamptz not null default now(),
    feature text not null check (feature in ('chatbot', 'action_plan')),
    outcome text not null check (outcome in (
        'ai_answer', 'prepared', 'off_topic', 'blocked', 'unavailable', 'emergency', 'limit_reached', 'error'
    )),
    -- A fixed code such as risk_figure. The check keeps sentences out.
    reason text check (reason ~ '^[a-z_]{1,30}$'),
    model text check (length(model) <= 80),
    input_tokens integer not null default 0 check (input_tokens >= 0),
    cached_input_tokens integer not null default 0 check (cached_input_tokens >= 0),
    cache_write_tokens integer not null default 0 check (cache_write_tokens >= 0),
    output_tokens integer not null default 0 check (output_tokens >= 0),
    cost_usd numeric(12, 8) check (cost_usd >= 0),
    latency_ms integer check (latency_ms >= 0)
);
create index ai_events_created_at on public.ai_events (created_at);

-- Read and written by server-api only.
alter table public.ai_events enable row level security;
revoke all on public.ai_events from public, anon, authenticated;

commit;
