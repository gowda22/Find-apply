"""Read-only job discovery from official, publicly documented ATS endpoints.

Never POST candidate data to an ATS API. Applications are handled separately
through the employer-hosted browser form, with site-specific safeguards.
"""
import csv, json, re, time
from pathlib import Path
from urllib.parse import quote
import requests
from bs4 import BeautifulSoup
from .models import Job

USER_AGENT = "FresherJobAgent/1.0 (+personal job research; reasonable read-only requests)"

def clean_html(html):
    if not html: return ""
    return BeautifulSoup(str(html), "html.parser").get_text(" ", strip=True)

def get_json(url, timeout=16):
    r=requests.get(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}, timeout=timeout)
    r.raise_for_status()
    return r.json()

def lever(slug, timeout=16):
    data = get_json(f"https://api.lever.co/v0/postings/{quote(slug)}?mode=json", timeout)
    jobs=[]
    for p in data:
        categories=p.get("categories") or {}
        loc=categories.get("location") or ""
        desc=p.get("descriptionPlain") or clean_html(p.get("description"))
        more=p.get("lists") or []
        for section in more:
            desc += " " + clean_html(section.get("content", ""))
        # Lever createdAt is creation timestamp, NOT the confirmed publication time.
        created=p.get("createdAt")
        created_date=(time.strftime("%Y-%m-%d", time.gmtime(created/1000)) if isinstance(created,(float,int)) else None)
        jobs.append(Job(job_id=str(p.get("id")), company=slug, title=p.get("text", ""),
          location=loc, url=p.get("hostedUrl") or p.get("applyUrl") or "", description=desc,
          provider="lever", published_date=created_date, date_kind="created" if created_date else "unknown",
          employment_type=categories.get("commitment") or ""))
    return jobs

def greenhouse(slug, timeout=16):
    data=get_json(f"https://boards-api.greenhouse.io/v1/boards/{quote(slug)}/jobs?content=true",timeout)
    jobs=[]
    for p in data.get("jobs",[]):
        # updated_at is not the original post date
        date=(p.get("updated_at") or "")[:10] or None
        jobs.append(Job(job_id=str(p.get("id")), company=slug, title=p.get("title", ""),
            location=(p.get("location") or {}).get("name", ""),
            url=p.get("absolute_url") or f"https://job-boards.greenhouse.io/{slug}/jobs/{p.get('id')}",
            description=clean_html(p.get("content")), provider="greenhouse",
            published_date=date, date_kind="updated" if date else "unknown"))
    return jobs

def ashby(slug, timeout=16):
    data=get_json(f"https://api.ashbyhq.com/posting-api/job-board/{quote(slug)}?includeCompensation=true",timeout)
    jobs=[]
    for p in data.get("jobs",[]):
        if p.get("isListed") is False: continue
        date=(p.get("publishedAt") or "")[:10] or None
        jobs.append(Job(job_id=str(p.get("id") or p.get("jobUrl")),company=slug,
            title=p.get("title", ""), location=p.get("location") or p.get("locationName") or "",
            url=p.get("jobUrl") or p.get("applyUrl") or "",
            description=p.get("descriptionPlain") or clean_html(p.get("descriptionHtml")),
            provider="ashby",published_date=date,date_kind="published" if date else "unknown",
            employment_type=p.get("employmentType") or ""))
    return jobs

def smartrecruiters(slug, timeout=16):
    """Official SmartRecruiters posting API; public jobs, India filter, paginated."""
    results=[]
    for offset in range(0,800,100):  # max 800; warn/report if company exceeds this
        data=get_json(f"https://api.smartrecruiters.com/v1/companies/{quote(slug)}/postings?limit=100&offset={offset}&destination=PUBLIC&country=IN",timeout)
        posts=data.get('content',[])
        for p in posts:
            posting_id=str(p.get('id',''))
            loc=p.get('location') or {}
            location=', '.join(str(loc.get(k)) for k in ['city','region','country'] if loc.get(k))
            title=p.get('name') or p.get('title') or ''
            # Fetch the full JD only for IT-looking titles. This stays within public employer APIs.
            description=''
            if re.search(r'software|developer|engineer|qa|analyst|data|cloud|support|technology|it |test|ai |ml |sap|backend|frontend|full stack|trainee',title,re.I):
                try:
                    details=get_json(f"https://api.smartrecruiters.com/v1/companies/{quote(slug)}/postings/{quote(posting_id)}",timeout)
                    sections=(details.get('jobAd') or {}).get('sections') or {}
                    description=' '.join(clean_html(v.get('text','')) for v in sections.values() if isinstance(v,dict))
                except (requests.RequestException,ValueError):pass
            published=(p.get('releasedDate') or p.get('publishedDate') or '')[:10] or None
            results.append(Job(job_id=posting_id,company=slug,title=title,location=location,
                url=p.get('ref') or f"https://jobs.smartrecruiters.com/{slug}/{posting_id}",
                description=description,provider='smartrecruiters',published_date=published,
                date_kind='published' if published else 'unknown',
                employment_type=(p.get('typeOfEmployment') or {}).get('label','') if isinstance(p.get('typeOfEmployment'),dict) else ''))
        if len(posts)<100:break
    return results

def recruitee(slug, timeout=16):
    data=get_json(f"https://{quote(slug)}.recruitee.com/api/offers/",timeout)
    results=[]
    for p in data.get('offers',[]):
        loc=p.get('location') or ''
        locations=p.get('locations') or []
        if locations and not loc:loc=', '.join(x.get('city','')+' '+x.get('country','') for x in locations if isinstance(x,dict))
        desc=p.get('description') or p.get('description_html') or p.get('requirements') or ''
        published=(p.get('published_at') or '')[:10] or None
        results.append(Job(job_id=str(p.get('id')),company=slug,title=p.get('title',''),
            location=str(loc),url=p.get('careers_apply_url') or p.get('careers_url') or '',
            description=clean_html(desc),provider='recruitee',published_date=published,
            date_kind='published' if published else 'unknown'))
    return results

PROVIDERS={"lever":lever,"greenhouse":greenhouse,"ashby":ashby,"smartrecruiters":smartrecruiters,"recruitee":recruitee}

def load_boards(config_path="boards.csv"):
    path=Path(config_path)
    if not path.exists():return []
    with path.open(encoding="utf-8-sig",newline="") as f:
        return [(row["provider"].strip().lower(),row["slug"].strip())
          for row in csv.DictReader(f) if row.get("provider") and row.get("slug")]

def scan_boards(boards, timeout=16, pause=0.3):
    results=[]; errors=[]
    for provider,slug in boards:
        if provider not in PROVIDERS:
            errors.append(f"Unsupported provider: {provider} / {slug}");continue
        try:
            items=PROVIDERS[provider](slug,timeout)
            results.extend(items)
        except (requests.RequestException,ValueError,KeyError,TypeError) as e:
            errors.append(f"{provider}/{slug}: {type(e).__name__}: {str(e)[:150]}")
        time.sleep(pause)
    return results, errors
