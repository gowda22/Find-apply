"""Conservative, auditable eligibility heuristics. Ambiguity => REVIEW, not invented certainty."""
import re
from datetime import date, datetime, timedelta

TECH_TITLES = re.compile(r"\b(software|developer|engineer|programmer|python|java|front.?end|back.?end|full.?stack|qa|quality assurance|test(?:er|ing| automation)?|data|analytics?|mis|business intelligence|power bi|technical|tech support|application support|product support|it support|cloud|devops|cyber|security analyst|database|sql|machine learning|ai/ml|artificial intelligence|sap|erp|implementation|solutions? (?:analyst|engineer)|systems? administrator|technical writer|technology|graduate engineer|trainee engineer|operations analyst|platform support|network (?:engineer|support)|site reliability)\b", re.I)
NON_IT=re.compile(r"\b(chef|kitchen|receptionist|sales executive|field sales|telecaller|delivery driver|warehouse associate|cashier|teacher|nurse|physician|accountant|chartered accountant)\b",re.I)
INTERNS=re.compile(r"\b(internship|apprenticeship|apprentice|unpaid intern|summer intern)\b",re.I)
CONTRACT=re.compile(r"\b(contract[- ]only|temporary position|part[- ]time|gig worker)\b",re.I)
PREFERRED_ROLES={
    'developer': ['Python','JavaScript','Django','Flask','REST APIs','SQL','Git','OOP'],
    'support': ['SQL','Python','REST APIs','API Integration','Git','MySQL'],
    'qa': ['Python','JavaScript','SQL','Git','REST APIs','CRUD'],
    'data': ['SQL','Python','SQLite','MySQL','Machine Learning'],
    'cloud': ['Vercel','Git','Python','REST APIs'],
    'ai': ['Python','TensorFlow','OpenCV','Machine Learning','Deep Learning'],
}

def role_family(title):
    t=title.lower()
    if re.search(r'\b(qa|test|quality assurance)\b',t):return 'qa'
    if re.search(r'\b(data|analytics?|mis|power bi|business intelligence)\b',t):return 'data'
    if re.search(r'\b(support|implementation|operations|technical writer|customer success)\b',t):return 'support'
    if re.search(r'\b(ai|machine learning|ml|deep learning)\b',t):return 'ai'
    if re.search(r'\b(cloud|devops|site reliability|network)\b',t):return 'cloud'
    return 'developer'

def exp_requirement(text):
    """Return (min required years, readable range). Negation/OR nuances flagged by review."""
    t=text.lower()
    mentions_freshers=bool(re.search(r'\b(freshers?\s+(?:with|are\s+eligible|are\s+welcome|welcome|eligible|can\s+apply)|fresh graduates?|new grads?|2026 graduate|no prior experience|zero experience|entry.level)\b',t))
    if re.search(r'\b(no freshers|freshers? (?:are )?not eligible|not for freshers|freshers? cannot apply)\b',t):mentions_freshers=False
    patterns=[
        r'(?:minimum|at least|requires?|must have|minimum of)\s+(\d+)\s*\+?\s*(?:years?|yrs?)',
        r'\b(\d+)\s*\+\s*(?:years?|yrs?)',
        r'\b(\d+)\s*(?:-|–|to)\s*(\d+)\s*(?:years?|yrs?)',
        r'\b(\d+)\s*(?:years?|yrs?)\s+(?:of )?(?:experience|professional)',
    ]
    for i,p in enumerate(patterns):
        m=re.search(p,t)
        if m:
            n=int(m.group(1))
            if i==2:return n,f'{n}–{m.group(2)} years'
            return n,f'{n}+ years' if i in (0,1) else f'{n} years'
    return (0,'Freshers mentioned') if mentions_freshers else (None,'Not specified')

def graduation_fit(description, year):
    # Only read years explicitly near "graduates", "batch", "class of" and "passing".
    t=description.lower()
    snippets=re.findall(r'.{0,35}\b(?:graduates?|graduating|batch|class of|passing year)\b.{0,65}',t)
    years=set()
    for snip in snippets:
        years.update(int(y) for y in re.findall(r'\b202[4-9]\b',snip))
    return not years or year in years, sorted(years)

def location_score(s):
    s=(s or '').lower()
    if any(x in s for x in ('bengaluru','bangalore')):return 18
    if any(x in s for x in ('karnataka','mysuru','mysore','mangaluru','mangalore','hubli')):return 14
    if 'remote' in s and not any(x in s for x in ('us only','usa only','europe only')):return 12
    if any(x in s for x in ('india','pune','hyderabad','chennai','delhi','noida','gurugram','mumbai','ahmedabad','surat','kochi')):return 9
    return 0

def date_freshness(job, days=3, today=None):
    """Only a true 'published' date can substantiate recent publishing."""
    if not job.published_date or job.date_kind!='published':return 'UNKNOWN'
    try:
        created=date.fromisoformat(job.published_date)
    except ValueError:return 'UNKNOWN'
    d=today or date.today()
    if created>d:return 'UNKNOWN'
    return 'RECENT' if (d-created).days<=days else 'OLD'

def score_job(job,profile, days=3):
    title=job.title or ''
    desc=job.description or ''
    combined=f'{title} {desc}'
    title_it=bool(TECH_TITLES.search(title))
    desc_it=bool(TECH_TITLES.search(desc))
    if NON_IT.search(title) and not title_it:
        job.eligibility='REJECT';job.reason='Non-IT job title';return job
    if not title_it and not desc_it:
        job.eligibility='REJECT';job.reason='No IT evidence';return job
    if re.search(r'\b(senior|staff|principal|lead|director|head of|architect|engineering manager)\b',title,re.I):
        job.eligibility='REJECT';job.reason='Senior/leadership title, not a fresher position';return job
    if INTERNS.search(title) or re.search(r'\bintern\b',title,re.I):
        job.eligibility='REJECT';job.reason='Internship/apprenticeship';return job
    if CONTRACT.search(job.employment_type or ''):
        job.eligibility='REJECT';job.reason='Not a permanent full-time role';return job
    # Contract info buried in the posting is ambiguous: send for review, not blind rejection.
    mn,exp=exp_requirement(desc)
    job.experience=exp
    grad_ok,years=graduation_fit(desc,profile.get('graduation_year',2026))
    if not grad_ok:
        job.eligibility='REJECT';job.reason=f'Graduation batch restriction: {years}';return job
    if mn is not None and mn>2:
        job.eligibility='REJECT';job.reason=f'Minimum experience is {exp}';return job
    if mn and mn>profile.get('full_time_experience_years',0) and not re.search(r'internship experience (?:counts|accepted)|internships? (?:count|accepted)',desc,re.I):
        job.eligibility='REVIEW'
        job.reason=f'{exp} indicated; check whether internship/project experience qualifies'
    else:
        job.eligibility='ELIGIBLE' if mn==0 else 'REVIEW'
        job.reason='Fresher language confirmed' if mn==0 else 'Employer experience terms need verification'
    # A scoring heuristic, NOT a hiring prediction.
    skills=[s['name'] if isinstance(s,dict) else s for s in profile.get('skills',[])]
    lower=combined.lower()
    matched=[s for s in skills if re.search(r'(?<!\w)'+re.escape(s.lower())+r'(?!\w)',lower)]
    job.matched_skills=matched
    family=role_family(title)
    family_matches=[x for x in PREFERRED_ROLES.get(family,[]) if x in skills]
    score=22 if title_it else 9
    score+=min(len(matched)*6,36)
    score+=min(len(family_matches)*2,12)
    score+=location_score(job.location)
    if mn==0:score+=12
    elif mn is None:score+=4
    elif mn<=2:score-=3
    else:score-=15
    job.score=max(0,min(score,100))
    return job
