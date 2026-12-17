# Mapilog Cloud Run deployment

## Production resources

- Google Cloud project: `mapilog-509017`
- Cloud Run service: `mapilog`
- Region: `asia-northeast1` (Tokyo)
- Artifact Registry repository: `mapilog`
- Canonical domain: `mapilog.xyz`
- Alias domain: `www.mapilog.xyz`
- Database: Supabase PostgreSQL through a pooled SSL connection

## Runtime contract

The container runs `horse_racing.web.app:app` with Uvicorn, listens on
`0.0.0.0`, and uses Cloud Run's `PORT` variable. The production database URL
is supplied from Secret Manager as `HORSE_RACING_DATABASE_URL`; it must never
be committed or stored as a plain Cloud Run environment variable.

The web process now uses its own engine: PostgreSQL transactions are READ ONLY,
with a 15-second **per-statement** timeout, a 3-second lock timeout and a
20-second idle-in-transaction timeout. SQLite web connections use `query_only`.
Collectors and migrations retain their existing writable engine and settings.
These guards do not impose a total HTTP deadline or a billing cap.

The [2026-12-17 web release](MAPILOG_WEB_RELEASE_2026-12-17.md) binds both web DB variables to the dedicated reader. Keep this separation for future releases. Membership requires the explicit Secret Manager binding
`HORSE_RACING_WEB_DATABASE_URL`. With membership disabled and that binding absent, the web process uses
`HORSE_RACING_DATABASE_URL` with the transaction guards above. This fallback
does **not** remove privileges from an existing `postgres` credential. A separate
login requires explicit table grants and an RLS policy compatible with backend
reads; do not grant `BYPASSRLS` or loosen `anon`/`authenticated` as a shortcut.

The web image is digest-pinned (same base as the jobs image) and runs as UID/GID
10001, with `/app/data` writable for local SQLite fallback. Source and
dependencies remain root-owned. Rebuild and smoke-test the image before release.

The packaged `src/horse_racing/web/data/horse_evaluation_v1.json` is required by
horse detail pages. Both upload/build ignore files must preserve this directory:
exclude root `/data/`, not every directory named `data`. The Docker build fails
if this reference file is absent. Include a real horse detail request in the
private container smoke test before routing any production traffic.

Keep Uvicorn `--no-proxy-headers`. Do not enable wildcard forwarded-header trust
to solve shared-IP rate limiting. Verify real client identity from two separate
networks against a protected candidate revision before configuring precise
trusted proxy CIDRs or an authenticated origin proxy. Neither has been verified
by local request tests. Never expose a public diagnostics route containing IPs,
headers, credentials or configuration values.

## First deployment

1. Build and push the image with Cloud Build.
2. Deploy a no-traffic Cloud Run revision with the database secret attached.
3. Verify `/health`, the dashboard, and a representative race page.
4. Move traffic to the verified revision and allow public invocation.
5. Create direct Cloud Run domain mappings for `mapilog.xyz` and
   `www.mapilog.xyz`.
6. Add exactly the DNS records returned by Cloud Run at the authoritative DNS
   provider, then wait for domain routing and the managed certificates to be
   ready.

## Continuous deployment

`cloudbuild.yaml` builds, pushes, and deploys the service. A repository trigger
must target the protected `main` branch. Secret bindings and service-level
settings persist when the trigger updates only the container image.

## 웹 배포와 복구

트래픽을 따로 전환하는 배포에서는 검토한 Git 커밋으로 빌드하고 이미지의 SHA-256
다이제스트를 기록한다. 현재 트래픽과 실행 설정을 기록하고, 다이제스트를 지정해
`--no-traffic`으로 새 리비전을 올린다. 리비전 `Ready` 상태, 이미지 다이제스트,
이전 트래픽 비율과 기존 런타임 설정을 확인한 뒤 전환한다. 공개 도메인에서 상태 확인,
홈, 일정, 경주·마필 상세, 배포 자산을 다시 점검한다.

```sh
gcloud run services describe mapilog --project=mapilog-509017 \
  --region=asia-northeast1 --format='json(status.traffic)'
```

복구할 리비전이 `Ready`인지 확인한 뒤 해당 리비전으로 트래픽을 되돌린다. 복구 후
트래픽 비율과 공개 도메인 응답을 다시 확인한다. 리비전 복구의 적용 범위는 웹 트래픽이다.
배포별 경로, 시험 결과와 복구 대상은 [2026년 12월 15일 웹 배포 기록](MAPILOG_WEB_RELEASE_2026-12-15.md)에 있다.

방문 통계는 수집·이용과 국외 이전을 모두 허용한 경우에 운영 도메인에서 활성화된다.
태그와 외부 서비스 설정은 [개인정보와 방문 통계 운영 기록](MAPILOG_WEB_PRIVACY.md)을 참고한다.

## Article administration

The operator screen is `/admin/articles`. It uses Google through Supabase Auth
and a server-side PKCE exchange. Public article URLs continue to use the
read-only web connection. For the initial setup:

1. In Google Auth Platform, create a Web OAuth client and register the Supabase
   Google provider callback (`https://PROJECT_REF.supabase.co/auth/v1/callback`).
   Configure the audience for your operators. Save the client ID and secret in
   Supabase Auth's Google provider settings.
2. In Supabase Auth's redirect allowlist, add the exact web callback
   `https://mapilog.xyz/admin/auth/callback`. Use a separate test Supabase
   project and an exact loopback callback for a local Google sign-in test.
3. Set `HORSE_RACING_ARTICLE_ADMIN_ORIGIN=https://mapilog.xyz`,
   `HORSE_RACING_ARTICLE_ADMIN_SUPABASE_URL` to the project origin and
   `HORSE_RACING_ARTICLE_ADMIN_SUPABASE_KEY` to its publishable key. Set
   `HORSE_RACING_ARTICLE_ADMIN_USER_IDS` to the comma-separated Supabase Auth
   user UUIDs of the approved operators. To enroll the first account, have the
   operator go through Google once, verify the resulting Google identity under
   Auth → Users, then add its UUID. An unlisted user receives no editor session.
   Once the operators are enrolled, disable new sign-ups if this Supabase Auth
   project serves only the editor.
4. Bind `HORSE_RACING_ARTICLE_WRITER_DATABASE_URL` from Secret Manager. Create
   a dedicated PostgreSQL login and set its password using a tool that keeps
   the password out of SQL history, such as `psql`'s `\password`. Use only
   the following article table privileges and policies for this login:

   ```sql
   create role mapilog_article_writer login nosuperuser nocreatedb nocreaterole nobypassrls;
   grant usage on schema public to mapilog_article_writer;
   grant select on public.race_articles to mapilog_article_writer;
   grant insert (slug, race_date, start_time, content),
         update (race_date, start_time, content, updated_at)
     on public.race_articles to mapilog_article_writer;
   create policy article_writer_select on public.race_articles
     for select to mapilog_article_writer using (true);
   create policy article_writer_insert on public.race_articles
     for insert to mapilog_article_writer with check (true);
   create policy article_writer_update on public.race_articles
     for update to mapilog_article_writer using (true) with check (true);
   ```

   Use `sslmode=verify-full` with Supabase's database root CA. Mount the CA as a
   read-only file in Cloud Run and set `sslrootcert` in the writer URL to that
   path. Pin the writer URL and CA to explicit Secret Manager versions.

After deployment, sign in with an approved operator and verify creating and
previewing an article against a test database. Send a non-operator account
through the same sign-in and verify it is denied. In production, verify the
existing articles can be opened in the editor and that the public listing
still works. A preview does not store a draft in the database. Publication
and edits use the same validation and table as `publish-articles`.

## Feedback writes

공개 페이지 푸터의 ‘의견 남기기’가 입력 창을 연다. 양식은 `/api/feedback`에 JSON을
전송한다. `/api/feedback/token`은 유효 기간 1시간의 서명된 CSRF 토큰과 피드백 API
경로에만 적용되는 7일짜리 익명 쿠키(HttpOnly, SameSite=Lax)를 발급한다. 두 경로는
캐시를 사용하지 않는다. 이메일은 선택이며 의견과 이메일은 공개 조회 대상에서 제외된다.

Production requires these **independent** Secret Manager bindings:

- `HORSE_RACING_FEEDBACK_DATABASE_URL`: `mapilog-feedback-database-url`
- `HORSE_RACING_FEEDBACK_SECRET`: `mapilog-feedback-signing-key`

The dedicated `mapilog_feedback_writer` login can INSERT only into
`mapilog_feedback.entries`, and SELECT only request IDs, timestamps and hashes
for deduplication and quotas. It cannot read messages/emails, UPDATE/DELETE
feedback, or write racing tables. Both RLS and private schema grants apply.
The existing racing read-only engine and collector credentials are unchanged.
The feedback engine reserves at most one connection per instance.

The submitter's cookie is hashed with a secret; IP addresses are not stored in
feedback. Limits are five submissions per browser per hour, twenty per day,
and one thousand total per rolling day, serialized with a transaction advisory
lock. A UUID request ID makes retries idempotent. Input/body limits, origin
validation, signed tokens, a honeypot and bounded in-memory request limits run
before insertion. Browser drafts remain in memory only.

Operators read submitted opinions through the Supabase SQL editor, using their
existing administrative account, for example:

```sql
select request_id, created_at, category, message, email, page_path
from mapilog_feedback.entries
order by created_at desc
limit 100;
```

`pg_cron` job `mapilog-feedback-retention` deletes entries older than seven days
hourly. Database backups follow the database provider's retention settings.
Local development uses a separate `data/feedback.sqlite3` when no feedback URL
is supplied. A Cloud Run process never silently falls back to local storage.

## Collection jobs

The public web service is deployed first. Long-running collection commands
such as `sync-latest` belong in separate Cloud Run Jobs. Raw source artifacts
must be copied to durable object storage before collection jobs are scheduled;
Cloud Run's local filesystem is ephemeral.
