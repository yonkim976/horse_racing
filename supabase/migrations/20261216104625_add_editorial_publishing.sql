-- Password is provisioned separately. No browser or API access to drafts.
create role mapilog_content_writer login noinherit nocreatedb nocreaterole
    nosuperuser nobypassrls connection limit 3;
create role mapilog_content_reader nologin noinherit nocreatedb nocreaterole
    nosuperuser nobypassrls;
grant mapilog_content_writer, mapilog_content_reader to postgres;
grant usage on schema public to mapilog_content_writer, mapilog_content_reader;

create table public.editorial_revisions (
    kind text not null check (kind in ('guide', 'note', 'story')),
    slug text not null check (length(slug) <= 120 and case when kind = 'guide'
        then slug ~ '^[1-9][0-9]{0,8}$' else slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$' end),
    revision integer not null check (revision > 0),
    document jsonb not null check (jsonb_typeof(document) = 'object'),
    created_at timestamptz not null default now(),
    primary key (kind, slug, revision),
    check (document ->> 'kind' is not distinct from kind),
    check (document ->> 'slug' is not distinct from slug),
    check (jsonb_typeof(document -> 'blocks') is not distinct from 'array')
);

create table public.editorial_heads (
    kind text not null,
    slug text not null,
    latest_revision integer not null,
    published_revision integer check (published_revision <= latest_revision),
    version integer not null check (version >= latest_revision),
    updated_at timestamptz not null default now(),
    primary key (kind, slug),
    foreign key (kind, slug, latest_revision)
        references public.editorial_revisions(kind, slug, revision),
    foreign key (kind, slug, published_revision)
        references public.editorial_revisions(kind, slug, revision)
);

alter table public.editorial_revisions enable row level security;
alter table public.editorial_heads enable row level security;
revoke all on public.editorial_revisions, public.editorial_heads
    from public, anon, authenticated, service_role;
grant select, insert (kind, slug, revision, document)
    on public.editorial_revisions to mapilog_content_writer;
grant select, insert (kind, slug, latest_revision, version),
    update (latest_revision, published_revision, version, updated_at)
    on public.editorial_heads to mapilog_content_writer;
create policy writer_read on public.editorial_revisions for select
    to mapilog_content_writer using (true);
create policy writer_append on public.editorial_revisions for insert
    to mapilog_content_writer with check (true);
create policy writer_read on public.editorial_heads for select
    to mapilog_content_writer using (true);
create policy writer_create on public.editorial_heads for insert
    to mapilog_content_writer with check (published_revision is null);
create policy writer_edit on public.editorial_heads for update
    to mapilog_content_writer using (true) with check (true);

grant select (kind, slug, published_revision) on public.editorial_heads to mapilog_content_reader;
grant select on public.editorial_revisions to mapilog_content_reader;
create policy reader_public on public.editorial_heads for select
    to mapilog_content_reader using (published_revision is not null);
create policy reader_public on public.editorial_revisions for select
    to mapilog_content_reader using (exists (
        select 1 from public.editorial_heads h
        where h.kind = editorial_revisions.kind and h.slug = editorial_revisions.slug
            and h.published_revision = editorial_revisions.revision
    ));
