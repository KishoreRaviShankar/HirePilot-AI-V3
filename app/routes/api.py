import json, webbrowser, logging
from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Query
from sqlalchemy.orm import Session
from sqlalchemy import func, or_, and_
from app.database import get_db
from app.models import Candidate, Job, Match, Application, ApplicationHistory, JobSource, SavedReport
from app.schemas import JobCreate, ApplicationUpdate, ConfirmApplied, SourceCreate, SourceUpdate
from app.config import settings
from app.services.resume import extract_resume, local_profile
from app.services.llm import LLMError, test_provider
from app.schemas import CandidateProfile
from starlette.concurrency import run_in_threadpool
from typing import Literal
from app.services.ai_agents import extract_profile, match_job, draft_application, interview_prep, career_recommendations
from app.services.job_sources import parse_csv, fetch_builtin, fetch_feed, fingerprint, validate_public_url

router=APIRouter(prefix="/api")
logger=logging.getLogger("hirepilot.api")
STATUSES={"Draft","Ready for Review","Approved","Applied","Interview","Rejected","Offer"}

def candidate_dict(c):
    return {"full_name":c.full_name,"email":c.email,"phone":c.phone,"location":c.location,
            "professional_summary":c.professional_summary,"skills":json.loads(c.skills_json or "[]"),
            "technical_skills":json.loads(c.technical_skills_json or "[]"),
            "non_technical_skills":json.loads(c.non_technical_skills_json or "[]"),
            "missing_information":json.loads(c.missing_information_json or "[]"),
            "experience":json.loads(c.experience_json or "[]"),"education":json.loads(c.education_json or "[]"),
            "projects":json.loads(c.projects_json or "[]"),"certifications":json.loads(c.certifications_json or "[]")}

def job_dict(j):
    return {"id":j.id,"title":j.title,"company":j.company,"location":j.location,"description":j.description,
            "url":j.url,"source":j.source,"employment_type":j.employment_type,"salary":j.salary,
            "remote_type":j.remote_type,"experience_level":j.experience_level,
            "skills":json.loads(j.skills_json or "[]"),
            "published_at":j.published_at.isoformat() if j.published_at else None}

def save_candidate(db, profile, text, filename):
    c=db.query(Candidate).first()
    if c is None: c=Candidate(); db.add(c)
    c.full_name=profile.full_name; c.email=profile.email; c.phone=profile.phone
    c.location=profile.location; c.professional_summary=profile.professional_summary
    for attr,key in [("skills_json","skills"),("technical_skills_json","technical_skills"),
                     ("non_technical_skills_json","non_technical_skills"),("missing_information_json","missing_information"),
                     ("experience_json","experience"),("education_json","education"),
                     ("projects_json","projects"),("certifications_json","certifications")]:
        setattr(c,attr,json.dumps(getattr(profile,key),ensure_ascii=False))
    c.resume_text=text; c.resume_filename=filename
    db.commit(); db.refresh(c); return c

def _save_jobs(db, rows):
    added=skipped=0
    for row in rows:
        fp=fingerprint(row)
        signature_match=(
            func.lower(Job.title)==str(row.get("title","")).lower(),
            func.lower(Job.company)==str(row.get("company","Not specified")).lower(),
            func.lower(Job.location)==str(row.get("location","Not specified")).lower(),
            func.substr(Job.description,1,500)==str(row.get("description",""))[:500],
        )
        duplicate_conditions=[Job.content_hash==fp]
        if row.get("url"): duplicate_conditions.append(Job.url==row["url"])
        duplicate_conditions.append(and_(*signature_match))
        exists=db.query(Job.id).filter(or_(*duplicate_conditions)).first()
        if exists: skipped+=1; continue
        row["content_hash"]=fp
        db.add(Job(**row)); added+=1
    db.commit()
    return added,skipped

def _source_view(s):
    return {"id":s.id,"name":s.name,"kind":s.kind,"url":s.url,"enabled":s.enabled,"builtin":s.builtin,
            "status":s.status,"last_error":s.last_error,"last_success_at":s.last_success_at.isoformat() if s.last_success_at else None,
            "last_fetched_count":s.last_fetched_count,"total_added":s.total_added}

@router.get("/health")
def health():
    return {"status":"ok","app":"HirePilot AI","version":"2.1.0",
            "llm_routing":{"extract":settings.llm_extract_provider,"reason":settings.llm_reason_provider,
                           "write":settings.llm_write_provider,"resume":settings.llm_resume_provider,
                           "cover_letter":settings.llm_cover_letter_provider,"interview":settings.llm_interview_provider,
                           "career":settings.llm_career_provider,"fallback":settings.llm_fallback_provider},
            "llm_models":{
                "extract":settings.gemini_model_fast if settings.llm_extract_provider=="gemini" else settings.groq_model_fast,
                "reason":settings.gemini_model_reasoning if settings.llm_reason_provider=="gemini" else settings.groq_model_reasoning,
                "resume":settings.gemini_model_resume if settings.llm_resume_provider=="gemini" else settings.groq_model_resume,
                "cover_letter":settings.gemini_model_cover_letter if settings.llm_cover_letter_provider=="gemini" else settings.groq_model_cover_letter,
                "interview":settings.gemini_model_interview if settings.llm_interview_provider=="gemini" else settings.groq_model_interview,
                "career":settings.gemini_model_career if settings.llm_career_provider=="gemini" else settings.groq_model_career},
            "gemini_configured":bool(settings.gemini_api_key),"groq_configured":bool(settings.groq_api_key)}

@router.post("/profile/upload")
async def upload_resume(file:UploadFile=File(...),db:Session=Depends(get_db)):
    name=file.filename or "resume"
    if name.rsplit(".",1)[-1].lower() not in {"pdf","docx","txt"}:
        raise HTTPException(415,"Supported resume formats: PDF, DOCX and TXT.")
    data=await file.read(settings.max_upload_mb*1024*1024+1)
    if len(data)>settings.max_upload_mb*1024*1024: raise HTTPException(413,f"Resume exceeds {settings.max_upload_mb} MB.")
    try:
        if not data: raise ValueError("Uploaded file is empty.")
        text=extract_resume(name,data)
        mode="ai"
        try:
            profile=await run_in_threadpool(extract_profile,text)
        except LLMError:
            mode="local"
            profile=local_profile(text)
        candidate=save_candidate(db,profile,text,name)
        return {"success":True,"profile":candidate_dict(candidate),"mode":mode,"message":"Resume analyzed and profile saved." if mode=="ai" else "AI unavailable. Basic local profile saved; review and edit it."}
    except Exception as exc:
        db.rollback(); logger.exception("Resume analysis failed")
        raise HTTPException(502,f"Resume analysis failed: {str(exc)[:500]}") from exc

@router.post("/profile/analyze")
def analyze_saved_profile(db:Session=Depends(get_db)):
    c=db.query(Candidate).first()
    if not c or not c.resume_text: raise HTTPException(404,"Upload a resume before analyzing the profile.")
    try:
        profile=extract_profile(c.resume_text)
        c=save_candidate(db,profile,c.resume_text,c.resume_filename)
        return {"success":True,"profile":candidate_dict(c)}
    except Exception as exc:
        db.rollback(); logger.exception("Saved resume analysis failed")
        raise HTTPException(502,f"Profile analysis failed: {str(exc)[:500]}") from exc

@router.get("/profile")
def get_profile(db:Session=Depends(get_db)):
    c=db.query(Candidate).first()
    if not c: raise HTTPException(404,"Upload and analyze a resume first.")
    return candidate_dict(c)

@router.post("/jobs")
def create_job(payload:JobCreate,db:Session=Depends(get_db)):
    row=payload.model_dump()
    if row["url"]:
        parsed_url=urlparse(row["url"])
        if parsed_url.scheme!="https" or not parsed_url.hostname or parsed_url.username or parsed_url.password:
            raise HTTPException(400,"Job URL must be a valid HTTPS URL without embedded credentials.")
    row["content_hash"]=fingerprint(row)
    existing=db.query(Job).filter(or_(Job.content_hash==row["content_hash"],Job.url==row["url"] if row["url"] else False)).first()
    if existing: return job_dict(existing)
    j=Job(**row); db.add(j); db.commit(); db.refresh(j); return job_dict(j)

@router.get("/jobs")
def list_jobs(q:str="",skills:str="",location:str="",remote_type:str="",experience_level:str="",
              employment_type:str="",company:str="",source:str="",date_posted:str="",
              sort:str="recent",page:int=Query(1,ge=1),page_size:int=Query(20,ge=1,le=100),
              db:Session=Depends(get_db)):
    latest=db.query(func.max(Match.id)).group_by(Match.job_id)
    query=db.query(Job)
    for value,cols in [(q,[Job.title,Job.description,Job.company]),(location,[Job.location]),
                       (company,[Job.company]),(source,[Job.source]),(remote_type,[Job.remote_type]),
                       (experience_level,[Job.experience_level]),(employment_type,[Job.employment_type])]:
        if value:
            query=query.filter(or_(*[col.ilike(f"%{value}%") for col in cols]))
    if skills:
        query=query.filter(or_(Job.description.ilike(f"%{skills}%"),Job.skills_json.ilike(f"%{skills}%")))
    if date_posted:
        days={"24h":1,"7d":7,"30d":30}.get(date_posted)
        if days: query=query.filter(Job.published_at>=datetime.now(timezone.utc).replace(tzinfo=None)-timedelta(days=days))
    total=query.count()
    if sort=="company": query=query.order_by(Job.company.asc(),Job.title.asc())
    elif sort=="best_match":
        from sqlalchemy import case
        best=db.query(Match.job_id,Match.score.label("score")).filter(Match.id.in_(latest)).subquery()
        query=query.outerjoin(best,Job.id==best.c.job_id).order_by(best.c.score.desc().nullslast(),Job.created_at.desc())
    else: query=query.order_by(Job.published_at.desc().nullslast(),Job.created_at.desc())
    rows=query.offset((page-1)*page_size).limit(page_size).all()
    ids=[j.id for j in rows]
    scores=dict(db.query(Match.job_id,Match.score).filter(Match.job_id.in_(ids),Match.id.in_(latest)).all()) if ids else {}
    items=[]
    for j in rows:
        item=job_dict(j); item["match_score"]=scores.get(j.id); items.append(item)
    return {"items":items,"total":total,"page":page,"page_size":page_size,
            "pages":(total+page_size-1)//page_size}

@router.get("/jobs/{job_id}")
def get_job(job_id:int,db:Session=Depends(get_db)):
    job=db.get(Job,job_id)
    if not job: raise HTTPException(404,"Job not found")
    item=job_dict(job)
    item["match_score"]=db.query(Match.score).filter(Match.job_id==job_id).order_by(Match.id.desc()).limit(1).scalar()
    return item

@router.post("/jobs/import-csv")
async def import_csv(file:UploadFile=File(...),db:Session=Depends(get_db)):
    if not (file.filename or "").lower().endswith(".csv"): raise HTTPException(415,"Upload a .csv file.")
    data=await file.read(5*1024*1024+1)
    if len(data)>5*1024*1024: raise HTTPException(413,"CSV import exceeds 5 MB.")
    try: rows=parse_csv(data)
    except Exception as exc: raise HTTPException(400,str(exc))
    added,skipped=_save_jobs(db,rows)
    return {"imported":added,"skipped":skipped}

@router.get("/sources")
def list_sources(db:Session=Depends(get_db)):
    return [_source_view(s) for s in db.query(JobSource).order_by(JobSource.builtin.desc(),JobSource.name).all()]

@router.post("/sources")
def add_source(payload:SourceCreate,db:Session=Depends(get_db)):
    try: safe=validate_public_url(payload.url)
    except ValueError as exc: raise HTTPException(400,str(exc))
    if db.query(JobSource).filter_by(name=payload.name).first(): raise HTTPException(409,"A source with this name already exists.")
    source=JobSource(name=payload.name,kind="feed",url=safe,enabled=True,builtin=False)
    db.add(source); db.commit(); db.refresh(source)
    return _source_view(source)

@router.patch("/sources/{source_id}")
def update_source(source_id:int,payload:SourceUpdate,db:Session=Depends(get_db)):
    s=db.get(JobSource,source_id)
    if not s: raise HTTPException(404,"Source not found")
    s.enabled=payload.enabled; db.commit(); return _source_view(s)

@router.delete("/sources/{source_id}")
def delete_source(source_id:int,db:Session=Depends(get_db)):
    s=db.get(JobSource,source_id)
    if not s: raise HTTPException(404,"Source not found")
    if s.builtin: raise HTTPException(400,"Built-in sources cannot be removed; disable them instead.")
    db.delete(s); db.commit(); return {"success":True}

def _fetch_one(source):
    if source.kind in {"arbeitnow","remotive"}: return fetch_builtin(source.kind)
    return fetch_feed(source.url,source.name)

@router.post("/sources/{source_id}/test")
def test_source(source_id:int,db:Session=Depends(get_db)):
    s=db.get(JobSource,source_id)
    if not s: raise HTTPException(404,"Source not found")
    last_success=s.last_success_at.replace(tzinfo=None) if s.last_success_at and s.last_success_at.tzinfo else s.last_success_at
    if s.kind=="remotive" and last_success and datetime.now(timezone.utc).replace(tzinfo=None)-last_success<timedelta(hours=6):
        return {"success":True,"cached":True,"fetched":s.last_fetched_count,
                "message":"Recent successful test reused to respect Remotive's refresh guidance.","source":_source_view(s)}
    try:
        rows=_fetch_one(s); s.status="Connected"; s.last_error=""; s.last_success_at=datetime.now(timezone.utc).replace(tzinfo=None)
        s.last_fetched_count=len(rows); db.commit()
        return {"success":True,"fetched":len(rows),"source":_source_view(s)}
    except Exception as exc:
        s.status="Error"; s.last_error=str(exc)[:1000]; db.commit()
        return {"success":False,"error":s.last_error,"source":_source_view(s)}

@router.post("/jobs/discover")
@router.post("/jobs/discover/feeds")
def discover_jobs(db:Session=Depends(get_db)):
    sources=db.query(JobSource).filter_by(enabled=True).all()
    totals={"fetched":0,"added":0,"skipped":0,"sources":[]}
    for s in sources:
        try:
            # Remotive asks API users to fetch a few times daily (max 4/day).
            last_success=s.last_success_at.replace(tzinfo=None) if s.last_success_at and s.last_success_at.tzinfo else s.last_success_at
            if s.kind=="remotive" and last_success and datetime.now(timezone.utc).replace(tzinfo=None)-last_success<timedelta(hours=6):
                totals["sources"].append({"name":s.name,"status":"Cached/Rate limited","fetched":s.last_fetched_count,"added":0,"error":"Remotive recommends no more than four requests per day; wait six hours before refreshing."})
                continue
            rows=_fetch_one(s); added,skipped=_save_jobs(db,rows)
            s.status="Connected"; s.last_error=""; s.last_success_at=datetime.now(timezone.utc).replace(tzinfo=None)
            s.last_fetched_count=len(rows); s.total_added+=added
            totals["fetched"]+=len(rows); totals["added"]+=added; totals["skipped"]+=skipped
            totals["sources"].append({"name":s.name,"status":"Connected","fetched":len(rows),"added":added,"skipped":skipped,"error":""})
            db.commit()
        except Exception as exc:
            db.rollback()
            s=db.get(JobSource,s.id)
            s.status="Error"; s.last_error=str(exc)[:1000]
            totals["sources"].append({"name":s.name,"status":"Error","fetched":0,"added":0,"error":s.last_error})
            db.commit()
            logger.warning("Job source failed name=%s error=%s",s.name,type(exc).__name__)
    db.commit()
    return totals

@router.post("/jobs/{job_id}/match")
def match(job_id:int,db:Session=Depends(get_db)):
    j=db.get(Job,job_id); c=db.query(Candidate).first()
    if not j: raise HTTPException(404,"Job not found")
    if not c: raise HTTPException(400,"Analyze a resume first")
    if len(j.description.split()) < 15:
        raise HTTPException(400,"Job description is too short for reliable matching. Add the actual requirements and responsibilities.")
    result=match_job(candidate_dict(c),job_dict(j))
    m=Match(job_id=j.id,candidate_id=c.id,score=result.score,explanation=result.explanation,
            missing_skills_json=json.dumps(result.missing_skills),strengths_json=json.dumps(result.strengths))
    db.add(m); db.commit(); db.refresh(m)
    return {"id":m.id,**result.model_dump()}

@router.post("/jobs/{job_id}/prepare")
def prepare(job_id:int,db:Session=Depends(get_db)):
    j=db.get(Job,job_id); c=db.query(Candidate).first()
    if not j: raise HTTPException(404,"Job not found")
    if not c: raise HTTPException(400,"Analyze a resume first")
    draft=draft_application(candidate_dict(c),job_dict(j))
    a=Application(job_id=j.id,status="Ready for Review",tailored_resume=json.dumps(draft,ensure_ascii=False),
                  cover_letter=draft.get("cover_letter",""),resume_version=c.resume_filename)
    db.add(a); db.flush()
    db.add(ApplicationHistory(application_id=a.id,old_status="",new_status="Ready for Review",note="AI draft created"))
    db.commit(); db.refresh(a)
    return {"id":a.id,"status":a.status,"draft":draft,"notice":"Draft saved. Review and approve before submitting."}

@router.get("/applications")
def applications(db:Session=Depends(get_db)):
    rows=db.query(Application).order_by(Application.created_at.desc()).all()
    return [{"id":a.id,"job_id":a.job_id,"job_title":a.job.title if a.job else "Unknown job",
             "company":a.job.company if a.job else "Unknown company","url":a.job.url if a.job else "",
             "status":a.status,"cover_letter":a.cover_letter,"tailored_resume":a.tailored_resume,
             "resume_version":a.resume_version,"notes":a.notes,
             "follow_up_date":a.follow_up_date.isoformat() if a.follow_up_date else None,
             "application_date":a.application_date.isoformat() if a.application_date else None,
             "created_at":a.created_at.isoformat() if a.created_at else "",
             "history":[{"old_status":h.old_status,"new_status":h.new_status,"note":h.note,
                         "created_at":h.created_at.isoformat()} for h in a.history]}
            for a in rows]

@router.patch("/applications/{application_id}")
def update_application(application_id:int,payload:ApplicationUpdate,db:Session=Depends(get_db)):
    if payload.status not in STATUSES: raise HTTPException(400,f"Status must be one of {sorted(STATUSES)}")
    a=db.get(Application,application_id)
    if not a: raise HTTPException(404,"Application not found")
    if payload.status=="Applied" and a.status!="Applied":
        raise HTTPException(400,"Use the explicit confirmation endpoint after you have submitted the application.")
    old=a.status; a.status=payload.status
    if payload.notes is not None: a.notes=payload.notes
    if payload.follow_up_date:
        try: a.follow_up_date=datetime.fromisoformat(payload.follow_up_date)
        except ValueError: raise HTTPException(400,"follow_up_date must be an ISO date or datetime.")
    if old!=a.status: db.add(ApplicationHistory(application_id=a.id,old_status=old,new_status=a.status))
    db.commit(); return {"success":True,"id":a.id,"status":a.status}

@router.post("/applications/{application_id}/confirm-applied")
def confirm_applied(application_id:int,payload:ConfirmApplied,db:Session=Depends(get_db)):
    if payload.confirmed is not True:
        raise HTTPException(400,"Explicit user confirmation is required before marking an application as Applied.")
    a=db.get(Application,application_id)
    if not a: raise HTTPException(404,"Application not found")
    old=a.status; a.status="Applied"; a.confirmation_reference=payload.confirmation_reference
    if payload.notes: a.notes=payload.notes
    a.application_date=datetime.now(timezone.utc).replace(tzinfo=None)
    db.add(ApplicationHistory(application_id=a.id,old_status=old,new_status="Applied",note="User confirmed submission"))
    db.commit()
    return {"success":True,"status":"Applied","message":"Marked applied based on your confirmation."}

@router.get("/applications/{application_id}/history")
def application_history(application_id:int,db:Session=Depends(get_db)):
    a=db.get(Application,application_id)
    if not a: raise HTTPException(404,"Application not found")
    return [{"old_status":h.old_status,"new_status":h.new_status,"note":h.note,"created_at":h.created_at.isoformat()} for h in a.history]

@router.get("/analytics")
def analytics(db:Session=Depends(get_db)):
    total_jobs=db.query(func.count(Job.id)).scalar() or 0
    total_apps=db.query(func.count(Application.id)).scalar() or 0
    counts=dict(db.query(Application.status,func.count(Application.id)).group_by(Application.status).all())
    avg=db.query(func.avg(Match.score)).filter(Match.id.in_(db.query(func.max(Match.id)).group_by(Match.job_id))).scalar()
    return {"total_jobs":total_jobs,"total_applications":total_apps,"average_match":round(avg or 0,1),"status_counts":counts}

@router.post("/jobs/{job_id}/interview-prep")
def prep_interview(job_id:int,db:Session=Depends(get_db)):
    j=db.get(Job,job_id); c=db.query(Candidate).first()
    if not j or not c: raise HTTPException(404,"Job or candidate profile not found")
    return save_report(db,c,"interview",interview_prep(candidate_dict(c),job_dict(j)),j.id)

@router.get("/career/insights")
def career_insights(db:Session=Depends(get_db)):
    jobs=db.query(Job).all()
    from collections import Counter
    skills=Counter()
    for j in jobs:
        for x in json.loads(j.skills_json or "[]"): skills[str(x).lower()]+=1
    return {"jobs_analyzed":len(jobs),"top_skills":[{"skill":k,"count":v} for k,v in skills.most_common(20)],
            "message":"Insights reflect skills explicitly supplied by the job sources; empty skill metadata is not inferred."}

@router.post("/career/recommendations")
def career_ai(db:Session=Depends(get_db)):
    c=db.query(Candidate).first()
    if not c: raise HTTPException(400,"Analyze a resume first.")
    profile=candidate_dict(c)
    market=career_insights(db)
    return save_report(db,c,"career",career_recommendations(profile,market))

@router.post("/browser/open/{job_id}")
def open_application_page(job_id:int,db:Session=Depends(get_db)):
    job=db.get(Job,job_id)
    if not job: raise HTTPException(404,"Job not found")
    p=urlparse(job.url or "")
    if p.scheme!="https" or not p.hostname: raise HTTPException(400,"This job has no valid HTTPS application URL.")
    # Browser is opened on the machine running HirePilot; never submits a form.
    return {"opened":True,"url":job.url,"notice":"Open the employer page in your browser, review the application and submit it yourself. HirePilot never submits applications automatically."}

@router.post("/ai/test/{provider}")
def ai_test(provider: Literal["gemini", "groq"]):
    return test_provider(provider)

@router.get("/profile/text")
def profile_text(db:Session=Depends(get_db)):
    c=db.query(Candidate).first()
    if not c: raise HTTPException(404,"Upload a resume first.")
    return {"text":c.resume_text}

@router.put("/profile")
def edit_profile(profile:CandidateProfile,db:Session=Depends(get_db)):
    c=db.query(Candidate).first()
    if not c: raise HTTPException(404,"Upload a resume first.")
    return candidate_dict(save_candidate(db,profile,c.resume_text,c.resume_filename))


def report_dict(db, r):
    j=db.get(Job,r.job_id) if r.job_id else None
    return {**json.loads(r.payload), "report_id":r.id,"job_id":r.job_id,"title":j.title if j else "Career report","company":j.company if j else "","created_at":r.created_at.isoformat()}

def save_report(db,c,kind,payload,job_id=None):
    r=SavedReport(candidate_id=c.id,job_id=job_id,kind=kind,payload=json.dumps(payload,ensure_ascii=False))
    db.add(r); db.commit(); db.refresh(r)
    return report_dict(db,r)

@router.get("/reports/{kind}")
def saved_reports(kind:Literal["interview","career"],db:Session=Depends(get_db)):
    c=db.query(Candidate).first()
    if not c: return []
    return [report_dict(db,r) for r in db.query(SavedReport).filter_by(candidate_id=c.id,kind=kind).order_by(SavedReport.id.desc()).all()]

@router.get("/jobs/{job_id}/match")
def read_match(job_id:int,db:Session=Depends(get_db)):
    m=db.query(Match).filter_by(job_id=job_id).order_by(Match.id.desc()).first()
    if not m: raise HTTPException(404,"No saved match")
    return {"score":m.score,"explanation":m.explanation,"strengths":json.loads(m.strengths_json),"missing_skills":json.loads(m.missing_skills_json)}
