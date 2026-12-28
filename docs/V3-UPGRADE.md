# V3 visual and persistence upgrade

The dashboard defaults to midnight navy, with cyan/violet accents, a graphical SVG navigation logo and favicon, a saved light theme and collapsible mobile navigation. AI Settings is removed from the UI; provider health/test API routes remain available in /docs. Saved interview and career reports use a new additive SQLite table. Previously unsaved reports cannot be recovered. Match displays use the latest stored score and viewing reasoning no longer generates another match. Very short job descriptions are rejected for new matching. The 15-word threshold is a heuristic, not a guarantee of description quality.

## Windows upgrade
Stop the old server. Extract into D:\HirePilot-AI-V3. Copy your private .env and SQLite database from your stopped V2 installation to the new folder (if using a custom DATABASE_URL, preserve its configuration and back up that database first). Do not upload these files. If starting fresh, copy .env.example to .env and enter your Gemini and Groq API keys. Model defaults follow the user's last reported working Gemini model; live availability is not verified. Keep your working model settings in .env.

```powershell
cd D:\HirePilot-AI-V3
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```
Open http://127.0.0.1:8000. Tables are created on startup without deleting existing records. For provider tests use /docs and the existing POST /api/ai/test/{provider} endpoint. Never expose this single-user application publicly without authentication and access controls.

## Validation and scope
Existing automated tests plus a new saved-report database test run locally. Python compilation and JavaScript syntax checks performed. No live provider calls or browser/mobile visual tests performed for V3. New external sources, PDF/DOCX export, authentication, reminders, and Docker deployment are not implemented in this visual/persistence upgrade. Existing features remain in the source. Verify the theme, mobile menu, report selection after reload/restart, and application tracker locally.
