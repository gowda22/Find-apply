import json,sqlite3
from datetime import datetime,timezone
from pathlib import Path
from .models import Job

SCHEMA="""
CREATE TABLE IF NOT EXISTS jobs (
  job_key TEXT PRIMARY KEY,
  company TEXT, job_id TEXT, title TEXT, location TEXT, url TEXT,
  published_date TEXT, date_kind TEXT, provider TEXT, score INTEGER,
  eligibility TEXT, experience TEXT, reason TEXT, status TEXT,
  resume_pdf TEXT, resume_docx TEXT, confirmation TEXT,
  last_scanned TEXT, payload TEXT
);
CREATE INDEX IF NOT EXISTS ix_jobs_status ON jobs(status);
CREATE TABLE IF NOT EXISTS reviews(
  job_key TEXT PRIMARY KEY, decision TEXT NOT NULL, evidence TEXT NOT NULL, ts TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT,
  job_key TEXT, ts TEXT, event TEXT, details TEXT);
"""

def job_key(job):return f"{job.provider}:{job.company.lower()}:{job.job_id}"

class Store:
    def __init__(self,path='private/jobs.sqlite3'):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True)
        self.con=sqlite3.connect(str(self.path));self.con.row_factory=sqlite3.Row
        self.con.executescript(SCHEMA)
    def close(self):self.con.close()
    def upsert(self,job):
        key=job_key(job);now=datetime.now(timezone.utc).isoformat()
        prev=self.con.execute('SELECT status,resume_pdf,resume_docx,confirmation FROM jobs WHERE job_key=?',(key,)).fetchone()
        status=prev['status'] if prev else job.status
        self.con.execute('''INSERT INTO jobs (job_key,company,job_id,title,location,url,published_date,date_kind,provider,score,eligibility,experience,reason,status,resume_pdf,resume_docx,confirmation,last_scanned,payload)
          VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
          ON CONFLICT(job_key) DO UPDATE SET title=excluded.title,location=excluded.location,url=excluded.url,published_date=excluded.published_date,
            date_kind=excluded.date_kind,score=excluded.score,eligibility=excluded.eligibility,experience=excluded.experience,
            reason=excluded.reason,last_scanned=excluded.last_scanned,payload=excluded.payload''',
            (key,job.company,job.job_id,job.title,job.location,job.url,job.published_date,job.date_kind,job.provider,job.score,
            job.eligibility,job.experience,job.reason,status,
            prev['resume_pdf'] if prev else None,prev['resume_docx'] if prev else None,prev['confirmation'] if prev else None,now,json.dumps(job.to_dict())))
        self.con.commit();return key
    def set_status(self,key,status,**updates):
        accepted={'resume_pdf','resume_docx','confirmation'}
        kwargs={k:v for k,v in updates.items() if k in accepted}
        fields=', '.join(["status=?"]+[f'{k}=?' for k in kwargs])
        self.con.execute(f'UPDATE jobs SET {fields} WHERE job_key=?',(status,*kwargs.values(),key))
        self.event(key,status,json.dumps(updates))
        self.con.commit()
    def event(self,key,event,details=''):
        self.con.execute('INSERT INTO events(job_key,ts,event,details) VALUES(?,?,?,?)',
            (key,datetime.now(timezone.utc).isoformat(),event,details))
        self.con.commit()
    def list(self,only_relevant=False):
        q='SELECT * FROM jobs'
        if only_relevant:q+=" WHERE eligibility != 'REJECT'"
        q+=' ORDER BY CASE WHEN date_kind="published" THEN 0 ELSE 1 END, published_date DESC, score DESC'
        return [dict(r) for r in self.con.execute(q).fetchall()]
    def get(self,key):
        r=self.con.execute('SELECT * FROM jobs WHERE job_key=?',(key,)).fetchone()
        return dict(r) if r else None

    def get_review(self,key):
        result=self.con.execute('SELECT * FROM reviews WHERE job_key=?',(key,)).fetchone()
        return dict(result) if result else None

    def save_review(self,key,decision,evidence):
        if decision not in ('CONFIRMED_FRESHER','NOT_ELIGIBLE'):
            raise ValueError('Unknown review decision')
        if not str(evidence).strip():
            raise ValueError('An employer-page reason or evidence is required')
        if not self.get(key):
            raise ValueError('Unknown job')
        sql = """INSERT INTO reviews(job_key,decision,evidence,ts)
          VALUES(?,?,?,?) ON CONFLICT(job_key)
          DO UPDATE SET decision=excluded.decision,evidence=excluded.evidence,ts=excluded.ts"""
        self.con.execute(sql,(key,decision,evidence.strip(),datetime.now(timezone.utc).isoformat()))
        self.con.commit()
        self.event(key,'REVIEW_DECISION',f'{decision}: {evidence.strip()}')
