-- Cover both revision pointers, including lookups for published-only readers.
create index ix_editorial_heads_latest on public.editorial_heads (kind, slug, latest_revision);
create index ix_editorial_heads_published on public.editorial_heads (kind, slug, published_revision);
