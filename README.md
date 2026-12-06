# Negros Island Region Graduate Supply and Demand System

The application is a React/TypeScript frontend and FastAPI backend for regional HEI workforce analytics. CHMSU is included as one of the NIR institutions; the analytics comparison group covers all configured NIR programs.

## Stack

- Frontend: React, TypeScript, Vite, Tailwind CSS
- Backend: FastAPI, SQLAlchemy, Alembic
- Production database: PostgreSQL 16
- Local development database: SQLite
- Hosting blueprint: Render (`render.yaml`)

## Run locally

Create/install the Python environment once:

```powershell
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
npm --prefix frontend install
```

In separate terminals:

```powershell
backend\.venv\Scripts\python.exe -m alembic upgrade head
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8001
npm --prefix frontend run dev
```

Use only this project's current URLs: open `http://localhost:5173`; FastAPI documentation is at `http://127.0.0.1:8001/docs`. The Vite server is pinned to port 5173 and will fail clearly if that port is occupied rather than silently starting on another port. The older `http://localhost:3000` and API `http://127.0.0.1:8000` instances are not launched by this project's current configuration.

The seed database contains illustrative sample records (currently 4 institutions and 7 programs), not a complete NIR institution/program census. Z-scores compare all records currently entered, so do not treat them as region-representative until participating HEI coverage and reporting periods have been verified.

Local demo accounts (development only):

| Role | Email sign-in | Fresh local seed password |
|---|---|---|
| Regional administrator | `nir.admin@example.test` | `admin123` |
| CHMSU registrar | `chmsu.registrar@example.test` | `chmsu123` |
| Labor analyst | `labor.analyst@example.test` | `analyst123` |

These `.test` addresses are local sign-in identifiers, not real mailboxes. Seed passwords are for a fresh local demo only. The local pilot passwords may differ after account provisioning; never use the seed passwords or placeholder addresses for production.

## Pilot users and access

- **Regional administrator:** manages user accounts, institutions, compliance settings, regional data, and capacity-plan approvals.
- **Institution registrar:** must be assigned to one existing HEI. The account can maintain student and graduate records only for that institution, view its records and regional analytics, and run retention workflows. It cannot manage users, import labor snapshots, or synchronize regional feeds.
- **Labor analyst:** can review regional analytics and graduate-tracer outcomes, manage/import labor signals, and synchronize configured authorized feeds. It cannot manage user accounts or access the student-record listing. Individual student alert details are hidden from this role; aggregate risk and alert counts remain available.

Students and graduates are data subjects represented by records, not login roles. Admin account creation requires a valid email; registrar accounts require an institution assignment, while analyst and administrator accounts cannot be institution-scoped. The system emails new accounts a one-time password setup link that expires after 48 hours; users choose their own password before signing in. Account creation requires configured email delivery and `FRONTEND_ORIGINS`; if delivery fails, no account is retained. Confirm participants and data-sharing permissions before entering real records.

## Working workflows

- Regional Z-score analytics and enrollment recommendations
- Skill-level Z-score normalization from explicitly tagged program and vacancy data
- Academic-term capacity proposals with explicit administrator approval and rationale
- Graduate-to-vacancy candidate matching using exact occupation or explicit shared skill tags (manual review required)
- Create and manage HEI, academic program, student, and graduate records through APIs
- Student/graduate CSV import and scoped CSV export
- Retention scan, alert resolution, auditable intervention records, and follow-up dates
- Labor signal entry, provenance-aware aggregate CSV snapshots, and authorized DOLE/PESO JSON feed adapters
- Persisted compliance statuses, summary report export, and audit trail
- Proposal-deliverable tracking for data readiness, ethics/privacy, integrations, analytics validation, pilot evaluation, training, and handover
- PSA employment-by-occupation indicator storage/import, kept separate from vacancy observations and vacancy Z-score calculations

### Vacancy data for NIR analytics

Vacancy signals used by regional analytics must have a dated reporting period and one of these geographies: Negros Occidental, Negros Oriental, Siquijor, Bacolod City, or Negros Island Region. National PSA vacancy estimates must not be entered as NIR vacancy counts. Legacy out-of-region rows are omitted from active vacancy analytics and reported in the dashboard's vacancy data quality panel.

Use **Labor Signals → Download vacancy CSV template** for manual snapshot uploads. The JSON feed endpoints configured through the `*_FEED_URL` settings must return either a JSON list or `{ "data": [...] }` with each record containing `occupation`, `category`, `vacancies`, `province`, and a dated `reporting_period`; optional values include `monthly_growth`, `source`, `source_url`, and `skill_tags`. Configure only an authorized HTTPS endpoint and never treat endpoint configuration as evidence of authorization or representative NIR coverage. Analytics displays active source, period, geography, category, and skill-tag coverage for review.

The PhilJobNet integration requires an authorized feed and uses complete-snapshot semantics so removed or expired source rows do not remain in analytics. Its response must be an object shaped as `{ "complete_snapshot": true, "source": "PhilJobNet", "reporting_period": "2026-Q4", "data": [{ "occupation": "...", "category": "...", "vacancies": 12, "province": "Negros Occidental", "source_url": "https://philjobnet.gov.ph/...", "skill_tags": [] }] }`. The period must be `YYYY-MM` or `YYYY-Qn`; each row must provide an actual numeric openings count. An explicitly complete empty `data` list clears the prior PhilJobNet snapshot. The importer rejects ad listings without an openings count, partial snapshots, mixed periods, and out-of-region records. It does not infer skills from job titles/descriptions. Publicly viewable PhilJobNet ads do not by themselves grant bulk-feed authorization; request an approved export/API from DOLE BLE or a participating PESO before configuring `PHILJOBNET_FEED_URL` and `PHILJOBNET_FEED_API_KEY`.
- JWT login, hashed passwords, and institution-level record scoping

The Proposal Delivery page starts with unverified project tasks marked “Not started.” Administrators can assign owners and due dates, record evidence references, and track progress; users can view the tracker. “Verified” is an internal tracking status only and does not grant external ethics, privacy, agency, or institutional approval. Evidence references are not file uploads; do not enter credentials or student personal data. The summary report includes deliverable status counts.

Student risk is recalculated when student records are created or updated, as well as by an explicit retention scan. Skill analytics and matching require skill tags; the system does not infer a skill taxonomy from program names. Capacity outputs are planning proposals, not automatic enrollment restrictions. The proposal does not define validated thresholds or a skill taxonomy, so those must be approved by CHED/NIR stakeholders before operational policy use.

Graduate degree-match status is only valid for employed graduates. The match rate is calculated as degree-matched employed graduates divided by all employed graduates.

Z-score analytics use `z = (x - mean) / standard deviation`. Administrators can choose population (`N`) or sample (`N-1`) standard deviation separately for program-demand and skill-demand analytics on the Z-Score Analytics page. A zero-variance comparison group returns `Z = 0`; sample mode also returns zero when fewer than two observations exist. Program demand uses category vacancy totals from the latest available labor-signal reporting period; when no category signal exists it uses the manually entered program demand. A category with one dated period uses it; multiple periods must be consistently formatted as `YYYY-MM` or `YYYY-Qn`, and the latest is selected. Placeholder or ambiguous periods such as `Demo data` and `Unspecified` use manual demand.

The same page lets administrators edit and persist the capacity recommendation parameters: demand Z-score weight, minimum and maximum capacity adjustment, placement-rate floor, ceiling and weight, and graduates-to-demand thresholds for increase/reduce actions. The current configured capacity equation is `round(base_capacity * (1 + clamp(demand_weight * demand_z, minimum_adjustment, maximum_adjustment)) * (1 - placement_weight + placement_weight * clamp(placement_rate, placement_floor, placement_ceiling)))`. Capacity recommendations use the saved values and include them in the calculation rationale. Initial values are provisional implementation defaults, not a proposal-specified or externally validated policy; administrators should review every cap and validate settings with CHED/NIR stakeholders before adoption. Settings changes are audit-logged.

Student contact fields are optional, require explicit alert consent, and are encrypted with `PII_ENCRYPTION_KEY`. Email delivery uses SMTP settings; SMS delivery uses an HTTPS JSON endpoint (`SMS_API_URL`, `SMS_API_KEY`) accepting `{ "to": "...", "message": "..." }`. Unconfigured sends remain visible as pending; failed sends can be retried by an administrator. Generate a Fernet key with `backend\.venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` and store it as a secret. Do not collect real student contact data or enable messaging until institutional privacy/ethics approval and informed consent are in place.

For local development, copy `.env.example` to `.env` in the project root and fill in the values you need. The backend loads that root `.env` when it starts; `.env` is ignored by Git. Password reset links and opted-in alert email use the Brevo transactional email API over HTTPS when `BREVO_API_KEY` and `BREVO_FROM` are configured. Register and verify the sender address in Brevo, and store the API key as a secret; never commit or share it. Local or paid deployments can alternatively use authenticated SMTP. Password reset links expire after 30 minutes and are single-use.

Render Free web services block outbound SMTP on ports 25, 465, and 587, so the Render Blueprint uses Brevo's HTTPS API instead. Set the `BREVO_API_KEY` secret in the API service's Render environment and verify `BREVO_FROM` as a sender in Brevo. The free Brevo plan currently includes up to 300 sends per day; provider terms and limits can change.

Seed rows are sample data, not official institutional or labor-market statistics. Live feeds require authorized HTTPS endpoints and the provider's approved authentication method. Configure the `*_FEED_URL` and, when required by the provider, `*_FEED_API_KEY` variables in [.env.example](./.env.example) for DOLE, PESO, DepEd, PhilJobNet, and industry feeds. Feed payloads must be JSON arrays (or `{ "data": [...] }`) with `occupation`, `category`, `vacancies`, `province`, and a dated `reporting_period`; `monthly_growth` and `source` are optional. Pilot Operations reports endpoint configuration and the last successful sync. A configured endpoint is not proof of authorization, and sync failures remain visible to the user who runs the test.

Administrators and labor analysts can upload aggregate labor-signal CSVs from the Labor Signals page. Use the downloadable template with these columns: `occupation,category,vacancies,province,source,reporting_period`; optional columns are `monthly_growth,skill_tags,source_url`. Use `YYYY-MM` months or `YYYY-Qn` quarters consistently within each category when multiple snapshots exist so analytics can select the latest period. A file must be a complete snapshot for exactly one source and one reporting period. Re-importing updates matching rows and removes omitted rows previously uploaded for that source; manually entered and feed records are not removed. Empty optional values are accepted, and blank growth defaults to zero. Unsupported columns are rejected to prevent importing personal data. Upload provenance records that data was uploaded; it does not establish that the source is official, authorized, or approved. Confirm data-sharing permission and source reliability before importing.

## Render deployment

1. Push this project to a Git provider connected to Render.
2. Create the services from `render.yaml`; it provisions the frontend, API, and PostgreSQL 16 database.
3. Set `INITIAL_ADMIN_PASSWORD` in the API service **before its first deployment**. This becomes the initial `admin` password; it is not seeded as the demo password in production.
4. Set `PII_ENCRYPTION_KEY` and, if approved, SMTP/SMS provider secrets. Back up the encryption key securely; losing it makes encrypted contact fields unreadable.
5. Configure authorized feed URLs/keys and institution-specific data only after approvals.
6. Review the frontend/API origin and Render environment variables, then verify `/openapi.json` and the login flow.

The Render blueprint is deployment configuration; it does not deploy itself. External provider access, institutional data-sharing agreements, IRB/privacy approvals, backups, and operational monitoring require the project owners' authorization and account configuration.
