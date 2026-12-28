> V3 upgrade: see [Windows upgrade and validation notes](docs/V3-UPGRADE.md). AI Settings is no longer displayed in the dashboard.

# HirePilot AI V3 — Intelligent Job Search & Career Automation Platform

HirePilot AI V3 is a multi-agent career automation platform built with Python, FastAPI, SQLAlchemy, SQLite, Google Gemini, Groq, HTML, CSS and JavaScript. It supports job discovery, resume intelligence, explainable matching, ATS-oriented resume optimization, cover letters, interview preparation, career recommendations and human-confirmed application tracking.

## What is included

- Resume upload and extraction for PDF, DOCX and TXT (12 MB default; configurable).
- Candidate profile extraction using Gemini, with Groq fallback.
- Built-in job discovery sources: Arbeitnow public Job Board API and Remotive public Remote Jobs API.
- Dashboard management for built-in and custom HTTPS RSS/Atom sources: add, remove, enable/disable, test, source status, last successful fetch, fetch counts and errors.
- Normalized job listings, duplicate detection, per-source fault isolation, source attribution and pagination.
- Job search by keyword/title, skills, location, company, source, work mode, experience, employment type and date posted; sort by recent, best match or company.
- Explainable AI matching, factual ATS resume tailoring, personalized cover letters, interview question preparation and career insights.
- Application tracking with status history, follow-up date, saved resume version and confirmation-only Applied state.
- Browser assistance opens the employer's original HTTPS URL in the user's browser. HirePilot never submits forms.
- SQLite persistence with additive migration for existing databases.
- Responsive HTML/CSS/JavaScript dashboard. No frontend framework or build step.

## V3 enhancements

- Midnight navy dashboard with cyan and violet accents, SVG logo and favicon.
- Persistent light and dark theme preferences, responsive layouts and collapsible mobile navigation.
- Mobile-friendly profile and job detail modals.
- Saved interview and career reports, restored after reload or server restart.
- Latest stored match score and reasoning retrieval without another AI generation.
- New matching rejects descriptions shorter than 15 words (a heuristic, not a quality guarantee).
- Additive SQLite migration introduces the `saved_reports` table.
- AI Settings removed from the dashboard; provider testing remains available through `/docs`.
- Updated PyMuPDF import compatibility.

## Public job source notes

### Arbeitnow

The built-in source uses `https://www.arbeitnow.com/api/job-board-api?page=1`. Arbeitnow describes this as a free public job-search API requiring no API key and notes that its listings are largely Europe-focused, with jobs integrated from ATS systems. Availability and usage policy remain controlled by the source provider. Arbeitnow asks commercial API users to contact them about a suitable arrangement before commercial-scale use. See [Arbeitnow's API announcement and documentation links](https://www.arbeitnow.com/blog/job-board-api).

### Remotive

The built-in source uses `https://remotive.com/api/remote-jobs?limit=100`. The public API does not require an API key. Remotive's terms require linking to the original Remotive job URL and crediting Remotive as the source; they prohibit passing its listings to third-party job boards. Remotive recommends fetching only a few times daily (typically no more than four) and says excessive requests may be blocked. HirePilot caches successful fetches for six hours before allowing another discovery fetch from Remotive. See [Remotive API documentation and terms](https://github.com/remotive-com/remote-jobs-api).

Custom feeds must be permitted for your intended use. HirePilot requires HTTPS, rejects private/local IP destinations and blocks redirects. Feed owners' terms and robots/access rules still apply. Do not add LinkedIn, Indeed or other feeds whose terms prohibit this use. Remotive jobs are attributed and linked to their original posting.

No job API is universally comprehensive. Job coverage, freshness and geographic availability vary by source. A field is left blank when the source does not provide it; HirePilot does not invent salary, experience, employment type or remote status.

## Multi-LLM architecture

Each agent task has independent provider routing. Defaults:

| Task | Default provider |
|---|---|
| Resume extraction | Gemini |
| Job description analysis / compatibility | Groq |
| Resume tailoring | Gemini |
| Cover letter generation | Groq |
| Interview preparation | Gemini |
| Career recommendations | Groq |

The app validates model JSON locally. Gemini Developer API JSON mode sends `response_mime_type=application/json` only; it does **not** send `response_schema` or unsupported `additionalProperties` fields. Groq uses its OpenAI-compatible Chat Completions JSON mode. Temporary network/5xx errors are retried with backoff; quota, authentication and configuration errors fall through to the configured other cloud provider. API keys and raw provider response bodies are not written to application logs.

Model IDs can change or be restricted by account, region and quota. The `.env.example` defaults use `gemini-3.6-flash` and Groq `openai/gpt-oss-120b` / `openai/gpt-oss-20b` as configured model examples, not a guarantee of current availability. Check the live official catalogs before upgrading or deploying:
- [Gemini models](https://ai.google.dev/gemini-api/docs/models)
- [Groq supported models](https://console.groq.com/docs/models)
- [Groq deprecations](https://console.groq.com/docs/deprecations)

Get credentials:
- Gemini: [Google AI Studio API keys](https://aistudio.google.com/app/apikey)
- Groq: [Groq Console API keys](https://console.groq.com/keys)

Both providers are optional at install time, but AI tasks require at least one configured provider. For the intended multi-provider fallback, configure both.

## Windows 10/11 installation

1. Install Python 3.11 or 3.12 (64-bit; original installation recommendation) from [python.org](https://www.python.org/downloads/).
   Local V3 validation also passed on Python 3.14.5.
2. Extract `HirePilot-AI-V3-Complete-Enhanced.zip` to a folder such as `C:\Apps\HirePilot`.
3. Open PowerShell in that folder.
4. Create the virtual environment:
   ```powershell
   py -3 -m venv .venv
   ```
5. Activate it:
   ```powershell
   .\.venv\Scripts\Activate.ps1
   ```
   If PowerShell blocks activation, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`, then activate again.
6. Upgrade pip and install dependencies:
   ```powershell
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```
7. Create your environment file:
   ```powershell
   Copy-Item .env.example .env
   ```
8. Edit `.env` and enter your credentials:
   ```dotenv
   GEMINI_API_KEY=your_google_ai_studio_key
   GROQ_API_KEY=your_groq_key
   ```
   Replace `SECRET_KEY` with a long random secret (for example, generate one with `python -c "import secrets; print(secrets.token_hex(32))"`). Do not share or commit `.env`.
9. Start the app:
   ```powershell
   python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```
10. Open [http://127.0.0.1:8000](http://127.0.0.1:8000). Interactive API documentation is at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).

Alternative: double-click `run_windows.bat`; it creates `.venv`, installs dependencies and copies `.env.example` if `.env` does not exist. Add API keys before using AI features.

## Database

The seven ORM models are `Candidate`, `Job`, `Match`, `Application`, `ApplicationHistory`, `JobSource` and `SavedReport`. Saved reports contain a candidate foreign key, optional job foreign key, report kind, text payload and creation timestamp. Previously unsaved reports cannot be recovered. See [architecture](docs/ARCHITECTURE.md).

The default database is `./hirepilot.db`. It is created automatically at first startup. Existing SQLite databases are preserved: startup performs `create_all` and additive `ALTER TABLE` migrations for newly introduced columns. Back up the database before upgrading. No existing candidate/job/application rows are intentionally deleted.

To use another database, set `DATABASE_URL` in `.env`, for example:
```dotenv
DATABASE_URL=sqlite:///./hirepilot.db
```
For PostgreSQL deployments, install the appropriate PostgreSQL driver and set a SQLAlchemy PostgreSQL URL. SQLite is the tested default.

## Using job discovery

1. Open **Job Discovery Sources** in the dashboard.
2. Arbeitnow and Remotive are enabled by default.
3. Click **Test** to check a source, or **Discover jobs** to fetch all enabled sources.
4. Add custom RSS/Atom feeds using their HTTPS URL. HirePilot validates the URL against local/private network destinations.
5. Toggle a source to enable or disable it. Custom feeds can be removed; built-in sources can only be disabled.
6. Filter jobs and click **Match**, **Prepare**, **Interview**, or **Open**.

Remotive refresh is intentionally throttled to a six-hour cache interval to respect its published usage guidance. If a source fails, other sources continue and its error is shown in the dashboard.

## Applications and safe browser assistance

Prepare creates a `Ready for Review` draft, including tailored resume content and a cover letter. Update statuses as you progress. The `Applied` transition is only accepted through the explicit confirmation endpoint and the UI asks you to confirm that you submitted it. HirePilot does not silently submit applications, bypass logins, defeat CAPTCHAs or claim that all employer portals support autofill.

The browser helper opens the employer's original HTTPS link in the user's browser. On a remote server, the user's own browser is opened by the dashboard client; no browser is controlled server-side.

## Deployment

For a private deployment:
1. Provision a Python 3.11/3.12 environment and persistent disk for `hirepilot.db`.
2. Configure `.env` securely through the hosting platform's secret manager.
3. Install `requirements.txt`.
4. Run:
   ```bash
   python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```
5. Put the service behind HTTPS reverse proxy (Caddy, Nginx or managed ingress), configure backups and monitor logs.

**Security deployment warning:** this starter app does not implement multi-user authentication or tenant isolation. Do not expose it directly to the public internet or store multiple people's resumes on a shared public instance without adding authentication/authorization, CSRF protections appropriate to your deployment, encrypted storage and a privacy policy. Keep it on localhost or behind a trusted VPN / authenticated reverse proxy. API keys remain server-side in `.env`.

## Configuration reference

| Variable | Purpose |
|---|---|
| `GEMINI_API_KEY`, `GROQ_API_KEY` | Provider credentials |
| `APP_NAME`, `SECRET_KEY` | Application name and private secret configuration |
| `LLM_WRITE_PROVIDER` | General writing provider |
| `GEMINI_FALLBACK_MODEL`, `GROQ_FALLBACK_MODEL` | Alternate model configuration |
| `OLLAMA_BASE_URL`, `OLLAMA_MODEL` | Optional local provider settings |
| `LLM_EXTRACT_PROVIDER` | Resume extraction provider |
| `LLM_REASON_PROVIDER` | Job analysis and matching provider |
| `LLM_RESUME_PROVIDER` | Resume tailoring provider |
| `LLM_COVER_LETTER_PROVIDER` | Cover letter provider |
| `LLM_INTERVIEW_PROVIDER` | Interview preparation provider |
| `LLM_CAREER_PROVIDER` | Career recommendations provider |
| `LLM_FALLBACK_PROVIDER` | Cross-provider fallback (`gemini` or `groq`) |
| `GEMINI_MODEL_*`, `GROQ_MODEL_*` | Per-task provider model IDs (`FAST`, `REASONING`, `WRITING`, `RESUME`, `COVER_LETTER`, `INTERVIEW`, `CAREER`) |
| `MAX_UPLOAD_MB` | Resume upload limit |
| `REQUEST_TIMEOUT_SECONDS` | Outbound provider/feed timeout |
| `DATABASE_URL` | SQLAlchemy database URL |

Ollama is optional and not started or enabled by default. To use it, install/run Ollama yourself and explicitly set a task provider to `ollama`. HirePilot does not attempt to bind port 11434.

## API endpoints

- `GET /api/health`
- `POST /api/profile/upload`, `POST /api/profile/analyze`, `GET /api/profile`
- `POST /api/jobs`, `GET /api/jobs`, `GET /api/jobs/{id}`, `POST /api/jobs/import-csv`
- `POST /api/jobs/discover`, `POST /api/jobs/discover/feeds`
- `GET /api/sources`, `POST /api/sources`, `PATCH /api/sources/{id}`, `DELETE /api/sources/{id}`, `POST /api/sources/{id}/test`
- `POST /api/jobs/{id}/match`, `POST /api/jobs/{id}/prepare`, `POST /api/jobs/{id}/interview-prep`
- `GET /api/applications`, `PATCH /api/applications/{id}`, `POST /api/applications/{id}/confirm-applied`, `GET /api/applications/{id}/history`
- `GET /api/analytics`, `GET /api/career/insights`, `POST /api/career/recommendations`
- `POST /api/browser/open/{job_id}`
- `POST /api/ai/test/{provider}`
- `GET /api/profile/text`, `PUT /api/profile`
- `GET /api/reports/{kind}`
- `GET /api/jobs/{job_id}/match`

31 route declarations are present. Route inventory does not imply exhaustive functional or security testing.

## Tests and troubleshooting

Run automated checks:
```powershell
python -m compileall -q app
python -m pip install pytest
python -m pytest -q
python -m pip check
```

Common issues:
- **AI not configured:** add `GEMINI_API_KEY` and/or `GROQ_API_KEY` to `.env`, then restart.
- **Gemini 503 / high demand:** transient failures retry; the configured Groq fallback is attempted. Check quota and model access.
- **Groq 429 / quota:** check Groq usage/limits; fallback to Gemini is attempted.
- **Unknown model / 404:** check current provider model catalog and update the matching model variable in `.env`.
- **Gemini JSON schema error:** this version deliberately uses JSON MIME mode without passing a response schema to Gemini Developer API; validation is local.
- **Feed test fails:** verify public HTTPS access, RSS/Atom response format, DNS, and source terms. Redirects and private IPs are intentionally rejected.
- **No Remotive refresh:** six-hour cache protection avoids excessive polling.
- **Port 8000 busy:** run with `--port 8001`.
- **Ollama port 11434 busy:** harmless unless you explicitly configure an agent to use Ollama; HirePilot never starts Ollama.
- **Scanned PDF has no text:** OCR is not included; use a text-based PDF or DOCX.
- **Browser helper:** if running remotely, the dashboard opens the job URL in the browser you are using; the server does not control your desktop browser.

## V3 validation results

Local Windows validation (December 2026):

| Validation | Result |
|---|---|
| Python version | 3.14.5 |
| Automated tests | 19 passed in 2.53 seconds; no warnings |
| Python compilation | Successful exit code reported |
| Dependency compatibility | No broken requirements found |
| Live Gemini and Groq requests | Successful in tested workflows |
| Desktop and mobile layouts | Manually tested |
| Light and dark themes | Manually tested |
| Interview and career reports | Persisted after reload and restart |
| Existing SQLite migration | Tested; 1,501 jobs displayed after migration |
| Database backup | Completed locally |
| Database models | 7 |
| API route declarations | 31 |

These are local validation results, not a production security certification. Full endpoint testing, live source availability, final security inspection, release packaging and fresh installation testing are not established by these results. The earlier build used mocked provider/feed tests; live provider success in the local environment does not guarantee future access.

## Responsible AI and privacy

Resume and job text is sent to the selected configured LLM provider for AI tasks. Review the providers' privacy and data-use terms before uploading sensitive personal information. AI-generated drafts may be wrong; verify every detail. The app intentionally avoids inventing credentials and requires human confirmation before marking an application submitted.

## V2 reliability update

Use the new `.env.example` as the starting point and copy your API keys privately. Groq JSON validation failures now retry in plain text mode with local schema validation; alternate configured models and providers are attempted. Temporary outages and quota errors trigger a 30-second process-local provider cooldown. In V3, independent connection/JSON tests remain available through `POST /api/ai/test/{provider}` in `/docs`; these may consume quota. If resume upload cannot reach AI, the original extracted text and a minimal email-only profile are saved, explicitly marked as local extraction. Review/edit the profile or retry AI analysis from My Profile. Uploading a new resume replaces the current candidate profile, so back up your database first. Provider/model configuration remains in `.env`; restart after changing it. Live credentials and availability are not verified by automated tests, although local live provider workflows were tested. Keep deployment private as described above.
