#!/usr/bin/env python3
import csv
import json
import os
import re
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from bs4 import BeautifulSoup
from experience_filter import is_valid_fresher_job
from otp_helper import solve_chrome_tab_otp
import chrome_tab_manager
import config
import form_answers

APPLIED_CSV = config.APPLIED_CSV
TARGET_TOTAL = config.TARGET_TOTAL
MAX_INTERNSHALA_TODAY = 80
TAB_IDX = 10
FAILED_FILE = config.tmp_path('failed_internshala_jobs.json')
SOURCE = "internshala_direct_applied"
C = config.CANDIDATE

STAGE_BUDGET = 150     # orchestrator stage timeout (SIGTERM) for Internshala
MIN_START_LEFT = 45    # don't start a new candidate with less than this left
START_TS = time.time()


def time_left():
    return STAGE_BUDGET - (time.time() - START_TS)

GENERIC_COMPANIES = {'confidential', 'companynameconfidential', 'techstartup', 'companyname', 'clientof', 'hiringfor'}

COVER_LETTER = C['cover_letter']

LISTING_URLS = [
    "https://internshala.com/jobs/software-development-jobs/",
    "https://internshala.com/jobs/software-development-jobs/page-2/",
    "https://internshala.com/jobs/fresher-jobs/",
    "https://internshala.com/jobs/fresher-jobs/page-2/",
    "https://internshala.com/jobs/web-development-jobs/",
    "https://internshala.com/jobs/python-django-jobs/",
    "https://internshala.com/jobs/full-stack-development-jobs/",
    "https://internshala.com/internships/software-development-internship/",
    "https://internshala.com/internships/software-development-internship/page-2/",
    "https://internshala.com/internships/web-development-internship/",
    "https://internshala.com/internships/web-development-internship/page-2/",
    "https://internshala.com/internships/python-django-internship/",
    "https://internshala.com/internships/python-django-internship/page-2/",
    "https://internshala.com/internships/full-stack-development-internship/",
    "https://internshala.com/internships/full-stack-development-internship/page-2/",
    "https://internshala.com/internships/backend-development-internship/",
    "https://internshala.com/internships/backend-development-internship/page-2/",
    "https://internshala.com/internships/front-end-development-internship/",
    "https://internshala.com/internships/front-end-development-internship/page-2/",
    "https://internshala.com/internships/node-js-development-internship/",
    "https://internshala.com/internships/java-development-internship/",
    "https://internshala.com/internships/android-app-development-internship/",
    "https://internshala.com/internships/react-native-development-internship/",
    "https://internshala.com/internships/data-science-internship/",
    "https://internshala.com/internships/artificial-intelligence-ai-internship/",
    "https://internshala.com/internships/artificial-intelligence-ai-internship/page-2/",
    "https://internshala.com/internships/machine-learning-internship/",
    "https://internshala.com/internships/mobile-app-development-internship/",
    "https://internshala.com/internships/mobile-app-development-internship/page-2/",
    "https://internshala.com/internships/software-testing-internship/",
    "https://internshala.com/internships/cloud-computing-internship/",
    "https://internshala.com/jobs/react-js-jobs/",
    "https://internshala.com/jobs/node-js-jobs/",
    "https://internshala.com/jobs/backend-development-jobs/",
    "https://internshala.com/jobs/front-end-development-jobs/",
    "https://internshala.com/jobs/software-testing-jobs/",
    "https://internshala.com/jobs/android-app-development-jobs/",
    "https://internshala.com/jobs/machine-learning-jobs/",
    "https://internshala.com/jobs/artificial-intelligence-ai-jobs/",
    "https://internshala.com/jobs/data-science-jobs/",
    "https://internshala.com/jobs/cloud-computing-jobs/",
    "https://internshala.com/internships/generative-ai-internship/",
    "https://internshala.com/internships/devops-internship/",
    "https://internshala.com/internships/cyber-security-internship/",
    "https://internshala.com/internships/flutter-development-internship/",
    "https://internshala.com/internships/computer-science-internship/",
    "https://internshala.com/internships/information-technology-internship/",
    "https://internshala.com/internships/data-analyst-internship/",
    "https://internshala.com/internships/web-developer-internship/",
    "https://internshala.com/internships/javascript-development-internship/",
    "https://internshala.com/internships/react-internship/",
    "https://internshala.com/internships/python-internship/",
    "https://internshala.com/internships/blockchain-development-internship/",
    "https://internshala.com/internships/embedded-systems-internship/",
    "https://internshala.com/internships/ios-app-development-internship/",
    "https://internshala.com/jobs/information-technology-jobs/",
    "https://internshala.com/jobs/cyber-security-jobs/",
    "https://internshala.com/jobs/data-analyst-jobs/",
    "https://internshala.com/jobs/computer-science-jobs/",
    "https://internshala.com/jobs/devops-jobs/",
    "https://internshala.com/jobs/flutter-development-jobs/",
]


def run_js(js_code, timeout=20):
    return chrome_tab_manager.run_tab_js(TAB_IDX, js_code, timeout=timeout)


def navigate(url):
    chrome_tab_manager.set_tab_url(TAB_IDX, url)
    time.sleep(3.5)


def get_failed_jobs():
    return config.load_failed(FAILED_FILE)


def record_failed_job(u):
    config.record_failed(FAILED_FILE, u)


def get_stats():
    applied = set()
    total = 0
    today_cnt = 0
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
                    comp_title = f"{r[1].strip().lower()}--{r[2].strip().lower()}"
                    applied.add(comp_title)
                    if r[0].strip().startswith(today_str) and ('internshala' in u or (len(r) >= 7 and 'internshala' in r[6].lower())):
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


def scrape_cards():
    js = r'''(() => {
        const cards = Array.from(document.querySelectorAll('.individual_internship, .job-tile'));
        const out = [];
        cards.forEach(c => {
            const titleEl = c.querySelector('.job-internship-name, .profile, h3');
            const compEl = c.querySelector('.company-name, .company_name');
            const stipEl = c.querySelector('.stipend, .salary');
            const statusEl = c.querySelector('.status-success, .status-info, .status-inactive, [class*="status"]');
            const expEl = c.querySelector('.experience, [class*="experience"]');
            const linkEl = c.querySelector('a.view_detail_button, a[href*="/internship/detail/"], a[href*="/job/detail/"], .job-title-href');
            let href = linkEl ? linkEl.href : (c.getAttribute('data-href') ? 'https://internshala.com' + c.getAttribute('data-href') : '');
            if (href && href.startsWith('/')) href = 'https://internshala.com' + href;
            const rawComp = compEl ? compEl.innerText.trim() : '';
            const cleanComp = rawComp.split('\n')[0].trim();
            const alreadyApplied = !!c.querySelector('.already_applied_badge, .applied_badge');
            out.push({
                title: titleEl ? titleEl.innerText.trim() : '',
                company: cleanComp,
                stipend: stipEl ? stipEl.innerText.trim() : '',
                exp: expEl ? expEl.innerText.trim() : '',
                posted: statusEl ? statusEl.innerText.trim() : '',
                href: href,
                alreadyApplied: alreadyApplied
            });
        });
        return JSON.stringify(out);
    })()'''
    raw = run_js(js)
    try:
        data = json.loads(raw)
        if isinstance(data, str):
            data = json.loads(data)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def apply_job(item):
    url = item['href'].rstrip('/')
    title = item['title']
    company = item['company']
    stipend = item.get('stipend', '')
    exp = item.get('exp', '')
    posted = item.get('posted', '')

    print(f"\n==========================================")
    print(f"[INTERNSHALA] Applying to: [{company}] {title}")
    print(f"Pay: {stipend or 'Check JD'} | Posted: {posted} | URL: {url}")
    print(f"==========================================")

    navigate(url)

    # Check CAPTCHA, already applied, and full JD text
    inspect_raw = run_js(r'''(() => {
        const text = (document.body.innerText || '');
        const low = text.toLowerCase();
        const hasCaptcha = low.includes('i am not a robot') || low.includes('verify you are human') ||
            Array.from(document.querySelectorAll('iframe')).some(f => {
                const s = (f.src || '').toLowerCase();
                return s.includes('recaptcha/api2/bframe') || s.includes('hcaptcha.com/box') || s.includes('challenges.cloudflare.com');
            });
        // Already applied to THIS job: no Apply button on the page, and the page says so
        // (a bare "already applied" can be a badge on a similar-jobs card).
        const hasApplyBtn = !!document.querySelector('#apply_now_button, .top_apply_now_cta, .apply_now_button');
        const appliedEl = Array.from(document.querySelectorAll('button, a, span, div')).some(e => (e.innerText || '').trim().toLowerCase() === 'already applied');
        const alreadyApplied = !hasApplyBtn && (low.includes('you have already applied') || appliedEl);
        return JSON.stringify({
            hasCaptcha: hasCaptcha,
            alreadyApplied: alreadyApplied,
            jd: text.slice(0, 4500)
        });
    })()''')
    try:
        info = json.loads(inspect_raw)
        if isinstance(info, str):
            info = json.loads(info)
    except Exception:
        info = {}

    if info.get('hasCaptcha'):
        print("[CAPTCHA] Security check detected on Internshala. Skipping.")
        return False
    if info.get('alreadyApplied'):
        # Not in applied.csv (main() filters those): it was submitted earlier but never logged.
        print("  -> Already applied on Internshala but not in applied.csv; logging it as applied.")
        config.log_application(company, title, url, 96.0, "applied", SOURCE, note="already applied on site (earlier submission was not logged)")
        return False

    jd_text = info.get('jd', '')
    if not jd_text:
        print("  [SKIP] JD text unavailable (page/JS timeout); not applying unfiltered.")
        return False
    ok, reason = is_valid_fresher_job(title, exp_str=exp, url=url, date_str=posted, body_text=jd_text, company_name=company, salary_str=stipend)
    if not ok:
        print(f"  [SKIP-JD] {reason}")
        record_failed_job(url)
        return False

    # Click Apply Now
    clicked = run_js(r'''(() => {
        const btn = document.querySelector('#apply_now_button, .top_apply_now_cta, .apply_now_button') ||
                    Array.from(document.querySelectorAll('a, button')).find(x => (x.innerText || '').toLowerCase().trim() === 'apply now' && x.offsetWidth > 0);
        if (btn) { btn.click(); return 'CLICKED'; }
        return 'NO_BTN';
    })()''')
    if clicked != 'CLICKED':
        print("  -> Apply Now button not found.")
        return False
    time.sleep(2.5)

    curr_url = run_js('window.location.href')
    if 'resume' in curr_url.lower():
        run_js('(() => { const b = document.querySelector(".proceed-btn, #proceed_btn, button.btn-primary"); if (b) b.click(); })()')
        time.sleep(2.5)

    # Check if external redirect or login prompt
    curr_url = run_js('window.location.href')
    if not curr_url:
        print("  -> Could not read the page URL (JS timeout). Skipping.")
        return False
    if 'internshala.com' not in curr_url.lower():
        print(f"  -> Redirected to external URL ({curr_url[:60]}). Skipping.")
        record_failed_job(url)
        return False

    # Fill Internshala application modal/form from config facts (__JA.answer), then submit.
    # Returns {action: 'SUBMITTED_CLICKED'|'NO_SUBMIT'|'needs_answer', q, guessed, pre}.
    fill_js = form_answers.ANSWER_JS + r'''(() => {
        const COVER = __COVER__;
        const evidence = () => {
            const text = (document.body.innerText || '').toLowerCase();
            const ev = ['application submitted successfully', 'your application has been submitted', 'applied successfully'].filter(p => text.includes(p));
            if (document.querySelector('#application_submitted_modal, .application_submitted')) ev.push('el:application_submitted');
            return ev;
        };
        const visible = el => el.offsetWidth > 0 || el.offsetHeight > 0;
        const labelOf = el => {
            const l = (el.id && document.querySelector('label[for="' + CSS.escape(el.id) + '"]')) || el.closest('label');
            return ((l && l.innerText) || el.getAttribute('aria-label') || el.value || '').trim();
        };
        // Question text: the input's own label, else the nearest ancestor holding the whole group
        // and some text besides the option labels.
        const questionOf = (g, optLabels) => {
            g = [].concat(g);
            const el = g[0];
            if (!optLabels) {
                const own = (el.id && document.querySelector('label[for="' + CSS.escape(el.id) + '"]')?.innerText) || el.closest('label')?.innerText || el.getAttribute('aria-label') || el.placeholder || '';
                if (own.trim()) return own.replace(/\s+/g, ' ').trim().slice(0, 400);
            }
            const strip = t => { (optLabels || []).forEach(o => { if (o) t = t.split(o).join(' '); }); return t.replace(/\s+/g, ' ').trim(); };
            let b = el.parentElement;
            while (b && b !== document.body && (!g.every(i => b.contains(i)) || !strip(b.innerText || ''))) b = b.parentElement;
            return b ? strip(b.innerText || '').slice(0, 400) : '';
        };
        const required = (el, q) => el.required || el.getAttribute('aria-required') === 'true' || q.includes('*');
        const setVal = (el, val, proto) => {
            const nativeSetter = Object.getOwnPropertyDescriptor(proto, 'value')?.set;
            if (nativeSetter) nativeSetter.call(el, val); else el.value = val;
            el.dispatchEvent(new Event('input', { bubbles: true }));
            el.dispatchEvent(new Event('change', { bubbles: true }));
        };
        const needs = q => JSON.stringify({ action: 'needs_answer', q: q, guessed: __JA.guessed });

        const sub = document.querySelector('#submit, input[type="submit"]') ||
                    Array.from(document.querySelectorAll('button')).find(x => ['submit', 'submit application'].includes((x.innerText || '').toLowerCase().trim()) && x.offsetWidth > 0);
        const root = (sub && sub.closest('form')) || document;

        // Radios and checkbox groups: one question per input name; pick the option whose own label is the answer
        const groups = {};
        Array.from(root.querySelectorAll('input[type="radio"], input[type="checkbox"]')).forEach(i => {
            const k = i.type + ':' + (i.name || i.id);
            (groups[k] = groups[k] || []).push(i);
        });
        for (const k of Object.keys(groups)) {
            const g = groups[k];
            if (g.some(i => i.checked)) continue;   // already answered
            const labels = g.map(labelOf);
            let target = null, q;
            if (g.length === 1 && g[0].type === 'checkbox') {
                q = questionOf(g[0]);
                if (__JA.answer(q, ['Yes', 'No']) === 'Yes') target = g[0];
            } else {
                q = questionOf(g, labels);
                const ans = __JA.answer(q, labels);
                if (ans === null) { if (required(g[0], q)) return needs(q); continue; }
                target = g[labels.indexOf(ans)] || null;
            }
            if (target && !target.checked) target.click();
        }

        // Textareas: the cover letter / "why should you be hired" box gets the cover letter, others __JA
        for (const t of Array.from(root.querySelectorAll('textarea'))) {
            if (t.value && t.value.trim().length) continue;
            const q = questionOf(t);
            const val = /cover letter|why should (you|we) be hired|why should we hire/i.test(q) ? COVER : __JA.answer(q, []);
            if (val === null) { if (required(t, q)) return needs(q); continue; }
            setVal(t, val, window.HTMLTextAreaElement.prototype);
        }

        for (const inp of Array.from(root.querySelectorAll('input[type="text"], input[type="number"]'))) {
            if (!visible(inp) || (inp.value && inp.value.trim() !== '')) continue;
            const q = questionOf(inp);
            const val = __JA.answer(q, [], inp.type === 'number' ? 'number' : undefined);
            if (val === null) { if (required(inp, q)) return needs(q); continue; }
            setVal(inp, val, window.HTMLInputElement.prototype);
        }

        if (sub) {
            const pre = evidence();
            sub.click();
            return JSON.stringify({ action: 'SUBMITTED_CLICKED', guessed: __JA.guessed, pre: pre });
        }
        return JSON.stringify({ action: 'NO_SUBMIT', guessed: __JA.guessed });
    })()'''.replace('__COVER__', json.dumps(COVER_LETTER))

    config.begin_submit()
    try:
        try:
            fres = json.loads(run_js(fill_js))
        except Exception:
            fres = {}
        action = fres.get('action')
        guessed = fres.get('guessed') or []
        if action == 'needs_answer':
            q = fres.get('q', '')
            print(f"  -> Required question has no truthful answer in config: {q[:100]!r}. Not submitting.")
            config.log_application(company, title, url, 96.0, "needs_answer", SOURCE, note=q)
            record_failed_job(url)
            return False
        if action != 'SUBMITTED_CLICKED':
            print(f"  -> Form could not find submit button ({action}).")
            if action == 'NO_SUBMIT':
                record_failed_job(url)
            return False

        time.sleep(3.5)
        solve_chrome_tab_otp(TAB_IDX, "Internshala")

        ver_raw = run_js(r'''(() => {
            const text = (document.body.innerText || '').toLowerCase();
            const ev = ['application submitted successfully', 'your application has been submitted', 'applied successfully'].filter(p => text.includes(p));
            if (document.querySelector('#application_submitted_modal, .application_submitted')) ev.push('el:application_submitted');
            return JSON.stringify({ ev: ev, snippet: text.slice(0, 150).replace(/\s+/g, ' ') });
        })()''')
        try:
            vdict = json.loads(ver_raw)
            if isinstance(vdict, str):
                vdict = json.loads(vdict)
        except Exception:
            vdict = {}

        pre = fres.get('pre') or []
        new_ev = [e for e in (vdict.get('ev') or []) if e not in pre]
        if new_ev:
            config.log_application(company, title, url, 96.0, "applied", SOURCE, note="; ".join(guessed)[:500])
            _, today_cnt, total, _ = get_stats()
            print(f"  >>> SUCCESS: [{company} - {title}] LOGGED! Total: {total} / {TARGET_TOTAL} | Internshala Today: {today_cnt} / {MAX_INTERNSHALA_TODAY} <<<")
            return True

        print(f"  -> Confirmation not verified ({vdict.get('snippet', '')[:100]}).")
        if ver_raw:
            record_failed_job(url)
        return False
    finally:
        config.end_submit()


QUERY_COOLDOWN_FILE = config.tmp_path('internshala_query_cooldown.json')

def load_query_cooldown():
    cd = config.load_json(QUERY_COOLDOWN_FILE, {})
    return cd if isinstance(cd, dict) else {}

def save_query_cooldown(cd):
    try:
        with open(QUERY_COOLDOWN_FILE, 'w') as f:
            json.dump(cd, f)
    except Exception:
        pass

def fetch_listing_cards_http(l_url):
    """Fast concurrent HTTP scraper for Internshala listing pages (~0.25s/page)."""
    try:
        req = urllib.request.Request(l_url, headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"})
        html = urllib.request.urlopen(req, timeout=8).read().decode("utf-8", "ignore")
        soup = BeautifulSoup(html, "html.parser")
        cards = []
        for c in soup.select(".individual_internship, .job-tile"):
            title_el = c.select_one(".job-internship-name, .profile, .job-title-href, h3")
            comp_el = c.select_one(".company-name, .company_name")
            stip_el = c.select_one(".stipend, .salary")
            status_el = c.select_one('.status-success, .status-info, .status-inactive, [class*="status"]')
            exp_el = c.select_one('.experience, [class*="experience"]')
            link_el = c.select_one('a.view_detail_button, a[href*="/internship/detail/"], a[href*="/job/detail/"], .job-title-href')
            href = (link_el.get("href") if link_el else "") or (c.get("data-href") or "")
            if href.startswith("/"):
                href = "https://internshala.com" + href
            raw_comp = comp_el.get_text("\n", strip=True) if comp_el else ""
            clean_comp = re.sub(r'\s*Actively hiring.*$', '', raw_comp.split("\n")[0], flags=re.I).strip()
            cards.append({
                "title": title_el.get_text(" ", strip=True) if title_el else "",
                "company": clean_comp,
                "stipend": stip_el.get_text(" ", strip=True) if stip_el else "",
                "exp": exp_el.get_text(" ", strip=True) if exp_el else "",
                "posted": status_el.get_text(" ", strip=True) if status_el else "",
                "href": href.split("?")[0],
                "alreadyApplied": bool(c.select_one(".already_applied_badge, .applied_badge"))
            })
        return l_url, cards, True
    except Exception:
        return l_url, [], False


def main():
    applied, today_cnt, total, _ = get_stats()
    print("==================================================")
    print("INTERNSHALA STRICT <=48H PAID RUNNER (Tab 10)")
    print(f"Current Cumulative Applied: {total} / {TARGET_TOTAL}")
    print(f"Internshala Today: {today_cnt} / {MAX_INTERNSHALA_TODAY}")
    print("==================================================")

    failed = get_failed_jobs()
    seen = set()
    cooldowns = load_query_cooldown()
    now_ts = time.time()
    active_urls = [u for u in LISTING_URLS if now_ts - cooldowns.get(u, 0) > 900]
    if not active_urls:
        active_urls = list(LISTING_URLS)
    active_urls.sort(key=lambda u: cooldowns.get(u, 0))
    batch_urls = active_urls
    print(f"Concurrent pre-scanning {len(batch_urls)} / {len(LISTING_URLS)} Internshala listings...")

    prefetched = []
    with ThreadPoolExecutor(max_workers=12) as ex:
        prefetched = list(ex.map(fetch_listing_cards_http, batch_urls))

    for l_url, cards, http_ok in prefetched:
        applied, today_cnt, total, recent_companies = get_stats()
        if today_cnt >= MAX_INTERNSHALA_TODAY or total >= TARGET_TOTAL:
            break

        if time_left() < MIN_START_LEFT:
            print(f"Less than {MIN_START_LEFT}s of the {STAGE_BUDGET}s Internshala stage left; exiting cleanly.")
            break

        if not http_ok:
            print(f"\nScanning listing (Chrome fallback): {l_url}")
            navigate(l_url)
            cards = scrape_cards()

        qualifying = []
        for c in cards:
            href = (c.get('href') or '').rstrip('/')
            title = c.get('title', '')
            company = c.get('company', '')
            posted = c.get('posted', '')
            stipend = c.get('stipend', '')
            exp = c.get('exp', '')
            if not href or not title or not company or c.get('alreadyApplied'):
                continue
            if href in applied or href in failed or href in seen:
                continue
            seen.add(href)
            if not posted:
                continue
            comp_clean = re.sub(r'[^a-z0-9]', '', company.lower().strip())
            if comp_clean and comp_clean not in GENERIC_COMPANIES and comp_clean in recent_companies:
                continue
            comp_title = f"{company.strip().lower()}--{title.strip().lower()}"
            if comp_title in applied:
                continue
            ok, reason = is_valid_fresher_job(title, exp_str=exp, url=href, date_str=posted, company_name=company, salary_str=stipend)
            if ok:
                qualifying.append(c)

        added_here = 0
        for c in qualifying:
            if time_left() < MIN_START_LEFT:
                print(f"Less than {MIN_START_LEFT}s of the {STAGE_BUDGET}s Internshala stage left; exiting cleanly.")
                return
            applied, today_cnt, total, recent_companies = get_stats()
            if today_cnt >= MAX_INTERNSHALA_TODAY or total >= TARGET_TOTAL:
                return
            # Re-check the 7-day company rule: an earlier job in this list may have been from the same company.
            # (get_stats re-reads applied.csv, and recent_companies is also updated in memory after each apply.)
            comp_clean = re.sub(r'[^a-z0-9]', '', c.get('company', '').lower().strip())
            if comp_clean and comp_clean not in GENERIC_COMPANIES and comp_clean in recent_companies:
                print(f"[SKIP-7DAY-COMPANY-LIMIT] Already applied to '{c.get('company')}' in past 7 days.")
                continue
            if (c.get('href') or '').rstrip('/') in applied:
                continue
            if apply_job(c):
                added_here += 1
                if comp_clean:
                    recent_companies.add(comp_clean)
            time.sleep(1.2)

        if added_here == 0 and time_left() >= MIN_START_LEFT:
            cooldowns[l_url] = time.time()
            save_query_cooldown(cooldowns)


if __name__ == '__main__':
    main()
