"""Run: streamlit run dashboard.py"""
import json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
import pandas as pd
import streamlit as st
from agent.cli import scan,prepare_all,make_one,load_profile,db,load_config
from agent.store import Store
from agent.questions import load_bank,save_bank,normalized_label
from agent.importer import import_company_csv

st.set_page_config(page_title='Fresher Job Agent',page_icon='🧑‍💻',layout='wide')
st.title('Fresher IT Job Agent')
st.caption('Employer job boards → eligibility check → truthful JD-specific resume → browser application')
st.warning('Forms are NOT automatically submitted unless you explicitly enable auto_submit in config.yaml. No CAPTCHA or declaration bypass.')

with st.sidebar:
    st.header('My profile')
    p=load_profile()
    st.write(f"**{p['full_name']}** · {p['graduation_year']} graduate")
    st.write(f"**Location:** {p['city']}")
    st.write(f"**Skills:** {', '.join((s['name'] if isinstance(s,dict) else s) for s in p['skills'][:8])}...")
    st.divider()
    st.subheader('Common application answers')
    st.caption('Only provide confirmed information. Unknown answers remain blank.')
    answers=p.setdefault('answers',{})
    with st.form('answers_form'):
        answers['current_company']=st.text_input('Current company',value=answers.get('current_company') or 'Fresher')
        answers['notice_period']=st.text_input('Notice period (leave blank if unknown)',value=answers.get('notice_period') or '') or None
        sal=st.text_input('Expected salary INR (optional)',value=str(answers.get('salary_expectation_inr') or ''))
        answers['salary_expectation_inr']=sal or None
        work=st.selectbox('Authorized to work in India?',options=['Unknown','Yes','No'],index={'Unknown':0,'Yes':1,'No':2}.get('Yes' if answers.get('work_authorized_in_india') is True else 'No' if answers.get('work_authorized_in_india') is False else 'Unknown',0))
        answers['work_authorized_in_india']={'Yes':True,'No':False,'Unknown':None}[work]
        relocate=st.selectbox('Willing to relocate?',options=['Unknown','Yes','No'],index={'Unknown':0,'Yes':1,'No':2}.get('Yes' if answers.get('willing_to_relocate') is True else 'No' if answers.get('willing_to_relocate') is False else 'Unknown',0))
        answers['willing_to_relocate']={'Yes':True,'No':False,'Unknown':None}[relocate]
        st.caption('Site-specific policy consent must still be reviewed on each portal.')
        if st.form_submit_button('Save answers'):
            (ROOT/'private/profile.json').write_text(json.dumps(p,indent=2,ensure_ascii=False),encoding='utf-8');st.success('Answers saved locally')

c1,c2,c3=st.columns(3)
with c1:
    if st.button('🔎 Scan all configured company boards',use_container_width=True):
        with st.spinner('Reading employer job feeds...'):
            report=scan()
        st.success(f"Discovered {report['found']} vacancies; {report['possible']} IT leads.")
        for err in report['errors']:st.info(err)
with c2:
    if st.button('📄 Tailor resumes for matching jobs',use_container_width=True):
        with st.spinner('Generating only truthful PDF/DOCX resumes...'):
            n=prepare_all()
        st.success(f'Prepared/resaved {n} job-specific resumes.')
with c3:
    st.link_button('Browse StartupArena',url='https://startuparena.gg/bangalore/map',use_container_width=True)

store=db();rows=store.list(only_relevant=True);store.close()
st.subheader('Application queue')
if not rows:
    st.info('No jobs scanned yet. Click Scan. Then add more employer boards to boards.csv to expand coverage.')
else:
    for r in rows:
        r['date_shown']=(r['published_date'] or 'Unknown')+' ('+r['date_kind']+')'
    dates=['All','Published only','Unknown/created/updated']
    f1,f2,f3=st.columns(3)
    with f1:minimum=st.slider('Minimum match (heuristic, not ATS score)',0,100,55)
    with f2:status=st.selectbox('Status',['All','DISCOVERED','PREPARED','NEEDS_REVIEW','PENDING_CONFIRMATION','APPLIED'])
    with f3:dt=st.selectbox('Date type',dates)
    filtered=[r for r in rows if r['score']>=minimum and (status=='All' or r['status']==status) and (dt=='All' or (dt=='Published only' and r['date_kind']=='published') or (dt=='Unknown/created/updated' and r['date_kind']!='published'))]
    if filtered:
        st.dataframe(pd.DataFrame([{'company':r['company'],'role':r['title'],'location':r['location'],'date':r['date_shown'],'experience':r['experience'],'match':r['score'],'eligible':r['eligibility'],'status':r['status'],'job_link':r['url'],'key':r['job_key']} for r in filtered]),
            column_config={'job_link':st.column_config.LinkColumn('Apply link')},hide_index=True,use_container_width=True)
        opts={f"{r['company']} | {r['title']} | {r['job_key'][-12:]}":r for r in filtered}
        selected=st.selectbox('Select a job to generate/resume review',list(opts))
        r=opts[selected]
        st.write('**Experience:**',r['experience'],' | **Fit reason:**',r['reason'])
        if st.button('Create custom resume for selected job'):
            pdf=make_one(r['job_key']);st.success('Created custom resume')
            st.download_button('Download tailored PDF',data=Path(pdf).read_bytes(),file_name=Path(pdf).name,mime='application/pdf')
        if r.get('resume_pdf') and Path(r['resume_pdf']).is_file():
            st.download_button('Download existing tailored PDF',data=Path(r['resume_pdf']).read_bytes(),file_name=Path(r['resume_pdf']).name,mime='application/pdf')
        st.link_button('Open official employer application',url=r['url'])
        st.code(f'python -m agent.cli apply "{r["job_key"]}" --hold',language='bash')
        st.caption('Run this command in your terminal to open a local browser, fill known fields and upload the tailored PDF. Add --submit only after you have set auto_submit: true in config.yaml.')
    else:st.info('No results match selected filters.')

st.divider()
st.subheader('Reusable answers to employer questions')
st.caption('Enter a question exactly as it appears on a job application. The agent will reuse a matching answer on another portal, but never automatically check privacy, demographic or legal declarations.')
qb=load_bank(ROOT)
with st.form('question_bank'):
    question=st.text_input('Question / form field label (example: What is your notice period?)')
    answer=st.text_input('Your truthful answer')
    if st.form_submit_button('Save Q&A'):
        if not question.strip() or not answer.strip():st.error('Provide both question and answer')
        else:
            qb[normalized_label(question)]=answer
            save_bank(ROOT,qb)
            st.success('Answer saved locally. It will be used only for exact matching labels.')
if qb:
    st.dataframe(pd.DataFrame([{'question':q,'saved_answer':a} for q,a in qb.items()]),hide_index=True,use_container_width=True)

st.divider()
st.subheader('Employer coverage')
st.write('This version searches the company ATS boards you configure; it does not claim to index all 700 StartupArena companies automatically.')
st.code((ROOT/'boards.csv').read_text(encoding='utf-8'),language='csv')
st.caption('You can import permitted company/careers CSV exports. Only recognized official ATS URLs can be onboarded automatically; unknown company websites require manual mapping.')
company_file=st.file_uploader('Import company career URLs CSV',type=['csv'])
if company_file and st.button('Import employer board links'):
    target=ROOT/'private/imported_company_urls.csv'
    target.write_bytes(company_file.getvalue())
    report=import_company_csv(target,ROOT/'boards.csv')
    st.success(f"Imported {len(report['added'])} new ATS boards; {report['unsupported_rows']} rows had unsupported URLs.")
st.caption('Daily Windows Task Scheduler setup is explained in README.md.')
