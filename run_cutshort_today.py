#!/usr/bin/env python3
import csv
import html
import json
import os
import re
import shutil
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from experience_filter import is_valid_fresher_job
import chrome_tab_manager
import config

APPLIED_CSV = config.APPLIED_CSV
CANONICAL_CSV = config.CANONICAL_CSV
TARGET_TOTAL = config.TARGET_TOTAL
MAX_CUTSHORT_TODAY = 80
TAB_IDX = 2
FAILED_FILE = config.tmp_path('failed_cutshort_jobs.json')
C = config.CANDIDATE

GENERIC_COMPANIES = {'confidential', 'companynameconfidential', 'techstartup', 'companyname', 'clientof', 'hiringfor'}

CATEGORY_SLUGS = [
    'software-development-jobs', 'full-stack-developer-jobs', 'backend-development-jobs',
    'frontend-development-jobs', 'python-jobs', 'react-jobs', 'node-js-jobs',
    'ai-jobs', 'machine-learning-jobs', 'android-development-jobs', 'qa-testing-jobs',
    'devops-jobs', 'data-science-jobs', 'web-development-jobs', 'internship-jobs',
    'fresher-jobs', 'java-jobs', 'typescript-jobs', 'react-native-jobs', 'flutter-jobs',
    'golang-jobs', 'django-jobs', 'fastapi-jobs', 'bangalore-jobs', 'remote-jobs'
]


def run_js(js_code, timeout=25):
    return chrome_tab_manager.run_tab_js(TAB_IDX, js_code, timeout=timeout)


def get_failed_jobs():
    return config.load_failed(FAILED_FILE)


def record_failed_job(u):
    if u:
        config.record_failed(FAILED_FILE, u.rstrip('/'))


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
                    u = r[3].strip().rstrip('/')
                    applied.add(u)
                    comp_title = f"{r[1].strip().lower()}--{r[2].strip().lower()}"
                    applied.add(comp_title)
                    if r[0].strip().startswith(today_str) and ('cutshort' in u or (len(r) >= 7 and 'cutshort' in r[6].lower())):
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


def fetch_slug_candidates(slug):
    out = []
    url = f'https://cutshort.io/jobs/{slug}'
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        html = urllib.request.urlopen(req, timeout=6).read().decode('utf-8', errors='ignore')
        m = re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', html)
        if not m:
            return out
        nd = json.loads(m.group(1))
        jobs = nd.get('props', {}).get('pageProps', {}).get('dehydratedState', {}).get('queries', [{}])[0].get('state', {}).get('data', {}).get('data', {}).get('pageData', {}).get('jobs', [])
        for j in jobs:
            pu = (j.get('publicUrl') or '').rstrip('/')
            if not pu:
                continue
            exp = j.get('expRange') or {}
            emin = exp.get('min', 0) or 0
            emax = exp.get('max', 0) or 0
            if emin > 0 or emax > 2.5:
                continue
            title = j.get('headline', '')
            comp = (j.get('companyDetails') or {}).get('name', '') or j.get('company', '')
            sal = j.get('salaryRangeText', '')
            desc = j.get('sanitizedComment', '') or ''
            ok, _ = is_valid_fresher_job(title, f"{emin}-{emax} yrs", pu, "", desc, comp, sal)
            if ok:
                out.append({'id': j.get('_id', ''), 'url': pu, 'title': title, 'company': comp, 'exp': f"{emin}-{emax} yrs", 'sal': sal})
    except Exception as e:
        print(f"[Cutshort] category '{slug}' scrape failed: {type(e).__name__}: {e}")
    return out


def fetch_authenticated_feed_candidates():
    """Query Cutshort's live authenticated findjobs/q feed on Tab 2 for 0-2 YOE jobs created <=48h."""
    chrome_tab_manager.set_tab_url(TAB_IDX, 'https://cutshort.io/profile/all-jobs', timeout=15)
    time.sleep(3.5)
    run_js('''
    window.__csFeedRes = 'RUNNING';
    (async () => {
      try {
        const results = [];
        const MAX_PAGES = 40;
        for (let start = 1; start <= MAX_PAGES; start += 25) {
          const batch = [];
          for (let p = start; p < start + 25 && p <= MAX_PAGES; p++) {
            batch.push(
              fetch('https://cutshort.io/findjobs/q?page=' + p + '&minexp=0&maxexp=2', {credentials: 'include'})
                .then(r => r.json()).catch(() => ({results: []}))
            );
          }
          const res = await Promise.all(batch);
          let empty = true;
          res.forEach(r => {
            const arr = r.results || [];
            if (arr.length) empty = false;
            results.push(...arr);
          });
          if (empty) break;
        }
        const now = Date.now(), h48 = 48 * 3600 * 1000;
        const seen = new Set();
        const fresh = [];
        for (const x of results) {
          if (!x || !x._id || seen.has(x._id)) continue;
          seen.add(x._id);
          const er = x.expRange || {};
          if ((er.min || 0) > 0 || (er.max || 0) > 2.5) continue;
          const cr = new Date(x.creationDate || 0).getTime();
          if (!cr || (now - cr) > h48) continue;
          fresh.push({
            id: x._id,
            url: (x.publicUrl || '').replace(/\\/+$/, ''),
            title: x.headline || '',
            company: (x.companyDetails && x.companyDetails.name) || x.company || '',
            emin: er.min || 0,
            emax: er.max || 0,
            sal: x.salaryRangeText || '',
            desc: (x.sanitizedComment || '').slice(0, 2500),
            cr: x.creationDate || ''
          });
        }
        window.__csFeedRes = JSON.stringify({scanned: seen.size, fresh});
      } catch (e) {
        window.__csFeedRes = JSON.stringify({err: e.message, fresh: []});
      }
    })();
    ''')
    raw = ''
    for _ in range(35):
        time.sleep(1.0)
        raw = run_js('window.__csFeedRes')
        if raw and raw != 'RUNNING':
            break
    out = []
    try:
        data = json.loads(raw)
        if isinstance(data, str):
            data = json.loads(data)
        print(f"Authenticated findjobs/q scanned {data.get('scanned', 0)} 0-2 YOE jobs; <=48h raw: {len(data.get('fresh', []))}")
        for x in data.get('fresh', []):
            u = x.get('url') or f"https://cutshort.io/profile/all-jobs?jobid={x['id']}"
            title_clean = html.unescape(x['title'] or '')
            comp_clean = html.unescape(x['company'] or '')
            exp_s = f"{x.get('emin', 0)}-{x.get('emax', 0)} yrs"
            ok, _ = is_valid_fresher_job(title_clean, exp_s, u, "Today", x.get('desc', ''), comp_clean, x.get('sal', ''))
            if ok:
                out.append({
                    'id': x['id'],
                    'url': u,
                    'title': title_clean,
                    'company': comp_clean,
                    'exp': exp_s,
                    'sal': x.get('sal', ''),
                    'date': x.get('cr', '')[:10] or 'Today',
                })
    except Exception as e:
        print(f"Auth feed parse warning: {e}")
    return out


def verify_recency_http(cand):
    url = cand['url']
    if cand.get('date'):
        return cand
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        html = urllib.request.urlopen(req, timeout=6).read().decode('utf-8', errors='ignore')
        m = re.search(r'Posted\s+(\d+\s+\w+\s+\d{4}|Today|Yesterday|\d+\s*(?:hours?|days?)\s+ago)', html, re.IGNORECASE)
        if not m:
            return None
        date_str = m.group(1)
        m_dmy = re.match(r'^(\d{1,2})\s+([A-Za-z]{3})\s+(\d{4})$', date_str.strip())
        if m_dmy:
            dt = datetime.strptime(f"{m_dmy.group(1)} {m_dmy.group(2)} {m_dmy.group(3)}", "%d %b %Y").date()
            if (datetime.now().date() - dt).days > 1:  # a bare date 2 days back can be up to ~72h old
                return None
            cand['date'] = date_str
            return cand
        ok, _ = is_valid_fresher_job(cand['title'], cand['exp'], url, date_str, "", cand['company'], cand['sal'])
        if ok:
            cand['date'] = date_str
            return cand
    except Exception:
        pass
    return None


def apply_cutshort_job(cand):
    url = cand['url']
    job_id = cand.get('id', '')
    company = cand['company']
    title = cand['title']

    print(f"\n==========================================")
    print(f"[CUTSHORT] Applying to: [{company}] {title}")
    print(f"Pay: {cand.get('sal')} | Posted: {cand.get('date')} | URL: {url}")
    print(f"==========================================")

    if job_id:
        chrome_tab_manager.set_tab_url(TAB_IDX, f"https://cutshort.io/profile/all-jobs?jobid={job_id}", timeout=15)
        time.sleep(3.5)
    else:
        chrome_tab_manager.set_tab_url(TAB_IDX, url, timeout=15)
        time.sleep(3.5)
        chk_raw = run_js(r'''(() => {
            const text = (document.body.innerText || '');
            const low = text.toLowerCase();
            const hasCaptcha = low.includes('verify you are human') || low.includes('i am not a robot') ||
                Array.from(document.querySelectorAll('iframe')).some(f => {
                    const s = (f.src || '').toLowerCase();
                    return s.includes('recaptcha/api2/bframe') || s.includes('hcaptcha.com/box') || s.includes('challenges.cloudflare.com');
                });
            const btn = Array.from(document.querySelectorAll('button, a')).find(b => b.offsetWidth > 0 && (b.innerText || '').trim() === 'Apply to this job');
            return JSON.stringify({ hasCaptcha, hasApply: !!btn, jd: text.slice(0, 4000) });
        })()''')
        try:
            chk = json.loads(chk_raw)
            if isinstance(chk, str):
                chk = json.loads(chk)
        except Exception:
            chk = {}
        if chk.get('hasCaptcha'):
            print("[CAPTCHA] Security check detected on Cutshort. Skipping.")
            return False
        if not chk.get('hasApply'):
            print("  -> Apply to this job button not found (not recorded; may be a slow load).")
            return False
        run_js(r'''(() => {
            const b = Array.from(document.querySelectorAll('button, a')).find(x => x.offsetWidth > 0 && (x.innerText || '').trim() === 'Apply to this job');
            if (b) b.click();
        })()''')
        time.sleep(3.0)

    # Check JD, CAPTCHA and already-applied status; Apply now is clicked only after the JD filter passes
    pre_raw = run_js(r'''(() => {
        const text = (document.body.innerText || '');
        const low = text.toLowerCase();
        const hasCaptcha = low.includes('verify you are human') || low.includes('i am not a robot');
        if (hasCaptcha) return JSON.stringify({ status: 'CAPTCHA' });
        if (low.includes('no jobs found')) return JSON.stringify({ status: 'NO_JOBS_FOUND' });
        const hasViewConv = Array.from(document.querySelectorAll('button, a')).some(x => x.offsetWidth > 0 && ['view conversation', 'go to conversation'].includes((x.innerText || '').toLowerCase().trim()));
        if (hasViewConv || low.includes('already have an active conversation')) {
            return JSON.stringify({ status: 'ALREADY' });
        }
        const b = Array.from(document.querySelectorAll('button')).find(x => x.offsetWidth > 0 && (x.innerText || '').trim() === 'Apply now');
        return JSON.stringify({ status: b ? 'HAS_APPLY_NOW' : 'NO_BTN', jd: text.slice(0, 4000) });
    })()''')
    try:
        pre = json.loads(pre_raw)
        if isinstance(pre, str):
            pre = json.loads(pre)
    except Exception:
        pre = {}
    if not isinstance(pre, dict):
        pre = {}

    st = pre.get('status', 'ERR')
    if st == 'CAPTCHA':
        print("[CAPTCHA] Security check detected on Cutshort. Skipping.")
        return False
    if st == 'ALREADY':
        print("  -> Already applied previously on Cutshort.")
        record_failed_job(url)
        return False
    if st == 'NO_JOBS_FOUND':
        print("  -> Job no longer listed on Cutshort.")
        record_failed_job(url)
        return False
    if not pre.get('jd'):
        print(f"  -> Job page not read ({st}); skipping without recording.")
        return False
    ok, reason = is_valid_fresher_job(title, cand.get('exp', ''), url, "Today", pre['jd'], company, cand.get('sal', ''))
    if not ok:
        print(f"  [SKIP-JD] {reason}")
        record_failed_job(url)
        return False
    if st != 'HAS_APPLY_NOW':
        print(f"  -> Apply now unavailable ({st}); not recorded.")
        return False

    clicked = run_js(r'''(() => {
        const b = Array.from(document.querySelectorAll('button')).find(x => x.offsetWidth > 0 && (x.innerText || '').trim() === 'Apply now');
        if (!b) return 'NO_BTN';
        b.click();
        return 'CLICKED';
    })()''')
    if clicked != 'CLICKED':
        print(f"  -> Apply now click failed ({clicked or 'no result'}); not recorded.")
        return False

    time.sleep(2.5)

    config.begin_submit()
    try:
        # Check if active conversation notice appeared instead of Send form; otherwise fill & click Send
        send_res = run_js(r'''(() => {
            const low = (document.body.innerText || '').toLowerCase();
            const b = Array.from(document.querySelectorAll('button')).find(x => x.offsetWidth > 0 && (x.innerText || '').trim() === 'Send');
            if (!b) {
                if (low.includes('already have an active conversation') || low.includes('go to conversation')) return 'ALREADY';
                return 'NO_SEND';
            }
            const C = __CANDIDATE_JSON__;
            const tas = Array.from(document.querySelectorAll('textarea')).filter(t => t.offsetWidth > 0);
            tas.forEach(ta => {
                if (!ta.value) {
                    const ns = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value')?.set;
                    const val = C.summary;
                    if (ns) ns.call(ta, val); else ta.value = val;
                    ta.dispatchEvent(new Event('input', {bubbles:true}));
                    ta.dispatchEvent(new Event('change', {bubbles:true}));
                }
            });
            b.click();
            return 'CLICKED_SEND';
        })()'''.replace('__CANDIDATE_JSON__', json.dumps(C)))

        if send_res == 'ALREADY':
            print("  -> Already have active conversation on Cutshort.")
            record_failed_job(url)
            return False
        if send_res != 'CLICKED_SEND':
            print(f"  -> Send button not found ({send_res or 'no result'}); not recorded.")
            return False

        time.sleep(3.5)

        ver_raw = run_js(r'''(() => {
            const t = (document.body.innerText || '').toLowerCase();
            if (t.includes('already have an active conversation')) return JSON.stringify({ already: true });
            const hasViewConv = Array.from(document.querySelectorAll('button, a')).some(x => x.offsetWidth > 0 && ['view conversation', 'go to conversation'].includes((x.innerText || '').toLowerCase().trim()));
            const ok = hasViewConv || t.includes('message sent') || t.includes('application sent');
            return JSON.stringify({ ok });
        })()''')
        try:
            v = json.loads(ver_raw)
            if isinstance(v, str):
                v = json.loads(v)
        except Exception:
            v = {}
        if not isinstance(v, dict):
            v = {}

        if v.get('already'):
            print("  -> Cutshort says there is already an active conversation; not a new application.")
            record_failed_job(url)
            return False

        if v.get('ok'):
            if config.log_application(company, title, url, 98.0, "applied", "cutshort_direct_applied"):
                _, today_cnt, total, _ = get_stats()
                print(f"  >>> SUCCESS: [{company} - {title}] LOGGED! Total: {total} / {TARGET_TOTAL} | Cutshort Today: {today_cnt} / {MAX_CUTSHORT_TODAY} <<<")
            return True

        # Not recorded: if the message did go out, the next run sees "View conversation" and skips it
        print("  -> Cutshort confirmation not detected.")
        return False
    finally:
        config.end_submit()


def main():
    applied, today_cnt, total, recent_companies = get_stats()
    print("==================================================")
    print("CUTSHORT STARTUP DIRECT <=48H RUNNER (Tab 2)")
    print(f"Current Cumulative Applied: {total} / {TARGET_TOTAL}")
    print(f"Cutshort Today: {today_cnt} / {MAX_CUTSHORT_TODAY}")
    print("==================================================")

    if today_cnt >= MAX_CUTSHORT_TODAY or total >= TARGET_TOTAL:
        return

    # 1. Primary authenticated live search feed
    auth_cands = fetch_authenticated_feed_candidates()

    # 2. Supplementary category slug scrape
    with ThreadPoolExecutor(max_workers=10) as ex:
        batches = list(ex.map(fetch_slug_candidates, CATEGORY_SLUGS))

    failed = get_failed_jobs()
    seen = set()
    pre_cands = []
    for c in auth_cands + [item for b in batches for item in b]:
        u = c['url'].rstrip('/')
        if u in seen or u in applied or u in failed:
            continue
        seen.add(u)
        comp_clean = re.sub(r'[^a-z0-9]', '', c['company'].lower().strip())
        if comp_clean and comp_clean not in GENERIC_COMPANIES and comp_clean in recent_companies:
            continue
        if f"{c['company'].strip().lower()}--{c['title'].strip().lower()}" in applied:
            continue
        pre_cands.append(c)

    print(f"Pre-filtered 0-2 YOE Cutshort candidates: {len(pre_cands)}. Checking <=48h dates...")
    with ThreadPoolExecutor(max_workers=10) as ex:
        fresh_cands = [x for x in ex.map(verify_recency_http, pre_cands) if x]

    print(f"Strictly <=48h Cutshort startup candidates: {len(fresh_cands)}")
    for cand in fresh_cands:
        applied, today_cnt, total, recent_companies = get_stats()
        if today_cnt >= MAX_CUTSHORT_TODAY or total >= TARGET_TOTAL:
            break
        comp_clean = re.sub(r'[^a-z0-9]', '', cand['company'].lower().strip())
        if comp_clean and comp_clean not in GENERIC_COMPANIES and comp_clean in recent_companies:
            continue
        apply_cutshort_job(cand)
        time.sleep(1.5)


if __name__ == '__main__':
    main()
