import argparse,csv,json,sys
from pathlib import Path
from datetime import date
import yaml
from .models import Job
from .sources import scan_boards,load_boards
from .scoring import score_job,date_freshness
from .store import Store,job_key
from .resume import prepare
from .apply import apply_job
from .importer import import_company_csv

ROOT=Path(__file__).resolve().parent.parent

def load_profile():
    p=ROOT/'private/profile.json'
    if not p.exists():raise SystemExit('Missing private/profile.json. Copy profile.example.json or configure your profile.')
    return json.loads(p.read_text(encoding='utf-8'))

def load_config():return yaml.safe_load((ROOT/'config.yaml').read_text(encoding='utf-8'))

def db():return Store(ROOT/'private/jobs.sqlite3')

def scan():
    config=load_config();profile=load_profile()
    boards=load_boards(ROOT/'boards.csv')
    print(f'Scanning {len(boards)} employer boards (not all Indian employers)...')
    jobs,errors=scan_boards(boards,config.get('requests_per_board_timeout_seconds',16))
    database=db()
    unique=set();added=0;matched=0
    for j in jobs:
        if not j.url:continue
        score_job(j,profile,config.get('max_age_days',3))
        key=job_key(j)
        if key in unique:continue
        unique.add(key)
        was=database.get(key)
        database.upsert(j)
        if not was:added+=1
        if j.eligibility!='REJECT':matched+=1
    database.close()
    print(f'Found {len(jobs)} board postings; {matched} IT possibilities; {added} new; {len(errors)} board errors')
    for e in errors:print('BOARD WARNING:',e)
    return {'found':len(jobs),'possible':matched,'new':added,'errors':errors}

def list_jobs(show_all=False,limit=100):
    d=db();rows=d.list(only_relevant=not show_all);d.close()
    print(f'{len(rows)} jobs in database. Sort: published date first, then match score.')
    print(f'{"SCORE":5} {"ELIGIBILITY":12} {"DATE (TYPE)":20} {"COMPANY":12} {"EXPERIENCE":18} JOB / URL')
    for r in rows[:limit]:
        print(f"{r['score']:>5} {r['eligibility']:<12} {(str(r['published_date'] or '?')+' '+r['date_kind']):20.20} {r['company'][:12]:12} {r['experience'][:18]:18} {r['title']}\n{'':62}{r['url']}\n{'':62}ID: {r['job_key']}")

def selected_job(key):
    d=db();r=d.get(key);d.close()
    if not r:raise SystemExit(f'Unknown job key: {key}')
    data=json.loads(r['payload'])
    return Job(**data),r

def make_one(key):
    job,r=selected_job(key)
    if r['status']=='APPLIED':raise SystemExit('Already applied; do not duplicate submission.')
    profile=load_profile()
    pdf,docx=prepare(job,profile,ROOT/'output/resumes')
    d=db();d.set_status(key,'PREPARED',resume_pdf=str(pdf),resume_docx=str(docx));d.close()
    print('Created:',pdf,'and',docx)
    return str(pdf)

def prepare_all(min_score=None):
    config=load_config();threshold=min_score if min_score is not None else config.get('min_match_score',55)
    d=db();rows=d.list(only_relevant=True);d.close()
    n=0
    for r in rows:
        if r['score']>=threshold and r['eligibility']!='REJECT' and r['status'] not in ('APPLIED','PENDING_CONFIRMATION'):
            make_one(r['job_key']);n+=1
    print('Resumes prepared:',n)
    return n

def apply_one(key,auto_submit=False,hold=False):
    job,r=selected_job(key)
    if r['status'] in ('APPLIED','PENDING_CONFIRMATION'):
        raise SystemExit(f"Not retrying job {key}: previous status {r['status']}")
    if job.eligibility=='REJECT':raise SystemExit('Eligibility rejected; not applying.')
    check=db();review=check.get_review(key);check.close()
    if review and review['decision']=='NOT_ELIGIBLE':raise SystemExit('User reviewed employer listing and marked not eligible.')
    if job.eligibility=='REVIEW' and (not review or review['decision']!='CONFIRMED_FRESHER'):
        raise SystemExit('Eligibility uncertain. Verify JD and record manual fresher review in dashboard first.')
    if auto_submit and job.eligibility!='ELIGIBLE':
        raise SystemExit('Autonomous submission blocked: heuristic eligibility is uncertain; manual-reviewed roles require a human final check.')
    config=load_config()
    if auto_submit and date_freshness(job,config.get('max_age_days',3))!='RECENT':
        raise SystemExit('Autonomous submission requires a verified recent PUBLISHED date; other jobs need manual review.')
    if auto_submit and not config.get('auto_submit',False):
        raise SystemExit('Auto submit disabled. Explicitly set auto_submit: true in config.yaml after reviewing risks.')
    resume=r.get('resume_pdf') or make_one(key)
    result,reason,receipt=apply_job(r,load_profile(),resume,submit=auto_submit,hold_browser=hold)
    d=db();d.set_status(key,result,confirmation=receipt);d.event(key,'BROWSER_RESULT',reason);d.close()
    print(f'{result}: {reason}');return result

def daily():
    scan();prepare_all()
    config=load_config()
    if not config.get('auto_submit',False):
        print('Safe mode: tailored resumes ready; no applications submitted. Review dashboard or use apply.')
        return
    d=db();rows=d.list(only_relevant=True);d.close()
    count=0
    for r in rows:
        if r['eligibility']!='ELIGIBLE' or r['score']<config.get('min_match_score',55):continue
        if r['status'] in ('APPLIED','PENDING_CONFIRMATION'):continue
        # For auto-apply, do not treat Lever creation / Greenhouse update as a true published date.
        if r['date_kind']!='published':continue
        try:
            if apply_one(r['job_key'],auto_submit=True)=='APPLIED':count+=1
        except Exception as e:print('APPLICATION BLOCKED:',r['job_key'],str(e))
    print('Confirmed applications today:',count)

def main():
    parser=argparse.ArgumentParser(description='Truthful fresher IT job agent')
    sub=parser.add_subparsers(dest='command',required=True)
    sub.add_parser('scan');l=sub.add_parser('list');l.add_argument('--all',action='store_true')
    l.add_argument('--limit',type=int,default=100)
    sub.add_parser('daily');im=sub.add_parser('import-boards');im.add_argument('csv_file');pa=sub.add_parser('prepare');pa.add_argument('job_key',nargs='?');
    a=sub.add_parser('apply');a.add_argument('job_key');a.add_argument('--submit',action='store_true');a.add_argument('--hold',action='store_true')
    args=parser.parse_args()
    if args.command=='scan':scan()
    elif args.command=='list':list_jobs(args.all,args.limit)
    elif args.command=='daily':daily()
    elif args.command=='import-boards':print(import_company_csv(args.csv_file,ROOT/'boards.csv'))
    elif args.command=='prepare':make_one(args.job_key) if args.job_key else prepare_all()
    elif args.command=='apply':apply_one(args.job_key,args.submit,args.hold)

if __name__=='__main__':main()
