# Multi-tenancy migration plan

Turns the OBATEK Worker Portal, built for Just Jon, into a field service CRM that many companies share, running on a new Railway project.

Decided:
- **One Postgres database shared by every company.** Every company-owned table carries a `company_id`. The API filters every query by it automatically, and Postgres row-level security (RLS) blocks other companies' rows as a backstop.
- **Just Jon's data moves into the new database as company #1.** The old Railway stays up, read-only, until the move is confirmed.
- **Companies sign themselves up, and workers join only by invite.** Public worker sign-up goes away.
- **The estimator is a paid add-on for each company, off by default.** Just Jon gets it turned on.
- **Database changes on a live system run at night, when no one is online.** Code is built and tested in the daytime on a branch. Only the steps marked **[NIGHT]** touch a live database.

## Status

| Phase | What | State |
|---|---|---|
| 1 | Fix the review findings | Done: commit `37eb62d` on `tester`. No schema change, so it can deploy any time. |
| 2 | Clean migration starting point for the new database | Not started |
| 3 | Multi-tenancy in the code | Not started |
| 4 | New Railway project and moving Just Jon in | Not started; the cutover is **[NIGHT]** |

---

## Phase 2: Clean migration starting point

The new database starts empty, and Just Jon's data arrives through an import script, not through Alembic's migration history. That makes this the time to drop the fragile startup pattern of creating tables first and then stamping the migration version.

- Move `alembic/versions/0001-0027` into `alembic/legacy/`, where Alembic won't load them. Generate one baseline revision, `0100_baseline`, that creates the full current schema.
- In the baseline, rename `inspection_photo.image_path` to `public_url`, to match `receipt` and `job_photo`. The table is empty in production, so no data has to move.
- `start.sh` runs only `alembic upgrade head`. Remove `create_db_and_tables()` from the startup code in `main.py`, and make `scripts/dev-db.sh` run `alembic upgrade head`. Tests can keep building tables directly on SQLite.
- Update CLAUDE.md and agents.md: the create-tables-first, stamp-head and "never upgrade an empty DB" rules go away. The SQLite guard rule stays.

This only affects the new database, so nothing runs at night here.

---

## Phase 3: Multi-tenancy in the code

### Data model
- **`Company` table:**
  - Identity: `name`, `slug` (unique), `legal_name`, `office_address`, `phone`, `email`, `hst_number`, `logo_s3_key`, `is_active`.
  - Money settings, which replace the constants in `services/job_cost.py`: `hst_rate`, `labour_rate`, `redseal_rate`, `billable_km_rate`, `km_rate_own_vehicle`, `minimum_hours`.
  - Other: `company_card_digits` (replaces the `COMPANY_CARD_DIGITS` env var) and `invoice_start_number`.
  - A new company's defaults equal today's Just Jon values.
- **`company_id` on every company-owned table**, child tables included, so the RLS rules never need joins. `app_settings` gets a key of `(company_id, key)`.
- **Shared by all companies:** `role` and `material_price_cache`.
- **Numbers count per company:** invoice and estimate numbers are unique within a company. Email and username stay unique across all companies, so login never has to ask which company. Each user belongs to one company.
- **`User.is_platform_admin`** marks the platform owner, separate from company admins.

### Keeping each company's data separate
- **Login tokens** carry `company_id`. In `api/deps.py`, the database session every route already uses sets `SET LOCAL app.current_company_id` for RLS, so routes keep their signatures.
- **`app/tenancy.py`** holds two database hooks:
  - One adds the company filter to every query (SQLAlchemy `with_loader_criteria` on a `do_orm_execute` event).
  - One stamps `company_id` on every new row, and refuses to save a row that belongs to another company (a `before_flush` event).
- **Unfiltered sessions** are used only by login, refresh, password reset, company sign-up, invite acceptance and the SMS scheduler. The scheduler handles one company at a time.
- **RLS:** a migration turns RLS on and forces it on every company table. The app connects as a non-superuser role, `app_user`, because Railway's default `postgres` user is a superuser and would bypass RLS. Migrations connect as the owner through `MIGRATION_DATABASE_URL`.

### Rates and branding per company
- **`job_cost.py`:** a `CompanyRates` object built from the company replaces the module-level constants. The rate lookup is unchanged except its last step: job, then estimate, then company.
  - Acceptance test: the characterization tests give identical figures for a company seeded with today's values.
- **Distance:** measured from `company.office_address`.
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

---

## Phase 4: New Railway project and moving Just Jon in

### Daytime preparation
1. Create the new Railway project with a Postgres service and the backend service.
   - Set these env vars: `DATABASE_URL` (as `app_user`), `MIGRATION_DATABASE_URL`, a new `SECRET_KEY`, and the S3, Resend, Twilio, Google and Mapbox keys.
   - Set `CORS_ORIGINS` and `FRONTEND_URL`.
   - Point a Vercel deployment of the frontend at the new backend through `VITE_API_URL`.
2. Write `backend/scripts/import_legacy.py`:
   - It reads `LEGACY_DATABASE_URL`.
   - It creates company #1 from today's Just Jon values, turns the estimator on, and makes the old quick-quote settings company #1 settings.
   - It copies every table with its IDs kept and `company_id = 1`, maps `inspection_photo.image_path` to `public_url`, and resets the ID sequences.
   - `--dry-run` prints row counts per table.
3. Rehearse on a local copy restored from a `pg_dump` of production:
   - Row counts must match table by table.
   - Payroll preview, invoice preview and Job Financials totals for two past periods must match the old app to the cent.
4. Confirm the old production database is at Alembic head `0027` (`alembic current`).

### Cutover night [NIGHT]
Follow the night checklist below. The specific steps:
1. Put the old app in read-only mode, or keep it running untouched if no one is online.
2. Take a final `pg_dump` of the old database and keep it.
3. Run `import_legacy.py` against the new database, then check the row counts and the money totals for the same two periods used in the rehearsal.
4. Switch the team's URL (the frontend domain or the Vercel project) to the new stack.
5. Keep the old Railway running, read-only, until you confirm everything is right, then shut it down.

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
