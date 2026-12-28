
from pathlib import Path
import logging
import os
import secrets
import base64
import binascii

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import inspect, text

from app.config import settings
from app.database import Base, engine
from app.models import JobSource
from app.routes.api import router


# Logging configuration
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s"
)

BASE_DIR = Path(__file__).resolve().parent


# Deployment authentication configuration
IS_RENDER = os.getenv("RENDER", "").lower() == "true"

AUTH_ENABLED = IS_RENDER or (
    os.getenv("AUTH_ENABLED", "false").lower() == "true"
)

AUTH_USERNAME = os.getenv("AUTH_USERNAME", "")
AUTH_PASSWORD = os.getenv("AUTH_PASSWORD", "")


# Prevent deployment without authentication credentials
if AUTH_ENABLED and (not AUTH_USERNAME or not AUTH_PASSWORD):
    raise RuntimeError(
        "Authentication is enabled, but AUTH_USERNAME "
        "or AUTH_PASSWORD is missing."
    )


# Database initialization
def initialize_database():
    Base.metadata.create_all(bind=engine)

    # Additive SQLite migration:
    # Preserves existing candidate/job/application records.
    if engine.dialect.name == "sqlite":
        additions = {
            "candidates": {
                "technical_skills_json": "TEXT DEFAULT '[]'",
                "non_technical_skills_json": "TEXT DEFAULT '[]'",
                "missing_information_json": "TEXT DEFAULT '[]'",
            },
            "jobs": {
                "employment_type": "VARCHAR(100) DEFAULT ''",
                "salary": "VARCHAR(200) DEFAULT ''",
                "remote_type": "VARCHAR(50) DEFAULT ''",
                "experience_level": "VARCHAR(100) DEFAULT ''",
                "skills_json": "TEXT DEFAULT '[]'",
                "published_at": "DATETIME",
                "content_hash": "VARCHAR(64) DEFAULT ''",
            },
            "applications": {
                "resume_version": "VARCHAR(255) DEFAULT ''",
                "application_date": "DATETIME",
                "follow_up_date": "DATETIME",
            },
        }

        with engine.begin() as conn:
            for table, cols in additions.items():
                existing = {
                    c["name"]
                    for c in inspect(conn).get_columns(table)
                }

                for name, definition in cols.items():
                    if name not in existing:
                        conn.execute(
                            text(
                                f'ALTER TABLE "{table}" '
                                f'ADD COLUMN "{name}" {definition}'
                            )
                        )

            conn.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS "
                    "ix_jobs_content_hash ON jobs(content_hash)"
                )
            )

    from app.database import SessionLocal

    db = SessionLocal()

    try:
        for name, kind, url in [
            (
                "Arbeitnow",
                "arbeitnow",
                "https://www.arbeitnow.com/api/job-board-api?page=1",
            ),
            (
                "Remotive",
                "remotive",
                "https://remotive.com/api/remote-jobs?limit=100",
            ),
        ]:
            if not db.query(JobSource).filter_by(name=name).first():
                db.add(
                    JobSource(
                        name=name,
                        kind=kind,
                        url=url,
                        enabled=True,
                        builtin=True,
                    )
                )

        db.commit()

    finally:
        db.close()


# Initialize database
initialize_database()


# FastAPI application
app = FastAPI(
    title=settings.app_name,
    version="3.0.0",
    description=(
        "Multi-agent career intelligence "
        "and job application assistant"
    ),
)


# Authentication middleware
@app.middleware("http")
async def authentication_middleware(request: Request, call_next):

    # Allow public health checks without exposing user data
    if (
        request.url.path == "/health"
        and request.method == "GET"
    ):
        return await call_next(request)

    # Keep local development accessible
    if not AUTH_ENABLED:
        return await call_next(request)

    authorization = request.headers.get("Authorization", "")

    scheme, _, credentials = authorization.partition(" ")

    if scheme.lower() == "basic":
        try:
            decoded = base64.b64decode(
                credentials,
                validate=True
            ).decode("utf-8")

            username, separator, password = decoded.partition(":")

            username_valid = secrets.compare_digest(
                username.encode("utf-8"),
                AUTH_USERNAME.encode("utf-8")
            )

            password_valid = secrets.compare_digest(
                password.encode("utf-8"),
                AUTH_PASSWORD.encode("utf-8")
            )

            if separator and username_valid and password_valid:
                response = await call_next(request)
                response.headers["Cache-Control"] = "no-store"
                return response

        except (ValueError, UnicodeError, binascii.Error):
            pass

    return Response(
        content="Authentication required.",
        status_code=401,
        headers={
            "WWW-Authenticate": 'Basic realm="HirePilot AI"',
            "Cache-Control": "no-store",
        },
    )


# Health check endpoint for Render
@app.get("/health", include_in_schema=False)
def health_check():
    return {
        "status": "healthy"
    }


# Static files
app.mount(
    "/static",
    StaticFiles(directory=str(BASE_DIR / "static")),
    name="static",
)


# HTML templates
templates = Jinja2Templates(
    directory=str(BASE_DIR / "templates")
)


# API routes
app.include_router(router)


# Dashboard
@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "app_name": settings.app_name
        },
    )
