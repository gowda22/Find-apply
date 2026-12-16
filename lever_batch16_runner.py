#!/usr/bin/env python3
import subprocess
import time
import json
import os
import csv
import re
import base64
import shutil
from datetime import datetime, timedelta
from experience_filter import is_valid_fresher_job, is_big_famous_company
import chrome_tab_manager
import config
import form_answers

RESUME_PATH = config.RESUME_PATH
APPLIED_CSV = config.APPLIED_CSV
CANONICAL_CSV = config.CANONICAL_CSV
QUEUE_FILE = config.tmp_path('lever_batch16_queue.json')
FAILED_FILE = config.tmp_path('failed_lever_jobs.json')

TARGET_TOTAL = config.TARGET_TOTAL
MAX_LEVER_TODAY = 150
TAB_IDX = 8
GENERIC_COMPANIES = {'confidential', 'companynameconfidential', 'techstartup', 'companyname', 'clientof', 'hiringfor'}
C = config.CANDIDATE

SOURCE = 'lever_direct_applied'
SUCCESS_PHRASES = ['thank you for applying', 'your application has been submitted', 'we have received your application',
                   'application received']

# --- Fill/verify helpers (same block in each ATS runner) -----------------------------------
# __JA.answer (form_answers) answers every question from config facts. The helpers below use only
# var/function so the snippet can be injected into the same page repeatedly.
from form_answers import JA_JS, resume_b64, any_resume_exists, parse_json, step, confirmed

PHRASES_JS = r'''(() => { const t = ((document.body.innerText || '') + ' ' + document.title).toLowerCase().replace(/[‘’]/g, "'").replace(/\s+/g, ' '); return __P__.filter(p => t.includes(p)); })()'''.replace('__P__', json.dumps(SUCCESS_PHRASES))

# -------------------------------------------------------------------------------------------


FAILED_JOBS = config.load_failed(FAILED_FILE)

def record_failed(val):
    config.record_failed(FAILED_FILE, val)


def run_chrome_js(js, timeout=25):
    return chrome_tab_manager.run_tab_js(TAB_IDX, js, timeout=timeout)

def navigate_chrome(url):
    chrome_tab_manager.set_tab_url(TAB_IDX, url)

def reset_browser_tab():
    pass

def get_stats():
    if not os.path.exists(APPLIED_CSV):
        return set(), 0, 0, set()
    today_str = datetime.now().strftime("%Y-%m-%d")
    cutoff_date = datetime.now() - timedelta(days=7)
    with open(APPLIED_CSV, 'r', encoding='utf-8', errors='ignore') as f:
        rows = [r for r in csv.reader(f) if len(r) >= 6 and r[5].strip() == 'applied']
    total_applied = len(rows)
    today_lever = sum(1 for r in rows if r[0].strip().startswith(today_str) and ('lever.co' in r[3] or 'lever' in (r[6] if len(r) > 6 else '').lower()))
    applied_urls = set()
    recent_companies = set()
    for r in rows:
        u = r[3].strip().rstrip('/')
        applied_urls.add(u)
        m = re.search(r'([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})', u, re.IGNORECASE)
        if m:
            applied_urls.add(m.group(1).lower())
        try:
            app_date = datetime.strptime(r[0].strip(), "%Y-%m-%d")
            if app_date >= cutoff_date:
                c_name = re.sub(r'[^a-z0-9]', '', r[1].strip().lower())
                if c_name and c_name not in GENERIC_COMPANIES:
                    recent_companies.add(c_name)
        except Exception:
            pass
    return applied_urls, today_lever, total_applied, recent_companies

def process_job(job):
    company = job.get('company', 'Tech Startup')
    title = job.get('title', 'Software Engineer')
    url = job.get('apply_url') or job.get('hosted_url') or ''
    if not url:
        return False

    clean_url = url.split('?')[0].rstrip('/')
    if not clean_url.endswith('/apply'):
        apply_url = clean_url + '/apply'
    else:
        apply_url = clean_url
    hosted_url = re.sub(r'/apply/?$', '', clean_url)

    m_uuid = re.search(r'([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})', clean_url, re.IGNORECASE)
    job_id = m_uuid.group(1)[:8] if m_uuid else str(int(time.time()))

    score = job.get('score')
    score = '95.0' if score in ('', None) else score
    guessed = []
    pdf_b64 = resume_b64(title)
    if not pdf_b64:
        print(f"[SKIP] Resume for '{title}' is missing or empty: {config.resume_for(title)[1]}")
        return False

    print(f"\n==========================================")
    print(f"[{datetime.now().strftime('%H:%M:%S')}] Navigating to [{company}] {title}...")
    print(f"Apply URL: {apply_url}")
    navigate_chrome(apply_url)
    time.sleep(4.5)

    # Check page state
    chk = run_chrome_js(r'''
    (() => {
        const text = document.body.innerText.toLowerCase();
        const url = window.location.href;
        return JSON.stringify({
            url: url,
            hasForm: !!document.querySelector("form"),
            hasCaptcha: text.includes("verify you are human") || Array.from(document.querySelectorAll("iframe")).some(f => /recaptcha\/api2\/bframe|hcaptcha\.com\/box|challenges\.cloudflare\.com/i.test(f.src || "")),
            hasSubmit: Array.from(document.querySelectorAll("button, input[type=submit]")).some(b => (b.innerText || b.value || "").toLowerCase().includes("submit application")),
            alreadyApplied: url.includes("already-received") || text.includes("already submitted") || text.includes("already applied")
        });
    })()
    ''')
    pstate = parse_json(chk)
    if not pstate:
        print("Page check timed out (transient). Skipping for now.")
        return False

    if pstate.get('alreadyApplied'):
        print(f"Job already applied previously on Lever. Skipping.")
        record_failed(clean_url)
        return False

    if pstate.get('hasCaptcha'):
        print(f"CAPTCHA / bot check detected on Lever {apply_url}. Skipping immediately per user instruction.")
        record_failed(clean_url)
        return False

    if not pstate.get('hasForm') and not pstate.get('hasSubmit'):
        print("No Lever application form found. Skipping.")
        record_failed(clean_url)
        return False

    print(f"Filling application form for [{company}] {title}...")
    fill_js = f'''
    (() => {{
        function setVal(el, val) {{
            if (!el) return;
            el.focus();
            const nativeSetter = Object.getOwnPropertyDescriptor(
                el instanceof HTMLTextAreaElement ? window.HTMLTextAreaElement.prototype : window.HTMLInputElement.prototype,
                "value"
            )?.set;
            if (nativeSetter) nativeSetter.call(el, val);
            else el.value = val;
            el.dispatchEvent(new Event("input", {{ bubbles: true }}));
            el.dispatchEvent(new Event("change", {{ bubbles: true }}));
        }}

        setVal(document.querySelector("input[name='name']"), {json.dumps(C['full_name'])});
        setVal(document.querySelector("input[name='email']"), {json.dumps(C['email'])});
        setVal(document.querySelector("input[name='phone']"), {json.dumps(C['phone'])});
        const locInp = document.querySelector("#location-input, input[name='location']");
        if (locInp) {{
            setVal(locInp, {json.dumps(C['city'])});
            locInp.dispatchEvent(new KeyboardEvent("keydown", {{ key: "a", bubbles: true }}));
            locInp.dispatchEvent(new KeyboardEvent("keyup", {{ key: "a", bubbles: true }}));
        }}
        setVal(document.querySelector("input[name='org']"), {json.dumps(C['current_company'])});
        setVal(document.querySelector("input[name='urls[LinkedIn]']"), {json.dumps(C['linkedin_url'])});
        setVal(document.querySelector("input[name='urls[GitHub]']"), {json.dumps(C['github_url'])});
        setVal(document.querySelector("input[name='urls[Portfolio]']"), {json.dumps(C['portfolio_url'])});

        // Attach Resume via DataTransfer
        const fileInp = document.querySelector("input[type='file'][name='resume']") || document.querySelector("input[type='file']");
        if (fileInp) {{
            try {{
                const byteCharacters = atob("{pdf_b64}");
                const byteNumbers = new Array(byteCharacters.length);
                for (let i = 0; i < byteCharacters.length; i++) {{
                    byteNumbers[i] = byteCharacters.charCodeAt(i);
                }}
                const byteArray = new Uint8Array(byteNumbers);
                const blob = new Blob([byteArray], {{ type: "application/pdf" }});
                const file = new File([blob], {json.dumps(C['resume_upload_name'])}, {{ type: "application/pdf" }});
                const container = new DataTransfer();
                container.items.add(file);
                fileInp.files = container.files;
                fileInp.dispatchEvent(new Event("change", {{ bubbles: true }}));
                fileInp.dispatchEvent(new Event("input", {{ bubbles: true }}));
            }} catch(e) {{
                console.error(e);
            }}
        }}

        // Custom questions: answered from config facts via __JA (never overwrite a filled field)
        document.querySelectorAll(".application-question, .custom-question").forEach(q => {{
            const label = (q.querySelector(".application-label, label")?.innerText || q.innerText || "").trim();
            q.querySelectorAll("input[type='text'], input[type='number'], input[type='url'], input:not([type]), textarea").forEach(inp => {{
                if (inp.value && inp.value.trim()) return;
                const a = __ans(label, [], inp.type === "number" ? "number" : "", __req(inp, label));
                if (a !== null) setVal(inp, a);
            }});
        }});

        function questionOf(el) {{
            const q = el.closest(".application-question, .custom-question, fieldset");
            return q ? (q.querySelector(".application-label, legend")?.innerText || q.innerText || "").trim() : __lbl(el);
        }}

        // Checkboxes: grouped by name; tick only what __JA answers (click() alone toggles it on)
        __groups("input[type='checkbox']").forEach(list => __checks(list, questionOf(list[0])));

        // Radio groups (sponsorship/authorization/EEO): pick the radio whose own label is the answer
        __groups("input[type='radio']").forEach(grp => __radio(grp, questionOf(grp[0])));

        // Native <select> dropdowns (incl. EEO: decline when offered)
        document.querySelectorAll("select").forEach(sel => {{
            __select(sel, __lbl(sel) || questionOf(sel) || sel.name || "");
        }});

        return __result("FILLED");
    }})()
    '''
    q = step(run_chrome_js(JA_JS + fill_js), guessed)
    if q:
        print(f"[NEEDS-ANSWER] No truthful answer for required question: {q}")
        config.log_application(company, title, hosted_url or clean_url, score, "needs_answer", SOURCE, note=q)
        record_failed(clean_url)
        return False
    time.sleep(1.5)

    # Select Lever's autocomplete location option so hidden #selected-location is populated
    run_chrome_js(r'''
    (() => {
        const res = document.querySelector(".dropdown-results");
        if (res && res.children.length > 0) {
            const opt = Array.from(res.children).find(el => (el.innerText || "").trim().length > 0) || res.children[0];
            if (opt) {
                ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click'].forEach(evt => {
                    try { opt.dispatchEvent(new MouseEvent(evt, { bubbles: true, cancelable: true, view: window })); } catch(e) {}
                });
                try { opt.click(); } catch(e) {}
                return "PICKED_LOC: " + (opt.innerText || "").trim();
            }
        }
        return "NO_LOC_DROPDOWN";
    })()
    ''')
    time.sleep(0.8)

    # Protected window: a SIGTERM waits until the result row is written
    config.begin_submit()
    try:
        return submit_and_log(company, title, clean_url, hosted_url, score, guessed)
    finally:
        config.end_submit()


def submit_and_log(company, title, clean_url, hosted_url, score, guessed):
    # Click Submit Application button
    print(f"Clicking 'SUBMIT APPLICATION' for [{company}] {title}...")
    sub = parse_json(run_chrome_js('''
    (() => {
        const found = __PHRASES__;
        const btn = document.querySelector("#btn-submit") || Array.from(document.querySelectorAll("button, input[type=submit]")).find(b => (b.innerText || b.value || "").toLowerCase().includes("submit application"));
        if (btn && !btn.disabled) {
            btn.scrollIntoView({ behavior: "instant", block: "center" });
            btn.click();
            return JSON.stringify({ clicked: true, url: location.href, found: found });
        }
        return JSON.stringify({ clicked: false });
    })()
    '''.replace('__PHRASES__', PHRASES_JS)))
    if not sub.get('clicked'):
        print("Submit button not found or disabled. Not logging.")
        return False
    time.sleep(4.0)

    # Verify confirmation receipt
    verify_js = r'''
    (() => {
        const url = window.location.href;
        const text = document.body.innerText.toLowerCase();
        const title = document.title.toLowerCase();
        const err = Array.from(document.querySelectorAll('.error-message, .posting-error, [class*="error"]')).filter(e => e.offsetHeight > 0).map(e => (e.innerText||'').trim()).filter(Boolean).slice(0, 3).join(' | ');
        const hasBotBlock = text.includes("hcaptcha") || text.includes("please verify you are human") ||
                            Array.from(document.querySelectorAll("iframe")).some(f => f.offsetWidth > 50 && /hcaptcha|recaptcha|turnstile/i.test(f.src || ""));
        const already = url.includes("already-received") || text.includes("application was already submitted") || text.includes("already applied");
        return JSON.stringify({ found: __PHRASES__, already: already, url: url, err: err, hasBotBlock: hasBotBlock });
    })()
    '''.replace('__PHRASES__', PHRASES_JS)
    vinfo = parse_json(run_chrome_js(verify_js))

    if vinfo.get('already'):
        print("Lever says this application was already submitted earlier. Skipping (not a new application).")
        record_failed(clean_url)
        return False

    if confirmed(sub, vinfo, ['thanks']):
        config.log_application(company, title, hosted_url or clean_url, score, 'applied', SOURCE, note="; ".join(guessed)[:500])
        print(f"\n>>> SUCCESS: Logged [{company} - {title}] in applied.csv! <<<\n")
        return True
    else:
        print(f"Submission verification failed (bot={vinfo.get('hasBotBlock')}, err={vinfo.get('err')}). URL: {vinfo.get('url')}")
        if vinfo:  # empty = run_js timed out (transient)
            record_failed(clean_url)
        return False

def main():
    applied_urls, today_lever, total_applied, recent_companies = get_stats()
    print(f"\n{'#'*65}")
    print(f"### LAUNCHING LEVER BATCH 16 RUNNER ###")
    print(f"Current Lever Today: {today_lever} / {MAX_LEVER_TODAY}")
    print(f"Overall Total Verified Applied: {total_applied} / {TARGET_TOTAL}")
    print(f"Remaining Lever Quota Today: {MAX_LEVER_TODAY - today_lever}")
    print(f"{'#'*65}\n")
    if not any_resume_exists():
        print(f"[ABORT] No resume file found (checked {config.RESUME_PATH} and automation.resume_tracks). Add one and rerun.")
        return


    if not os.path.exists(QUEUE_FILE):
        print(f"Queue file {QUEUE_FILE} not found.")
        return

    queue = config.load_json(QUEUE_FILE, [])

    print(f"Loaded {len(queue)} strictly vetted startup IT jobs from queue.")

    for job in queue:
        applied_urls, today_lever, total_applied, recent_companies = get_stats()
        if today_lever >= MAX_LEVER_TODAY or total_applied >= TARGET_TOTAL:
            print(f"Target reached or daily Lever quota reached ({today_lever}/{MAX_LEVER_TODAY})!")
            break

        company = job.get('company', '')
        if is_big_famous_company(company)[0]:
            continue
        comp_clean = re.sub(r'[^a-z0-9]', '', company.lower().strip())
        if comp_clean and comp_clean not in GENERIC_COMPANIES and comp_clean in recent_companies:
            print(f"[SKIP-7DAY-COMPANY-LIMIT] Already applied to '{company}' in past 7 days.")
            continue

        u = job.get('apply_url') or job.get('hosted_url') or ''
        clean_u = u.split('?')[0].rstrip('/')
        m = re.search(r'([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})', u, re.IGNORECASE)
        uuid = m.group(1).lower() if m else ''

        if u in applied_urls or clean_u in applied_urls or uuid in applied_urls or clean_u in FAILED_JOBS:
            continue

        try:
            ok = process_job(job)
            if ok:
                applied_urls, today_lever, total_applied, _ = get_stats()
                print(f"*** PROGRESS: Lever Today: {today_lever}/{MAX_LEVER_TODAY} | Overall Total: {total_applied}/{TARGET_TOTAL} ***")
                time.sleep(2.0)
            else:
                time.sleep(1.0)
        except Exception as e:
            print(f"Error processing job {u}: {e}")
            time.sleep(1.5)

    applied_urls, today_lever, total_applied, _ = get_stats()
    print(f"\n==========================================")
    print(f"Lever Batch 16 Runner Finished.")
    print(f"Lever Applications Today: {today_lever} / {MAX_LEVER_TODAY}")
    print(f"Total Applied in CSV: {total_applied} / {TARGET_TOTAL}")
    print(f"==========================================\n")

if __name__ == '__main__':
    main()
