#!/usr/bin/env python3
import subprocess
import json
import time
import re
import csv
import os
from datetime import datetime, timedelta
from experience_filter import is_valid_fresher_job, is_big_famous_company, DOMAIN_BLACKLIST as GLOBAL_DOMAIN_BLACKLIST
from otp_helper import solve_chrome_tab_otp
import chrome_tab_manager
import config

APPLIED_CSV = config.APPLIED_CSV
TARGET_TOTAL = config.TARGET_TOTAL
MAX_FOUNDIT_TODAY = 300
TAB_IDX = 9

STAGE_BUDGET = 70      # orchestrator stage timeout (SIGTERM) for Foundit
MIN_START_LEFT = 45    # don't start a new candidate with less than this left
START_TS = time.time()

def time_left():
    return STAGE_BUDGET - (time.time() - START_TS)

RAW_QUERIES = [
    "software",
    "developer",
    "python",
    "react",
    "fullstack",
    "backend",
    "frontend",
    "ai",
    "qa",
    "node",
    "java",
    "sdet",
    "devops",
    "cloud",
    "android",
    "data analyst",
    "fresher",
    "intern",
]

QUERIES = []
for q in RAW_QUERIES:
    q_enc = q.replace(" ", "+")
    for start in [0, 15]:
        QUERIES.append(f"https://www.foundit.in/srp/results?sort=2&limit=15&query={q_enc}&experienceRanges=0%7E2&quickApplyJobs=true&start={start}")

MNC_BLACKLIST = [
    'google', 'amazon', 'microsoft', 'apple', 'meta', 'cisco',
    'accenture', 'deloitte', 'wipro', 'infosys', 'tcs', 'cognizant', 'capgemini',
    'ey', 'kpmg', 'pwc', 'ibm', 'oracle', 'sap', 'intel', 'nvidia', 'salesforce',
    'hcl', 'tech mahindra', 'ltimindtree', 'mphasis', 'genpact', 'mindtree', 'ntt', 'virtusa',
    'dxc', 'solera', 'jp morgan', 'netapp'
]

SENIOR_BLACKLIST = [
    'senior', 'sr.', 'sr ', 'lead', 'principal', 'staff', 'director', 
    'manager', 'head of', 'architect', 'expert', '3+ year', '4+ year', 
    '5+ year', 'sde 2', 'sde 3', 'sde2', 'sde3', 'sde ii', 'sde iii'
]

DOMAIN_BLACKLIST = [
    'marketing', 'sales', 'growth', 'seo', 'content', 'telecall', 
    'customer success', 'customer support', 'recruiter', 'hr', 
    'mechanical', 'civil', 'designer', 'product manager', 'technical support',
    'non voice', 'voice process', 'bpo', 'telecaller', 'finance',
    'relationship', 'counselor', 'consultant', 'officer', 'executive',
    'insurance', 'loan', 'credit', 'branch', 'pharma', 'pharmacy', 'production',
    'manufacturing', 'chemical', 'biotech', 'civil', 'mechanical', 'electrical', 'telecom'
]

TECH_ALLOWLIST = [
    'software', 'developer', 'sde', 'full stack', 'fullstack', 'mern', 'mean',
    'frontend', 'front end', 'backend', 'back end', 'web', 'android', 'ios', 'flutter',
    'react', 'python', 'java', 'node', 'django', 'golang', 'next.js', 'typescript',
    'artificial intelligence', 'ai', 'generative ai', 'gen ai', 'machine learning', 'ml',
    'data analyst', 'data science', 'data scientist', 'data engineer',
    'qa', 'quality assurance', 'sdet', 'testing', 'test engineer', 'automation',
    'devops', 'cloud', 'aws', 'cyber', 'security', 'blockchain', 'programmer', 'coding', 'engineer'
]

GENERIC_COMPANIES = {'confidential', 'companynameconfidential', 'techstartup', 'companyname', 'clientof', 'hiringfor'}

def get_stats():
    applied = set()
    total = 0
    today_foundit = 0
    today_str = datetime.now().strftime("%Y-%m-%d")
    recent_companies = set()
    cutoff_date = datetime.now() - timedelta(days=7)
    if os.path.exists(APPLIED_CSV):
        with open(APPLIED_CSV, 'r', encoding='utf-8') as f:
            for r in csv.reader(f):
                if len(r) >= 6 and r[5].strip() == 'applied':
                    total += 1
                    u = r[3].strip()
                    applied.add(u)
                    comp_title = f"{r[1].strip().lower()}--{r[2].strip().lower()}"
                    applied.add(comp_title)
                    if r[0].strip().startswith(today_str) and ('foundit' in u or (len(r) > 6 and 'foundit' in r[6].lower())):
                        today_foundit += 1
                    try:
                        app_date = datetime.strptime(r[0].strip(), "%Y-%m-%d")
                        if app_date >= cutoff_date:
                            c_name = re.sub(r'[^a-z0-9]', '', r[1].strip().lower())
                            if c_name and c_name not in GENERIC_COMPANIES:
                                recent_companies.add(c_name)
                    except Exception:
                        pass
    return applied, today_foundit, total, recent_companies

def run_js(js_code):
    return chrome_tab_manager.run_tab_js(TAB_IDX, js_code)

def navigate(url):
    chrome_tab_manager.set_tab_url(TAB_IDX, url)
    time.sleep(2.6)

FAILED_FILE = config.tmp_path('failed_foundit_jobs.json')
COOLDOWN_FILE = config.tmp_path('foundit_query_cooldown.json')

def get_failed_jobs():
    return config.load_failed(FAILED_FILE)

def record_failed_job(val):
    config.record_failed(FAILED_FILE, val)

def load_cooldowns():
    cd = config.load_json(COOLDOWN_FILE, {})
    return cd if isinstance(cd, dict) else {}

def save_cooldowns(cd):
    try:
        with open(COOLDOWN_FILE, 'w') as f: json.dump(cd, f)
    except Exception: pass

# Confirmation evidence: an "Applied" button inside the job pane (not a list card) and a
# success toast/notification anywhere. Compared before vs after the Quick Apply click.
PANE_JS = r"""
const jaEvidence = (pane) => {
    const ev = [];
    const btns = Array.from(pane.querySelectorAll("button, a")).filter(b => b.offsetWidth > 0 && b.offsetHeight > 0);
    if (btns.some(b => /^applied\b/i.test((b.innerText || "").trim()))) ev.push("pane:applied-button");
    Array.from(document.querySelectorAll("[class*=toast], [class*=notification], [class*=alert], [class*=success]"))
        .map(t => (t.innerText || "").trim().toLowerCase())
        .forEach(t => {
            if (t.includes("applied successfully")) ev.push("toast:applied successfully");
            if (t.includes("you have applied")) ev.push("toast:you have applied");
        });
    return Array.from(new Set(ev));
};
"""

def main():
    applied, today_foundit, total, _ = get_stats()
    print("==================================================")
    print("FOUNDIT QUICK APPLY RUNNER (Tab 9)")
    print(f"Current Cumulative Applied: {total} / {TARGET_TOTAL}")
    print(f"Foundit Applied Today: {today_foundit} / {MAX_FOUNDIT_TODAY}")
    print("==================================================")

    failed = get_failed_jobs()
    cooldowns = load_cooldowns()
    now_ts = time.time()
    active_queries = [q for q in QUERIES if now_ts - cooldowns.get(q, 0) > 900]
    if not active_queries:
        active_queries = list(QUERIES)
    active_queries.sort(key=lambda q: cooldowns.get(q, 0))
    skip_start15 = set()

    for query_url in active_queries:
        if time_left() < MIN_START_LEFT:
            print(f"Less than {MIN_START_LEFT}s of the {STAGE_BUDGET}s Foundit stage left; exiting cleanly.")
            break
        if query_url in skip_start15:
            cooldowns[query_url] = time.time()
            save_cooldowns(cooldowns)
            continue
        applied, today_foundit, total, _ = get_stats()
        if today_foundit >= MAX_FOUNDIT_TODAY or total >= TARGET_TOTAL:
            print("Daily cap reached or Target reached!")
            break

        print(f"\nNavigating to: {query_url}")
        navigate(query_url)

        # Dismiss tooltip if present
        run_js('''
        (() => {
            const btn = Array.from(document.querySelectorAll("button, span, div")).find(e => (e.innerText || "").trim().toLowerCase() === "got it!");
            if (btn) btn.click();
        })()
        ''')
        time.sleep(0.5)

        # Scrape cards
        cards_raw = run_js(r'''
        (() => {
            const wrappers = Array.from(document.querySelectorAll(".srpResultCard, .cardContainer, [class*='srpResultCard']"))
                .filter(w => !w.className.includes("noResults") && !w.innerText.toLowerCase().includes("tips for searching"));
            const seen = new Set();
            const out = [];
            wrappers.forEach((w, idx) => {
                const rawTxt = (w.innerText || "").trim();
                if (!rawTxt || seen.has(rawTxt.slice(0, 80))) return;
                seen.add(rawTxt.slice(0, 80));
                let text = rawTxt.split(String.fromCharCode(10)).map(t => t.trim()).filter(Boolean);
                text = text.filter(t => !/^showing\s+\d+/i.test(t) && !/^sorry\s+no/i.test(t) && !/^select\s+all/i.test(t) && !/^\(?\s*upto\s+\d+/i.test(t));
                const dateLine = text.find(t => /posted|days? ago|today|yesterday|hours? ago|just now/i.test(t)) || "";
                const expLine = text.find(t => /\d+\s*-\s*\d+\s*years?|fresher/i.test(t)) || text[2] || "";
                const salLine = text.find(t => /₹|rs\.?|lpa|unpaid|not disclosed/i.test(t)) || "";
                const link = w.querySelector('a[href*="/job/"]') || w.closest('a[href*="/job/"]');
                out.push({
                    idx: idx,
                    url: link ? link.href.split("?")[0] : "",
                    title: text[0] || "",
                    company: text[1] || "",
                    exp: expLine,
                    sal: salLine,
                    loc: text[3] || "",
                    date: dateLine
                });
            });
            return JSON.stringify(out);
        })()
        ''')
        try:
            cards = json.loads(cards_raw)
            if isinstance(cards, str):
                cards = json.loads(cards)
            if not isinstance(cards, list):
                cards = []
        except:
            cards = []

        print(f"Found {len(cards)} cards on page.")
        has_recent = any(re.search(r'\b(today|yesterday|just now|hour|hours|minute|minutes|a day|1 day|2 days)\b', (c.get('date') or ''), re.I) for c in cards if isinstance(c, dict))
        if 'start=0' in query_url and (len(cards) < 14 or not has_recent):
            skip_start15.add(query_url.replace('start=0', 'start=15'))
        added_here = 0

        for c in cards:
            if not isinstance(c, dict):
                continue
            if time_left() < MIN_START_LEFT:
                print(f"Less than {MIN_START_LEFT}s of the {STAGE_BUDGET}s Foundit stage left; exiting cleanly.")
                break
            applied, today_foundit, total, recent_companies = get_stats()
            if today_foundit >= MAX_FOUNDIT_TODAY or total >= TARGET_TOTAL:
                break

            idx = c['idx']
            title = c['title']
            company = c['company']
            exp = c['exp']

            if not title or not company or title.lower().startswith("sorry") or title.lower().startswith("showing") or title.lower().startswith("select all") or "select all" in company.lower():
                continue

            job_url = (c.get('url') or '').rstrip('/')
            if not job_url:
                continue  # no real job link on the card; can't log a verifiable URL
            comp_title = f"{company.strip().lower()}--{title.strip().lower()}"
            if comp_title in applied or comp_title in failed or job_url in applied or job_url in failed:
                continue

            comp_clean = re.sub(r'[^a-z0-9]', '', company.lower().strip())
            if comp_clean and comp_clean not in GENERIC_COMPANIES and comp_clean in recent_companies:
                continue
            t_lower = title.lower()
            c_lower = company.lower()
            e_lower = exp.lower()

            # Disqualify MNC giants & domain blacklist cleanly
            if is_big_famous_company(company)[0] or any(re.search(r'\b' + re.escape(mnc) + r'\b', c_lower) if len(mnc) <= 4 else mnc in c_lower for mnc in MNC_BLACKLIST):
                continue
            # Disqualify senior titles
            if any(sb in t_lower for sb in SENIOR_BLACKLIST):
                continue
            # Disqualify non-IT domains
            all_domain_bad = set(DOMAIN_BLACKLIST) | set(GLOBAL_DOMAIN_BLACKLIST)
            if any(re.search(r'\b' + re.escape(db) + r'\b', t_lower) if len(db) <= 3 else db in t_lower for db in all_domain_bad):
                continue
            if any(re.search(r'\b' + re.escape(db) + r'\b', c_lower) if len(db) <= 3 else db in c_lower for db in all_domain_bad):
                continue
            # Must be tech
            if not any(re.search(r'\b' + re.escape(ta) + r'\b', t_lower) if len(ta) <= 3 else ta in t_lower for ta in TECH_ALLOWLIST):
                continue

            # Strict fresher check (Bottom limit = 0, Upper limit <= 2, Posted <= 48 hours, Not MNC, Not Unpaid)
            is_fresher, reason = is_valid_fresher_job(title, exp_str=exp, url="", date_str=c.get('date', ''), company_name=company, salary_str=c.get('sal', ''))
            if not is_fresher:
                continue

            print(f"\nApplying to: [{company}] {title} (Exp: {exp})")

            # Click card to open right pane
            run_js(f'''
            (() => {{
                const wrappers = Array.from(document.querySelectorAll(".srpResultCard, .cardContainer, [class*='srpResultCard']"))
                    .filter(w => !w.className.includes("noResults") && !w.innerText.toLowerCase().includes("tips for searching"));
                if (wrappers[{idx}]) {{
                    wrappers[{idx}].scrollIntoView({{ behavior: "smooth", block: "center" }});
                    wrappers[{idx}].click();
                }}
            }})()
            ''')
            time.sleep(1.2)

            # Verify JD in right pane for unpaid or >2 YOE
            jd_text = run_js('(() => (document.querySelector(".jdContainer, .jobDescription, [class*=jobDescription]")?.innerText || document.body.innerText || "").slice(0, 4000))()')
            if not jd_text:
                print("  [SKIP] JD text unavailable (JS timeout); not applying unfiltered.")
                continue
            jd_ok, jd_reason = is_valid_fresher_job(title, exp_str=exp, url="", date_str=c.get('date', ''), body_text=jd_text, company_name=company, salary_str=c.get('sal', ''))
            if not jd_ok:
                print(f"  [SKIP-JD] [{company}] {title}: {jd_reason}")
                continue

            # Check for captcha or robot check (ignore invisible analytics aframe)
            has_captcha = run_js('''
            (() => {
                const text = (document.body.innerText || "").toLowerCase();
                const hasInteractiveFrame = Array.from(document.querySelectorAll("iframe")).some(f => {
                    const s = (f.src || "").toLowerCase();
                    return s.includes("recaptcha/api2/bframe") || s.includes("hcaptcha.com/box") || s.includes("challenges.cloudflare.com");
                });
                const hasBlockText = text.includes("i am not a robot") || 
                                     text.includes("verify you are human") || 
                                     text.includes("complete the security check") ||
                                     text.includes("ray id");
                return (hasInteractiveFrame || hasBlockText) ? "CAPTCHA" : "OK";
            })()
            ''')
            if has_captcha == "CAPTCHA":
                print(f"  [CAPTCHA] Robot / Captcha check detected on Foundit. Skipping immediately.")
                continue

            # Click the Quick Apply button inside the job-details pane of THIS job (never a list card's button).
            # The pane is the nearest ancestor of the JD that holds a Quick Apply button and no list card;
            # it is marked so the verification below looks only at it.
            click_js = PANE_JS + """
            (() => {
                document.querySelectorAll("[data-ja-pane]").forEach(e => e.removeAttribute("data-ja-pane"));
                const cards = Array.from(document.querySelectorAll(".srpResultCard, .cardContainer, [class*='srpResultCard']"));
                const isQA = b => b.offsetWidth > 0 && b.offsetHeight > 0 && (b.innerText || "").trim() === "Quick Apply";
                let pane = document.querySelector(".jdContainer, .jobDescription, [class*=jobDescription]");
                while (pane && pane !== document.body && !Array.from(pane.querySelectorAll("button, a")).some(isQA)) pane = pane.parentElement;
                if (!pane || pane === document.body || cards.some(w => pane.contains(w))) return JSON.stringify({ status: "NO_PANE" });
                if (!(pane.innerText || "").toLowerCase().includes(__TITLE__.toLowerCase())) return JSON.stringify({ status: "PANE_OTHER_JOB" });
                pane.setAttribute("data-ja-pane", "1");
                const pre = jaEvidence(pane);
                Array.from(pane.querySelectorAll("button, a")).find(isQA).click();
                return JSON.stringify({ status: "CLICKED", pre: pre });
            })()
            """.replace("__TITLE__", json.dumps(title))

            config.begin_submit()
            try:
                try:
                    click_res = json.loads(run_js(click_js))
                except Exception:
                    click_res = {}

                if click_res.get('status') != "CLICKED":
                    print(f"  -> Quick Apply button not found in the job pane ({click_res.get('status')}).")
                    continue

                time.sleep(2.0)
                solve_chrome_tab_otp(TAB_IDX, "Foundit")
                time.sleep(1.0)

                # Verify submission: only evidence that was not there before the click counts
                try:
                    ver = json.loads(run_js(PANE_JS + """
                    (() => {
                        const pane = document.querySelector("[data-ja-pane]");
                        return JSON.stringify({ ev: pane ? jaEvidence(pane) : [] });
                    })()
                    """))
                except Exception:
                    ver = None
                pre = click_res.get('pre') or []
                new_ev = [e for e in ((ver or {}).get('ev') or []) if e not in pre]

                if new_ev:
                    config.log_application(company, title, job_url, 96.0, "applied", "foundit_quick_applied")
                    applied, today_foundit, total, _ = get_stats()
                    added_here += 1
                    print(f"  >>> SUCCESS: [{company} - {title}] LOGGED in applied.csv ({', '.join(new_ev)})! Total: {total} / {TARGET_TOTAL} | Foundit today: {today_foundit} / {MAX_FOUNDIT_TODAY} <<<")
                else:
                    print("  -> Application confirmation not detected.")
                    if ver is not None:
                        record_failed_job(comp_title)
            finally:
                config.end_submit()

            time.sleep(1.0)

        if added_here == 0 and time_left() >= MIN_START_LEFT:  # don't cool a query whose cards weren't tried
            cooldowns[query_url] = time.time()
            save_cooldowns(cooldowns)

    print("\nFoundit run complete!")

if __name__ == '__main__':
    main()
