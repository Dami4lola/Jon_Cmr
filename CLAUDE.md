# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

OBATEK Worker Portal: a workforce management app (timesheets, jobs, estimates, invoices, payroll, job financials, inspections) with a FastAPI backend and a React PWA frontend. `agents.md` holds the project's coding preferences (domain naming, no "what" comments, one-thing functions, no emojis in code) and they apply here. Some file paths in `agents.md` are out of date; the real locations are listed below.

## Commands

Backend (run from `backend/`, Python 3.11):

```bash
pip install -r requirements.txt
cp .env.example .env              # SECRET_KEY is required; it has no default
./scripts/dev-db.sh               # fresh local DB: create_all + alembic stamp head
uvicorn app.main:app --reload     # http://localhost:8000, Swagger at /docs
alembic upgrade head              # only for applying new migrations to an existing DB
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

All checks the Stop hook runs (compile, pytest, tsc, vitest), from the repo root: `sh .claude/hooks/check.sh`. The PostToolUse hook also syntax-checks each edited file and rejects Alembic migrations that lack the existence or SQLite guards described below.

## Architecture

### Backend (`backend/app/`)

- `main.py` mounts one router per module in `api/` under `/api/<resource>`. On startup the lifespan runs `create_db_and_tables()` and `seed_roles()`, and starts the APScheduler SMS reminder job only if Twilio is configured.
- `api/deps.py` is where RBAC lives. Routes take typed dependencies (`CurrentUser`, `CurrentWorker`, `ManagerUser`, `AdminUser`, `EstimatorUser`, `DBSession`) instead of checking roles inline. The roles are worker, estimator (worker plus the estimate calculator), manager and admin; `User.is_manager`, `is_admin` and `can_use_estimator` hold the role logic.
- `config.py` reads `.env`. `OFFICE_ADDRESS`, `COMPANY_CARD_DIGITS` and `AWS_S3_BUCKET_NAME` have hard-coded defaults that belong to the original business, and the PDF logo is `services/justjon_logo.png`; these matter for the multi-tenancy work.
- `models/` holds the SQLModel tables, `schemas/` the request and response models, `services/` the business logic, PDFs (ReportLab) and integrations (S3, Resend, Twilio, distance, SerpApi material pricing).

### The money engine: `services/job_cost.py`

This is the single source of truth for what a timesheet costs the company (payroll) and what it bills the client (invoices, Job Financials). `api/payroll.py`, `api/invoices.py`, `api/timesheets.py` and `api/financials.py` all import from it. Read the module docstring before touching any pay or billing figure. The key rules:

- Constants live at the top: `HST_RATE` (13%), `MINIMUM_HOURS` (4), `LABOUR_RATE`, `REDSEAL_RATE`, `BILLABLE_KM_RATE`, `KM_RATE_OWN_VEHICLE`. Hours round to the quarter hour, the break is subtracted, then the 4-hour floor applies.
- Cost and billing differ only in the labour rate (worker's `hourly_rate` vs the billed-out or Red Seal rate), the travel rate, and HST (subcontractor HST on cost vs 13% to the client). Materials pass through at cost on both sides.
- Invariant: `financials.total_cost - company_materials_cost == payroll.grand_total` for the same timesheets.
- The stored `Timesheet.calculated_pay` column is broken legacy (the old `services/payout.py` that wrote it is gone). Never read it for a figure. The `calculated_pay` field in the timesheet response schema keeps the name because the frontend reads it, but it is computed by `job_cost`.
- The characterization tests (`tests/test_invoice_characterization.py`, `tests/test_payroll_characterization.py`) pin current outputs. If a change to pricing is intentional, re-baseline them in the same commit.

Invoices auto-number as `INV-YYYY-NNNN` and estimates as `EST-YYYY-NNNN` through `services/document_numbers.py`; the invoice start number is a manager setting (`/api/settings/invoice-start-number`). A job can have several invoices (progress billing, invoice periods).

### Estimates

`api/estimates.py` and `components/EstimateCalculator.tsx` implement the estimator in `ESTIMATOR_FEATURE_SPEC.md`. An accepted estimate converts into a job (`services/job_prep.py` derives the job scope and "what to bring" list). `/quote` is a public, unauthenticated quick-quote page.

### Distance

`services/distance.py` measures from `OFFICE_ADDRESS` to the job site with Google Distance Matrix, and falls back to Mapbox when Google is unavailable.

### Database and migrations

Production is Postgres (Railway). Local dev and tests use SQLite; `tests/conftest.py` sets `SECRET_KEY` and a SQLite `DATABASE_URL` before importing the app.

`start.sh` runs `SQLModel.metadata.create_all()` before `alembic upgrade head`, and stamps head on a fresh database. So:

- Every migration `upgrade()` must check `inspector.get_table_names()` / `inspector.get_columns()` before `op.create_table()` / `op.add_column()`, or the deploy fails with DuplicateTable/DuplicateColumn.
- Guard `op.alter_column(type_=...)` with `conn.dialect.name != "sqlite"` (see `0025`). SQLite also doesn't enforce numeric precision, so a passing test doesn't prove Postgres will accept the value.
- Never run `alembic upgrade head` on an empty database. Migrations 0002-0013 and 0016 predate the guard rule; use `scripts/dev-db.sh`.
- The `Procfile` skips migrations; production must run `start.sh`.

### Frontend (`frontend/src/`)

- `api/` has a typed module per resource on top of the shared axios instance in `api/client.ts` (bearer token, 401 handling, user-facing error messages). `VITE_API_URL` is read at build time.
- `store/authStore.ts` (Zustand) holds the user and the role checks (`isManager()`, `isAdmin()`, `isEstimator()`). `components/layout/ProtectedRoute.tsx` gates routes with the `requireManager`, `requireAdmin` and `requireEstimator` props in `App.tsx`. The backend enforces the same roles independently.
- `lib/queryClient.ts`: TanStack Query in `offlineFirst` mode, persisted to localStorage (`obatek-query-cache`). It also has a manual offline mutation queue (`queueMutationIfOffline`, replayed on the `online` event, at most 3 retries).
- `vite.config.ts` configures the Workbox PWA. API responses are cached NetworkFirst in `api-cache-vN`; bump the version when worker-facing figures change, so the cache can't serve stale pay offline.
- Pages live in `pages/` (there is no `features/` folder). The `@` alias points to `src/`.

## Reference docs

- `OBATEK_DEVELOPER_GUIDE.md`: data model, endpoint list, auth flow. Its payout section predates `job_cost.py`; trust the code.
- `ESTIMATOR_FEATURE_SPEC.md`: estimator pricing rules and known placeholder values.
- `MULTI_TENANCY_PLAN.md`: the phased move to a shared, multi-company database on a new Railway project. Steps that touch a live database are marked [NIGHT] and run only when no one is online.

## Lessons

<!-- Maintained by /reflect and the weekly learning workflow. Short, specific, current. -->
