from pathlib import Path
import logging
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import inspect, text
from app.config import settings
from app.database import Base, engine
from app.models import JobSource
from app.routes.api import router

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
BASE_DIR=Path(__file__).resolve().parent

def initialize_database():
    Base.metadata.create_all(bind=engine)
    # Additive SQLite migration: preserves existing candidate/job/application records.
    if engine.dialect.name == "sqlite":
        additions = {
            "candidates": {"technical_skills_json":"TEXT DEFAULT '[]'","non_technical_skills_json":"TEXT DEFAULT '[]'","missing_information_json":"TEXT DEFAULT '[]'"},
            "jobs": {"employment_type":"VARCHAR(100) DEFAULT ''","salary":"VARCHAR(200) DEFAULT ''",
                     "remote_type":"VARCHAR(50) DEFAULT ''","experience_level":"VARCHAR(100) DEFAULT ''",
                     "skills_json":"TEXT DEFAULT '[]'","published_at":"DATETIME",
                     "content_hash":"VARCHAR(64) DEFAULT ''"},
            "applications": {"resume_version":"VARCHAR(255) DEFAULT ''","application_date":"DATETIME",
                             "follow_up_date":"DATETIME"},
        }
        with engine.begin() as conn:
            for table, cols in additions.items():
                existing={c["name"] for c in inspect(conn).get_columns(table)}
                for name, definition in cols.items():
                    if name not in existing:
                        conn.execute(text(f'ALTER TABLE "{table}" ADD COLUMN "{name}" {definition}'))
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_jobs_content_hash ON jobs(content_hash)"))
    from app.database import SessionLocal
    db=SessionLocal()
    try:
        for name,kind,url in [
            ("Arbeitnow","arbeitnow","https://www.arbeitnow.com/api/job-board-api?page=1"),
            ("Remotive","remotive","https://remotive.com/api/remote-jobs?limit=100")]:
            if not db.query(JobSource).filter_by(name=name).first():
                db.add(JobSource(name=name,kind=kind,url=url,enabled=True,builtin=True))
        db.commit()
    finally:
        db.close()

initialize_database()
app=FastAPI(title=settings.app_name,version="3.0.0",description="Multi-agent career intelligence and job application assistant")
app.mount("/static",StaticFiles(directory=str(BASE_DIR/"static")),name="static")
templates=Jinja2Templates(directory=str(BASE_DIR/"templates"))
app.include_router(router)

@app.get("/",response_class=HTMLResponse)
def dashboard(request:Request):
    return templates.TemplateResponse(request=request,name="index.html",context={"app_name":settings.app_name})
