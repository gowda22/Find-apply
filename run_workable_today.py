#!/usr/bin/env python3
import base64
import csv
import json
import os
import re
import shutil
import time
from datetime import datetime, timedelta
from experience_filter import is_valid_fresher_job, is_big_famous_company
import chrome_tab_manager
import config
import form_answers

RESUME_PATH = config.RESUME_PATH
APPLIED_CSV = config.APPLIED_CSV
CANONICAL_CSV = config.CANONICAL_CSV
QUEUE_FILE = config.tmp_path('vetted_workable_today.json')
FAILED_FILE = config.tmp_path('failed_workable_jobs.json')

TARGET_TOTAL = config.TARGET_TOTAL
MAX_WORKABLE_TODAY = 150
TAB_IDX = 8
GENERIC_COMPANIES = {'confidential', 'companynameconfidential', 'techstartup', 'companyname', 'clientof', 'hiringfor'}
C = config.CANDIDATE

SOURCE = "workable_direct_applied"
SUCCESS_PHRASES = ['application has been submitted', 'your application was sent', 'thank you for applying',
                   "we've received your application", 'we have received your application', 'application received']

# --- Fill/verify helpers (same block in each ATS runner) -----------------------------------
# __JA.answer (form_answers) answers every question from config facts. The helpers below use only
# var/function so the snippet can be injected into the same page repeatedly.
from form_answers import JA_JS, resume_b64, any_resume_exists, parse_json, step, confirmed

PHRASES_JS = r'''(() => { const t = ((document.body.innerText || '') + ' ' + document.title).toLowerCase().replace(/[‘’]/g, "'").replace(/\s+/g, ' '); return __P__.filter(p => t.includes(p)); })()'''.replace('__P__', json.dumps(SUCCESS_PHRASES))

# -------------------------------------------------------------------------------------------


FAILED_JOBS = config.load_failed(FAILED_FILE)


def record_failed(val):
    config.record_failed(FAILED_FILE, val)



def run_js(js_code, timeout=25):
    return chrome_tab_manager.run_tab_js(TAB_IDX, js_code, timeout=timeout)


def get_stats():
    if not os.path.exists(APPLIED_CSV):
        return set(), 0, 0, set()
    today_str = datetime.now().strftime("%Y-%m-%d")
    cutoff_date = datetime.now() - timedelta(days=7)
    with open(APPLIED_CSV, 'r', encoding='utf-8', errors='ignore') as f:
        rows = [r for r in csv.reader(f) if len(r) >= 6 and r[5].strip() == 'applied']
    total_applied = len(rows)
    today_wk = sum(
        1 for r in rows
        if r[0].strip().startswith(today_str) and ('workable.com' in r[3] or 'workable' in (r[6] if len(r) > 6 else '').lower())
    )
    applied_urls = set()
    recent_companies = set()
    for r in rows:
        u = r[3].strip().rstrip('/')
        applied_urls.add(u)
        applied_urls.add(u.replace('/apply', ''))
        m = re.search(r'/j/([A-Z0-9]+)', u, re.IGNORECASE)
        if m:
            applied_urls.add(m.group(1).upper())
        applied_urls.add(f"{r[1].strip().lower()}--{r[2].strip().lower()}")
        try:
            app_date = datetime.strptime(r[0].strip(), "%Y-%m-%d")
            if app_date >= cutoff_date:
                c_name = re.sub(r'[^a-z0-9]', '', r[1].strip().lower())
                if c_name and c_name not in GENERIC_COMPANIES:
                    recent_companies.add(c_name)
        except Exception:
            pass
    return applied_urls, today_wk, total_applied, recent_companies


def process_job(job):
    company = job.get('company', 'Tech Startup')
    title = job.get('title', 'Software Engineer')
    url = (job.get('url') or '').split('?')[0].rstrip('/')
    if not url:
        return False

    apply_url = url if url.endswith('/apply') else f"{url}/apply/"
    base_url = re.sub(r'/apply/?$', '', url)
    shortcode = job.get('shortcode', '')
    score = job.get('score')
    score = 95.0 if score in ('', None) else score
    guessed = []
    pdf_b64 = resume_b64(title)
    if not pdf_b64:
        print(f"  [SKIP] Resume for '{title}' is missing or empty: {config.resume_for(title)[1]}")
        return False

    print(f"\n==========================================")
    print(f"[{datetime.now().strftime('%H:%M:%S')}] Applying on Workable: [{company}] {title}")
    print(f"URL: {apply_url}")
    print(f"==========================================")

    chrome_tab_manager.set_tab_url(TAB_IDX, apply_url)
    for _ in range(10):
        time.sleep(0.5)
        ready = run_js("document.readyState === 'complete' && (!!document.querySelector('input#firstname, form') || (document.body.innerText||'').length > 200)")
        if ready == "true" or ready is True:
            break
    time.sleep(1.2)

    chk = run_js(r'''
    (() => {
        const text = (document.body.innerText || "").toLowerCase();
        const hasCaptcha = text.includes("verify you are human") ||
                           Array.from(document.querySelectorAll("iframe")).some(f => /recaptcha\/api2\/bframe|hcaptcha\.com\/box|challenges\.cloudflare\.com/i.test(f.src || ""));
        const hasForm = !!document.querySelector("input#firstname, input[name='email'], form");
        const already = text.includes("already applied") || text.includes("you have already submitted");
        return JSON.stringify({ hasCaptcha, hasForm, already, snippet: text.slice(0, 4500) });
    })()
    ''')
    pstate = parse_json(chk)
    if not pstate:
        print("  -> Page check timed out (transient). Skipping for now.")
        return False

    if pstate.get('hasCaptcha'):
        print(f"  [CAPTCHA] Bot check detected on {apply_url}. Skipping immediately.")
        record_failed(base_url)
        if shortcode:
            record_failed(shortcode)
        return False

    if pstate.get('already') or not pstate.get('hasForm'):
        print("  -> Already applied or no Workable form found. Skipping.")
        record_failed(base_url)
        if shortcode:
            record_failed(shortcode)
        return False

    jd_text = pstate.get('snippet', '')
    if not jd_text:
        print(f"  [SKIP] No page text to filter on for [{company}] {title}. Skipping for now.")
        return False
    jd_ok, jd_reason = is_valid_fresher_job(title, "", base_url, "", body_text=jd_text, company_name=company)
    if not jd_ok:
        print(f"  [SKIP-WORKABLE-JD] [{company}] {title}: {jd_reason}")
        record_failed(base_url)
        if shortcode:
            record_failed(shortcode)
        return False

    fill_js = f'''
    (() => {{
        function setVal(el, val) {{
            if (!el) return;
            el.focus();
            const proto = el instanceof HTMLTextAreaElement ? window.HTMLTextAreaElement.prototype : window.HTMLInputElement.prototype;
            const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
            if (setter) setter.call(el, val);
            else el.value = val;
            el.dispatchEvent(new Event("input", {{ bubbles: true }}));
            el.dispatchEvent(new Event("change", {{ bubbles: true }}));
        }}

        setVal(document.querySelector("#firstname, input[name='firstname']"), {json.dumps(C['first_name'])});
        setVal(document.querySelector("#lastname, input[name='lastname']"), {json.dumps(C['last_name'])});
        setVal(document.querySelector("#email, input[name='email']"), {json.dumps(C['email'])});
        setVal(document.querySelector("#input_phone, input[name='phone'], input[type='tel']"), {json.dumps(C['phone'])});
        setVal(document.querySelector("#address, input[name='address']"), {json.dumps(C['address'])});
        setVal(document.querySelector("#city, input[name='city']"), {json.dumps(C['city'])});
        setVal(document.querySelector("#postcode, input[name='postcode']"), {json.dumps(C['postcode'])});
        setVal(document.querySelector("#country, input[name='country']"), {json.dumps(C['country'])});
        setVal(document.querySelector("#headline, input[name='headline']"), {json.dumps(C['headline'])});

        const summary = document.querySelector("#summary, textarea[name='summary']");
        if (summary && !summary.value) {{
            setVal(summary, {json.dumps(C['summary'])});
        }}
        const cover = document.querySelector("#cover_letter, textarea[name='cover_letter']");
        if (cover && !cover.value) {{
            setVal(cover, {json.dumps(C['cover_letter'])});
        }}

        // Attach Resume PDF to required or resume file inputs
        try {{
            const byteCharacters = atob("{pdf_b64}");
            const byteNumbers = new Array(byteCharacters.length);
            for (let i = 0; i < byteCharacters.length; i++) byteNumbers[i] = byteCharacters.charCodeAt(i);
            const blob = new Blob([new Uint8Array(byteNumbers)], {{ type: "application/pdf" }});
            const file = new File([blob], {json.dumps(C['resume_upload_name'])}, {{ type: "application/pdf" }});
            const dt = new DataTransfer();
            dt.items.add(file);
            const fileInputs = Array.from(document.querySelectorAll("input[type='file']"));
            fileInputs.forEach((inp, idx) => {{
                if (inp.required || idx === fileInputs.length - 1) {{
                    inp.files = dt.files;
                    inp.dispatchEvent(new Event("change", {{ bubbles: true }}));
                    inp.dispatchEvent(new Event("input", {{ bubbles: true }}));
                }}
            }});
        }} catch(e) {{}}

        // Custom text/number/url fields & QA_*/CA_* questions (walk up ancestors to locate label)
        function ctxOf(el) {{
            let p = el.parentElement;
            let ctx = __lbl(el) || el.placeholder || "";
            for (let k = 0; k < 5 && p && !__lbl(el); k++) {{
                const t = (p.innerText || "").trim();
                if (t.length > 8 && t.length < 350) {{ ctx = t; break; }}
                p = p.parentElement;
            }}
            return ctx;
        }}
        document.querySelectorAll("input[type='text'], input[type='url'], input[type='number'], textarea").forEach(inp => {{
            if (inp.value && inp.value.trim()) return;
            if (inp.getAttribute("role") === "combobox") return;
            const id = (inp.id || "").toLowerCase();
            if (["firstname","lastname","email","address","city","postcode","country","headline","summary","cover_letter"].includes(id)) return;
            const ctx = ctxOf(inp);
            const a = (inp.type === "url" && !/linkedin/i.test(ctx)) ? {json.dumps(C['github_url'])}
                    : __ans(ctx, [], inp.type === "number" ? "number" : "", __req(inp, ctx));
            if (a !== null) setVal(inp, a);
        }});

        function groupQ(el) {{
            const g = el.closest("fieldset, div[role='group'], div[role='radiogroup']");
            return g ? (g.querySelector("legend")?.innerText || g.innerText || "").trim() : ctxOf(el);
        }}

        // Radio groups: pick the radio whose own label is the answer
        __groups("input[type='radio']").forEach(grp => __radio(grp, groupQ(grp[0])));

        // Checkboxes (privacy / consent / gdpr / multi-choice): tick only what __JA answers
        __groups("input[type='checkbox']").forEach(list => __checks(list, list.length > 1 ? groupQ(list[0]) : ""));

        // Selects
        document.querySelectorAll("select").forEach(sel => __select(sel, __lbl(sel) || ctxOf(sel)));
        return __result("FILLED");
    }})()
    '''
    q = step(run_js(JA_JS + fill_js), guessed)
    if q:
        print(f"  [NEEDS-ANSWER] No truthful answer for required question: {q}")
        config.log_application(company, title, base_url, score, "needs_answer", SOURCE, note=q)
        record_failed(base_url)
        if shortcode:
            record_failed(shortcode)
        return False
    time.sleep(1.0)

    # Resolve Workable React combobox dropdowns (role="combobox", e.g., CA_* notice period / right-to-work)
    cb_ids_raw = run_js(r'''
    (() => {
        return JSON.stringify(
            Array.from(document.querySelectorAll('input[role="combobox"]'))
                .filter(el => el.offsetHeight > 0 && (!el.value || !el.value.trim()))
                .map(el => el.id || el.getAttribute('aria-controls') || '')
                .filter(Boolean)
        );
    })()
    ''')
    try:
        cb_ids = json.loads(cb_ids_raw)
        if isinstance(cb_ids, str):
            cb_ids = json.loads(cb_ids)
    except Exception:
        cb_ids = []

    for cid in cb_ids[:6]:
        run_js(f'''
        (() => {{
            const cb = document.getElementById({json.dumps(cid)});
            if (cb) {{
                cb.scrollIntoView({{ behavior: "instant", block: "center" }});
                cb.click();
            }}
        }})()
        ''')
        time.sleep(0.45)
        res = run_js(JA_JS + f'''
        (() => {{
            const cb = document.getElementById({json.dumps(cid)});
            if (!cb) return __result("NO_CB");
            let p = cb.parentElement;
            let ctx = "";
            for (let k = 0; k < 5 && p; k++) {{
                const t = (p.innerText || "").trim();
                if (t.length > 8 && t.length < 350) {{ ctx = t.toLowerCase(); break; }}
                p = p.parentElement;
            }}
            const ctrlId = cb.getAttribute("aria-controls");
            const listbox = (ctrlId ? document.getElementById(ctrlId) : null) ||
                            Array.from(document.querySelectorAll('[role="listbox"]')).find(lb => lb.offsetHeight > 0 && !lb.innerText.includes({json.dumps('(' + C['phone_country_code'] + ')')}));
            if (!listbox) return __result("NO_LB");
            const opts = Array.from(listbox.querySelectorAll('[role="option"], li, div')).filter(o => o.offsetHeight > 0 && (o.innerText || "").trim().length > 0);
            if (!opts.length) return __result("NO_OPTS");
            const texts = opts.map(o => (o.innerText || "").trim());
            const pick = opts[texts.indexOf(__ans(ctx, texts, "", __req(cb, ctx)))];
            if (pick) pick.click();
            else cb.dispatchEvent(new KeyboardEvent("keydown", {{ key: "Escape", code: "Escape", keyCode: 27, bubbles: true }}));
            return __result(pick ? "PICKED" : "NONE");
        }})()
        ''')
        q = step(res, guessed)
        if q:
            print(f"  [NEEDS-ANSWER] No truthful answer for required question: {q}")
            config.log_application(company, title, base_url, score, "needs_answer", SOURCE, note=q)
            record_failed(base_url)
            if shortcode:
                record_failed(shortcode)
            return False
        time.sleep(0.35)

    time.sleep(1.0)

    # Protected window: a SIGTERM waits until the result row is written
    config.begin_submit()
    try:
        return submit_and_log(company, title, base_url, shortcode, score, guessed)
    finally:
        config.end_submit()


def submit_and_log(company, title, base_url, shortcode, score, guessed):
    print("  -> Clicking Submit application...")
    sub = parse_json(run_js(r'''
    (() => {
        const found = __PHRASES__;
        const btn = document.querySelector('button[data-ui="apply-button"]') ||
                    Array.from(document.querySelectorAll('button[type="submit"], button')).find(b => /submit application/i.test((b.innerText||"").trim()));
        if (btn && !btn.disabled) {
            btn.scrollIntoView({ behavior: "instant", block: "center" });
            btn.click();
            return JSON.stringify({ clicked: true, url: location.href, found: found });
        }
        return JSON.stringify({ clicked: false });
    })()
    '''.replace('__PHRASES__', PHRASES_JS)))
    if not sub.get('clicked'):
        print("  -> Submit button not found or disabled. Not logging.")
        return False
    time.sleep(4.5)

    vinfo = parse_json(run_js(r'''
    (() => {
        const url = window.location.href.toLowerCase();
        const text = (document.body.innerText || "").toLowerCase();
        const found = __PHRASES__;
        const err = Array.from(document.querySelectorAll('[role="alert"], [class*="error" i]'))
            .filter(e => e.offsetHeight > 0).map(e => (e.innerText||"").trim()).filter(Boolean).slice(0, 3).join(" | ");
        const already = text.includes("already applied") || text.includes("you have already submitted");
        return JSON.stringify({ found, url, err, already });
    })()
    '''.replace('__PHRASES__', PHRASES_JS)))

    if vinfo.get('already'):
        print("  -> Workable says this job was already applied to earlier. Skipping (not a new application).")
        record_failed(base_url)
        if shortcode:
            record_failed(shortcode)
        return False

    if confirmed(sub, vinfo, ['submitted', 'thank']):
        config.log_application(company, title, base_url, score, "applied", SOURCE, note="; ".join(guessed)[:500])
        _, today_wk, total_applied, _ = get_stats()
        print(f"  >>> SUCCESS: [{company} - {title}] LOGGED in applied.csv! Workable Today: {today_wk} | Total: {total_applied} / {TARGET_TOTAL} <<<")
        return True
    else:
        print(f"  -> Submission verification failed (err={vinfo.get('err')}). URL: {vinfo.get('url')}")
        if vinfo:  # empty = run_js timed out (transient)
            record_failed(base_url)
            if shortcode:
                record_failed(shortcode)
        return False


def main():
    applied_urls, today_wk, total_applied, recent_companies = get_stats()
    print("==================================================")
    print("WORKABLE STARTUP APPLY RUNNER (Tab 8)")
    print(f"Current Applied: {total_applied} / {TARGET_TOTAL} | Workable Today: {today_wk} / {MAX_WORKABLE_TODAY}")
    print("==================================================")

    if not any_resume_exists():
        print(f"[ABORT] No resume file found (checked {config.RESUME_PATH} and automation.resume_tracks). Add one and rerun.")
        return

    if not os.path.exists(QUEUE_FILE):
        print(f"Queue file {QUEUE_FILE} not found.")
        return

    queue = config.load_json(QUEUE_FILE, [])

    actionable = []
    for j in queue:
        u = (j.get('url') or '').split('?')[0].rstrip('/')
        sc = (j.get('shortcode') or '').upper()
        comp = j.get('company', '')
        title = j.get('title', '')
        ct = f"{comp.strip().lower()}--{title.strip().lower()}"
        if is_big_famous_company(comp)[0]:
            continue
        if u in applied_urls or (sc and sc in applied_urls) or ct in applied_urls or u in FAILED_JOBS or (sc and sc in FAILED_JOBS):
            continue
        actionable.append(j)

    print(f"Actionable Workable startup jobs: {len(actionable)} (out of {len(queue)})")
    for job in actionable:
        applied_urls, today_wk, total_applied, recent_companies = get_stats()
        if today_wk >= MAX_WORKABLE_TODAY or total_applied >= TARGET_TOTAL:
            break
        comp = job.get('company', '')
        comp_clean = re.sub(r'[^a-z0-9]', '', comp.lower().strip())
        if comp_clean and comp_clean not in GENERIC_COMPANIES and comp_clean in recent_companies:
            print(f"[SKIP-7DAY-COMPANY-LIMIT] Already applied to '{comp}' in past 7 days.")
            continue
        process_job(job)
        time.sleep(1.0)


if __name__ == '__main__':
    main()
