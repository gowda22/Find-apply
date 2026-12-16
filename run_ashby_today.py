#!/usr/bin/env python3
import subprocess
import time
import json
import os
import csv
import base64
import re
from datetime import datetime, timedelta
from experience_filter import is_valid_fresher_job, DOMAIN_BLACKLIST, STRICT_SENIOR_BLACKLIST
from otp_helper import solve_chrome_tab_otp
import chrome_tab_manager
import config
import form_answers

RESUME_PATH = config.RESUME_PATH
APPLIED_CSV = config.APPLIED_CSV
CANONICAL_CSV = config.CANONICAL_CSV
QUEUE_FILE = config.tmp_path('vetted_ashby_today.json')
TARGET_TOTAL = config.TARGET_TOTAL
MAX_ASHBY_TODAY = 150
TAB_IDX = 4
C = config.CANDIDATE

SENIOR_BLACKLIST = STRICT_SENIOR_BLACKLIST + [
    '3+ year', '4+ year', '5+ year', '6+ year', '7+ year', '8+ year'
]

GENERIC_COMPANIES = {'confidential', 'companynameconfidential', 'techstartup', 'companyname', 'clientof', 'hiringfor'}
FAILED_FILE = config.tmp_path('failed_ashby_jobs.json')
SOURCE = "ashby_direct_applied"
SUCCESS_PHRASES = ['application was successfully submitted', 'application submitted', 'application success',
                   'thank you for submitting', 'thanks for submitting', 'thank you for applying', 'thanks for applying',
                   'we have received your application', "we've received your", 'application received',
                   'your application has been submitted']

# --- Fill/verify helpers (same block in each ATS runner) -----------------------------------
# __JA.answer (form_answers) answers every question from config facts. The helpers below use only
# var/function so the snippet can be injected into the same page repeatedly.
from form_answers import JA_JS, resume_b64, any_resume_exists, parse_json, step, confirmed

PHRASES_JS = r'''(() => { const t = ((document.body.innerText || '') + ' ' + document.title).toLowerCase().replace(/[‘’]/g, "'").replace(/\s+/g, ' '); return __P__.filter(p => t.includes(p)); })()'''.replace('__P__', json.dumps(SUCCESS_PHRASES))

# -------------------------------------------------------------------------------------------


def get_failed_jobs():
    return config.load_failed(FAILED_FILE)

def record_failed_job(u, jid=""):
    config.record_failed(FAILED_FILE, u)
    if jid:
        config.record_failed(FAILED_FILE, jid)

def needs_answer(company, title, apply_url, jid, score, q):
    print(f"  -> [NEEDS-ANSWER] No truthful answer for required question: {q}")
    config.log_application(company, title, apply_url, score, "needs_answer", SOURCE, note=q)
    record_failed_job(apply_url, jid)
    return False


def get_stats():
    applied = set()
    total_applied = 0
    today_ashby = 0
    today_str = datetime.now().strftime("%Y-%m-%d")
    recent_companies = set()
    cutoff_date = datetime.now() - timedelta(days=7)
    if os.path.exists(APPLIED_CSV):
        with open(APPLIED_CSV, 'r', encoding='utf-8', errors='ignore') as f:
            for r in csv.reader(f):
                if len(r) >= 6 and r[5].strip() == 'applied':
                    total_applied += 1
                    u = r[3].strip()
                    applied.add(u)
                    m = re.search(r'([a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12})', u)
                    if m:
                        applied.add(m.group(1))
                    if r[0].strip().startswith(today_str) and 'ashbyhq.com' in u:
                        today_ashby += 1
                    try:
                        app_date = datetime.strptime(r[0].strip(), "%Y-%m-%d")
                        if app_date >= cutoff_date:
                            c_name = re.sub(r'[^a-z0-9]', '', r[1].strip().lower())
                            if c_name and c_name not in GENERIC_COMPANIES:
                                recent_companies.add(c_name)
                    except Exception:
                        pass
    return applied, total_applied, today_ashby, recent_companies

def run_chrome_js(js_code):
    return chrome_tab_manager.run_tab_js(TAB_IDX, js_code)

def apply_ashby_job(job):
    company = job['company']
    title = job['title']
    url = job['url'].rstrip('/')
    apply_url = url if url.endswith('/application') else f"{url}/application"
    jid = job.get('id', '')
    score = job.get('score')
    score = 98.0 if score in ('', None) else score
    guessed = []

    # Strict fresher validation (0 or 1 year experience ONLY)
    is_fresher, reason = is_valid_fresher_job(title, "", apply_url, company_name=company)
    if not is_fresher:
        print(f"[REJECT-NON-FRESHER] [{company}] {title}: {reason}")
        record_failed_job(apply_url, jid)
        return False

    t_low = title.lower()
    if any(re.search(r'\b' + re.escape(s) + r'\b', t_low) for s in SENIOR_BLACKLIST):
        print(f"[SKIP-SENIOR] [{company}] {title}")
        record_failed_job(apply_url, jid)
        return False
    if any(re.search(r'\b' + re.escape(d) + r'\b', t_low) for d in DOMAIN_BLACKLIST):
        print(f"[SKIP-DOMAIN] [{company}] {title}")
        record_failed_job(apply_url, jid)
        return False

    applied, total_applied, today_ashby, recent_companies = get_stats()
    comp_clean = re.sub(r'[^a-z0-9]', '', company.lower().strip())
    if comp_clean and comp_clean not in GENERIC_COMPANIES and comp_clean in recent_companies:
        print(f"[SKIP-7DAY-COMPANY-LIMIT] Already applied to '{company}' in past 7 days.")
        return False

    if apply_url in applied or url in applied or (jid and jid in applied):
        print(f"[SKIP] Already applied: [{company}] {title}")
        return False

    if today_ashby >= MAX_ASHBY_TODAY:
        print(f"[CAP] Ashby daily limit ({MAX_ASHBY_TODAY}) reached!")
        return False

    if total_applied >= TARGET_TOTAL:
        print(f"[TARGET] Grand target {TARGET_TOTAL} reached!")
        return False

    pdf_b64 = resume_b64(title)
    if not pdf_b64:
        print(f"[SKIP] Resume for '{title}' is missing or empty: {config.resume_for(title)[1]}")
        return False

    print(f"\n==========================================")
    print(f"[{datetime.now().strftime('%H:%M:%S')}] Applying to: [{company}] {title}")
    print(f"URL: {apply_url}")
    print(f"Ashby Today: {today_ashby} / {MAX_ASHBY_TODAY} | Total Applied: {total_applied} / {TARGET_TOTAL}")
    print(f"==========================================")

    # Navigate
    chrome_tab_manager.set_tab_url(TAB_IDX, apply_url)
    # Wait up to 12s for form inputs to actually exist
    for _ in range(12):
        m_check = run_chrome_js("(() => !!document.getElementById('_systemfield_name') || !!document.querySelector('input[name*=\"name\" i], input[type=\"email\"]'))()")
        if m_check == "true":
            break
        time.sleep(1.0)
    time.sleep(1.5)

    # Check captcha or closed
    inspect_raw = run_chrome_js(r'''
    (() => {
        const bodyText = (document.body.innerText || '').toLowerCase();
        const hasInteractiveCaptcha = Array.from(document.querySelectorAll("iframe")).some(f => {
            const src = (f.src || "").toLowerCase();
            return src.includes("recaptcha/api2/bframe") || src.includes("hcaptcha.com/box") || src.includes("challenges.cloudflare.com");
        }) || bodyText.includes("i am not a robot") || bodyText.includes("verify you are human") || bodyText.includes("complete the security check");

        const isNotFound = bodyText.includes('page not found') || bodyText.includes('the page you requested was not found');
        const hasForm = !isNotFound && !!document.querySelector('form, [class*="application-form"], #_systemfield_name, .ashby-application-form-field-entry, [class*="jobPostingForm"], button.ashby-application-form-submit-button, input[type="file"]');
        const isClosed = bodyText.includes('no longer accepting applications') || bodyText.includes('this job is closed');
        const alreadyApplied = bodyText.includes('you have already applied') || bodyText.includes('application submitted') || bodyText.includes('application success');
        return JSON.stringify({
            hasCaptcha: hasInteractiveCaptcha,
            hasForm: hasForm,
            isClosed: isClosed,
            isNotFound: isNotFound,
            alreadyApplied: alreadyApplied
        });
    })()
    ''')
    try:
        pdict = json.loads(inspect_raw)
    except:
        pdict = {}
    if not pdict:
        print("  -> Page check timed out (transient). Skipping for now.")
        return False


    if pdict.get('hasCaptcha'):
        print("  -> Captcha detected. Skipping immediately.")
        record_failed_job(apply_url, jid)
        return False
    if pdict.get('isNotFound'):
        print("  -> Page not found (404). Skipping immediately.")
        record_failed_job(apply_url, jid)
        return False
    if pdict.get('isClosed'):
        print("  -> Job is closed. Skipping.")
        record_failed_job(apply_url, jid)
        return False
    if pdict.get('alreadyApplied'):
        print("  -> Already applied previously. Skipping.")
        record_failed_job(apply_url, jid)
        return False
    if not pdict.get('hasForm'):
        print("  -> No application form found. Skipping.")
        record_failed_job(apply_url, jid)
        return False

    # Autofill fields
    fill_js = r'''
    (() => {
        const C = __CANDIDATE_JSON__;
        // Date fields: graduation/end dates get the graduation date, start/joining dates get today
        // (notice period is immediate); any other date is left empty.
        const __dateFor = h => {
            if (/graduat|end date|completion|passing/.test(h)) return C.graduation_date;
            if (/start|join|available|earliest|when can/.test(h)) {
                const t = new Date();
                return String(t.getMonth() + 1).padStart(2, '0') + '/' + String(t.getDate()).padStart(2, '0') + '/' + t.getFullYear();
            }
            return null;
        };
        function setVal(el, val) {
            if (!el) return;
            el.focus();
            const nativeSetter = Object.getOwnPropertyDescriptor(
                el instanceof HTMLTextAreaElement ? window.HTMLTextAreaElement.prototype : window.HTMLInputElement.prototype,
                "value"
            )?.set;
            if (nativeSetter) nativeSetter.call(el, val);
            else el.value = val;
            el.dispatchEvent(new Event('input', { bubbles: true }));
            el.dispatchEvent(new Event('change', { bubbles: true }));
            el.blur();
        }

        const nameInp = document.getElementById('_systemfield_name') || document.querySelector('input[name*="name"]:not([name*="first"]):not([name*="last"])');
        if (nameInp) setVal(nameInp, C.full_name);
        const firstInp = document.querySelector('input[name*="first" i], input[placeholder*="first" i]');
        if (firstInp) setVal(firstInp, C.first_name);
        const lastInp = document.querySelector('input[name*="last" i], input[placeholder*="last" i]');
        if (lastInp) setVal(lastInp, C.last_name);
        const emailInp = document.getElementById('_systemfield_email') || document.querySelector('input[type="email"], input[name*="email" i]');
        if (emailInp) setVal(emailInp, C.email);
        const phoneInp = document.getElementById('_systemfield_phone') || document.querySelector('input[type="tel"], input[name*="phone" i]');
        if (phoneInp) setVal(phoneInp, C.phone);

        // Field entries. Only leaf entries (no nested entry/fieldset), so a wrapper's heading is never
        // used for another question's input or buttons.
        function titleOf(el) {
            const e = el.closest('.ashby-application-form-field-entry, fieldset');
            if (!e) return __lbl(el);
            const t = e.querySelector('.ashby-application-form-question-title, legend');
            const q = ((t && t.innerText) || e.innerText.split('\n')[0] || '').trim();
            return q + (e.querySelector('[class*="required" i]') ? ' *' : '');
        }
        document.querySelectorAll('.ashby-application-form-field-entry, fieldset, div[class*="field"]').forEach(entry => {
            if (entry.querySelector('.ashby-application-form-field-entry, fieldset')) return;
            const heading = titleOf(entry.querySelector('input, textarea, select, button') || entry);
            const hLow = heading.toLowerCase();
            const textInp = entry.querySelector('input:not([type="checkbox"]):not([type="radio"]):not([type="file"]):not([type="submit"]):not([type="button"]):not(.ashby-application-form-input-autocomplete):not([role="combobox"]), textarea');

            if (textInp && !textInp.value) {
                if (textInp.classList.contains('ashby-application-form-input-date') || (textInp.placeholder || '').toLowerCase().includes('date') || hLow.includes('date') || hLow.includes('graduat')) {
                    const d = __dateFor(hLow);
                    if (d) setVal(textInp, d);
                } else {
                    const a = (textInp.type === 'url' && !/linkedin|github/.test(hLow)) ? (C.portfolio_url || C.github_url)
                            : __ans(heading, [], textInp.type === 'number' ? 'number' : '', __req(textInp, heading));
                    if (a !== null) setVal(textInp, a);
                }
            }

            // Button choices (pills): only option buttons of this question, never submit/upload buttons
            if (entry.matches('.ashby-application-form-field-entry, fieldset') && !entry.querySelector('.ashby-application-form-input-yesno, [class*="yesno"], input[type="file"]')) {
                const buttons = Array.from(entry.querySelectorAll('button')).filter(b =>
                    b.getAttribute('type') !== 'submit' && !b.matches('.ashby-application-form-submit-button') &&
                    !/submit|upload|attach|apply|remove|replace|cancel|accept all|necessary only/i.test(b.innerText || ''));
                if (buttons.length > 1) {
                    const texts = buttons.map(b => (b.innerText || '').trim());
                    const choiceBtn = buttons[texts.indexOf(__ans(heading, texts, '', /[*✱]/.test(heading)))];
                    if (choiceBtn) {
                        choiceBtn.dispatchEvent(new MouseEvent('mousedown', { bubbles: true }));
                        choiceBtn.dispatchEvent(new MouseEvent('mouseup', { bubbles: true }));
                        choiceBtn.dispatchEvent(new MouseEvent('click', { bubbles: true }));
                        choiceBtn.click();
                    }
                }
            }

            // Select elements
            const selectEl = entry.querySelector('select');
            if (selectEl) __select(selectEl, heading);
        });

        // Dedicated Education History Handler
        const eduContainer = document.querySelector('[data-field-path*="education"], [class*="EducationEntry"], .ashby-application-form-input-education-entry');
        if (eduContainer) {
            const schoolInp = eduContainer.querySelector('input[placeholder*="Search schools" i], input[id*="education_history-school" i], .ashby-application-form-input-autocomplete');
            if (schoolInp) {
                schoolInp.focus();
                schoolInp.select();
                try {
                    document.execCommand('selectAll', false, null);
                    document.execCommand('insertText', false, C.university);
                } catch(e) {
                    schoolInp.value = C.university;
                }
                schoolInp.dispatchEvent(new Event('input', { bubbles: true }));
                schoolInp.dispatchEvent(new Event('change', { bubbles: true }));
            }
            const degreeInp = eduContainer.querySelector('input[id*="education_history-degree" i], input[placeholder*="Bachelor" i]');
            if (degreeInp) setVal(degreeInp, C.degree);
            
            const majorInp = eduContainer.querySelector('input[id*="education_history-major" i], input[placeholder*="Computer Science" i]');
            if (majorInp) setVal(majorInp, C.major);

            const startSelects = eduContainer.querySelectorAll('#_systemfield_education_history-startDate select, [id*="startDate"] select');
            if (startSelects.length >= 2) {
                startSelects[0].value = String(parseInt(C.graduation_start_month || '12', 10));
                startSelects[0].dispatchEvent(new Event('change', { bubbles: true }));
                startSelects[1].value = C.graduation_start_year;
                startSelects[1].dispatchEvent(new Event('change', { bubbles: true }));
            }

            const endSelects = eduContainer.querySelectorAll('#_systemfield_education_history-endDate select, [id*="endDate"] select');
            if (endSelects.length >= 2) {
                endSelects[0].removeAttribute('disabled');
                endSelects[0].value = String(parseInt(C.graduation_end_month || '8', 10));
                endSelects[0].dispatchEvent(new Event('change', { bubbles: true }));
                endSelects[1].removeAttribute('disabled');
                endSelects[1].value = C.graduation_year;
                endSelects[1].dispatchEvent(new Event('change', { bubbles: true }));
            }

            // "Currently studying" only while the configured graduation date is still ahead
            const stillStudentCb = eduContainer.querySelector('input[type="checkbox"][id*="isCurrent" i]');
            const stillStudying = new Date(+C.graduation_year, (+C.graduation_end_month || 8) - 1, 28) > new Date();
            if (stillStudentCb && stillStudying && !stillStudentCb.checked) {
                stillStudentCb.click();
            }
        }

        // Dedicated Datepicker inputs handler (empty ones only)
        document.querySelectorAll('.ashby-application-form-input-date, input[placeholder*="Pick date" i]').forEach(dInp => {
            if (dInp.value) return;
            const d = __dateFor(titleOf(dInp).toLowerCase());
            if (!d) return;
            setVal(dInp, d);
            dInp.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', keyCode: 13, bubbles: true }));
        });

        // Radio groups (grouped by name): answer from each radio's own label
        __groups('input[type="radio"]').forEach(list => {
            const first = list[0];
            let q = titleOf(first);
            if (/whatsapp/i.test(first.name || '') || (first.closest('.ashby-application-form-field-entry') || {}).querySelector?.('input[type="tel"]')) {
                const desc = list.map(r => __lbl(r)).join(' ') + ' ' + ((first.closest('.ashby-application-form-field-entry') || {}).innerText || '');
                if (/whatsapp|consent/i.test(desc)) q = 'Do you consent to receiving WhatsApp messages?';
            }
            __radio(list, q);
        });

        // Checkboxes: one group per name or question container; tick only what __JA answers
        const cbGroups = new Map();
        document.querySelectorAll('input[type="checkbox"]:not(._input_1svni_78):not([id*="isCurrent" i])').forEach(cb => {
            if (cb.closest('.ashby-application-form-input-yesno, [class*="yesno"]')) return;
            const key = cb.name || cb.closest('.ashby-application-form-input-checkbox-group, [class*="checkbox-group"], ul, ol, div[role="group"], .ashby-application-form-field-entry') || cb;
            if (!cbGroups.has(key)) cbGroups.set(key, []);
            cbGroups.get(key).push(cb);
        });
        cbGroups.forEach(list => __checks(list, list.length > 1 ? titleOf(list[0]) : ''));

        // Dedicated Yes/No pill handler
        document.querySelectorAll('.ashby-application-form-input-yesno, [class*="yesno"]').forEach(yn => {
            const heading = titleOf(yn);
            const yesBtn = yn.querySelector('button[data-option="yes"]') || Array.from(yn.querySelectorAll('button')).find(b => b.innerText.trim().toLowerCase() === 'yes');
            const noBtn = yn.querySelector('button[data-option="no"]') || Array.from(yn.querySelectorAll('button')).find(b => b.innerText.trim().toLowerCase() === 'no');
            const a = __ans(heading, ['Yes', 'No'], '', /[*✱]/.test(heading));
            const targetBtn = a === 'Yes' ? yesBtn : (a === 'No' ? noBtn : null);
            if (targetBtn) {
                ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click'].forEach(evt => {
                    targetBtn.dispatchEvent(new MouseEvent(evt, { bubbles: true, cancelable: true, view: window }));
                });
                targetBtn.click();
            }
        });

        // All remaining unselected selects
        document.querySelectorAll('select').forEach(sel => __select(sel, titleOf(sel)));


        // Dismiss cookie banner if present
        const cookieBtn = Array.from(document.querySelectorAll('button')).find(b => {
            const t = (b.innerText||'').trim().toLowerCase();
            return t === 'accept all' || t === 'necessary only';
        });
        if (cookieBtn) cookieBtn.click();

        return __result('FILLED_TEXT');
    })()
    '''
    q = step(run_chrome_js(JA_JS + fill_js.replace("__CANDIDATE_JSON__", json.dumps(C))), guessed)
    if q:
        return needs_answer(company, title, apply_url, jid, score, q)
    time.sleep(0.8)

    # Resolve each Ashby Autocomplete / Combobox sequentially so focus never steals the previous dropdown
    cb_cnt_raw = run_chrome_js("document.querySelectorAll('input.ashby-application-form-input-autocomplete, input[role=\"combobox\"]').length")
    try:
        cb_cnt = int(str(cb_cnt_raw).strip() or "0")
    except Exception:
        cb_cnt = 0

    for cb_idx in range(min(cb_cnt, 8)):
        info = parse_json(run_chrome_js(f'''
        (() => {{
            const ac = document.querySelectorAll('input.ashby-application-form-input-autocomplete, input[role="combobox"]')[{cb_idx}];
            if (!ac) return JSON.stringify({{ status: 'MISSING' }});
            if (ac.value && ac.value.trim().length > 2) return JSON.stringify({{ status: 'ALREADY_SET' }});
            let p = ac.parentElement;
            let heading = '';
            while (p && p !== document.body) {{
                const h = p.querySelector('label, [class*="heading"], [class*="title"]');
                if (h) {{ heading = h.innerText.toLowerCase(); break; }}
                p = p.parentElement;
            }}
            let query = {json.dumps(C['city'])};
            if (heading.includes('hear') || heading.includes('source') || heading.includes('referral')) {{
                query = 'a';
            }} else if (heading.includes('school') || heading.includes('university') || heading.includes('college')) {{
                query = {json.dumps(C['university'])};
            }} else if (heading.includes('country') || heading.includes('citizenship') || heading.includes('nationality')) {{
                query = {json.dumps(C['country'])};
            }}
            ac.scrollIntoView({{ behavior: 'instant', block: 'center' }});
            ac.focus();
            ac.click();
            try {{
                document.execCommand('selectAll', false, null);
                document.execCommand('insertText', false, query);
            }} catch(e) {{
                const nativeSet = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
                nativeSet.call(ac, query);
            }}
            ac.dispatchEvent(new Event('input', {{ bubbles: true }}));
            ac.dispatchEvent(new Event('change', {{ bubbles: true }}));
            return JSON.stringify({{ status: 'TYPED', heading: heading, query: query }});
        }})()
        '''))
        if info.get('status') != 'TYPED':
            continue
        time.sleep(0.95)
        res = run_chrome_js(JA_JS + '''
        (() => {
            const HEADING = __HEADING__, QUERY = __QUERY__;
            const opts = Array.from(document.querySelectorAll('[role="option"], [data-floating-ui-portal] [role="option"], [data-floating-ui-portal] li')).filter(el => el.offsetHeight > 0 && (el.innerText || '').trim().length > 0);
            if (opts.length > 0) {
                const texts = opts.map(o => o.innerText.trim());
                const ql = QUERY.toLowerCase();
                const match = (ql.length > 2 && (opts.find(o => o.innerText.trim().toLowerCase() === ql) || opts.find(o => o.innerText.toLowerCase().includes(ql)))) ||
                              opts[texts.indexOf(__ans(HEADING, texts, '', /[*\u2731]/.test(HEADING)))];
                if (match) {
                    ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click'].forEach(evt => {
                        match.dispatchEvent(new MouseEvent(evt, { bubbles: true, cancelable: true, view: window }));
                    });
                    match.click();
                    return __result('CLICKED_OPTION: ' + match.innerText.trim());
                }
                return __result('NO_MATCH');
            }
            return __result('NO_OPTIONS_OPEN');
        })()
        '''.replace('__HEADING__', json.dumps(info.get('heading') or '')).replace('__QUERY__', json.dumps(info.get('query') or '')))
        q = step(res, guessed)
        if q:
            return needs_answer(company, title, apply_url, jid, score, q)
        time.sleep(0.4)

    # Attach resume via DataTransfer directly on Ashby file input & dropzone
    attach_js = f'''
    (() => {{
        try {{
            const byteCharacters = atob('{pdf_b64}');
            const byteNumbers = new Array(byteCharacters.length);
            for (let i = 0; i < byteCharacters.length; i++) {{
                byteNumbers[i] = byteCharacters.charCodeAt(i);
            }}
            const byteArray = new Uint8Array(byteNumbers);
            const blob = new Blob([byteArray], {{ type: 'application/pdf' }});
            const file = new File([blob], {json.dumps(C['resume_upload_name'])}, {{ type: 'application/pdf', lastModified: Date.now() }});
            const container = new DataTransfer();
            container.items.add(file);

            const fileInp = document.getElementById('_systemfield_resume') || 
                            document.querySelector('input[type="file"][name*="resume"]') || 
                            Array.from(document.querySelectorAll('input[type="file"]')).pop();
            if (fileInp) {{
                fileInp.files = container.files;
                fileInp.dispatchEvent(new Event('change', {{ bubbles: true }}));
                fileInp.dispatchEvent(new Event('input', {{ bubbles: true }}));
            }}

            const dropzone = fileInp ? (fileInp.closest('div[class*="entry"], .ashby-application-form-field-entry') || fileInp.parentElement) : document.querySelector('[class*="dropzone"]');
            if (dropzone) {{
                ['dragenter', 'dragover', 'drop'].forEach(name => {{
                    dropzone.dispatchEvent(new DragEvent(name, {{
                        bubbles: true,
                        cancelable: true,
                        dataTransfer: container
                    }}));
                }});
            }}
            return 'ATTACHED: ' + {json.dumps(C['resume_upload_name'])};
        }} catch(e) {{
            return 'ERROR: ' + e.toString();
        }}
    }})()
    '''
    run_chrome_js(attach_js)
    time.sleep(1.5)

    # Final sweep: click any remaining open options
    run_chrome_js('''
    (() => {
        const opts = Array.from(document.querySelectorAll('[role="option"], [data-floating-ui-portal] li')).filter(el => (el.innerText || '').trim().length > 0);
        const match = opts.find(o => o.innerText.trim() === __COUNTRY__);
        if (match) {
            ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click'].forEach(evt => {
                match.dispatchEvent(new MouseEvent(evt, { bubbles: true, cancelable: true, view: window }));
            });
            match.click();
        }
    })()
    '''.replace('__COUNTRY__', json.dumps(C['country'])))
    time.sleep(1.0)

    # Human-like pause before submitting to avoid Ashby anti-spam heuristics
    time.sleep(1.5)
    # Protected window: a SIGTERM waits until the result row is written
    config.begin_submit()
    try:
        return submit_and_log(company, title, apply_url, jid, score, guessed)
    finally:
        config.end_submit()


def submit_and_log(company, title, apply_url, jid, score, guessed):
    # Submit application
    print("  -> Clicking Submit Application...")
    sub = parse_json(run_chrome_js('''
    (() => {
        const found = __PHRASES__;
        const btn = document.querySelector('.ashby-application-form-submit-button') ||
                    Array.from(document.querySelectorAll('button, input[type="submit"]')).find(b => {
                        const t = (b.innerText || b.value || '').trim().toLowerCase();
                        return (t === 'submit application' || t === 'apply' || t === 'submit') && !b.className.includes('yesno');
                    });
        if (btn) {
            btn.scrollIntoView({ behavior: "smooth", block: "center" });
            ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click'].forEach(evt => {
                btn.dispatchEvent(new MouseEvent(evt, { bubbles: true, cancelable: true, view: window }));
            });
            btn.click();
            return JSON.stringify({ clicked: true, url: location.href, found: found });
        }
        return JSON.stringify({ clicked: false });
    })()
    '''.replace('__PHRASES__', PHRASES_JS)))
    if not sub.get('clicked'):
        print("  -> Submit button not found. Not logging.")
        return False

    time.sleep(3.0)
    solve_chrome_tab_otp(TAB_IDX, company)

    # Verify confirmation with polling (up to 15s)
    vdict = {}
    for _ in range(12):
        time.sleep(1.0)
        vdict = parse_json(run_chrome_js(r'''
        (() => {
            const url = window.location.href;
            const isLoading = !!document.querySelector('._loading_zyh3g_82, [class*="loading"], [aria-busy="true"]');
            return JSON.stringify({
                url: url,
                found: __PHRASES__,
                loading: isLoading,
                snippet: (document.body.innerText || '').slice(0, 200).split('\n').join(' ')
            });
        })()
        '''.replace('__PHRASES__', PHRASES_JS)))
        if confirmed(sub, vdict, ['/submitted', '/confirmation', '/success']):
            break

    if confirmed(sub, vdict, ['/submitted', '/confirmation', '/success']):
        config.log_application(company, title, apply_url, score, "applied", SOURCE, note="; ".join(guessed)[:500])
        applied, total_applied, today_ashby, _ = get_stats()
        print(f"  >>> SUCCESS: [{company} - {title}] LOGGED in applied.csv! Cumulative Total: {total_applied} / {TARGET_TOTAL} <<<")
        return True
    else:
        err_msg = ""
        try:
            err_msg = run_chrome_js(r'''
            (() => {
                return JSON.stringify(Array.from(document.querySelectorAll('[role="alert"], .ashby-application-form-error, [class*="error" i], [class*="Error" i]')).map(a => (a.innerText || '').trim()).filter(Boolean).slice(0, 5));
            })()
            ''')
        except:
            pass
        print(f"  -> Submission verification failed. Snippet: {vdict.get('snippet', '')} | Errors: {err_msg}")
        if vdict:  # empty = run_js timed out (transient)
            record_failed_job(apply_url, jid)
        return False

def main():
    applied, total_applied, today_ashby, _ = get_stats()
    print("==================================================")
    print("ASHBY BATCH 15 MASTER RUNNER (0-2 YOE Tech Startups)")
    print(f"Current Cumulative Applied: {total_applied} / {TARGET_TOTAL}")
    print(f"Ashby Applied Today: {today_ashby} / {MAX_ASHBY_TODAY}")
    print(f"Remaining to Target: {TARGET_TOTAL - total_applied}")
    print("==================================================")

    if not any_resume_exists():
        print(f"[ABORT] No resume file found (checked {config.RESUME_PATH} and automation.resume_tracks). Add one and rerun.")
        return

    if total_applied >= TARGET_TOTAL:
        print(f"TARGET {TARGET_TOTAL} ALREADY REACHED!")
        return

    if not os.path.exists(QUEUE_FILE):
        print(f"Queue file {QUEUE_FILE} not found!")
        return

    queue = config.load_json(QUEUE_FILE, [])

    applied, total_applied, today_ashby, recent_companies = get_stats()
    failed_jobs = get_failed_jobs()
    SKIP_COMPANIES = {'ramp', 'aurelian', 'amplify', 'bland', 'workos', 'render'}
    fresh_jobs = []
    for job in queue:
        comp = job.get('company', '')
        comp_clean = re.sub(r'[^a-z0-9]', '', comp.lower().strip())
        if comp_clean in SKIP_COMPANIES:
            continue
        u = job.get('url', '').rstrip('/')
        apply_u = u if u.endswith('/application') else f"{u}/application"
        jid = job.get('id', '')
        if apply_u in applied or u in applied or (jid and jid in applied) or apply_u in failed_jobs or u in failed_jobs or (jid and jid in failed_jobs):
            continue
        if comp_clean and comp_clean not in GENERIC_COMPANIES and comp_clean in recent_companies:
            continue
        fresh_jobs.append(job)

    print(f"Actionable fresh Ashby jobs prioritized: {len(fresh_jobs)} (out of {len(queue)})")

    fail_counts = {}
    for job in fresh_jobs:
        applied, total_applied, today_ashby, recent_companies = get_stats()
        if total_applied >= TARGET_TOTAL:
            print(f"\n*** GRAND TARGET {TARGET_TOTAL} HIT! TERMINATING ASHBY RUNNER. ***")
            break
        if today_ashby >= MAX_ASHBY_TODAY:
            print(f"\n*** TODAY'S ASHBY LIMIT ({MAX_ASHBY_TODAY}) REACHED. STOPPING ASHBY RUNNER. ***")
            break

        comp = job.get('company', '')
        comp_clean = re.sub(r'[^a-z0-9]', '', comp.lower().strip())
        if comp_clean and comp_clean not in GENERIC_COMPANIES and comp_clean in recent_companies:
            print(f"[SKIP-7DAY-COMPANY-LIMIT] Already applied to '{comp}' in past 7 days.")
            continue
        if comp_clean and fail_counts.get(comp_clean, 0) >= 2:
            print(f"[SKIP-COMPANY-RETRY-CAP] Skipping remaining roles for '{comp}' after 2 failures in this batch.")
            continue

        success = apply_ashby_job(job)
        if success:
            time.sleep(2.0)
        elif comp_clean:
            fail_counts[comp_clean] = fail_counts.get(comp_clean, 0) + 1

if __name__ == '__main__':
    main()
