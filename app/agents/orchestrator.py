# Small orchestration facade retained for extension and testing.
from app.services.ai_agents import (
    extract_profile, match_job, draft_application, interview_prep,
    career_recommendations,
)
from app.services.job_sources import fetch_builtin, fetch_feed

class CareerOrchestrator:
    def extract_profile(self, resume_text):
        return extract_profile(resume_text)

    def discover_builtin(self, source_kind):
        return fetch_builtin(source_kind)

    def discover_feed(self, url, source_name):
        return fetch_feed(url, source_name)

    def match(self, candidate, job):
        return match_job(candidate, job)

    def prepare_application(self, candidate, job):
        return draft_application(candidate, job)

    def interview_prep(self, candidate, job):
        return interview_prep(candidate, job)

    def career_recommendations(self, candidate, market):
        return career_recommendations(candidate, market)

orchestrator = CareerOrchestrator()
