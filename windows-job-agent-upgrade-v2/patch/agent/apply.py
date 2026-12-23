"""Local Playwright browser runner; no anti-bot bypass, never fabricate answers.

Supports conservative form filling on Lever/Greenhouse and a generic fill-first
strategy on Ashby. When a portal changes or requires new information, STOP.
"""
import re
from pathlib import Path
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright,TimeoutError as PWTimeout
from .questions import load_bank,safe_answer

SUPPORTED={"jobs.lever.co","job-boards.greenhouse.io","boards.greenhouse.io","jobs.ashbyhq.com"}

class ApplicationError(Exception):pass

def fill(page,selectors,value):
    if value is None or str(value).strip()=='' :return False
    for s in selectors:
        try:
            loc=page.locator(s).first
            if loc.count() and loc.is_visible() and loc.is_enabled():
                loc.fill(str(value),timeout=2000);return True
        except Exception:pass
    return False

def required_unanswered(page):
    """Any mandatory input not confidently answered blocks autonomous submission."""
    return page.locator('input[required], select[required], textarea[required], [aria-required="true"]').evaluate_all("""els => els.filter(e => {
      if (!(e instanceof HTMLInputElement || e instanceof HTMLSelectElement || e instanceof HTMLTextAreaElement)) return true;
      if (e.type === 'hidden' || e.type === 'submit' || e.type === 'button') return false;
      const st = getComputedStyle(e); if (st.display === 'none' || st.visibility === 'hidden') return false;
      if (e.type === 'checkbox' || e.type === 'radio') return !e.checked;
      if (e.type === 'file') return !e.files || e.files.length === 0;
      return !String(e.value || '').trim();
    }).map(e=>({name:e.name || null,id:e.id || null,label:e.labels && e.labels[0] ? e.labels[0].innerText : '',type:e.type || e.tagName}))""")

def apply_job(job_row,profile,resume_path,submit=False,hold_browser=False):
    """Returns (status, message, confirmation).

    submit=True must be an intentional action. Application is marked APPLIED
    only when employer acknowledgment text/URL is observed.
    """
    url=job_row['url']
    host=urlparse(url).hostname or ''
    if host not in SUPPORTED:return 'NEEDS_REVIEW',f'Portal {host} needs an authorized manual/browser adapter',None
    resume=Path(resume_path).resolve()
    if not resume.is_file() or resume.suffix.lower()!='.pdf':return 'NEEDS_REVIEW','Tailored PDF not found',None
    if host=='jobs.lever.co' and not url.rstrip('/').endswith('/apply'):
        url=url.rstrip('/')+'/apply'
    with sync_playwright() as pw:
        context=pw.chromium.launch_persistent_context('browser_session',headless=False,accept_downloads=True)
        page=context.new_page()
        try:
            page.goto(url,wait_until='domcontentloaded',timeout=35000)
            page.wait_for_timeout(1400)
            parts=profile['full_name'].split()
            first=profile.get('first_name') or parts[0]
            last=profile.get('last_name') or ' '.join(parts[1:])
            fill(page,['input[name="name"]','#name','input[name="full_name"]'],profile['full_name'])
            fill(page,['#first_name','input[name="first_name"]'],first)
            fill(page,['#last_name','input[name="last_name"]'],last)
            fill(page,['input[name="email"]','#email','input[type="email"]'],profile['email'])
            fill(page,['input[name="phone"]','#phone','input[type="tel"]'],profile['phone'])
            fill(page,['input[name="org"]','input[name="currentCompany"]'],profile.get('answers',{}).get('current_company'))
            fill(page,['input[name="location"]','input[name="currentLocation"]'],profile['city'])
            fill(page,['input[name="urls[LinkedIn]"]','input[name="linkedin"]'],profile.get('linkedin'))
            # Optional, exact-label user answer bank for common employment questions.
            # Never auto-consent to legal or demographic declarations.
            bank=load_bank(Path(__file__).resolve().parent.parent)
            try:
                fields=page.locator('input[required], textarea[required], select[required]').all()
                for field in fields:
                    tag=field.evaluate('(e)=>e.tagName.toLowerCase()')
                    typ=field.get_attribute('type') or ''
                    if typ in ('file','checkbox','radio','hidden','submit'):continue
                    try:
                        if field.input_value().strip():continue
                    except Exception:continue
                    label=field.evaluate('e=>(e.labels && e.labels[0] && e.labels[0].innerText) || e.getAttribute("aria-label") || ""')
                    answer=safe_answer(label,bank)
                    if answer is None:continue
                    try:
                        if tag=='select':field.select_option(label=str(answer),timeout=2000)
                        else:field.fill(str(answer),timeout=2000)
                    except Exception:pass
            except Exception:pass
            # Only employer-hosted form's actual resume file input. Never upload random files.
            upload=False
            for selector in [
                'input[type="file"][name*="resume" i]',
                'input[type="file"][id*="resume" i]',
                'input[type="file"][name*="cv" i]',
                'input[type="file"][id*="cv" i]',
                'input[type="file"][aria-label*="resume" i]',
                'input[type="file"][aria-label*="cv" i]',
            ]:
                try:
                    loc=page.locator(selector).first
                    if loc.count():loc.set_input_files(str(resume),timeout=3000);upload=True;break
                except Exception:pass
            if not upload:
                msg='Resume upload control unavailable; stop before submission.'
                return 'NEEDS_REVIEW',msg,None
            page.wait_for_timeout(1200)
            unanswered=required_unanswered(page)
            if unanswered:
                msg=f'Required answers or declarations need user review: {unanswered[:10]}'
                if hold_browser:input(msg+'\nComplete the form yourself, then press Enter here to close browser. ')
                return 'NEEDS_REVIEW',msg,None
            if not submit:
                if hold_browser:input('Form filled. Review it in the browser. Submit manually if desired, then press Enter. ')
                return 'PREPARED','Form filled and PDF uploaded; not submitted (safe default)',None
            # Do not click unreviewed policy consent checkboxes / CAPTCHAs.
            text=page.locator('body').inner_text(timeout=5000).lower()
            if 'captcha' in text or 'verify you are human' in text:
                return 'NEEDS_REVIEW','CAPTCHA or verification requires human action',None
            button=page.locator('button[type="submit"], input[type="submit"]').first
            if not button.count():return 'NEEDS_REVIEW','Submit button not safely located',None
            button.click(timeout=5000)
            page.wait_for_timeout(2700)
            body=page.locator('body').inner_text(timeout=5000).lower()
            destination=page.url.lower()
            confirmation=bool(re.search(r'thank you for (?:applying|your application)|application (?:was )?(?:submitted|received|successful)|successfully applied',body)) or '/thanks' in destination
            if confirmation:return 'APPLIED','Employer acknowledgment observed',page.url
            return 'PENDING_CONFIRMATION','Submit clicked, but no explicit receipt visible; do not retry automatically',None
        except (PWTimeout,ApplicationError) as exc:
            return 'NEEDS_REVIEW',f'Browser/site issue: {str(exc)[:250]}',None
        finally:
            if hold_browser and not submit:
                pass
            context.close()
