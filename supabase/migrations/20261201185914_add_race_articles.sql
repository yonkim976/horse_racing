create table public.race_articles (
    slug varchar(120) primary key
        check (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
    race_date date not null,
    start_time time,
    content jsonb not null check (jsonb_typeof(content) = 'object'),
    published_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    check (content ->> 'slug' is not distinct from slug),
    check (content ->> 'date' is not distinct from to_char(race_date, 'YYYY-MM-DD')),
    check (content ->> 'start_time' is not distinct from left(start_time::text, 5))
);

create index ix_race_articles_order
    on public.race_articles (race_date desc, start_time, slug);

alter table public.race_articles enable row level security;
revoke all on table public.race_articles from public, anon, authenticated, service_role;
