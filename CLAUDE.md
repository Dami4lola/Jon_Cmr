# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

OBATEK Worker Portal: a workforce management app (timesheets, jobs, estimates, invoices, payroll, job financials, inspections) with a FastAPI backend and a React PWA frontend. `agents.md` holds the project's coding preferences (domain naming, no "what" comments, one-thing functions, no emojis in code) and they apply here. Some file paths in `agents.md` are out of date; the real locations are listed below.

## Commands

Backend (run from `backend/`, Python 3.11):

```bash
pip install -r requirements.txt
cp .env.example .env              # SECRET_KEY is required; it has no default
./scripts/dev-db.sh               # create or update the local DB (alembic upgrade head)
uvicorn app.main:app --reload     # http://localhost:8000, Swagger at /docs
pytest                            # all tests (SQLite, no external services)
pytest tests/test_job_cost.py::test_name   # single test
```

Frontend (run from `frontend/`):

```bash
npm install
cp .env.example .env              # VITE_API_URL=http://localhost:8000/api
npm run dev                       # http://localhost:5173, proxies /api to :8000
npm run build                     # generate-icons + tsc + vite build
npm run test:run                  # vitest once; `npm test` for watch mode
npx vitest run src/components/WorkerPicker.test.tsx   # single test file
```

There is no ESLint config file in `frontend/`, so `npm run lint` will not work until one is added. `tsc` (via `npm run build`) is the type check.

Full stack: `docker compose up --build` (Postgres, API on 8000, nginx frontend on 80).

New sign-ups get the worker role. To reach manager or admin screens locally, promote an account with the SQL in the README's "First admin account" section.

All checks the Stop hook runs (compile, pytest, tsc, vitest), from the repo root: `sh .claude/hooks/check.sh`. The PostToolUse hook also syntax-checks each edited file and rejects Alembic migrations that change a column type without the SQLite guard described below.

## Architecture

### Backend (`backend/app/`)

- `main.py` mounts one router per module in `api/` under `/api/<resource>`. On startup the lifespan runs `seed_roles()` (tables come from `alembic upgrade head` in `start.sh`), and starts the APScheduler SMS reminder job only if Twilio is configured.
- `api/deps.py` is where RBAC lives. Routes take typed dependencies (`CurrentUser`, `CurrentWorker`, `ManagerUser`, `AdminUser`, `EstimatorUser`, `DBSession`) instead of checking roles inline. The roles are worker, estimator (worker plus the estimate calculator), manager and admin; `User.is_manager`, `is_admin` and `can_use_estimator` hold the role logic.
- Companies: every table that inherits `CompanyOwned` (`models/company.py`) belongs to one company. `app/tenancy.py` filters every query on those tables by the session's company and stamps `company_id` on new rows; a session with no company raises `CompanyScopeError` instead of returning everyone's data. Access and refresh tokens carry `company_id`, and `get_current_user` scopes the session to it before loading the user, so `DBSession` is the signed-in user's company and routes never filter by company themselves. On Postgres, `scope_to_company` also sets `app.current_company_id` on every transaction for row-level security. Routes that run before anyone is signed in (login, refresh, password reset, sign-up, the public quick quote) take `UnscopedSession`, find the account or company through `services/auth_lookup.py` (Postgres `SECURITY DEFINER` functions; a plain query on SQLite), then scope the session. Never query company tables across companies in app code: as `app_user` Postgres returns nothing. Background jobs list companies with `active_company_ids` and call `scope_to_company(session, id)` for each. Sessions (refresh token rotation, the idle limit, reset links) live in `services/sessions.py`. An id taken from a request body (a worker, client or job) must be loaded through the session before it is saved, so another company's id comes back as not found. `role`, `material_price_cache`, `job_worker_link` and `user_role_link` have no `company_id`. In tests, `tests/helpers.py` gives `add_company` and `company_session`.
- Features: a company has what its plan includes (`plan_feature`), with `company_feature_override` rows turning one on or off for one company. `services/features.py` (`enabled_features`, `company_has_feature`) reads them in one query per request, kept in `session.info`. `invoice_templates` (the Full, Customer and Detailed invoice copies and the estimate's charge lines on invoices) is in no plan; Just Jon gets it by override. Without it a company gets `services/classic_invoice_pdf.py` and can't save those lines. In tests, `give_feature` in `tests/helpers.py`.
- `config.py` reads `.env`. Nothing about a particular business lives there: each company's name, legal name, office address, phone, email, HST number, logo (`logo_s3_key`) and invoice terms (`settings["invoice_terms"]`) are on its `company` row. PDFs, the reset email and SMS reminders get them from `services/branding.py` (`branding_for_session`). S3 keys start with `companies/{id}/` (`upload_file_to_s3(..., company_id=)`); files uploaded before that keep their old keys, which are read back from each stored URL. With `AWS_S3_BUCKET_NAME` unset, uploads are refused with a 503.
- `models/` holds the SQLModel tables, `schemas/` the request and response models, `services/` the business logic, PDFs (ReportLab) and integrations (S3, Resend, Twilio, distance, SerpApi material pricing).

### The money engine: `services/job_cost.py`

This is the single source of truth for what a timesheet costs the company (payroll) and what it bills the client (invoices, Job Financials). `api/payroll.py`, `api/invoices.py`, `api/timesheets.py` and `api/financials.py` all import from it. Read the module docstring before touching any pay or billing figure. The key rules:

- Rates belong to each company (the `company` table). `CompanyRates.for_company` reads them; routes get them with `rates_for_session(session)` (`services/companies.py`) and pass `company_rates=` to every engine call. The constants at the top (`HST_RATE` 13%, `MINIMUM_HOURS` 4, `LABOUR_RATE`, `REDSEAL_RATE`, `BILLABLE_KM_RATE`, `KM_RATE_OWN_VEHICLE`) are only a new company's starting values and the default for unit tests, so a route that forgets `company_rates=` silently prices at Just Jon's rates; `tests/test_company_rates.py` drives every money endpoint with different rates to catch that. Hours round to the quarter hour, the break is subtracted, then the company's minimum applies. The frontend reads the rates from `GET /api/company` (`useCompanyRates`).
- Cost and billing differ only in the labour rate (worker's `hourly_rate` vs the billed-out or Red Seal rate), the travel rate, and HST (subcontractor HST on cost vs 13% to the client). Materials pass through at cost on both sides.
- Invariant: `financials.total_cost - company_materials_cost == payroll.grand_total` for the same timesheets.
- The stored `Timesheet.calculated_pay` column is broken legacy (the old `services/payout.py` that wrote it is gone). Never read it for a figure. The `calculated_pay` field in the timesheet response schema keeps the name because the frontend reads it, but it is computed by `job_cost`.
- The characterization tests (`tests/test_invoice_characterization.py`, `tests/test_payroll_characterization.py`) pin current outputs for a company with today's Just Jon rates (`JUST_JON_RATES` in `tests/helpers.py`). If a change to pricing is intentional, re-baseline them in the same commit.

Invoices auto-number as `INV-YYYY-NNNN` and estimates as `EST-YYYY-NNNN` through `services/document_numbers.py`; the invoice start number is a manager setting (`/api/settings/invoice-start-number`). A job can have several invoices (progress billing, invoice periods).

### Estimates

`api/estimates.py` and `components/EstimateCalculator.tsx` implement the estimator in `ESTIMATOR_FEATURE_SPEC.md`. An accepted estimate converts into a job (`services/job_prep.py` derives the job scope and "what to bring" list). `/quote` is a public, unauthenticated quick-quote page.

### Distance

`services/distance.py` measures from the company's `office_address` (`office_address_for_session`) to the job site; a company with no office address gets no distance with Google Distance Matrix, and falls back to Mapbox when Google is unavailable.

### Database and migrations

Production is Postgres (Railway). Local dev and tests use SQLite; `tests/conftest.py` sets `SECRET_KEY` and a SQLite `DATABASE_URL` before importing the app.

Alembic alone builds the database: `start.sh` (and the `Procfile`) run `alembic upgrade head`, then start uvicorn. The history starts at `alembic/versions/0100_baseline.py`; the old `0001`-`0028` live in `alembic/legacy/` for reference and are not loaded. On this branch:

- New migrations go after `0100_baseline` and need no existence checks. `tests/test_migrations.py` fails if the migrated schema drifts from the models, so add a migration in the same commit as any model change.
- Guard `op.alter_column(type_=...)` with `conn.dialect.name != "sqlite"` (see `alembic/legacy/0025`). SQLite also doesn't enforce numeric precision, so a passing test doesn't prove Postgres will accept the value.
- On Postgres, `0102_row_level_security` forces row-level security on every table except `role`, `material_price_cache`, `plan`, `feature` and `plan_feature`. A migration that adds a table must also enable and force RLS on it and add a `tenant_isolation` policy (copy `0102`). A new foreign key between two company tables also needs a matching `(company_id, column) -> (company_id, id)` foreign key on Postgres (copy `0103_same_company_links`), because foreign keys are checked without RLS; `alembic/env.py` leaves those out of autogenerate by name. `tests/test_rls.py` fails until both are in place; it runs only against Postgres: `TEST_POSTGRES_URL=postgresql://obatek:obatek_password@127.0.0.1:5433/postgres pytest tests/test_rls.py`. The app connects as a superuser until it switches to `app_user`, and superusers aren't subject to RLS.
- This history doesn't connect to the live Railway database, which is at legacy revision `0028` once that runs at night (`0027` before). Never deploy this branch to it; the live app ships from `tester`.

### Frontend (`frontend/src/`)

- `api/` has a typed module per resource on top of the shared axios instance in `api/client.ts` (bearer token, 401 handling, user-facing error messages). `VITE_API_URL` is read at build time.
- Sessions: access tokens last 15 minutes. `api/client.ts` renews them with the refresh token (one shared refresh, then the request is retried) and ends the session only when the server refuses the refresh. `components/IdleSessionGuard.tsx` warns after 25 idle minutes and signs out at 30, never while offline; the limits come from `/auth/me` (`IDLE_TIMEOUT_MINUTES`, `IDLE_WARNING_MINUTES`). Requests that send work saved on the device pass `BACKGROUND` from `api/client.ts`, so a refused session leaves the page and the queued work alone. An idle or expired sign-out is `endSession()`, which keeps estimate drafts and the offline queues; only the Sign out button (`logout()`) deletes drafts.
- `store/authStore.ts` (Zustand) holds the user and the role checks (`isManager()`, `isAdmin()`, `isEstimator()`), and `hasFeature(code)` for the company's features, which `/auth/me` returns on the user. The user is saved on the device, so roles and features are there the moment the app opens, with or without signal: `components/AuthInitializer.tsx` renders at once and refreshes the user in the background, keeping the saved copy if that fails. `components/layout/ProtectedRoute.tsx` gates routes with the `requireManager`, `requireAdmin` and `requireEstimator` props in `App.tsx`. The backend enforces the same roles independently.
- `lib/queryClient.ts`: TanStack Query in `offlineFirst` mode, persisted to localStorage (`obatek-query-cache`). It also has an offline timesheet queue in localStorage (`obatek-mutation-queue`). Inspections and their photos are queued in IndexedDB by `lib/offlineInspections.ts`. Both are sent when the signal returns, every minute while online, and after login. Anything the server refuses stays on the device with the reason until the worker sends it again or deletes it; nothing saved offline is dropped automatically.
- `vite.config.ts` configures the Workbox PWA. API responses are cached NetworkFirst in `api-cache-vN`; bump the version when worker-facing figures change, so the cache can't serve stale pay offline.
- Pages live in `pages/` (there is no `features/` folder). The `@` alias points to `src/`.

## Reference docs

- `OBATEK_DEVELOPER_GUIDE.md`: data model, endpoint list, auth flow. Its payout section predates `job_cost.py`; trust the code.
- `ESTIMATOR_FEATURE_SPEC.md`: estimator pricing rules and known placeholder values.
- `MULTI_TENANCY_PLAN.md`: the phased move to a shared, multi-company database on a new Railway project. Steps that touch a live database are marked [NIGHT] and run only when no one is online.

## Lessons

<!-- Maintained by /reflect and the weekly learning workflow. Short, specific, current. -->

- Edit repo files by relative path or through Bash; the folder name has a narrow no-break space before "PM".
- In zsh, `$VAR` holding several words isn't split; use an array or pass arguments separately.
- Install backend packages with `python3.11 -m pip --python backend/.venv/bin/python install`; the venv has no pip.
- After changing a service function's signature, grep `backend/tests` for monkeypatched lambdas and fakes of it.
- Confirm each new RLS or tenancy test fails with its protection removed; two passed for unrelated reasons.
- With two or more companies, `/api/auth/register` refuses; create local test users in a `scope_to_company` session.
- ReportLab compresses PDF text; view a PDF with `sips -s format png in.pdf --out out.png`.
- `sh .claude/hooks/check.sh` prints nothing when everything passes; read its exit code.
- Vitest mocks of `api/client` must export `BACKGROUND`, which the offline queues import.
- jsdom has no `PointerEvent`; dispatch `new Event('pointerdown')` in vitest instead.
- macOS tools are BSD: use `sed -i ''` and `cat -et`, not `cat -A`.
