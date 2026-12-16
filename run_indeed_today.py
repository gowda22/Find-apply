#!/usr/bin/env python3
import csv
import json
import os
import random
import re
import time
from datetime import datetime, timedelta
from experience_filter import is_valid_fresher_job
from otp_helper import solve_chrome_tab_otp
import chrome_tab_manager
import config
import form_answers

APPLIED_CSV = config.APPLIED_CSV
CANONICAL_CSV = config.CANONICAL_CSV
TARGET_TOTAL = config.TARGET_TOTAL
MAX_INDEED_TODAY = 80
TAB_IDX = 7
FAILED_FILE = config.tmp_path('failed_indeed_jobs.json')
C = config.CANDIDATE

GENERIC_COMPANIES = {'confidential', 'companynameconfidential', 'techstartup', 'companyname', 'clientof', 'hiringfor'}

QUERIES = [
    "https://in.indeed.com/jobs?q=software+engineer+fresher&l=India&fromage=2",
    "https://in.indeed.com/jobs?q=software+developer+intern&l=India&fromage=2",
    "https://in.indeed.com/jobs?q=full+stack+developer+fresher&l=India&fromage=2",
    "https://in.indeed.com/jobs?q=python+developer+fresher&l=India&fromage=2",
    "https://in.indeed.com/jobs?q=react+developer+fresher&l=India&fromage=2",
    "https://in.indeed.com/jobs?q=backend+developer+fresher&l=India&fromage=2",
    "https://in.indeed.com/jobs?q=frontend+developer+fresher&l=India&fromage=2",
    "https://in.indeed.com/jobs?q=ai+ml+engineer+fresher&l=India&fromage=2",
    "https://in.indeed.com/jobs?q=android+developer+fresher&l=India&fromage=2",
    "https://in.indeed.com/jobs?q=qa+sdet+fresher&l=India&fromage=2",
    "https://in.indeed.com/jobs?q=junior+software+developer&l=Bengaluru%2C+Karnataka&fromage=2",
    "https://in.indeed.com/jobs?q=software+developer+remote&l=India&fromage=2",
    "https://in.indeed.com/jobs?q=node+js+developer+fresher&l=India&fromage=2",
    "https://in.indeed.com/jobs?q=java+developer+fresher&l=India&fromage=2",
    "https://in.indeed.com/jobs?q=mern+stack+developer+fresher&l=India&fromage=2",
    "https://in.indeed.com/jobs?q=data+analyst+fresher&l=India&fromage=2",
    "https://in.indeed.com/jobs?q=devops+cloud+engineer+fresher&l=India&fromage=2",
    "https://in.indeed.com/jobs?q=flutter+developer+fresher&l=India&fromage=2",
]

COOLDOWN_FILE = config.tmp_path('indeed_query_cooldown.json')

def load_cooldowns():
    return config.load_json(COOLDOWN_FILE, {})

def save_cooldowns(cd):
    try:
        with open(COOLDOWN_FILE, 'w') as f: json.dump(cd, f)
    except Exception: pass


def run_js(js_code, timeout=20):
    return chrome_tab_manager.run_tab_js(TAB_IDX, js_code, timeout=timeout)


def get_failed_jobs():
    return config.load_failed(FAILED_FILE)


def record_failed_job(u, jk=""):
    for k in (u, jk):
        if k:
            config.record_failed(FAILED_FILE, k)


def get_stats():
    applied = set()
    today_cnt = 0
    total = 0
    today_str = datetime.now().strftime("%Y-%m-%d")
    recent_companies = set()
    cutoff_date = datetime.now() - timedelta(days=7)

    if os.path.exists(APPLIED_CSV):
        with open(APPLIED_CSV, 'r', encoding='utf-8', errors='ignore') as f:
            for r in csv.reader(f):
                if len(r) >= 6 and r[5].strip() == 'applied':
                    total += 1
                    u = r[3].strip()
                    applied.add(u)
                    m = re.search(r'jk=([a-zA-Z0-9]+)', u)
                    if m:
                        applied.add(m.group(1))
                    comp_title = f"{r[1].strip().lower()}--{r[2].strip().lower()}"
                    applied.add(comp_title)
                    if r[0].strip().startswith(today_str) and 'indeed.com' in u:
                        today_cnt += 1
                    try:
                        app_date = datetime.strptime(r[0].strip(), "%Y-%m-%d")
                        if app_date >= cutoff_date:
                            c_name = re.sub(r'[^a-z0-9]', '', r[1].strip().lower())
                            if c_name and c_name not in GENERIC_COMPANIES:
                                recent_companies.add(c_name)
                    except Exception:
                        pass
    return applied, today_cnt, total, recent_companies


# One SmartApply step. Fields are answered by __JA.answer (form_answers.ANSWER_JS is prepended at run time).
SMART_APPLY_SOLVER_JS = r"""
(() => {
    const out = (o) => { o.guessed = __JA.guessed; return JSON.stringify(o); };
    try {
        const bodyText = (document.body.innerText || '').toLowerCase();
        const url = window.location.href.toLowerCase();

        const hasCaptcha = bodyText.includes("verify you are human") ||
                           bodyText.includes("i am not a robot") ||
                           bodyText.includes("i'm not a robot") ||
                           Array.from(document.querySelectorAll("iframe")).some(f => {
                               const s = (f.src || "").toLowerCase();
                               return s.includes("recaptcha/api2/bframe") || s.includes("hcaptcha.com/box") || s.includes("challenges.cloudflare.com");
                           });
        if (hasCaptcha) return out({ action: "captcha_skip" });

        if (url.includes('post-apply') || bodyText.includes('your application has been submitted') || bodyText.includes('application submitted')) {
            return out({ action: "submitted" });
        }

        const submitBtn = Array.from(document.querySelectorAll("button, a")).find(b => {
            const t = (b.innerText || '').trim().toLowerCase();
            return (t.includes("submit your application") || t === "submit application" || t === "submit") && b.offsetHeight > 0 && !b.disabled;
        });
        if (submitBtn) {
            submitBtn.scrollIntoView({ behavior: "instant", block: "center" });
            submitBtn.click();
            return out({ action: "clicked_submit" });
        }

        const txt = el => ((el && (el.innerText || el.textContent)) || '').replace(/\s+/g, ' ').trim();
        const labelOf = el => {
            const l = txt(el.labels && el.labels[0]) || (el.getAttribute('aria-label') || '').trim();
            if (l) return l;
            const fs = el.closest('fieldset');
            const lg = fs && fs.querySelector('legend');
            if (lg) return txt(lg);
            for (let p = el.parentElement, i = 0; p && i < 4; p = p.parentElement, i++) {
                const t = txt(p);
                if (t) return t.slice(0, 300);
            }
            return el.placeholder || '';
        };
        const optLabel = r => txt((r.id && document.querySelector('label[for="' + CSS.escape(r.id) + '"]')) || r.closest('label')) || (r.getAttribute('aria-label') || '').trim() || r.value || '';
        // Indeed marks optional questions "(optional)"; everything else is treated as required
        const isReq = (el, q) => el.required || el.getAttribute('aria-required') === 'true' || (!!q && !/optional/i.test(q));
        let needs = null;
        const need = (el, q) => { if (!needs && isReq(el, q)) needs = q || 'unlabelled required field'; };

        const inputs = Array.from(document.querySelectorAll("input, textarea")).filter(i => i.type !== "hidden" && i.type !== "radio" && i.type !== "checkbox" && i.type !== "file" && i.type !== "search" && i.type !== "submit" && i.type !== "button");
        inputs.forEach(inp => {
            if (inp.value && inp.value.trim() !== "") return;
            const q = labelOf(inp);
            const val = __JA.answer(q, [], inp.type === "number" || inp.inputMode === "numeric" ? 'number' : undefined);
            if (val === null) { need(inp, q); return; }
            const nativeSetter = Object.getOwnPropertyDescriptor(
                inp instanceof HTMLTextAreaElement ? window.HTMLTextAreaElement.prototype : window.HTMLInputElement.prototype,
                "value"
            )?.set;
            if (nativeSetter) nativeSetter.call(inp, val);
            else inp.value = val;
            inp.dispatchEvent(new Event('input', { bubbles: true }));
            inp.dispatchEvent(new Event('change', { bubbles: true }));
        });

        const radios = Array.from(document.querySelectorAll("input[type='radio']"));
        const radioGroups = {};
        radios.forEach(r => {
            const name = r.name || 'unnamed';
            if (!radioGroups[name]) radioGroups[name] = [];
            radioGroups[name].push(r);
        });
        Object.values(radioGroups).forEach(group => {
            if (group.some(r => r.checked)) return;
            const labels = group.map(optLabel);
            const fs = group[0].closest('fieldset');
            let q = fs ? (txt(fs.querySelector('legend')) || (fs.getAttribute('aria-label') || '').trim()) : '';
            if (!q) {
                let box = group[0].parentElement;
                while (box && box !== document.body && !group.every(r => box.contains(r))) box = box.parentElement;
                if (box && box !== document.body) {
                    const rest = labels.reduce((t, l) => t.replace(l, ''), txt(box)).trim();
                    q = rest.length > 2 || !box.parentElement ? txt(box) : txt(box.parentElement);
                }
            }
            const a = __JA.answer(q, labels);
            const target = a === null ? null : group[labels.indexOf(a)];
            if (!target) { need(group[0], q); return; }
            target.click();
        });

        const selects = Array.from(document.querySelectorAll("select"));
        selects.forEach(sel => {
            if (sel.value && sel.value !== "" && !sel.value.toLowerCase().includes("select")) return;
            const opts = Array.from(sel.options);
            const q = labelOf(sel);
            const a = __JA.answer(q, opts.map(o => o.text.trim()));
            const opt = a === null ? null : opts.find(o => o.text.trim() === a);
            if (!opt) { need(sel, q); return; }
            sel.value = opt.value;
            sel.dispatchEvent(new Event('change', { bubbles: true }));
        });

        // Checkboxes: tick only when the answer to the label is Yes
        const cbs = Array.from(document.querySelectorAll("input[type='checkbox']:not(:checked)"));
        cbs.forEach(cb => {
            const fs = cb.closest('fieldset');
            const legend = fs ? txt(fs.querySelector('legend')) : '';
            const q = ((legend ? legend + ' ' : '') + optLabel(cb)).trim();
            const a = __JA.answer(q, ["Yes", "No"]);
            if (a === "Yes") cb.click();
            else if (a === null) need(cb, q);
        });

        if (needs) return out({ action: "needs_answer", q: needs });

        const continueBtn = Array.from(document.querySelectorAll("button, a")).find(b => {
            const t = (b.innerText || '').trim().toLowerCase();
            return (t === "continue" || t.includes("continue") || t === "review your application" || t.includes("review your application")) && b.offsetHeight > 0 && !b.disabled;
        });
        if (continueBtn) {
            continueBtn.scrollIntoView({ behavior: "instant", block: "center" });
            continueBtn.click();
            return out({ action: "clicked_continue" });
        }

        return out({ action: "no_action" });
    } catch(e) {
        return out({ action: "error", error: e.message });
    }
})();
"""


def apply_candidate(cand):
    url = cand['url']
    company = cand['company']
    title = cand['title']
    jk = cand['jk']
    sal = cand.get('sal', '')

    print(f"\n==========================================")
    print(f"[INDEED] Applying to: [{company}] {title} (JK: {jk})")
    print(f"Pay: {sal or 'Check JD'} | URL: {url}")
    print(f"==========================================")

    chrome_tab_manager.set_tab_url(TAB_IDX, url)
    time.sleep(3.5)

    check_raw = run_js(r'''(() => {
        const text = (document.body.innerText || '');
        const low = text.toLowerCase();
        const hasCaptcha = low.includes("verify you are human") || low.includes("i am not a robot") ||
            Array.from(document.querySelectorAll("iframe")).some(f => {
                const s = (f.src || "").toLowerCase();
                return s.includes("recaptcha/api2/bframe") || s.includes("hcaptcha.com/box") || s.includes("challenges.cloudflare.com");
            });
        const isApplied = low.includes("applied on indeed") || low.includes("you applied");
        const applyBtn = Array.from(document.querySelectorAll("button, a, [role='button']")).find(b => {
            const t = (b.innerText || '').trim().toLowerCase();
            return (t === "apply now" || t.startsWith("apply now") || t.includes("apply with indeed") || b.id === "indeedApplyButton") && b.offsetHeight > 0;
        });
        const companySiteBtn = Array.from(document.querySelectorAll("button, a")).find(b => {
            const t = (b.innerText || '').trim().toLowerCase();
            return (t.includes("apply on company site") || t.includes("apply on employer site")) && b.offsetHeight > 0;
        });
        const jdEl = document.querySelector('#jobDescriptionText, .jobsearch-JobComponent-description');
        const jd = jdEl ? jdEl.innerText.slice(0, 4000) : text.slice(0, 4000);
        return JSON.stringify({
            hasCaptcha: hasCaptcha,
            isApplied: isApplied,
            hasApplyNow: !!applyBtn,
            hasExternal: !!companySiteBtn,
            jd: jd
        });
    })()''')

    try:
        chk = json.loads(check_raw)
        if isinstance(chk, str):
            chk = json.loads(chk)
    except Exception:
        chk = {}
    if not isinstance(chk, dict) or not chk:
        print("  -> Job page not read (no result); skipping without recording.")
        return False

    if chk.get('hasCaptcha'):
        print("[CAPTCHA] Security check detected on Indeed. Skipping immediately.")
        return False
    if chk.get('isApplied'):
        print("  -> Already applied previously on Indeed.")
        record_failed_job(url, jk)
        return False
    if chk.get('hasExternal') and not chk.get('hasApplyNow'):
        print("  -> External company site redirect. Skipping.")
        record_failed_job(url, jk)
        return False
    if not chk.get('hasApplyNow'):
        print("  -> No direct Apply Now button found (not recorded; may be a slow load).")
        return False

    jd_text = chk.get('jd', '')
    if not jd_text:
        print("  -> Job description empty; not applying unfiltered.")
        return False
    ok, reason = is_valid_fresher_job(title, "", url, body_text=jd_text, company_name=company, salary_str=sal)
    if not ok:
        print(f"  [SKIP-JD] {reason}")
        record_failed_job(url, jk)
        return False

    run_js(r'''(() => {
        const applyBtn = Array.from(document.querySelectorAll("button, a, [role='button']")).find(b => {
            const t = (b.innerText || '').trim().toLowerCase();
            return (t === "apply now" || t.startsWith("apply now") || t.includes("apply with indeed") || b.id === "indeedApplyButton") && b.offsetHeight > 0;
        });
        if (applyBtn) {
            applyBtn.scrollIntoView({ behavior: 'instant', block: 'center' });
            applyBtn.click();
        }
    })()''')
    time.sleep(2.5)

    solver_js = form_answers.ANSWER_JS + SMART_APPLY_SOLVER_JS
    guessed = []
    clicked_submit = False
    try:
        for step in range(1, 9):
            config.begin_submit()  # the step may click Submit; the window is kept open only if it did
            raw_sol = run_js(solver_js)
            try:
                sol = json.loads(raw_sol)
                if isinstance(sol, str):
                    sol = json.loads(sol)
            except Exception:
                sol = {}
            if not isinstance(sol, dict):
                sol = {}
            act = sol.get("action")
            if act != "clicked_submit":
                config.end_submit()
            for g in sol.get("guessed") or []:
                if g not in guessed:
                    guessed.append(g)
            print(f"  [SmartApply Step {step}] {act}")
            if act == "captcha_skip":
                print("  [CAPTCHA] Detected inside SmartApply. Skipping immediately.")
                return False
            elif act == "needs_answer":
                q = sol.get("q", "")
                print(f"  [NEEDS-ANSWER] {q}")
                config.log_application(company, title, url, 98.0, "needs_answer", "indeed_easy_applied", note=q[:500])
                record_failed_job(url, jk)
                return False
            elif act == "submitted":
                break
            elif act == "clicked_submit":
                clicked_submit = True
                time.sleep(3.5)
                break
            elif act == "clicked_continue":
                time.sleep(2.0)
            else:
                time.sleep(1.5)

        if not clicked_submit:
            if act == "submitted":
                print("  -> Page already shows a submitted application (no submit click by us); not logging.")
                record_failed_job(url, jk)
            else:
                print("  -> Submit button never reached; not recorded.")
            return False

        solve_chrome_tab_otp(TAB_IDX, "Indeed")

        verify_raw = run_js(r'''(() => {
            const url = window.location.href.toLowerCase();
            const text = (document.body.innerText || '').toLowerCase();
            const title = (document.title || '').toLowerCase();
            return JSON.stringify({
                confirmed: url.includes('post-apply') || text.includes('your application has been submitted') || text.includes('application submitted') || title.includes('submitted')
            });
        })()''')
        try:
            vinfo = json.loads(verify_raw)
            if isinstance(vinfo, str):
                vinfo = json.loads(vinfo)
        except Exception:
            vinfo = {}
        if not isinstance(vinfo, dict):
            vinfo = {}

        if vinfo.get('confirmed'):
            if config.log_application(company, title, url, 98.0, "applied", "indeed_easy_applied", note="; ".join(guessed)[:500]):
                _, today_cnt, total, _ = get_stats()
                print(f"  >>> SUCCESS: [{company} - {title}] LOGGED! Total: {total} / {TARGET_TOTAL} | Indeed Today: {today_cnt} / {MAX_INDEED_TODAY} <<<")
            return True

        print("  -> Confirmation receipt not detected (not recorded).")
        return False
    finally:
        if clicked_submit:
            config.end_submit()


def main():
    start_ts = time.time()
    applied, today_cnt, total, _ = get_stats()
    print("==================================================")
    print("INDEED STRICT <=48H EASY APPLY RUNNER (Tab 7)")
    print(f"Current Cumulative Applied: {total} / {TARGET_TOTAL}")
    print(f"Indeed Today: {today_cnt} / {MAX_INDEED_TODAY}")
    print("==================================================")

    failed = get_failed_jobs()
    seen = set()
    cooldowns = load_cooldowns()
    now_ts = time.time()
    active_queries = [q for q in QUERIES if now_ts - cooldowns.get(q, 0) > 900]
    if not active_queries:
        print("All Indeed queries are cooling down; exiting.")
        return
    active_queries.sort(key=lambda q: cooldowns.get(q, 0))

    for q in active_queries:
        if time.time() - start_ts > 85:
            print("Reached 85s soft rotation budget for Indeed; exiting cleanly.")
            break
        applied, today_cnt, total, recent_companies = get_stats()
        if today_cnt >= MAX_INDEED_TODAY or total >= TARGET_TOTAL:
            break

        print(f"\nScanning Indeed query: {q}")
        chrome_tab_manager.set_tab_url(TAB_IDX, q)
        time.sleep(4.0)

        cards_raw = run_js(r'''(() => {
            const text = (document.body.innerText || '').toLowerCase();
            if (text.includes('verify you are human') || text.includes('additional verification required')) {
                return JSON.stringify({ captcha: true, cards: [] });
            }
            const nodes = Array.from(document.querySelectorAll('.job_seen_beacon'));
            const seenJk = new Set();
            const cards = [];
            const fakeJks = new Set(['abcdef0123456789', '123456789abcdef0', 'fedcba9876543210', 'f1e2d3c4b5a67890', '789abcdef0123456', '0123456789abcdef']);
            nodes.forEach(n => {
                const a = n.querySelector('a[id^="job_"], h2 a, a[data-jk]');
                let jk = '';
                if (a) {
                    const idJk = (a.id || '').startsWith('job_') ? a.id.slice(4) : '';
                    const hrefJk = (a.href || '').match(/jk=([a-zA-Z0-9]+)/)?.[1] || '';
                    const attrJk = a.getAttribute('data-jk') || '';
                    jk = [idJk, hrefJk, attrJk].find(k => k && !fakeJks.has(k.toLowerCase())) || '';
                }
                if (!jk || seenJk.has(jk)) return;
                seenJk.add(jk);
                const title = (n.querySelector('[id^="jobTitle"], h2.jobTitle, h2 a, a[data-jk]')?.innerText || '').trim();
                const comp = (n.querySelector('[data-testid="company-name"], .companyName')?.innerText || '').trim();
                const sal = (n.querySelector('[data-testid="attribute_snippet_testid"], .salary-snippet-container, .metadata')?.innerText || '').trim();
                const raw = (n.innerText || '').toLowerCase();
                const easyApply = raw.includes('easily apply');
                cards.push({ jk, title, comp, sal, easyApply, url: `https://in.indeed.com/viewjob?jk=${jk}` });
            });
            return JSON.stringify({ captcha: false, cards });
        })()''')

        try:
            data = json.loads(cards_raw)
            if isinstance(data, str):
                data = json.loads(data)
        except Exception:
            data = {}

        if data.get('captcha'):
            print("[CAPTCHA] Security check detected on Indeed search page. Stopping Indeed stage.")
            break

        cards = data.get('cards', [])
        print(f"Found {len(cards)} cards.")
        added_here = 0

        for c in cards:
            if time.time() - start_ts > 85:
                print("Reached 85s soft rotation budget for Indeed; exiting cleanly.")
                return
            applied, today_cnt, total, recent_companies = get_stats()
            if today_cnt >= MAX_INDEED_TODAY or total >= TARGET_TOTAL:
                return

            jk = c.get('jk', '')
            u = c.get('url', '')
            title = c.get('title', '')
            comp = c.get('comp', '')
            sal = c.get('sal', '')

            if not jk or not u or not title or not comp or not c.get('easyApply'):
                continue
            if u in applied or jk in applied or u in failed or jk in failed or jk in seen:
                continue
            seen.add(jk)

            comp_clean = re.sub(r'[^a-z0-9]', '', comp.lower().strip())
            if comp_clean and comp_clean not in GENERIC_COMPANIES and comp_clean in recent_companies:
                continue

            comp_title = f"{comp.lower()}--{title.lower()}"
            if comp_title in applied:
                continue

            ok, reason = is_valid_fresher_job(title, "", u, date_str="Today", company_name=comp, salary_str=sal)
            if not ok:
                continue

            if apply_candidate({'url': u, 'company': comp, 'title': title, 'jk': jk, 'sal': sal}):
                added_here += 1
            time.sleep(1.5)

        if added_here == 0:
            cooldowns[q] = time.time()
            save_cooldowns(cooldowns)


if __name__ == '__main__':
    main()
