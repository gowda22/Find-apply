"""Fresher IT Job Agent – simpler Windows dashboard, safe submission controls."""
import json, os, subprocess, sys
from pathlib import Path
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from agent.cli import scan, prepare_all, make_one, load_profile, db, load_config
from agent.questions import load_bank,save_bank,normalized_label
from agent.importer import import_company_csv
from agent.scoring import date_freshness
from agent.models import Job

st.set_page_config(page_title='JobPilot | Fresher IT Agent', page_icon='🚀', layout='wide', initial_sidebar_state='collapsed')
st.markdown('''<style>
.block-container{padding-top:1.4rem;max-width:1180px}
[data-testid="stAppViewContainer"]{background:linear-gradient(135deg,#f8fbff 0%,#f9fafb 62%,#f8f7ff 100%)}
@media (prefers-color-scheme:dark){[data-testid="stAppViewContainer"]{background:#121722}}
.hero{border-radius:18px;padding:22px 26px;background:linear-gradient(115deg,#16254c,#334ca6);color:white;margin-bottom:20px}
.hero h1{font-weight:750;color:white;font-size:2rem;margin:0 0 6px}
.hero p{font-size:1rem;color:#e2e8ff;margin:0}
.step{font-weight:700;font-size:.84rem;color:#657392;letter-spacing:.08em;text-transform:uppercase}
.smallnote{font-size:.9rem;color:#66718d}
[data-testid="stMetric"]{padding:12px 16px;background:rgba(110,140,200,.08);border:1px solid rgba(100,120,155,.14);border-radius:14px}
</style>''',unsafe_allow_html=True)
st.markdown('<div class="hero"><h1>🚀 JobPilot · Fresher IT Agent</h1><p>Find matching jobs. Tailor truthful résumés. Fill forms. Track every submission.</p></div>',unsafe_allow_html=True)

cfg=load_config()
profile=load_profile()
store=db();rows=store.list(only_relevant=False)
reviews={r['job_key']:store.get_review(r['job_key']) for r in rows}
store.close()

ready=[r for r in rows if r['eligibility']=='ELIGIBLE' and r['score']>=cfg.get('min_match_score',55) and r['status'] not in ('APPLIED','PENDING_CONFIRMATION') and not (reviews.get(r['job_key']) and reviews[r['job_key']]['decision']=='NOT_ELIGIBLE')]
manual_ready=[r for r in rows if r['eligibility']=='REVIEW' and reviews.get(r['job_key']) and reviews[r['job_key']]['decision']=='CONFIRMED_FRESHER' and r['status'] not in ('APPLIED','PENDING_CONFIRMATION')]
review_rows=[r for r in rows if r['eligibility']=='REVIEW' and not reviews.get(r['job_key']) and r['status'] not in ('APPLIED','PENDING_CONFIRMATION')]
confirmed=[r for r in rows if r['status']=='APPLIED']
pending=[r for r in rows if r['status']=='PENDING_CONFIRMATION']

metrics=st.columns(5)
for c,(name,num) in zip(metrics,[('All vacancies',len(rows)),('Eligible leads',len(ready)),('Needs review',len(review_rows)),('Submitted confirmed',len(confirmed)),('Pending receipt',len(pending))]):
    c.metric(name,num)
st.caption('Eligible leads are automated heuristics, not a guarantee of employer eligibility. “Needs review” is NOT a rejection.')

with st.sidebar:
    st.header('My information')
    st.write(f"**{profile.get('full_name')}** · {profile.get('graduation_year')} graduate")
    st.write(f"**Location:** {profile.get('city')}")
    with st.expander('My common application answers',expanded=False):
        saved=profile.setdefault('answers',{})
        with st.form('save_common_answers'):
            saved['current_company']=st.text_input('Current company',value=saved.get('current_company') or 'Fresher')
            saved['notice_period']=st.text_input('Notice period (blank if unsure)',value=saved.get('notice_period') or '') or None
            saved['salary_expectation_inr']=st.text_input('Expected annual salary INR (optional)',value=str(saved.get('salary_expectation_inr') or '')) or None
            authorization=st.selectbox('Eligible to work in India?', ['Unknown','Yes','No'],index={None:0,True:1,False:2}.get(saved.get('work_authorized_in_india'),0))
            saved['work_authorized_in_india']={'Unknown':None,'Yes':True,'No':False}[authorization]
            relocation=st.selectbox('Willing to relocate?', ['Unknown','Yes','No'],index={None:0,True:1,False:2}.get(saved.get('willing_to_relocate'),0))
            saved['willing_to_relocate']={'Unknown':None,'Yes':True,'No':False}[relocation]
            if st.form_submit_button('Save answers'):
                (ROOT/'private/profile.json').write_text(json.dumps(profile,indent=2,ensure_ascii=False),encoding='utf-8')
                st.success('Saved on this computer')
    st.info('Your data and résumés stay in the local private/ and output/ folders. Keep them out of public GitHub repositories.')

def format_job(r):
    return f"{r['company']}  ·  {r['title'][:60]}  |  {r['location'][:26]}  |  {r['job_key'][-9:]}"

def select_job(candidates,key):
    if not candidates:
        st.info('No jobs in this category yet.')
        return None
    labels={format_job(r):r for r in candidates}
    label=st.selectbox('Choose a job',list(labels),key=key)
    return labels[label]

def latest_row(jobkey):
    d=db();r=d.get(jobkey);d.close();return r

def pdf_ready(row):
    return bool(row.get('resume_pdf') and Path(row['resume_pdf']).is_file())

def run_browser_job(jobkey,auto=False):
    """Browser run occurs in its own CMD, keeping Streamlit responsive."""
    if os.name!='nt':
        return False,'Browser launch via dashboard is currently configured for Windows. Use CLI apply command.'
    script=ROOT/('auto_apply_one.bat' if auto else 'fill_one_application.bat')
    if not script.is_file():return False,f'Missing script: {script.name}'
    try:
        subprocess.Popen(['cmd.exe','/c',str(script),jobkey],cwd=str(ROOT),creationflags=subprocess.CREATE_NEW_CONSOLE)
        return True,'A new Command Prompt and browser window should open. Check its messages if the browser does not appear.'
    except OSError as e:return False,f'Could not start browser: {e}'

find_tab,review_tab,apply_tab,track_tab=st.tabs(['1 · Find jobs','2 · Check REVIEW jobs','3 · Fill & apply','4 · Track & daily schedule'])

with find_tab:
    st.markdown('### Search and prepare — two buttons')
    c1,c2=st.columns(2)
    with c1:
        if st.button('🔎 Scan configured employers',type='primary',use_container_width=True):
            with st.spinner('Reading official company job feeds...'):
                report=scan()
            st.success(f"Found {report['found']} vacancies · {report['possible']} IT leads · {report['new']} new")
            if report['errors']:st.info(f"Some boards could not be reached ({len(report['errors'])}). The other boards were still scanned.")
    with c2:
        if st.button('📄 Prepare matching résumés',use_container_width=True):
            with st.spinner('Writing truthful JD-matched PDF and Word résumés...'):
                count=prepare_all()
            st.success(f'{count} tailored résumés created or updated. No applications submitted.')
    st.caption('Searches your configured ATS boards, not every Bengaluru company. A generated résumé is not a sent application.')
    st.markdown('### Recently discovered IT opportunities')
    data=[r for r in rows if r['eligibility']!='REJECT'][:80]
    if data:
        st.dataframe(pd.DataFrame([{
            'Company':r['company'],'Job':r['title'],'Location':r['location'],
            'Experience':r['experience'],'Posting date':(r['published_date'] or '?')+' ('+r['date_kind']+')',
            'JD match':f"{r['score']}%",'Eligibility':r['eligibility'],'Application status':r['status'],'Official link':r['url']
        } for r in data]),hide_index=True,use_container_width=True,column_config={'Official link':st.column_config.LinkColumn()})
    else:st.info('Click Scan to discover employer vacancies.')
    with st.expander('Add more employers'):
        st.write('Add official company ATS boards to boards.csv or import a CSV of official career URLs. The agent cannot automatically access every company or 700 private directory listings.')
        imported=st.file_uploader('Company careers CSV',type=['csv'],key='company_csv')
        if imported and st.button('Import career URLs'):
            target=ROOT/'private/imported_company_urls.csv';target.write_bytes(imported.getvalue())
            report=import_company_csv(target,ROOT/'boards.csv')
            st.success(f"Added {len(report['added'])} boards; {report['unsupported_rows']} URLs need manual mapping")

with review_tab:
    st.markdown('### “REVIEW” means the JD needs a human check')
    st.write('This does **not** mean the employer is reviewing your application. It means the agent could not verify fresher eligibility from the job description.')
    candidate=select_job(review_rows,'review_job')
    if candidate:
        st.write(f"**{candidate['title']}** — {candidate['company']}")
        st.info(f"Reason: {candidate['reason']} · Experience: {candidate['experience']}")
        st.link_button('Read original company job description',candidate['url'])
        with st.form('review_form'):
            decision=st.radio('After checking the employer JD, what is true?',
                ['Yes, the JD explicitly accepts 2026 fresh graduates / 0 years',
                 'No, the mandatory requirements exclude me'])
            note=st.text_input('Quote or summarize the eligibility evidence on the company page',placeholder='e.g., “2026 graduates eligible; 0 years required”')
            verified=st.checkbox('I checked the employer JD, not just the job title')
            if st.form_submit_button('Save review'):
                if not (verified and note.strip()):st.error('Open the employer JD and provide the specific evidence.')
                else:
                    d=db();d.save_review(candidate['job_key'],'CONFIRMED_FRESHER' if decision.startswith('Yes') else 'NOT_ELIGIBLE',note);d.close()
                    st.success('Eligibility review saved. Refresh the page to update the queue.')
    st.caption('A manual review permits browser form filling but does not turn uncertain experience or an unverified posting date into a safe unattended application.')

with apply_tab:
    st.markdown('### Apply to a verified opportunity')
    st.info('The safest first test: click “Fill form and attach résumé”. A separate browser opens; you review required details before submitting. Only some ATS platforms are supported.')
    options=ready+manual_ready
    options=[r for r in options if r['status'] not in ('APPLIED','PENDING_CONFIRMATION')]
    job=select_job(options,'apply_job')
    if job:
        st.write(f"**{job['title']}** · {job['company']} · {job['location']}")
        st.caption(f"Match heuristic: {job['score']} · Experience: {job['experience']} · Date: {job['published_date'] or 'unknown'} ({job['date_kind']})")
        st.link_button('Open official employer job listing',job['url'])
        r=latest_row(job['job_key'])
        if not pdf_ready(r):
            if st.button('Generate PDF for this job'):
                path=make_one(job['job_key']);st.success(f'Generated: {Path(path).name}');st.rerun()
        else:
            st.success('Tailored PDF is available on this computer.')
            st.download_button('⬇️ Download JD-specific résumé',data=Path(r['resume_pdf']).read_bytes(),file_name=Path(r['resume_pdf']).name,mime='application/pdf')
        c1,c2=st.columns(2)
        with c1:
            if st.button('🖥️ Fill form and attach résumé',use_container_width=True,disabled=not pdf_ready(r),type='primary'):
                ok,msg=run_browser_job(job['job_key'])
                (st.success if ok else st.error)(msg)
        with c2:
            st.caption('Auto-submit is a separate, higher-risk mode. Keep it off until the first browser form and attachment work correctly.')
            safe_auto=(job['eligibility']=='ELIGIBLE' and cfg.get('auto_submit',False)
                and date_freshness(Job(**json.loads(job['payload'])),cfg.get('max_age_days',3))=='RECENT')
            authorize=st.checkbox('I authorize submitting this exact verified job')
            if st.button('Submit this job automatically',disabled=not (safe_auto and authorize and pdf_ready(r))):
                ok,msg=run_browser_job(job['job_key'],auto=True)
                (st.success if ok else st.error)(msg)
            if not safe_auto:st.caption('Disabled: needs confirmed fresher eligibility, a true recent publication date, and deliberate auto_submit enabling in config.yaml.')
        st.warning('Never submit automatically when required answers, consent statements, CAPTCHA, or sign-in are unresolved. Do not apply twice if a previous submission is pending.')
    st.divider()
    with st.expander('Save repeated answers for applications'):
        bank=load_bank(ROOT)
        with st.form('answer_bank'):
            question=st.text_input('Exact employer question')
            answer=st.text_input('Your truthful answer')
            if st.form_submit_button('Save answer'):
                if question.strip() and answer.strip():
                    bank[normalized_label(question)]=answer;save_bank(ROOT,bank);st.success('Saved')
                else:st.error('Enter both fields')
        if bank:st.dataframe(pd.DataFrame([{'Question':q,'Answer':v} for q,v in bank.items()]),hide_index=True)

with track_tab:
    st.markdown('### Record a submission and prevent duplicates')
    st.write('If you pressed Submit but received no email, that is **pending confirmation** unless you saw an employer success page, application ID, or verified portal status.')
    trackable=[r for r in rows if r['eligibility']!='REJECT' or r['status'] in ('APPLIED','PENDING_CONFIRMATION')]
    selected=select_job(trackable,'track_job')
    if selected:
        st.write(f"Current status: **{selected['status']}**")
        with st.form('manual_application_record'):
            result=st.radio('What happened?',[
                'I clicked Submit but have no confirmation',
                'The employer portal confirmed my application',
                'I have not submitted this job'],index=0)
            evidence=st.text_input('Evidence (portal confirmation URL, application ID, or note)',
                placeholder='Example: success message shown on portal at 10:15 AM')
            if st.form_submit_button('Save application status'):
                if result.startswith('The employer') and not evidence.strip():
                    st.error('Add the employer confirmation you actually saw.')
                else:
                    status=('PENDING_CONFIRMATION' if result.startswith('I clicked') else
                            'APPLIED' if result.startswith('The employer') else 'NEEDS_REVIEW')
                    d=db();d.set_status(selected['job_key'],status,confirmation=evidence.strip() or None)
                    d.event(selected['job_key'],'USER_RECORDED',result);d.close()
                    st.success(f'Status saved: {status}. Refresh to update counts.')
    st.markdown('### Daily run at 9 PM')
    st.write('Your existing Windows Task Scheduler task `job_hunt` starts `run_daily.bat`. It can search and prepare résumés without Chrome or the dashboard open, provided the laptop is awake and online.')
    logfile=ROOT/'private/daily.log'
    if logfile.exists():
        lines=logfile.read_text(encoding='utf-8',errors='replace').splitlines()
        with st.expander('Latest daily log (last 25 lines)',expanded=False):
            st.code('\n'.join(lines[-25:]) or 'Empty log')
    else:st.info('No daily.log yet. Run job_hunt once in Windows Task Scheduler.')
    st.caption('This scheduled task is search + résumé prep by default. Browser submission requires a usable interactive desktop and supported job portal.')
    with st.expander('When applications need sign-in, CAPTCHA or an unknown answer'):
        st.write('Sign in yourself, complete verification, and review legal/privacy declarations. The agent must not invent answers or bypass checks. Use the question bank only for truthful, reusable non-sensitive answers.')

st.caption('JobPilot v2 · Local-only profile data · Official employer job portals · No guaranteed application receipt without employer confirmation')
