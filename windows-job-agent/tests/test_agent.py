from datetime import date
from pathlib import Path
import json
from agent.models import Job
from agent.scoring import score_job,date_freshness,exp_requirement
from agent.resume import prepare
from agent.store import Store,job_key

ROOT=Path(__file__).resolve().parents[1]
PROFILE=json.loads((ROOT/'profile.example.json').read_text(encoding='utf-8'))

def sample_job(description='Freshers welcome. Use Python, REST APIs, SQL, Django, OOP for backend services.'):
    return Job('j-1','hevodata','Associate Software Development Engineer','Bengaluru, India','https://jobs.lever.co/hevodata/j-1',description,'lever')

def test_fresher_developer_matches():
    j=score_job(sample_job(),PROFILE)
    assert j.eligibility=='ELIGIBLE'
    assert j.score>=55
    assert 'Python' in j.matched_skills

def test_experience_requirement_avoids_senior():
    j=score_job(sample_job('Must have minimum 4 years of professional experience in Python'),PROFILE)
    assert j.eligibility=='REJECT'

def test_all_it_roles_not_just_developer():
    for title in ('QA Engineer','Data Analyst','IT Support Engineer','SAP Trainee','Implementation Engineer','Junior Cloud Engineer','MIS Analyst','Technical Writer'):
        j=score_job(Job('x','demo',title,'Bengaluru','https://jobs.lever.co/demo/x','Fresh graduates eligible. Python SQL REST APIs','lever'),PROFILE)
        assert j.eligibility!='REJECT',title

def test_internships_excluded():
    j=score_job(Job('y','demo','AI Internship','Bengaluru','x','Freshers welcome. Python','lever'),PROFILE)
    assert j.eligibility=='REJECT'

def test_2025_only_batch_excluded():
    j=score_job(sample_job('Only 2025 batch graduates can apply. Python developer.'),PROFILE)
    assert j.eligibility=='REJECT'

def test_published_date_not_update_timestamp():
    j=sample_job();j.published_date='2026-12-10';j.date_kind='updated'
    assert date_freshness(j,3,date(2026,12,10))=='UNKNOWN'
    j.date_kind='published'
    assert date_freshness(j,3,date(2026,12,10))=='RECENT'

def test_resumes_use_only_factual_profile(tmp_path):
    j=score_job(sample_job('Freshers welcome; Python REST APIs SQL. Required: Kubernetes and Docker (not in user skill bank).'),PROFILE)
    pdf,docx=prepare(j,PROFILE,tmp_path)
    assert pdf.stat().st_size>1000 and docx.stat().st_size>1000
    import fitz
    content=' '.join(p.get_text() for p in fitz.open(pdf))
    assert 'Python' in content and 'Django' in content
    assert 'Kubernetes' not in content and 'Docker' not in content
    assert '8.06' in content and '2026' in content

def test_sqlite_dedup_preserves_applied_status(tmp_path):
    db=Store(tmp_path/'jobs.sqlite3');j=score_job(sample_job(),PROFILE)
    k=db.upsert(j)
    db.set_status(k,'APPLIED',confirmation='employer-receipt')
    j.score=95;db.upsert(j)
    assert db.get(k)['status']=='APPLIED'
    assert db.get(k)['confirmation']=='employer-receipt'
    assert len(db.list())==1
    db.close()

def test_contradictory_fresher_and_senior_experience_is_rejected():
    j=score_job(sample_job('Freshers welcome. However candidates must have at least 4 years of experience.'),PROFILE)
    assert j.eligibility=='REJECT'

def test_senior_title_is_not_applied_to():
    j=Job('z','demo','Senior Software Engineer','Bengaluru','x','Python; no experience details','lever')
    assert score_job(j,PROFILE).eligibility=='REJECT'

def test_answer_bank_does_not_reuse_legal_consents():
    from agent.questions import safe_answer, normalized_label
    bank={'what is your notice period':'Immediately','i agree to privacy policy':'Yes'}
    assert safe_answer('What is your notice period?',bank)=='Immediately'
    assert safe_answer('I agree to privacy policy',bank) is None

def test_freshers_with_practical_experience_are_eligible():
    j=score_job(sample_job('Freshers with software development project experience, ideally internships. Python REST APIs.'),PROFILE)
    assert j.eligibility=='ELIGIBLE'

def test_import_company_boards_deduplicates(tmp_path):
    from agent.importer import import_company_csv,parse_board_url
    assert parse_board_url('https://jobs.lever.co/hevodata/xyz')==('lever','hevodata')
    assert parse_board_url('https://jobs.ashbyhq.com/aiprise/abc')==('ashby','aiprise')
    assert parse_board_url('https://jobs.smartrecruiters.com/Eurofins/123')==('smartrecruiters','Eurofins')
    assert parse_board_url('https://example.com/careers') is None
    src=tmp_path/'companies.csv';src.write_text('company_name,career_url\nCompany One,https://jobs.lever.co/hevodata/job1\nCompany Two,https://jobs.lever.co/hevodata/job2\nCompany Three,https://example.com/jobs\n')
    dst=tmp_path/'boards.csv';dst.write_text('provider,slug,notes\n')
    r=import_company_csv(src,dst)
    assert len(r['added'])==1 and r['unsupported_rows']==1
