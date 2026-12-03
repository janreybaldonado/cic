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

Students and graduates are data subjects represented by records, not login roles. Admin account creation requires an email and a 12-character minimum password; registrar accounts require an institution assignment, while analyst and administrator accounts cannot be institution-scoped. Sign-in emails are not verified or used for password-reset delivery. Confirm participants and data-sharing permissions before entering real records.

## Working workflows

- Regional Z-score analytics and enrollment recommendations
- Skill-level Z-score normalization from explicitly tagged program and vacancy data
- Academic-term capacity proposals with explicit administrator approval and rationale
- Graduate-to-vacancy candidate matching using exact occupation or explicit shared skill tags (manual review required)
- Create and manage HEI, academic program, student, and graduate records through APIs
- Student/graduate CSV import and scoped CSV export
- Retention scan, alert resolution, and intervention records
- Labor signal entry, provenance-aware aggregate CSV snapshots, and authorized DOLE/PESO JSON feed adapters
- Persisted compliance statuses, summary report export, and audit trail
- Proposal-deliverable tracking for data readiness, ethics/privacy, integrations, analytics validation, pilot evaluation, training, and handover
- JWT login, hashed passwords, and institution-level record scoping

The Proposal Delivery page starts with unverified project tasks marked “Not started.” Administrators can assign owners and due dates, record evidence references, and track progress; users can view the tracker. “Verified” is an internal tracking status only and does not grant external ethics, privacy, agency, or institutional approval. Evidence references are not file uploads; do not enter credentials or student personal data. The summary report includes deliverable status counts.

Student risk is recalculated when student records are created or updated, as well as by an explicit retention scan. Skill analytics and matching require skill tags; the system does not infer a skill taxonomy from program names. Capacity outputs are planning proposals, not automatic enrollment restrictions. The proposal does not define validated thresholds or a skill taxonomy, so those must be approved by CHED/NIR stakeholders before operational policy use.

Graduate degree-match status is only valid for employed graduates. The match rate is calculated as degree-matched employed graduates divided by all employed graduates.

The provisional capacity recommendation is `round(base_capacity * (1 + clamp(0.08 * demand_z, -0.15, 0.25)) * (0.85 + 0.15 * clamp(employment_rate, 0.5, 1.0)))`; a zero base capacity remains zero. `demand_z` is computed across NIR program vacancy values, and `employment_rate = employed graduates / graduates` (zero if there are no graduates). Program action labels use graduates-to-demand ratio thresholds of 1.25 and 0.85. These are implementation assumptions, not a proposal-specified or externally validated policy; admins must review every proposed cap.

Student contact fields are optional, require explicit alert consent, and are encrypted with `PII_ENCRYPTION_KEY`. Email delivery uses SMTP settings; SMS delivery uses an HTTPS JSON endpoint (`SMS_API_URL`, `SMS_API_KEY`) accepting `{ "to": "...", "message": "..." }`. Unconfigured sends remain visible as pending; failed sends can be retried by an administrator. Generate a Fernet key with `backend\.venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` and store it as a secret. Do not collect real student contact data or enable messaging until institutional privacy/ethics approval and informed consent are in place.

For local development, copy `.env.example` to `.env` in the project root and fill in the values you need. The backend loads that root `.env` when it starts; `.env` is ignored by Git. Gmail SMTP uses `smtp.gmail.com` on port `465`; set `SMTP_USERNAME` and `SMTP_FROM` to the Gmail account and put a Google App Password (not the regular account password) in `SMTP_PASSWORD`. Never commit or share `.env`.

Seed rows are sample data, not official institutional or labor-market statistics. Live feeds require authorized URLs and credentials. Configure the `*_FEED_URL` and `*_FEED_API_KEY` variables in [.env.example](./.env.example) for DOLE, PESO, DepEd, PhilJobNet, and industry feeds. Feed payloads must be JSON arrays (or `{ "data": [...] }`) with `occupation`, `category`, `vacancies`, and `province`; `monthly_growth` and `source` are optional.

Administrators and labor analysts can upload aggregate labor-signal CSVs from the Labor Signals page. Use the downloadable template with these columns: `occupation,category,vacancies,province,source,reporting_period`; optional columns are `monthly_growth,skill_tags,source_url`. A file must be a complete snapshot for exactly one source and one reporting period. Re-importing updates matching rows and removes omitted rows previously uploaded for that source; manually entered and feed records are not removed. Empty optional values are accepted, and blank growth defaults to zero. Unsupported columns are rejected to prevent importing personal data. Upload provenance records that data was uploaded; it does not establish that the source is official, authorized, or approved. Confirm data-sharing permission and source reliability before importing.

## Render deployment

1. Push this project to a Git provider connected to Render.
2. Create the services from `render.yaml`; it provisions the frontend, API, and PostgreSQL 16 database.
3. Set `INITIAL_ADMIN_PASSWORD` in the API service **before its first deployment**. This becomes the initial `admin` password; it is not seeded as the demo password in production.
4. Set `PII_ENCRYPTION_KEY` and, if approved, SMTP/SMS provider secrets. Back up the encryption key securely; losing it makes encrypted contact fields unreadable.
5. Configure authorized feed URLs/keys and institution-specific data only after approvals.
6. Review the frontend/API origin and Render environment variables, then verify `/openapi.json` and the login flow.

The Render blueprint is deployment configuration; it does not deploy itself. External provider access, institutional data-sharing agreements, IRB/privacy approvals, backups, and operational monitoring require the project owners' authorization and account configuration.
