# HirePilot AI architecture

## Request flow

FastAPI serves the Jinja2 dashboard, static HTML/CSS/JavaScript assets and JSON API. SQLAlchemy persists candidate, job, source, match, application and application-history records in SQLite by default. Startup performs additive SQLite schema upgrades and seeds built-in job sources; it does not delete existing rows.

## Specialist agents and model routing

1. **Resume Intelligence Agent** — PyMuPDF / python-docx / TXT extraction, then structured factual profile extraction.
2. **Job Discovery Agent** — built-in Arbeitnow and Remotive adapters plus user-managed RSS/Atom feeds; normalizes source fields, records source status, and deduplicates by canonical URL or an exact title/company/location/description signature.
3. **Job Description & Matching Agent** — analyzes requirements, compares candidate evidence, scores compatibility and identifies skill gaps.
4. **Resume Optimization Agent** — generates factual ATS-oriented summaries, skills and project bullets.
5. **Cover Letter Agent** — writes a role-specific letter using the candidate profile and source job description.
6. **Interview Preparation Agent** — generates technical and HR questions with answer outlines.
7. **Application Management Agent** — stores drafts, resume version, cover letter, follow-up date and append-only status history. `Applied` requires explicit user confirmation.
8. **Career Intelligence Agent** — aggregates source-provided skills and can produce AI learning recommendations grounded in those aggregates.

Provider and model routing are configured per task. Gemini Developer API structured output uses JSON MIME mode without transmitting a response schema; JSON is parsed and validated locally. Groq uses its OpenAI-compatible JSON mode. Temporary failures retry with backoff and then route to the alternate cloud provider. Ollama is optional and never launched by HirePilot.

## Job-source controls

`JobSource` records built-in and custom source metadata, enabled state, last status, last error, last successful fetch, last fetched count and cumulative jobs added. Custom feed URLs must be HTTPS and resolve exclusively to public IP addresses. Redirects are blocked. Feed operators remain responsible for permissions and terms of use. Remotive results are linked to their original listings, attributed and cached for six hours between refreshes.

## Data model

- `Candidate` has many `Match` records.
- `Job` has many `Match` and `Application` records.
- `Application` belongs to one `Job` and has many `ApplicationHistory` records.
- `JobSource` stores source configuration and operational status.

The dashboard uses plain HTML, CSS and JavaScript; no frontend build process is required. Application preparation is draft-only. Employer pages open in the user's browser; no form submission or portal bypass is automated.
