import json
import socket
from unittest.mock import patch

import pytest
from app.models import Candidate, Job, Application, ApplicationHistory, JobSource, Match
from app.database import Base
from app.services.job_sources import _normalize, fingerprint, validate_public_url
from app.services import llm

def test_models_have_bidirectional_relationships():
    assert hasattr(Application, "job")
    assert hasattr(Job, "applications")
    assert hasattr(Candidate, "matches")
    assert hasattr(Match, "candidate")
    assert hasattr(Application, "history")
    assert hasattr(JobSource, "last_success_at")

def test_application_job_join_fields():
    assert "job_id" in Application.__table__.columns
    assert "title" in Job.__table__.columns
    assert "application_id" in ApplicationHistory.__table__.columns

def test_normalize_public_job_and_optional_fields():
    job = _normalize({
        "title":"Python Engineer","company_name":"Example Ltd","location":"Remote",
        "description":"Build APIs","url":"https://jobs.example.org/1",
        "job_type":"full_time","salary":"INR 10-15 LPA","remote":True,
        "tags":["Python","FastAPI"],"publication_date":"2026-12-01"
    }, "Test")
    assert job["title"] == "Python Engineer"
    assert job["company"] == "Example Ltd"
    assert job["remote_type"] == "Remote"
    assert json.loads(job["skills_json"]) == ["Python","FastAPI"]
    assert job["salary"] == "INR 10-15 LPA"
    assert job["published_at"] is not None

def test_normalize_skips_incomplete_or_non_https_jobs():
    assert _normalize({"title":"Missing desc","url":"https://example.org"}, "Test") is None
    assert _normalize({"title":"Bad URL","description":"desc","url":"http://example.org"}, "Test") is None

def test_duplicate_fingerprint_uses_url():
    a={"url":"https://jobs.example.org/role/1","title":"A"}
    b={"url":"https://jobs.example.org/role/1","title":"Different title"}
    assert fingerprint(a) == fingerprint(b)

def test_custom_feed_url_rejects_private_and_http(monkeypatch):
    monkeypatch.setattr(socket,"getaddrinfo",lambda *a,**k:[(None,None,None,None,("127.0.0.1",443))])
    with pytest.raises(ValueError,match="Private"):
        validate_public_url("https://internal.example/feed.xml")
    with pytest.raises(ValueError,match="HTTPS"):
        validate_public_url("http://example.org/feed.xml")

def test_custom_feed_url_accepts_public_https(monkeypatch):
    monkeypatch.setattr(socket,"getaddrinfo",lambda *a,**k:[(None,None,None,None,("93.184.216.34",443))])
    assert validate_public_url("https://example.org/jobs.xml") == "https://example.org/jobs.xml"

def test_gemini_json_mode_does_not_send_schema(monkeypatch):
    captured={}
    class Response:
        text='{"ok":true}'
    class Models:
        def generate_content(self, **kwargs):
            captured.update(kwargs)
            return Response()
    class Client:
        def __init__(self, **kwargs): self.models=Models()
        def __enter__(self): return self
        def __exit__(self,*args): pass
    monkeypatch.setattr(llm,"genai",type("G",(),{"Client":Client}))
    monkeypatch.setattr(llm,"types",type("T",(),{"GenerateContentConfig":lambda **kw:type("Config",(),kw)(),"HttpOptions":lambda **kw:kw}))
    monkeypatch.setattr(llm.settings,"gemini_api_key","test-key")
    assert llm._gemini_call("gemini-test","prompt",{"type":"object"}) == '{"ok":true}'
    config=captured["config"]
    assert getattr(config,"response_mime_type",None) == "application/json"
    assert not hasattr(config,"response_schema") or getattr(config,"response_schema",None) is None

def test_json_output_validation_rejects_invalid_shape(monkeypatch):
    monkeypatch.setattr(llm,"generate",lambda *a,**k:'{"count":"not-number"}')
    with pytest.raises(llm.LLMError,match="incompatible JSON"):
        llm.generate_object("reason","prompt",{"type":"object","properties":{"count":{"type":"integer"}}})

def test_provider_fallback_routes_role(monkeypatch):
    calls=[]
    monkeypatch.setitem(llm.ROLE_PROVIDERS,"reason","groq")
    monkeypatch.setattr(llm.settings,"llm_fallback_provider","gemini")
    def fake_call(provider,model,prompt,schema):
        calls.append((provider,model))
        if provider=="groq": raise RuntimeError("503 temporary unavailable")
        return "ok"
    monkeypatch.setattr(llm,"_call",fake_call)
    monkeypatch.setattr(llm.time,"sleep",lambda *_:None)
    assert llm.generate("reason","prompt") == "ok"
    assert calls[0][0]=="groq" and calls[-1][0]=="gemini"


def test_groq_json_mode_and_provider_request(monkeypatch):
    captured={}
    class Response:
        def raise_for_status(self): pass
        def json(self): return {"choices":[{"message":{"content":'{"ok":true}'}}]}
    def fake_post(url, **kwargs):
        captured["url"]=url; captured.update(kwargs); return Response()
    monkeypatch.setattr(llm.settings,"groq_api_key","mock-groq-key")
    monkeypatch.setattr(llm.httpx,"post",fake_post)
    result=llm._groq_call("openai/gpt-oss-20b","return JSON",{"type":"object"})
    assert result == '{"ok":true}'
    assert captured["json"]["response_format"] == {"type":"json_object"}
    assert captured["headers"]["Authorization"] == "Bearer mock-groq-key"

def test_save_jobs_deduplicates_in_database():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.database import Base
    from app.routes.api import _save_jobs
    engine=create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    db=sessionmaker(bind=engine)()
    row={"title":"Data Analyst","company":"Acme","location":"Remote",
         "description":"SQL and Python","url":"https://jobs.acme.example/123","source":"Unit",
         "employment_type":"","salary":"","remote_type":"Remote","experience_level":"",
         "skills_json":"[]","published_at":None}
    assert _save_jobs(db,[row]) == (1,0)
    assert _save_jobs(db,[row]) == (0,1)
    cross_source=dict(row,url="https://another.example/jobs/123",source="Other")
    assert _save_jobs(db,[cross_source]) == (0,1)
    db.close()


def test_custom_feed_management_routes_with_mocked_connection(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    from app.database import Base, get_db
    from app.routes import api as api_module

    engine=create_engine("sqlite:///:memory:",connect_args={"check_same_thread":False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    LocalSession=sessionmaker(bind=engine)
    def override_db():
        db=LocalSession()
        try: yield db
        finally: db.close()
    test_app=FastAPI()
    test_app.include_router(api_module.router)
    test_app.dependency_overrides[get_db]=override_db
    monkeypatch.setattr(api_module,"validate_public_url",lambda u:u)
    monkeypatch.setattr(api_module,"_fetch_one",lambda s:[{"title":"Test","url":"https://jobs.example.org/1"}])
    client=TestClient(test_app)

    created=client.post("/api/sources",json={"name":"My feed","url":"https://example.org/jobs.xml"})
    assert created.status_code==200
    sid=created.json()["id"]
    tested=client.post(f"/api/sources/{sid}/test")
    assert tested.status_code==200 and tested.json()["fetched"]==1
    disabled=client.patch(f"/api/sources/{sid}",json={"enabled":False})
    assert disabled.status_code==200 and disabled.json()["enabled"] is False
    assert client.delete(f"/api/sources/{sid}").status_code==200

def test_invalid_custom_feed_url_route_returns_400(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    from app.database import Base, get_db
    from app.routes import api as api_module

    engine=create_engine("sqlite:///:memory:",connect_args={"check_same_thread":False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    LocalSession=sessionmaker(bind=engine)
    def override_db():
        db=LocalSession()
        try: yield db
        finally: db.close()
    test_app=FastAPI()
    test_app.include_router(api_module.router)
    test_app.dependency_overrides[get_db]=override_db
    def reject(_): raise ValueError("Private network address blocked")
    monkeypatch.setattr(api_module,"validate_public_url",reject)
    response=TestClient(test_app).post("/api/sources",json={"name":"Unsafe","url":"https://localhost/feed.xml"})
    assert response.status_code==400


def test_custom_rss_feed_normalization_with_mocked_parser(monkeypatch):
    import sys, types
    from app.services import job_sources
    fake_feed=types.SimpleNamespace(
        bozo=False,
        entries=[{"title":"Backend Engineer","summary":"Python services",
                  "link":"https://employer.example/jobs/backend",
                  "published":"2026-12-02T10:00:00Z"}]
    )
    monkeypatch.setitem(sys.modules,"feedparser",types.SimpleNamespace(parse=lambda content:fake_feed))
    monkeypatch.setattr(job_sources,"validate_public_url",lambda url:url)
    monkeypatch.setattr(job_sources,"_get",lambda url:types.SimpleNamespace(content=b"<rss/>"))
    rows=job_sources.fetch_feed("https://employer.example/jobs.xml","Employer RSS")
    assert len(rows)==1
    assert rows[0]["title"]=="Backend Engineer"
    assert rows[0]["source"]=="Employer RSS"
    assert rows[0]["url"]=="https://employer.example/jobs/backend"


def test_discovery_continues_after_individual_source_failure(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    from app.database import Base, get_db
    from app.models import JobSource, Job
    from app.routes import api as api_module

    engine=create_engine("sqlite:///:memory:",connect_args={"check_same_thread":False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    LocalSession=sessionmaker(bind=engine)
    def override_db():
        db=LocalSession()
        try: yield db
        finally: db.close()
    test_app=FastAPI(); test_app.include_router(api_module.router)
    test_app.dependency_overrides[get_db]=override_db
    db=LocalSession()
    db.add_all([JobSource(name="Healthy",kind="feed",url="https://example.org/good.xml",enabled=True),
                JobSource(name="Broken",kind="feed",url="https://example.org/bad.xml",enabled=True)])
    db.commit(); db.close()
    def fake_fetch(source):
        if source.name=="Broken": raise RuntimeError("feed unavailable")
        return [{"title":"Platform Engineer","company":"Acme","location":"Remote",
                 "description":"Build systems","url":"https://jobs.acme.example/1","source":"Healthy",
                 "employment_type":"","salary":"","remote_type":"Remote","experience_level":"",
                 "skills_json":"[]","published_at":None}]
    monkeypatch.setattr(api_module,"_fetch_one",fake_fetch)
    result=TestClient(test_app).post("/api/jobs/discover")
    assert result.status_code==200
    body=result.json()
    assert body["added"]==1
    assert {x["status"] for x in body["sources"]}=={"Connected","Error"}
    db=LocalSession()
    assert db.query(Job).count()==1
    assert db.query(JobSource).filter_by(name="Broken").first().status=="Error"
    db.close()


def test_v2_json_recovery(monkeypatch):
    monkeypatch.setattr(llm,'COOLDOWN',{})
    monkeypatch.setitem(llm.ROLE_PROVIDERS,'extract','groq')
    calls=[]
    def fake(provider,model,prompt,schema):
        calls.append(schema)
        if schema: raise llm.LLMError('json_validate_failed')
        return '```json\n{"ok":true}\n```'
    monkeypatch.setattr(llm,'_call',fake)
    assert llm.generate_object('extract','test',{'type':'object','required':['ok']}) == {'ok':True}
    assert calls[1] is None


def test_v2_local_profile():
    from app.services.resume import local_profile
    p=local_profile('Example person\nhello@example.com')
    assert p.email=='hello@example.com' and not p.skills and p.missing_information

def test_saved_report_persistence():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from app.database import Base
    from app.models import Candidate, Job
    from app.routes.api import save_report, saved_reports
    engine=create_engine('sqlite://')
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        c=Candidate(full_name='Test'); j=Job(title='AI Intern',description='Python development')
        db.add_all([c,j]); db.commit()
        first=save_report(db,c,'interview',{'questions':[{'question':'First'}]},j.id)
        save_report(db,c,'career',{'summary':'Saved career'})
    with Session(engine) as db:
        assert saved_reports('interview',db)[0]==first
        assert saved_reports('career',db)[0]['summary']=='Saved career'
