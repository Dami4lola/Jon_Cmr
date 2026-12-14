# Multi-tenancy migration plan

Turns the OBATEK Worker Portal, built for Just Jon, into a field service CRM that many companies share, running on a new Railway project.

Decided:
- **One Postgres database shared by every company.** Every company-owned table carries a `company_id`. The API filters every query by it automatically, and Postgres row-level security (RLS) blocks other companies' rows as a backstop.
- **Just Jon's data moves into the new database as company #1.** The old Railway stays up, read-only, until the move is confirmed.
- **Companies sign themselves up, and workers join only by invite.** Public worker sign-up goes away.
- **The estimator is a paid add-on for each company, off by default.** Just Jon gets it turned on.
- **Each company gets a subdomain, `{slug}.obatek.net`** (Just Jon is `justjon.obatek.net`). The bare `obatek.net` and `www` show company sign-up and "find your company". The subdomain is for branding only: the company a request belongs to always comes from the login token, never from the Host header.
- **Frontend and backend both run in the new Railway project.** nginx in the frontend service passes `/api/` to the backend over Railway's private network, so each company's site and its API share one origin and need no CORS. Vercel is retired at cutover. DNS for `obatek.net` stays on Cloudflare.
- **Work saved offline is never lost, including through the move.** Anything a worker saved on their phone without signal must reach the new system, even if they open the app for the first time after cutover, offline or online.
- **Database changes on a live system run at night, when no one is online.** Code is built and tested in the daytime on a branch. Only the steps marked **[NIGHT]** touch a live database.

## Status

| Phase | What | State |
|---|---|---|
| 1 | Fix the review findings | Done: commit `37eb62d` on `tester`. No schema change, so it can deploy any time. |
| 2 | Clean migration starting point for the new database | Done on the `multitenancy` branch. Never deploy that branch to the live Railway: its migration history doesn't include the live database's revision (`0027`, then `0028`). The live app keeps shipping from `tester`. |
| 3 | Multi-tenancy in the code | In progress on `multitenancy`. Done: data model and company separation (`0101_companies`, `app/tenancy.py`); per-company rates in `job_cost.py` and `GET /api/company`; sessions with 15-minute access tokens, silent refresh and a 30-minute idle sign-out; RLS, roles and pre-login functions in Postgres (`0102_row_level_security`, tested by `tests/test_rls.py`). The app connects as `app_user` (`DATABASE_URL`; migrations use `MIGRATION_DATABASE_URL`), with tokens that carry the company, rotating refresh tokens and single-use reset links. Links between company tables carry the company on Postgres (`0103_same_company_links`), so even the database owner can't point a row at another company's. Each company's own name, contact details, HST number, logo and invoice terms on its invoices, estimates and payslips, its name in SMS reminders and reset emails, distances from its own office, and its uploads under `companies/{id}/` in S3; no Just Jon details remain in the code or config. Next: the estimator add-on, onboarding and subdomains. |
| 4 | New Railway project and moving Just Jon in | Not started; the cutover is **[NIGHT]** |

---

## Phase 2: Clean migration starting point

The new database starts empty, and Just Jon's data arrives through an import script, not through Alembic's migration history. That makes this the time to drop the fragile startup pattern of creating tables first and then stamping the migration version.

- Move `alembic/versions/0001-0027` into `alembic/legacy/`, where Alembic won't load them. Generate one baseline revision, `0100_baseline`, that creates the full current schema.
- In the baseline, rename `inspection_photo.image_path` to `public_url`, to match `receipt` and `job_photo`. The table is empty in production, so no data has to move.
- `start.sh` runs only `alembic upgrade head`. Remove `create_db_and_tables()` from the startup code in `main.py`, and make `scripts/dev-db.sh` run `alembic upgrade head`. Tests can keep building tables directly on SQLite.
- Update CLAUDE.md and agents.md: the create-tables-first, stamp-head and "never upgrade an empty DB" rules go away. The SQLite guard rule stays.

This only affects the new database, so nothing runs at night here.

`tests/test_migrations.py` migrates an empty database and fails if the result differs from the models.

The baseline matches the models, not necessarily the live database. On the live database, `create_all` built most tables before the guarded migrations ran, so some `ON DELETE CASCADE` rules from the legacy migrations (for example, receipts and estimate lines) may or may not be there. The ORM deletes those child rows itself, so the app doesn't depend on them. The Phase 4 rehearsal compares the two schemas.

---

## Phase 3: Multi-tenancy in the code

### Data model
- **`Company` table:**
  - Identity: `name`, `slug` (unique), `legal_name`, `office_address`, `phone`, `email`, `hst_number`, `logo_s3_key`.
  - `status` (`trial`, `active`, `suspended`, `cancelled`; only the first two can sign in), `timezone` (checked against Postgres's list; `company_today()` gives the company's date), `settings` (jsonb, for minor options only) and `plan_id`.
  - Money settings, which replace the constants in `services/job_cost.py`: `hst_rate`, `labour_rate`, `redseal_rate`, `billable_km_rate`, `km_rate_own_vehicle`, `minimum_hours`.
  - Other: `company_card_digits` (replaces the `COMPANY_CARD_DIGITS` env var). The invoice start number stays in `app_settings`, which is now per company.
  - A new company's defaults equal today's Just Jon values.
- **`company_id` on every company-owned table**, child tables included, so the RLS rules never need joins. `app_settings` gets a key of `(company_id, key)`.
  - Except the two pure link tables, `job_worker_link` and `user_role_link`. They only pair two company-owned ids, and the app writes them through relationships, which can't stamp an extra column. Their RLS policy checks the job or user they point at.
- **Shared by all companies:** `role` and `material_price_cache`.
- **Numbers count per company:** invoice and estimate numbers are unique within a company. Email and username stay unique across all companies, so login never has to ask which company. Each user belongs to one company.
- **`User.is_platform_admin`** marks the platform owner, separate from company admins.

### Keeping each company's data separate
- **The company comes from the token.** Access and refresh tokens carry `company_id`; `get_current_user` scopes the session to it and then loads the user, which under RLS only exists in that company. `DBSession` in `api/deps.py` is that scoped session, and `app/tenancy.py` sets `app.current_company_id` at the start of every transaction (routes commit and keep going), so routes keep their signatures. A suspended company gets a 403. Tokens from before this change carry no company and must sign in again.
- **`app/tenancy.py`** holds two database hooks:
  - One adds the company filter to every query (SQLAlchemy `with_loader_criteria` on a `do_orm_execute` event).
  - One stamps `company_id` on every new row, and refuses to save a row that belongs to another company (a `before_flush` event).
- **Before sign-in**, login, password reset, sign-up and the public quick quote find the account or company through `services/auth_lookup.py` (the definer functions), then scope the session. The SMS scheduler lists companies with `active_company_ids()` and handles one at a time.
- **Sessions:** refresh tokens are stored as SHA-256 hashes and rotate on every refresh within a family that keeps its 7-day expiry. Reusing a replaced token within 2 minutes (a response lost on weak signal) gets a new token; after that the whole family is revoked. A refresh is refused once the app reports more than 35 minutes without activity. Reset links are single-use hashed tokens, and resetting a password revokes every session. Passwords hash with argon2id; bcrypt hashes still verify and are upgraded at the next sign-in.
- **A session with no company refuses to touch company data** (`CompanyScopeError`), so a missed scope fails loudly instead of leaking.
- **Ids from request bodies** (workers, clients, jobs) are loaded through the scoped session before they are saved, so another company's id is "not found".
- **Until onboarding and subdomains land**, `/auth/register` and the public quick quote use the only active company, and refuse once there are two.
- **RLS:** `0102_row_level_security` turns RLS on and forces it on every company table, with a `tenant_isolation` policy on `current_company_id()`. Work done before sign-in (login, password reset, public pages by slug, the scheduler's company list) goes through `SECURITY DEFINER` functions owned by `auth_lookup`, a role that can't log in and reads only the columns those functions return. Company sign-up gets its function with onboarding. Platform admin actions will also be definer functions, not a second owner connection. Ids stay integers; email stays unique across companies, so forgot-password stays by email. The app connects as a non-superuser role, `app_user`, because Railway's default `postgres` user is a superuser and would bypass RLS. Migrations connect as the owner through `MIGRATION_DATABASE_URL`.

### Rates and branding per company
- **`job_cost.py`:** a `CompanyRates` object built from the company replaces the module-level constants. The rate lookup is unchanged except its last step: job, then estimate, then company.
  - Acceptance test: the characterization tests give identical figures for a company seeded with today's values.
- **Distance:** measured from `company.office_address`. Not done with the rates; it moves with the branding work, since it needs the address on every distance call.
- **PDFs, email and SMS:** use the company's name, address, email, HST number and logo in place of the hard-coded Just Jon details.
- **S3 keys:** start with `companies/{id}/`.

### The estimator as an add-on
- **The switch:** a `company_feature` table holding `(company_id, feature, enabled_at)`. New companies start with no features. Only the platform admin can toggle a feature, through `PUT /api/platform/companies/{id}/features`.
- **Client management moves first:** `api/clients.py` uses the estimator permission today. Move it to a `ClientEditor` permission (a manager, or an estimator in a company that has the add-on) before adding the feature check. Otherwise companies without the add-on lose their client list.
- **Backend enforcement:**
  - The estimator permission, `EstimatorUser`, also requires the company to have the add-on. Every estimate route goes through it.
  - Convert-to-job and the quick-quote rate settings get the same check.
- **Public quote:** `/api/public/{company_slug}/quick-quote` returns a 404 for companies without the add-on. Quick-quote rates and the admin fee become company settings.
- **Frontend:**
  - `/auth/me` returns the company's enabled features, and the auth store keeps them.
  - `isEstimator()` and the estimator-only routes check the feature.
  - Hide the estimator nav item, the estimate panel on the manager dashboard and `ConvertEstimateDialog` for companies without it.
- **Usage counting:** a `feature_usage` table counts SerpApi and Google calls per company per month, so the add-on can be billed later.

### Onboarding
- `POST /api/auth/signup-company` creates the company, its admin user and the admin's worker profile in one transaction.
- **Invites:** an `Invite` table, a manager-only `POST /api/invites` and `POST /api/auth/accept-invite`. Invite emails go out through Resend. `/auth/register` is removed.
- **Frontend:**
  - Company sign-up and accept-invite pages.
  - An invite flow on the users page.
  - An admin-only company settings page.
  - Rates read from `GET /api/company` in place of the hard-coded `0.13` and `1.50`.
  - Bump `api-cache-vN`.

### Company subdomains
Each company works at `{slug}.obatek.net`. The subdomain sets the branding and the URLs. It never decides which company's data a request sees; the token does that.

**Backend**
- **Slug rules**, checked at company sign-up:
  - It must be a valid DNS label: `^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$`.
  - Reserved, not allowed: `www`, `app`, `api`, `admin`, `platform`, `mail`, `static`, `assets`, `help`, `support`, `status`, `docs`.
  - Only the platform admin can change a slug, because a change breaks bookmarks and installed apps. The old slug keeps serving the handoff page (see Phase 4) so work saved offline under it isn't lost.
- **`GET /api/public/companies/{slug}`** returns only public branding (name, logo URL) for the login and quote pages. It returns a 404 for unknown or inactive companies.
- **Login:**
  - The frontend sends the slug from the host with the login request.
  - If it doesn't match the user's company, the login is refused with a message naming the right address. A platform admin can log in on any subdomain.
  - A login with no slug is allowed, for the old app's handoff release (Phase 4).
  - Email stays unique across all companies.
- **Links in emails:**
  - `APP_BASE_DOMAIN` (default `obatek.net`) and `APP_SCHEME` replace `FRONTEND_URL` in `config.py`.
  - One helper, `company_url(company, path)`, builds every link. The password reset link in `services/email.py` and the invite emails use it.
- **CORS:** the site and the API share an origin, so `CORS_ORIGINS` only needs the local dev origins. No wildcard regex.
- **Behind nginx:** `start.sh` runs uvicorn with `--proxy-headers --forwarded-allow-ips='*'`, so the scheme and client IP are right.

**Frontend**
- **`lib/tenant.ts`:**
  - `currentCompanySlug()` reads `window.location.hostname` against `VITE_APP_BASE_DOMAIN`, and returns `null` on the root domain.
  - In dev, `justjon.localhost:5173` works in Chrome. `VITE_DEV_COMPANY_SLUG` is the fallback.
- **Routing:**
  - The root domain renders only the company sign-up and find-your-company pages.
  - A subdomain renders the app, with a login page in the company's branding.
  - After sign-up, the new admin is sent to `https://{slug}.obatek.net`.
- **API calls:** `VITE_API_URL` defaults to `/api` (relative) in `api/client.ts`, so every subdomain calls its own origin.
- **Offline cache:**
  - The Workbox rule in `vite.config.ts` matches only `https://api.*/api/` today, so same-origin API calls would silently stop being cached.
  - Change the match to `({ url, sameOrigin }) => sameOrigin && url.pathname.startsWith('/api/')`, and bump to `api-cache-v3`.
  - Each subdomain is its own origin, so it gets its own installed app, service worker and query cache. That also keeps companies' cached data apart on a shared device.
- **Public quote:** `/quote` on a subdomain reads the slug from the host and calls `/api/public/{slug}/quick-quote`.

---

## Phase 4: New Railway project and moving Just Jon in

### Daytime preparation
1. Create the new Railway project with three services: Postgres, the backend, and the frontend, built from `frontend/Dockerfile`.
   - Backend env vars: `DATABASE_URL` (as `app_user`), `MIGRATION_DATABASE_URL`, a new `SECRET_KEY`, `APP_BASE_DOMAIN=obatek.net`, and the S3, Resend, Twilio, Google and Mapbox keys.
   - The backend gets no public domain. Only the frontend reaches it, over Railway's private network.
   - `frontend/nginx.conf` becomes a template (`/etc/nginx/templates/default.conf.template`, which the official nginx image fills from env vars):
     - `server_name _;`
     - `location /api/ { proxy_pass http://${BACKEND_HOST}:${BACKEND_PORT}; }`, passing the `Host`, `X-Forwarded-For` and `X-Forwarded-Proto` headers through.
     - `client_max_body_size 12m;`, since uploads are capped at 10 MB.
2. Point the domain at the frontend service:
   - In Railway, add the custom domains `obatek.net` and `*.obatek.net` to the frontend service.
   - In Cloudflare, add a CNAME for `*` and a flattened CNAME for `@`, both to Railway's target, plus the `_acme-challenge` CNAME Railway asks for.
   - Set every record to **DNS only (grey cloud)**, so Railway can issue and renew the wildcard certificate.
3. Rehearse the hosting on a Railway staging environment under a test subdomain, such as `staging-test.obatek.net`. Check login, offline caching of `/api/`, a password reset link and the public quote.
4. Write `backend/scripts/import_legacy.py`:
   - It reads `LEGACY_DATABASE_URL`.
   - It creates company #1 from today's Just Jon values, turns the estimator on, and makes the old quick-quote settings company #1 settings.
   - It gives company #1 an enabled `company_feature_override` row for `invoice_templates` (the Full, Customer and Detailed invoice copies and the estimate's charge lines on invoices; seeded by `0104`). Just Jon has used them on the old app since `0028`, and no plan includes them.
   - Company #1's branding, which used to be hard-coded: legal name "Just Jon Industries INC.", office address 867 Brooke Valley Road, Perth, ON (check this against the live `OFFICE_ADDRESS` variable, which distances were measured from), phone 613-200-9362, email justjonindustries@gmail.com, HST number 709114680RT0001, `company_card_digits` from the live `COMPANY_CARD_DIGITS`, and `settings.invoice_terms` = "Total payable upon receipt. Overdue accounts subject to 2% monthly interest."
   - It uploads `backend/scripts/assets/justjon_logo.png` to `companies/1/logo.png` and sets `logo_s3_key`. Existing receipts and photos stay at their old keys.
   - It copies every table with its IDs kept and `company_id = 1`, maps `inspection_photo.image_path` to `public_url`, and resets the ID sequences.
   - `--dry-run` prints row counts per table.
5. Rehearse the import on a local copy restored from a `pg_dump` of production:
   - Compare `pg_dump --schema-only` of the live database with the new one. Every live column must have a home in the new schema (or be knowingly dropped) before the import script is trusted.
   - Row counts must match table by table.
   - Payroll preview, invoice preview and Job Financials totals for two past periods must match the old app to the cent.
6. Confirm the old production database is at Alembic head `0028` (`alembic current`). `0028` adds the invoice's estimate charge lines and `redseal_amount`; the import copies them like any other column.
7. Build the **offline handoff release** of the old frontend. Browsers keep saved data per web address, so `justjon.obatek.net` can't read what the old app saved: the timesheet queue (`obatek-mutation-queue` in localStorage) and inspections with their photos (`obatek-offline` in IndexedDB). Photos are too big to pass along in a link, so the old app sends its own saved work straight to the new system:
   - This release is built with `VITE_API_URL` pointing at the new backend. The new backend's `CORS_ORIGINS` allows the old Vercel address for as long as that address serves this release.
   - While the device is offline, the app works exactly as before and keeps saving.
   - Once online, the worker logs in (against the new system) and the app's normal sync sends the queued timesheets and inspections. Only when both queues are empty does it redirect to `https://justjon.obatek.net`. Anything the server refuses stays in the old app's "Saved on this device" list until the worker deals with it.
   - Login in the new system accepts a request with no company slug, since the old app doesn't send one. Email is unique across all companies, so the account is unambiguous.
   - It must ship as code, not as a Vercel redirect rule: the installed app's service worker serves the app from its cache, so a server-side redirect would never be seen, and the saved work would sit stranded.
   - Test it in the rehearsal: save a timesheet and an inspection with photos offline on the old app, cut over, come back online, and check that each lands in the new database once.
8. As a belt-and-braces step, a day or two before cutover, ask the crew to open the old app while online so their queues empty early.

### Cutover night [NIGHT]
Follow the night checklist below. The specific steps:
1. Put the old app in read-only mode, or keep it running untouched if no one is online.
2. Take a final `pg_dump` of the old database and keep it.
3. Run `import_legacy.py` against the new database, then check the row counts and the money totals for the same two periods used in the rehearsal.
4. Check `https://justjon.obatek.net` loads, logs in and shows the same payroll preview as the rehearsal.
5. Deploy the offline handoff release to the old Vercel project. Workers log in again at `justjon.obatek.net` and re-add the app to their home screen, since it's a new web address.
6. Keep the old Railway running, read-only, until you confirm everything is right, then shut it down.
7. Keep the old Vercel project serving the handoff release for at least 60 days, so a phone that stayed offline, or wasn't opened, still hands over its queue. Then shut it down and delete `frontend/vercel.json`.

---

## Night checklist [NIGHT]

Use this for every change that touches a live database.

1. **Confirm no one is online.** Check that no timesheet has been created or updated in the last hour, and that the Railway request logs are quiet.
2. **Back up.** Take a Railway Postgres backup, or run `pg_dump "$DATABASE_URL" > backup-YYYYMMDD-HHMM.sql`. Check that the file isn't empty before going on.
3. **Note the rollback point:** the current Alembic revision (`alembic current`) and the commit that is deployed.
4. **Run the change:** deploy, or run the migration or import.
5. **Check it:**
   - `/api/health` responds and logging in works.
   - The worker dashboard loads.
   - The payroll preview for the last processed period matches the figure before the change.
   - One invoice PDF renders.
6. **If anything fails:** redeploy the previous commit and restore the backup. Don't leave a half-applied change in place until morning.
7. **Write down** the date, what ran, the backup file name and the check results.
