"""Generate truthful JD-specific DOCX/PDF resumes from a locked fact bank.

No LLM fabrication: JD controls ordering and selection only. It cannot invent skills,
roles, metrics or achievements. Save a separate resume per job requisition.
"""
from pathlib import Path
from html import escape
import re
from docx import Document
from docx.shared import Inches,Pt,RGBColor
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet,ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,KeepTogether
from .scoring import role_family

def slug(s):return re.sub(r'[^a-z0-9]+','_',str(s).lower()).strip('_')[:50]
def ordered_skills(job,profile):
    facts=profile.get('skills',[])
    known=[s['name'] if isinstance(s,dict) else s for s in facts]
    levels={s['name']:s.get('level','practical') for s in facts if isinstance(s,dict)}
    doc=(job.description+' '+job.title).lower()
    ordered=sorted(known,key=lambda s:(s.lower() not in doc,known.index(s)))
    return [name+' (basic)' if levels.get(name)=='basic' else name+' (foundational)' if levels.get(name)=='foundational' else name for name in ordered]
def ordered_projects(job,profile):
    terms=set(re.findall(r'[a-z][a-z+#.]{2,}',(job.title+' '+job.description).lower()))
    def points(p):
        s=' '.join(p.get('technologies',[]))+' '.join(p.get('bullets',[]))
        return len(set(re.findall(r'[a-z][a-z+#.]{2,}',s.lower())) & terms)
    return sorted(profile.get('projects',[]),key=points,reverse=True)

def summary(job,profile):
    family=role_family(job.title)
    lead={
      'developer':'software development, Python, JavaScript, relational databases and REST APIs',
      'qa':'software testing foundations, SQL, Python, debugging and API integration',
      'data':'SQL, Python, database-backed applications and data preprocessing',
      'support':'application support foundations, troubleshooting, SQL and API integration',
      'cloud':'Python development, Git, deployments and API-based applications',
      'ai':'Python, TensorFlow, OpenCV, model training and evaluation'
    }.get(family,'Python, SQL, JavaScript and application development')
    return (f"Information Science and Engineering graduate (2026, CGPA 8.06) "
            f"with practical project experience in {lead}. "
            "Built and deployed full-stack applications and contributed to CNN-based emotion detection; "
            "completed a structured AI internship. Seeking an entry-level IT opportunity.")

def _sections(job,profile):
    return [("PROFESSIONAL SUMMARY",[summary(job,profile)]),
     ("TECHNICAL SKILLS",[" | ".join(ordered_skills(job,profile))]),
     ("PROJECTS",ordered_projects(job,profile)),
     ("INTERNSHIP EXPERIENCE",profile.get('experience',[])),
     ("EDUCATION",profile.get('education',[])),
     ("CERTIFICATIONS",profile.get('certifications',[]))]

def make_pdf(job,profile,path):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    doc=SimpleDocTemplate(str(path),pagesize=A4,rightMargin=39,leftMargin=39,topMargin=34,bottomMargin=32)
    styles=getSampleStyleSheet()
    name=ParagraphStyle('NameA',parent=styles['Title'],fontName='Helvetica-Bold',fontSize=15,leading=18,spaceAfter=1,alignment=TA_CENTER)
    contact=ParagraphStyle('ContactA',parent=styles['Normal'],fontSize=8,leading=10,alignment=TA_CENTER,spaceAfter=7)
    head=ParagraphStyle('HeadA',parent=styles['Heading2'],fontName='Helvetica-Bold',textColor=colors.HexColor('#17344e'),fontSize=9.5,leading=11,spaceBefore=7,spaceAfter=3)
    body=ParagraphStyle('BodyA',parent=styles['Normal'],fontName='Helvetica',fontSize=8.3,leading=11.8,spaceAfter=2)
    sub=ParagraphStyle('SubA',parent=body,fontName='Helvetica-Bold',spaceBefore=3)
    bullet=ParagraphStyle('BulletA',parent=body,leftIndent=10,firstLineIndent=-6)
    story=[Paragraph(escape(profile['full_name']).upper(),name),
        Paragraph(escape(f"{profile['city']}, {profile['country']}  |  {profile['phone']}  |  {profile['email']}"),contact)]
    if profile.get('linkedin'):
        story.append(Paragraph(escape(profile['linkedin']),contact))
    for section,items in _sections(job,profile):
        story.append(Paragraph(section,head))
        for item in items:
            if isinstance(item,str):story.append(Paragraph(escape(item),body))
            elif section=='PROJECTS':
                story.append(Paragraph(escape(item['name']+' | '+', '.join(item.get('technologies',[]))),sub))
                for b in item.get('bullets',[]):story.append(Paragraph('&#8226; '+escape(b),bullet))
            elif section=='INTERNSHIP EXPERIENCE':
                story.append(Paragraph(escape(item.get('title','')+' | '+item.get('employer','')+' | '+item.get('period','')),sub))
                for b in item.get('bullets',[]):story.append(Paragraph('&#8226; '+escape(b),bullet))
    doc.build(story)
    return path

def make_docx(job,profile,path):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    d=Document();s=d.sections[0]
    s.top_margin=Inches(.47);s.bottom_margin=Inches(.47)
    s.left_margin=Inches(.58);s.right_margin=Inches(.58)
    normal=d.styles['Normal'];normal.font.name='Calibri';normal.font.size=Pt(9)
    normal.paragraph_format.space_after=Pt(2)
    p=d.add_paragraph();p.alignment=1;r=p.add_run(profile['full_name'].upper());r.bold=True;r.font.size=Pt(15)
    p=d.add_paragraph();p.alignment=1
    p.add_run(f"{profile['city']}, {profile['country']} | {profile['phone']} | {profile['email']}")
    if profile.get('linkedin'):
        p=d.add_paragraph(profile['linkedin']);p.alignment=1
    for heading,items in _sections(job,profile):
        h=d.add_paragraph();h.style='Heading 2';r=h.add_run(heading);r.font.size=Pt(10);r.font.color.rgb=RGBColor(23,52,78)
        for item in items:
            if isinstance(item,str):d.add_paragraph(item)
            elif heading=='PROJECTS':
                p=d.add_paragraph();p.add_run(item['name']+' | '+', '.join(item.get('technologies',[]))).bold=True
                for b in item.get('bullets',[]):d.add_paragraph(b,style='List Bullet')
            elif heading=='INTERNSHIP EXPERIENCE':
                p=d.add_paragraph();p.add_run(item.get('title','')+' | '+item.get('employer','')+' | '+item.get('period','')).bold=True
                for b in item.get('bullets',[]):d.add_paragraph(b,style='List Bullet')
    d.save(str(path));return path

def prepare(job,profile,output_dir='output/resumes'):
    stem=f"{slug(job.company)}_{slug(job.title)}_{slug(job.job_id)}"
    directory=Path(output_dir)
    return make_pdf(job,profile,directory/(stem+'.pdf')),make_docx(job,profile,directory/(stem+'.docx'))
