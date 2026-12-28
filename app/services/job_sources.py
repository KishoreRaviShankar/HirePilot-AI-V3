import csv, io, hashlib, ipaddress, socket
from datetime import datetime, timezone
from urllib.parse import urlparse
import httpx
from app.config import settings

ARBEITNOW_URL = "https://www.arbeitnow.com/api/job-board-api?page=1"
REMOTIVE_URL = "https://remotive.com/api/remote-jobs?limit=100"

def validate_public_url(url: str) -> str:
    p = urlparse((url or "").strip())
    if p.scheme != "https" or not p.hostname or p.username or p.password:
        raise ValueError("Feed URL must be an HTTPS URL without embedded credentials.")
    if p.port not in (None, 443):
        raise ValueError("Only the standard HTTPS port (443) is allowed.")
    host = p.hostname.lower()
    if host in {"localhost"} or host.endswith((".localhost", ".local", ".internal")):
        raise ValueError("Private and local network hosts are not allowed.")
    try:
        addresses = {x[4][0] for x in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)}
    except socket.gaierror as exc:
        raise ValueError("Feed hostname could not be resolved.") from exc
    if not addresses:
        raise ValueError("Feed hostname did not resolve.")
    for addr in addresses:
        ip = ipaddress.ip_address(addr)
        if not ip.is_global:
            raise ValueError("Private, loopback, link-local and reserved network addresses are blocked.")
    return url.strip()

def _get(url):
    with httpx.Client(timeout=settings.request_timeout_seconds, follow_redirects=False,
                      headers={"User-Agent":"HirePilotAI/1.0 (job-feed reader)"}, trust_env=False) as client:
        response = client.get(url)
        if response.is_redirect:
            raise ValueError("Redirects are blocked for feed security. Use the final HTTPS URL.")
        response.raise_for_status()
        return response

def _date(value):
    if not value: return None
    try:
        from dateutil import parser
        dt = parser.parse(str(value))
        return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt
    except Exception:
        return None

def _normalize(row, source):
    title = str(row.get("title") or row.get("name") or "").strip()
    company = str(row.get("company_name") or row.get("company") or "Not specified").strip()
    location = str(row.get("location") or row.get("candidate_required_location") or "").strip()
    description = str(row.get("description") or row.get("description_text") or "").strip()
    url = str(row.get("url") or row.get("job_url") or row.get("application_url") or "").strip()
    parsed_url=urlparse(url)
    if not title or not description or parsed_url.scheme!="https" or not parsed_url.hostname:
        return None
    tags = row.get("tags") or []
    if isinstance(tags, str): tags = [tags]
    remote = row.get("remote")
    employment = row.get("job_type") or row.get("employment_type") or row.get("job_types") or ""
    if isinstance(employment, (list, tuple)):
        employment = ", ".join(str(x) for x in employment)
    remote_type = ("Remote" if remote is True or "remote" in location.lower() else
                   "Hybrid" if "hybrid" in location.lower() else
                   "On-site" if location else "")
    published = _date(row.get("publication_date") or row.get("created_at") or row.get("published"))
    return {"title":title[:250], "company":company[:250], "location":location[:250] or "Not specified",
            "description":description[:50000], "url":url[:1000], "source":source,
            "employment_type":str(employment)[:100],
            "salary":str(row.get("salary") or "")[:200], "remote_type":remote_type,
            "experience_level":str(row.get("experience_level") or "")[:100],
            "skills_json":__import__("json").dumps(tags[:100]), "published_at":published}

def fetch_builtin(kind):
    if kind == "arbeitnow":
        normalized=[]
        # The API is paginated. Bound requests per discovery run to keep the
        # public source inexpensive and avoid hammering its service.
        for page in range(1, 6):
            data = _get(f"https://www.arbeitnow.com/api/job-board-api?page={page}").json()
            rows = data.get("data", []) if isinstance(data, dict) else []
            normalized.extend(x for x in (_normalize(r, "Arbeitnow") for r in rows) if x)
            meta = data.get("meta", {}) if isinstance(data, dict) else {}
            last_page = meta.get("last_page")
            if not rows or (last_page and page >= int(last_page)):
                break
        return normalized
    if kind == "remotive":
        data = _get(REMOTIVE_URL).json()
        rows = data.get("jobs", []) if isinstance(data, dict) else []
        return [x for x in (_normalize(r, "Remotive") for r in rows) if x]
    raise ValueError("Unknown built-in source.")

def fetch_feed(url, source_name):
    safe = validate_public_url(url)
    response = _get(safe)
    import feedparser
    parsed = feedparser.parse(response.content)
    if parsed.bozo and not parsed.entries:
        raise ValueError("The URL did not return a valid RSS/Atom feed.")
    rows=[]
    for e in parsed.entries:
        desc=e.get("summary") or e.get("description") or ""
        link=e.get("link") or ""
        row=_normalize({"title":e.get("title"),"company":"Not specified","location":"",
                        "description":desc,"url":link,"published":e.get("published") or e.get("updated")},source_name)
        if row: rows.append(row)
    return rows

def parse_csv(data: bytes):
    text=data.decode("utf-8-sig")
    reader=csv.DictReader(io.StringIO(text))
    required={"title","description"}
    if not reader.fieldnames or not required.issubset({x.strip().lower() for x in reader.fieldnames}):
        raise ValueError("CSV must include title and description columns.")
    rows=[]
    for r in reader:
        r={str(k).strip().lower():v for k,v in r.items() if k}
        if r.get("title","").strip() and r.get("description","").strip():
            job_url=(r.get("url") or "").strip()
            if job_url:
                parsed_url=urlparse(job_url)
                if parsed_url.scheme!="https" or not parsed_url.hostname:
                    job_url=""
            rows.append({"title":r["title"][:250],"company":(r.get("company") or "Not specified")[:250],
                         "location":(r.get("location") or "Not specified")[:250],
                         "description":r["description"][:50000],"url":job_url[:1000],
                         "source":(r.get("source") or "CSV")[:120]})
    return rows

def fingerprint(row):
    raw=(row.get("url","").strip().lower() or "|".join([row.get("title","").lower(),row.get("company","").lower(),row.get("location","").lower()]))
    if row.get("url","").strip():
        from urllib.parse import urlsplit, urlunsplit
        parts=urlsplit(row["url"].strip())
        raw=urlunsplit((parts.scheme.lower(),parts.netloc.lower(),parts.path,parts.query,""))
    else:
        raw="|".join(str(row.get(k,"")).strip().casefold() for k in ("title","company","location"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
