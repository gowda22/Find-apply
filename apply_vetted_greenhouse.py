import subprocess
import time
import json
import csv
import base64
import os
import re
from datetime import datetime, timedelta
from experience_filter import is_valid_fresher_job
import chrome_tab_manager
import config
import form_answers

APPLIED_CSV = config.APPLIED_CSV
CANONICAL_CSV = config.CANONICAL_CSV
RESUME_PATH = config.RESUME_PATH
FAILED_FILE = config.tmp_path('failed_greenhouse_jobs.json')
TARGET_TOTAL = config.TARGET_TOTAL
MAX_GH_TODAY = 250
C = config.CANDIDATE

FAILED_GH_JOBS = config.load_failed(FAILED_FILE)

def record_failed_gh(val):
    config.record_failed(FAILED_FILE, val)

SOURCE = "greenhouse_direct_applied"
SUCCESS_PHRASES = ['application submitted', 'application has been received', 'thank you for applying',
                   'thanks for applying', 'thanks for taking the time', 'application received', 'successfully submitted']

# --- Fill/verify helpers (same block in each ATS runner) -----------------------------------
# __JA.answer (form_answers) answers every question from config facts. The helpers below use only
# var/function so the snippet can be injected into the same page repeatedly.
from form_answers import JA_JS, resume_b64, any_resume_exists, parse_json, step, confirmed

PHRASES_JS = r'''(() => { const t = ((document.body.innerText || '') + ' ' + document.title).toLowerCase().replace(/[‘’]/g, "'").replace(/\s+/g, ' '); return __P__.filter(p => t.includes(p)); })()'''.replace('__P__', json.dumps(SUCCESS_PHRASES))

# -------------------------------------------------------------------------------------------

def run_js(code):
    return chrome_tab_manager.run_tab_js(6, code)

GENERIC_COMPANIES = {'confidential', 'companynameconfidential', 'techstartup', 'companyname', 'clientof', 'hiringfor'}

def get_stats():
    applied = set()
    total = 0
    gh_today = 0
    today_str = datetime.now().strftime("%Y-%m-%d")
    recent_companies = set()
    cutoff_date = datetime.now() - timedelta(days=7)
    if os.path.exists(APPLIED_CSV):
        with open(APPLIED_CSV, 'r', encoding='utf-8', errors='ignore') as f:
            for r in csv.reader(f):
                if len(r) >= 6 and r[5].strip() == 'applied':
                    total += 1
                    u = r[3].strip().rstrip('/')
                    applied.add(u)
                    for m in re.finditer(r'(\d{6,10})', u):
                        applied.add(m.group(1))
                    if r[0].strip().startswith(today_str) and 'greenhouse.io' in u:
                        gh_today += 1
                    try:
                        app_date = datetime.strptime(r[0].strip(), "%Y-%m-%d")
                        if app_date >= cutoff_date:
                            c_name = re.sub(r'[^a-z0-9]', '', r[1].strip().lower())
                            if c_name and c_name not in GENERIC_COMPANIES:
                                recent_companies.add(c_name)
                    except Exception:
                        pass
    return applied, gh_today, total, recent_companies

def needs_answer(company, title, queue_url, score, q):
    print(f"[NEEDS-ANSWER] No truthful answer for required question: {q}")
    config.log_application(company, title, queue_url, score, "needs_answer", SOURCE, note=q)
    record_failed_gh(queue_url)
    return False

def apply_job(company, title, url, score=98.0):
    queue_url = url.rstrip('/')  # results are always recorded under the queue URL (url may be rewritten below)
    guessed = []
    # Strict fresher validation (0 or 1 year experience ONLY)
    is_fresher, reason = is_valid_fresher_job(title, "", url, company_name=company)
    if not is_fresher:
        print(f"[REJECT-NON-FRESHER] [{company}] {title}: {reason}")
        record_failed_gh(queue_url)
        return False
    applied, gh_today, total, recent_companies = get_stats()
    comp_clean = re.sub(r'[^a-z0-9]', '', company.lower().strip())
    if comp_clean and comp_clean not in GENERIC_COMPANIES and comp_clean in recent_companies:
        print(f"[SKIP-7DAY-COMPANY-LIMIT] Already applied to '{company}' in past 7 days.")
        return False

    jids = [m.group(1) for m in re.finditer(r'(\d{6,10})', url)]
    if url in applied or any(j in applied for j in jids):
        print(f"[SKIP] Already applied to {company} - {title} ({url})")
        return False

    if gh_today >= MAX_GH_TODAY:
        print(f"[CAP] Greenhouse daily limit ({MAX_GH_TODAY}) reached!")
        return False

    pdf_b64 = resume_b64(title)
    if not pdf_b64:
        print(f"[SKIP] Resume for '{title}' is missing or empty: {config.resume_for(title)[1]}")
        return False

    print(f"\n==========================================")
    print(f"Applying to [{company}] {title}")
    print(f"URL: {url}")
    print(f"GH Today: {gh_today} / {MAX_GH_TODAY} | Total Applied: {total} / {TARGET_TOTAL}")
    print(f"==========================================\n")

    # If company careers page with gh_jid, use universal direct embed form URL
    if "gh_jid=" in url and "greenhouse.io" not in url:
        m = re.search(r'gh_jid=(\d+)', url)
        if m:
            gh_jid = m.group(1)
            url = f"https://boards.greenhouse.io/embed/job_app?for={company}&token={gh_jid}"
            print(f"[REWRITE] Using direct Greenhouse embed URL: {url}")

    # Navigate
    chrome_tab_manager.set_tab_url(6, url)
    time.sleep(7.5)

    # Check if page embeds Greenhouse in an iframe (e.g. Brex, etc.)
    if "greenhouse.io" not in url:
        iframe_src = run_js('''
        (() => {
            const f = document.querySelector('iframe[src*="greenhouse.io/embed/job_app"]');
            return (f && f.src) ? f.src : "";
        })()
        ''')
        if iframe_src and iframe_src.startswith("http") and "doubleclick" not in iframe_src and "adsrvr" not in iframe_src and "googleapis" not in iframe_src:
            print(f"[IFRAME] Found embedded Greenhouse iframe, redirecting to direct application form...")
            chrome_tab_manager.set_tab_url(6, iframe_src)
            time.sleep(6.0)



    # Check captcha
    has_captcha = run_js('''
    (() => {
        const text = (document.body.innerText || "").toLowerCase();
        const hasInteractive = Array.from(document.querySelectorAll("iframe")).some(f => {
            const src = (f.src || "").toLowerCase();
            return src.includes("recaptcha/api2/bframe") || src.includes("hcaptcha.com/box");
        }) || text.includes("i am not a robot") || text.includes("complete the security check");
        return hasInteractive ? "CAPTCHA" : "OK";
    })()
    ''')
    if has_captcha == "CAPTCHA":
        print("[CAPTCHA] Interactive captcha detected! Skipping immediately per user mandate.")
        record_failed_gh(queue_url)
        return False

    page_status = run_js('''
    (() => {
        const text = (document.body.innerText || "").toLowerCase();
        if (/\b404\b|not found/i.test(document.title) || text.includes("the page you were looking for doesn't exist") || text.includes("page not found")) return "NOT_FOUND";
        if (text.includes("no longer open") || text.includes("has been closed") || text.includes("no longer accepting applications")) return "CLOSED";
        if (!document.querySelector("form, #application_form, #first_name, input[type='file']")) return "NO_FORM";
        return "OK";
    })()
    ''')
    if not page_status:
        print("[SKIP] Page check timed out (transient). Skipping for now.")
        return False
    if page_status in ["NOT_FOUND", "CLOSED", "NO_FORM"]:
        print(f"[{page_status}] Job form unavailable. Skipping immediately.")
        record_failed_gh(queue_url)
        return False

    # 1. Fill basic text and links
    fill_basic = f'''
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
            el.blur();
        }}

        setVal(document.getElementById("first_name"), {json.dumps(C['first_name'])});
        setVal(document.getElementById("last_name"), {json.dumps(C['last_name'])});
        setVal(document.getElementById("preferred_name"), {json.dumps(C['preferred_name'])});
        setVal(document.getElementById("email"), {json.dumps(C['email'])});

        // Education fields (only for plain text inputs, NOT comboboxes)
        const schoolInp = document.getElementById("school--0") || document.querySelector("input[id*='school']");
        if (schoolInp && !schoolInp.value && schoolInp.getAttribute("role") !== "combobox" && !schoolInp.classList.contains("select__input")) setVal(schoolInp, {json.dumps(C['university'])});
        const degInp = document.getElementById("degree--0") || document.querySelector("input[id*='degree']");
        if (degInp && !degInp.value && degInp.getAttribute("role") !== "combobox" && !degInp.classList.contains("select__input")) setVal(degInp, {json.dumps(C['degree'])});
        const discInp = document.getElementById("discipline--0") || document.querySelector("input[id*='discipline']");
        if (discInp && !discInp.value && discInp.getAttribute("role") !== "combobox" && !discInp.classList.contains("select__input")) setVal(discInp, {json.dumps(C['major'])});

        // Education year & month fields
        document.querySelectorAll("input").forEach(inp => {{
            if (inp.closest("header, nav, [class*='search'], [id*='search']")) return;
            const pText = (inp.closest("label, .field, div")?.innerText || "").toLowerCase();
            const iid = (inp.id || "").toLowerCase();
            const iname = (inp.name || "").toLowerCase();
            if (inp.classList.contains("select__input")) return;
            if (iid.includes("end-year") || iid.includes("end_year") || iname.includes("end_year") || pText.includes("end date year") || pText.includes("end year") || pText.includes("graduation year")) {{
                setVal(inp, {json.dumps(C['graduation_year'])});
            }} else if (iid.includes("start-year") || iid.includes("start_year") || iname.includes("start_year") || pText.includes("start date year") || pText.includes("start year")) {{
                setVal(inp, {json.dumps(C['graduation_start_year'])});
            }} else if (iid.includes("end-month") || iid.includes("end_month") || iname.includes("end_month") || pText.includes("end date month") || pText.includes("end month")) {{
                setVal(inp, {json.dumps(C['graduation_end_month'])});
            }} else if (iid.includes("start-month") || iid.includes("start_month") || iname.includes("start_month") || pText.includes("start date month") || pText.includes("start month")) {{
                setVal(inp, {json.dumps(C['graduation_start_month'])});
            }}
        }});

        // All text inputs: answered from config facts via __JA (never overwrite a filled field)
        document.querySelectorAll("textarea, input:not([type=file]):not([type=checkbox]):not([type=radio]):not([type=hidden]):not([type=submit]):not([type=button])").forEach(inp => {{
            if (inp.closest("header, nav, [class*='search'], [id*='search']") || ["first_name", "last_name", "email", "phone", "country", "candidate-location"].includes(inp.id) || inp.getAttribute("role") === "combobox" || inp.classList.contains("select__input")) return;
            if (inp.value && inp.value.trim()) return;
            const iid = (inp.id || "").toLowerCase();
            const iname = (inp.name || "").toLowerCase();
            if (!/exp/.test(iid + iname) && (iid.includes("year") || iname.includes("year"))) {{
                setVal(inp, (iid.includes("start") || iname.includes("start")) ? {json.dumps(C['graduation_start_year'])} : {json.dumps(C['graduation_year'])});
                return;
            }}
            if (iid.includes("month") || iname.includes("month")) {{
                setVal(inp, (iid.includes("start") || iname.includes("start")) ? {json.dumps(C['graduation_start_month'])} : {json.dumps(C['graduation_end_month'])});
                return;
            }}
            const lblId = inp.getAttribute("aria-labelledby");
            const lblEl = lblId ? document.getElementById(lblId) : null;
            const lbl = (lblEl?.innerText || __lbl(inp) || inp.closest(".field, div")?.innerText || "").trim();
            const a = __ans(lbl, [], inp.type === "number" ? "number" : "", __req(inp, lbl));
            if (a !== null) setVal(inp, a);
        }});

        // Native <select> elements
        document.querySelectorAll("select").forEach(sel => {{
            __select(sel, __lbl(sel) || sel.closest(".field, label, div")?.innerText || "");
        }});

        // Checkboxes: grouped by name; tick only what __JA answers (consents yes, marketing no, ...)
        __groups("input[type=checkbox]").forEach(list => {{
            const fs = list[0].closest("fieldset");
            __checks(list, (fs?.querySelector("legend")?.innerText || (list.length > 1 ? fs?.innerText : "") || "").trim());
        }});

        // Radio groups
        __groups("input[type=radio]").forEach(grp => {{
            const fs = grp[0].closest("fieldset, .field");
            __radio(grp, (fs?.querySelector("legend")?.innerText || fs?.innerText || "").trim());
        }});

        // Resume file
        const fileInp = document.getElementById("resume") || document.querySelector("input[type=file]");
        if (fileInp && (!fileInp.files || fileInp.files.length === 0)) {{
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
            }} catch(e) {{}}
        }}

        // Cover Letter file & text
        const clInp = document.getElementById("cover_letter") || document.querySelector("input[id*='cover_letter']");
        // Only when required, and labelled as what it is (your resume): there is no separate cover-letter file.
        const __isReq = el => !!el && (el.required || el.getAttribute('aria-required') === 'true' || /[*]/.test((el.closest('.field, fieldset, div') || {{}}).innerText || ''));
        if (clInp && __isReq(clInp) && (!clInp.files || clInp.files.length === 0)) {{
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
                clInp.files = container.files;
                clInp.dispatchEvent(new Event("change", {{ bubbles: true }}));
                clInp.dispatchEvent(new Event("input", {{ bubbles: true }}));
            }} catch(e) {{}}
        }}

        // Any other REQUIRED file inputs (e.g. transcript): upload the resume, named as the resume
        document.querySelectorAll("input[type=file]").forEach(finp => {{
            if (__isReq(finp) && (!finp.files || finp.files.length === 0)) {{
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
                    finp.files = container.files;
                    finp.dispatchEvent(new Event("change", {{ bubbles: true }}));
                    finp.dispatchEvent(new Event("input", {{ bubbles: true }}));
                }} catch(e) {{}}
            }}
        }});
        return __result("BASIC_DONE");
    }})()
    '''
    q = step(run_js(JA_JS + fill_basic), guessed)
    if q:
        return needs_answer(company, title, queue_url, score, q)
    time.sleep(1.0)

    # 2. Country (from config)
    run_js('''
    (() => {
        const cInp = document.getElementById("country");
        if (cInp) {
            const control = cInp.closest('[class*="control"]');
            if (control) {
                control.dispatchEvent(new MouseEvent("mousedown", { button: 0, bubbles: true, cancelable: true }));
                control.dispatchEvent(new MouseEvent("mouseup", { button: 0, bubbles: true, cancelable: true }));
                control.dispatchEvent(new MouseEvent("click", { button: 0, bubbles: true, cancelable: true }));
            }
            cInp.focus();
            const nativeSetter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value")?.set;
            if (nativeSetter) nativeSetter.call(cInp, __COUNTRY__);
            else cInp.value = __COUNTRY__;
            cInp.dispatchEvent(new Event("input", { bubbles: true }));
            cInp.dispatchEvent(new Event("change", { bubbles: true }));
        }
    })()
    '''.replace("__COUNTRY__", json.dumps(C['country'])))
    time.sleep(1.0)
    run_js('''
    (() => {
        const listbox = document.getElementById("react-select-country-listbox") || document.querySelector(".select__menu");
        const opts = listbox ? Array.from(listbox.querySelectorAll('.select__option, [role="option"]')) : Array.from(document.querySelectorAll('div[id*="country-option"]'));
        const opt = opts.find(o => o.innerText.includes(__CODE__) || (o.innerText.startsWith(__COUNTRY__) && !o.innerText.includes("Ocean")));
        if (opt) {
            opt.dispatchEvent(new MouseEvent("mousedown", { button: 0, bubbles: true, cancelable: true }));
            opt.dispatchEvent(new MouseEvent("mouseup", { button: 0, bubbles: true, cancelable: true }));
            opt.dispatchEvent(new MouseEvent("click", { button: 0, bubbles: true, cancelable: true }));
            opt.click();
        } else {
            const cInp = document.getElementById("country");
            if (cInp) cInp.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", keyCode: 13, which: 13, bubbles: true }));
        }
        const cInp = document.getElementById("country");
        if (cInp) cInp.blur();
    })()
    '''.replace("__COUNTRY__", json.dumps(C['country'])).replace("__CODE__", json.dumps(C['phone_country_code'])))
    time.sleep(1.0)

    # 3. Phone (native setter so React sees the value)
    run_js(f'''
    (() => {{
        const p = document.getElementById("phone");
        if (p) {{
            p.focus();
            const nativeSetter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value")?.set;
            if (nativeSetter) nativeSetter.call(p, {json.dumps(C['phone'])});
            else p.value = {json.dumps(C['phone'])};
            p.dispatchEvent(new Event("input", {{ bubbles: true }}));
            p.dispatchEvent(new Event("change", {{ bubbles: true }}));
            p.blur();
        }}
    }})()
    ''')
    time.sleep(1.0)

    # 4. Location (City, from config)
    run_js('''
    (() => {
        const lInp = document.getElementById("candidate-location");
        if (lInp) {
            const control = lInp.closest('.select__control, [class*="control"]');
            if (control) {
                control.dispatchEvent(new MouseEvent("mousedown", { button: 0, bubbles: true, cancelable: true }));
                control.dispatchEvent(new MouseEvent("mouseup", { button: 0, bubbles: true, cancelable: true }));
                control.dispatchEvent(new MouseEvent("click", { button: 0, bubbles: true, cancelable: true }));
            }
            lInp.focus();
            const nativeSetter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value")?.set;
            if (nativeSetter) nativeSetter.call(lInp, __CITY__);
            else lInp.value = __CITY__;
            lInp.dispatchEvent(new Event("input", { bubbles: true }));
            lInp.dispatchEvent(new Event("change", { bubbles: true }));
        }
    })()
    '''.replace("__CITY__", json.dumps(C['city'])))
    time.sleep(2.0)
    run_js('''
    (() => {
        const listbox = document.getElementById("react-select-candidate-location-listbox") || document.querySelector(".select__menu");
        const opts = listbox ? Array.from(listbox.querySelectorAll('.select__option, [role="option"]')) : Array.from(document.querySelectorAll('div[id*="candidate-location-option"]'));
        const opt = opts.find(o => o.innerText.includes(__CITY__)) || opts[0];
        if (opt) {
            opt.dispatchEvent(new MouseEvent("mousedown", { button: 0, bubbles: true, cancelable: true }));
            opt.dispatchEvent(new MouseEvent("mouseup", { button: 0, bubbles: true, cancelable: true }));
            opt.dispatchEvent(new MouseEvent("click", { button: 0, bubbles: true, cancelable: true }));
            opt.click();
        } else {
            const lInp = document.getElementById("candidate-location");
            if (lInp) {
                lInp.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", keyCode: 13, which: 13, bubbles: true }));
            }
        }
        const lInp = document.getElementById("candidate-location");
        if (lInp) lInp.blur();
    })()
    '''.replace("__CITY__", json.dumps(C['city'])))
    time.sleep(1.0)

    # 5. Dropdowns
    # 5. Dropdowns (up to 2 passes to catch conditional fields like race)
    for pass_num in range(2):
        raw_dropdowns = run_js('''
        (() => {
            const form = document.querySelector('form, #application_form, #application') || document;
            const comboboxes = Array.from(form.querySelectorAll('input[role="combobox"]')).filter(i => {
                if (i.id.includes('filter') || ["country", "candidate-location"].includes(i.id)) return false;
                const control = i.closest('.select__control, [class*="control"]');
                const txt = (control?.innerText || "").trim().toLowerCase();
                return !txt || txt.includes("select...") || txt.includes("choose...") || txt.includes("select an option");
            });
            return JSON.stringify(comboboxes.map(i => {
                const lblId = i.getAttribute("aria-labelledby");
                const lblEl = lblId ? document.getElementById(lblId) : null;
                const lbl = (lblEl?.innerText || i.closest("label")?.innerText || i.closest(".field, div")?.innerText || "").trim();
                return { id: i.id, label: lbl };
            }));
        })()
        ''')
        try:
            dropdowns = json.loads(raw_dropdowns)
        except:
            dropdowns = []

        if not dropdowns and pass_num > 0:
            break

        for d in dropdowns:
            lbl = d.get('label', '')
            fid = d.get('id')
            if not fid or fid == "iti-0__search-input": continue
            low = lbl.lower()
            # Country pickers: type the config country to filter the long list (not for yes/no questions)
            search = C['country'] if re.search(r'\bcountry\b|nationality', low) and not re.match(r'(are|do|did|have|has|will|is|can|were)\b', low) else ""
            run_js(f'''
            (() => {{
                if (document.activeElement && document.activeElement.tagName === "INPUT") {{
                    document.activeElement.blur();
                }}
                const inp = document.getElementById({json.dumps(fid)});
                const control = inp ? inp.closest('.select__control, [class*="control"]') : null;
                if (control) {{
                    control.scrollIntoView({{ block: "center" }});
                    const rect = control.getBoundingClientRect();
                    const init = {{ bubbles: true, cancelable: true, view: window, button: 0, clientX: rect.x + rect.width / 2, clientY: rect.y + rect.height / 2 }};
                    control.dispatchEvent(new PointerEvent("pointerdown", init));
                    control.dispatchEvent(new MouseEvent("mousedown", init));
                    control.dispatchEvent(new PointerEvent("pointerup", init));
                    control.dispatchEvent(new MouseEvent("mouseup", init));
                    control.dispatchEvent(new MouseEvent("click", init));
                }}
                if (inp) {{
                    inp.focus();
                    const searchVal = {json.dumps(search)};
                    if (searchVal) {{
                        try {{
                            const nativeSetter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value")?.set;
                            if (nativeSetter) nativeSetter.call(inp, searchVal);
                            else inp.value = searchVal;
                            inp.dispatchEvent(new Event("input", {{ bubbles: true }}));
                        }} catch(e) {{}}
                    }}
                }}
            }})()
            ''')
            time.sleep(1.2)
            res = run_js(JA_JS + f'''
            (() => {{
                const FID = {json.dumps(fid)};
                const LABEL = {json.dumps(lbl)};
                const inp = document.getElementById(FID);
                const ariaControls = inp ? inp.getAttribute("aria-controls") : null;
                const fieldEl = inp ? (inp.closest(".field, [class*='field']") || inp.closest(".select__control")?.parentElement) : null;
                const listbox = (ariaControls ? document.getElementById(ariaControls) : null) ||
                                document.getElementById("react-select-" + FID + "-listbox") ||
                                (fieldEl ? fieldEl.querySelector(".select__menu, [class*='-menu']") : null) ||
                                document.querySelector(".select__menu");

                let opts = [];
                if (listbox) {{
                    opts = Array.from(listbox.querySelectorAll('.select__option, [role="option"], [class*="-option"]'));
                }}
                if (opts.length === 0) {{
                    opts = Array.from(document.querySelectorAll('.select__menu .select__option, div[id*=' + JSON.stringify(FID + "-option") + '], [role="option"]'));
                }}
                opts = opts.filter(o => {{
                    const t = (o.innerText || "").trim().toLowerCase();
                    return t && !t.includes("no options") && !t.includes("select...") && !t.includes("choose...") && !t.includes("select an option") && !String(o.className).includes("iti") && !o.id.includes("iti");
                }});
                const texts = opts.map(o => (o.innerText || "").trim());
                const target = opts[texts.indexOf(__ans(LABEL, texts, "", inp ? __req(inp, LABEL) : LABEL.includes("*")))];
                if (target) {{
                    const tRect = target.getBoundingClientRect();
                    const tInit = {{ bubbles: true, cancelable: true, view: window, button: 0, clientX: tRect.x + 10, clientY: tRect.y + 10 }};
                    target.dispatchEvent(new PointerEvent("pointerdown", tInit));
                    target.dispatchEvent(new MouseEvent("mousedown", tInit));
                    target.dispatchEvent(new PointerEvent("pointerup", tInit));
                    target.dispatchEvent(new MouseEvent("mouseup", tInit));
                    target.dispatchEvent(new MouseEvent("click", tInit));
                    target.click();
                }} else if (inp) {{
                    inp.dispatchEvent(new KeyboardEvent("keydown", {{ key: "Escape", code: "Escape", keyCode: 27, which: 27, bubbles: true }}));
                    inp.blur();
                }}
                return __result(target ? "PICKED: " + target.innerText.trim() : "NONE");
            }})()
            ''')
            q = step(res, guessed)
            print(f"Dropdown [{fid}] '{low[:35]}' -> {parse_json(res).get('action', res)}")
            if q:
                return needs_answer(company, title, queue_url, score, q)
            time.sleep(0.4)

    # Protected window: a SIGTERM waits until the result row is written
    config.begin_submit()
    try:
        return submit_and_log(company, title, queue_url, score, guessed)
    finally:
        config.end_submit()


def submit_and_log(company, title, queue_url, score, guessed):
    # 6. Click Submit
    print("Clicking Submit...")
    sub = parse_json(run_js('''
    (() => {
        const found = __PHRASES__;
        const btn = document.querySelector('.submit_button_container button, #submit_app, button[id*="submit"], button[data-qa="submit-button"]') ||
                    Array.from(document.querySelectorAll('button[type="submit"], input[type="submit"], button')).reverse().find(b => {
                        const t = (b.innerText || b.value || '').trim().toLowerCase();
                        return (t === 'submit' || t === 'submit application' || t === 'apply' || t === 'resubmit') && !b.className.includes('search') && !b.className.includes('filter');
                    });
        if (btn) {
            btn.scrollIntoView({ behavior: "smooth", block: "center" });
            btn.click();
        }
        return JSON.stringify({ clicked: !!btn, url: location.href, found: found });
    })()
    '''.replace("__PHRASES__", PHRASES_JS)))
    if not sub.get('clicked'):
        print("[SKIP] Submit button not found / click not confirmed. Not logging.")
        return False
    time.sleep(7.5)

    # 7. Check Confirmation or Security Code Prompt
    chk_js = '''
    (() => {
        const text = (document.body.innerText || "").toLowerCase();
        const url = window.location.href;
        const hasSecurityCode = text.includes("security code") || text.includes("verification code") || text.includes("we sent a code") || text.includes("enter the code") || text.includes("enter code");
        const codeInput = document.querySelector('input[name*="code"], input[id*="code"], input[placeholder*="code"], input[autocomplete="one-time-code"], input[id*="security"]');
        const errs = Array.from(document.querySelectorAll('[class*="error"], [aria-invalid="true"]'))
            .filter(e => !e.closest("header, nav, [class*='search'], [id*='search']"))
            .map(e => e.innerText.trim())
            .filter(t => t && !t.toLowerCase().includes("search for a topic"));
        return JSON.stringify({
            url: url,
            errors: errs,
            found: __PHRASES__,
            hasSecurityCode: hasSecurityCode,
            hasCodeInput: !!codeInput
        });
    })()
    '''.replace("__PHRASES__", PHRASES_JS)
    data = parse_json(run_js(chk_js))
    success = confirmed(sub, data, ['/confirmation'])

    if not success and (data.get("hasSecurityCode") or data.get("hasCodeInput")):
        print(f"🔒 Security Code required on page! Fetching OTP from Gmail...")
        time.sleep(5.0)
        from otp_helper import wait_for_otp
        otp = wait_for_otp(service_name=company, timeout_seconds=30)
        if not otp:
            otp = wait_for_otp(service_name='greenhouse', timeout_seconds=20)
        if otp:
            print(f"🔑 Entering OTP {otp} into security code input...")
            run_js(f'''
            (() => {{
                const otp = {json.dumps(str(otp))}.trim();
                // Restore first_name if corrupted
                const fn = document.getElementById('first_name');
                if (fn && fn.value === otp) {{
                    const setVal = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')?.set;
                    if (setVal) setVal.call(fn, {json.dumps(C['first_name'])});
                    else fn.value = {json.dumps(C['first_name'])};
                    fn.dispatchEvent(new Event('input', {{ bubbles: true }}));
                    fn.dispatchEvent(new Event('change', {{ bubbles: true }}));
                }}

                const secInputs = Array.from(document.querySelectorAll('input[id^="security-input-"]'));
                if (secInputs.length > 0) {{
                    try {{
                        const dt = new DataTransfer();
                        dt.setData('text/plain', otp);
                        secInputs[0].dispatchEvent(new ClipboardEvent('paste', {{ bubbles: true, cancelable: true, clipboardData: dt }}));
                    }} catch(e) {{}}

                    const setVal = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')?.set;
                    for (let i = 0; i < secInputs.length && i < otp.length; i++) {{
                        const inp = secInputs[i];
                        if (setVal) setVal.call(inp, otp[i]);
                        else inp.value = otp[i];
                        inp.dispatchEvent(new Event('input', {{ bubbles: true }}));
                        inp.dispatchEvent(new Event('change', {{ bubbles: true }}));
                        inp.dispatchEvent(new KeyboardEvent('keydown', {{ key: otp[i], bubbles: true }}));
                        inp.dispatchEvent(new KeyboardEvent('keyup', {{ key: otp[i], bubbles: true }}));
                    }}
                }} else {{
                    const inp = document.querySelector('input[name*="code"], input[id*="code"], input[placeholder*="code"], input[autocomplete="one-time-code"], input[id*="security"]');
                    if (inp) {{
                        const setVal = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')?.set;
                        if (setVal) setVal.call(inp, otp);
                        else inp.value = otp;
                        inp.dispatchEvent(new Event('input', {{ bubbles: true }}));
                        inp.dispatchEvent(new Event('change', {{ bubbles: true }}));
                    }}
                }}

                setTimeout(() => {{
                    const submitBtn = Array.from(document.querySelectorAll('button')).find(b => 
                        b.offsetWidth > 0 && /submit|verify|resubmit|confirm|continue/i.test(b.innerText) && !b.disabled && !b.className.includes('disabled')
                    ) || Array.from(document.querySelectorAll('button')).find(b => 
                        b.offsetWidth > 0 && /submit|verify|resubmit|confirm|continue/i.test(b.innerText)
                    );
                    if (submitBtn) {{
                        submitBtn.click();
                    }}
                }}, 600);
            }})()
            ''')
            time.sleep(7.0)
            data = parse_json(run_js(chk_js))
            success = confirmed(sub, data, ['/confirmation'])

    if success:
        config.log_application(company, title, queue_url, score, "applied", SOURCE, note="; ".join(guessed)[:500])
        applied, gh_today, total, _ = get_stats()
        print(f"\n>>> SUCCESS! Logged [{company} - {title}] to applied.csv! Cumulative Total: {total} / {TARGET_TOTAL} <<<\n")
        return True
    else:
        print(f"[FAILED] No new confirmation. Errors remaining: {data.get('errors')}")
        if data:  # empty = run_js timed out (transient): retry another day
            record_failed_gh(queue_url)
        return False

VETTED_JOBS = config.load_json(config.tmp_path('vetted_greenhouse_today.json'), [])

if __name__ == '__main__':
    print("=== Launching Vetted Greenhouse Batch Runner ===")
    if not any_resume_exists():
        print(f"[ABORT] No resume file found (checked {config.RESUME_PATH} and automation.resume_tracks). Add one and rerun.")
        raise SystemExit(1)
    applied, gh_today, total, recent_companies = get_stats()
    print(f"Current Status: {total} / {TARGET_TOTAL} total applied | GH Today: {gh_today} / {MAX_GH_TODAY}")
    fresh_gh = []
    for j in VETTED_JOBS:
        comp_clean = re.sub(r'[^a-z0-9]', '', j.get('company', '').lower().strip())
        u = j.get('url', '').rstrip('/')
        if u in applied or u in FAILED_GH_JOBS:
            continue
        if comp_clean and comp_clean not in GENERIC_COMPANIES and comp_clean in recent_companies:
            continue
        fresh_gh.append(j)

    print(f"Actionable fresh Greenhouse jobs prioritized: {len(fresh_gh)} (out of {len(VETTED_JOBS)})")

    for j in fresh_gh:
        applied, gh_today, total, recent_companies = get_stats()
        if total >= TARGET_TOTAL or gh_today >= MAX_GH_TODAY:
            print("Target reached or GH daily limit reached!")
            break
        comp_clean = re.sub(r'[^a-z0-9]', '', j.get('company', '').lower().strip())
        if comp_clean and comp_clean not in GENERIC_COMPANIES and comp_clean in recent_companies:
            print(f"[SKIP-7DAY-COMPANY-LIMIT] Already applied to '{j.get('company')}' in past 7 days.")
            continue
        score = j.get('score')
        success = apply_job(j['company'], j['title'], j['url'], 98.0 if score in ('', None) else score)
        if success:
            time.sleep(2.0)
