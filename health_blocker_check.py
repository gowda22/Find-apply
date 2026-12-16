#!/usr/bin/env python3
"""30-minute blockage & health checker with automatic remediation for Find-apply."""
import argparse
import csv
import json
import os
import py_compile
import subprocess
import sys
import time
from datetime import datetime

import config
import watchdog_1hr

HEALTH_LOG = config.tmp_path("blocker_health_history.json")

PORTAL_TABS = [
    ("LinkedIn", 1, "https://www.linkedin.com/login"),
    ("Cutshort", 2, "https://cutshort.io/"),
    ("Wellfound", 3, "https://wellfound.com/login"),
    ("Unstop", 5, "https://unstop.com/auth/login"),
    ("Indeed", 7, "https://secure.indeed.com/auth"),
    ("Naukri", 8, "https://www.naukri.com/nlogin/login"),
    ("Foundit", 9, "https://www.foundit.in/rio/login"),
    ("Internshala", 10, "https://internshala.com/login/user"),
]


def _check_dependencies(auto_fix=True):
    missing = []
    for mod in ("requests", "bs4", "websocket", "psutil"):
        try:
            __import__(mod)
        except ImportError:
            missing.append(mod)
    if missing and auto_fix:
        req = config.script_path("requirements.txt")
        try:
            subprocess.run(
                [sys.executable, "-m", "pip", "install", "-r", req],
                check=True,
                capture_output=True,
                text=True,
                timeout=120,
            )
            return True, f"Installed missing packages: {', '.join(missing)}"
        except Exception as e:
            return False, f"Failed installing {missing}: {e}"
    return (not missing), ("OK" if not missing else f"Missing: {', '.join(missing)}")


def _check_config_and_resume():
    blockers = []
    if not os.path.exists(config.CONFIG_PATH):
        blockers.append("config.json is missing")
    else:
        c = config.CANDIDATE
        if c.get("first_name", "").startswith("Your") or c.get("email") == "you@example.com":
            blockers.append("config.json still contains placeholder candidate details")
        if not config.AUTOMATION.get("skills"):
            blockers.append("automation.skills is empty in config.json")
    from form_answers import any_resume_exists
    if not any_resume_exists():
        blockers.append(f"No non-empty resume PDF found at {config.RESUME_PATH}")
    return blockers


def _repair_runtime_json(auto_fix=True):
    fixed = []
    corrupted = []
    os.makedirs(config.TMP_DIR, exist_ok=True)
    for fname in os.listdir(config.TMP_DIR):
        if not fname.endswith(".json"):
            continue
        fpath = os.path.join(config.TMP_DIR, fname)
        try:
            with open(fpath, "r", encoding="utf-8") as f:
                json.load(f)
        except Exception:
            corrupted.append(fname)
            if auto_fix:
                default_val = [] if ("queue" in fname or "tabs" in fname or "history" in fname) else {}
                config.write_json_atomic(fpath, default_val)
                fixed.append(fname)
    if os.path.exists(config.LINKEDIN_PAUSE_FILE):
        try:
            with open(config.LINKEDIN_PAUSE_FILE, "r", encoding="utf-8") as f:
                until = float(f.read().strip())
            if time.time() >= until and auto_fix:
                os.remove(config.LINKEDIN_PAUSE_FILE)
                fixed.append("removed expired .linkedin_pause_until")
        except Exception:
            if auto_fix:
                os.remove(config.LINKEDIN_PAUSE_FILE)
                fixed.append("removed invalid .linkedin_pause_until")
    return corrupted, fixed


def _check_scripts_and_filters():
    errors = []
    for fname in os.listdir(config.BASE_DIR):
        if fname.endswith(".py"):
            try:
                py_compile.compile(os.path.join(config.BASE_DIR, fname), doraise=True)
            except Exception as e:
                errors.append(f"{fname}: {e}")
    test_script = config.script_path("test_filters.py")
    if os.path.exists(test_script):
        res = subprocess.run([sys.executable, test_script], cwd=config.BASE_DIR, capture_output=True, text=True, timeout=30)
        if res.returncode != 0:
            errors.append(f"test_filters.py failed: {(res.stderr or res.stdout).strip()[:200]}")
    return errors


def _check_chrome_and_portals(auto_fix=True):
    import chrome_tab_manager as ctm

    wid = ctm.get_job_window_id()
    if not wid:
        return False, [], ["Chrome CDP failed to start or connect"]

    js_ok = ctm.run_tab_js(4, "1 + 1", timeout=15) == "2"
    if not js_ok and auto_fix:
        time.sleep(2.5)
        js_ok = ctm.run_tab_js(4, "1 + 1", timeout=15) == "2"
    if not js_ok and auto_fix:
        # Reset tab mapping once and re-verify
        tabs_file = config.tmp_path("chrome_cdp_tabs.json")
        if os.path.exists(tabs_file):
            os.remove(tabs_file)
        wid = ctm.get_job_window_id()
        js_ok = ctm.run_tab_js(4, "1 + 1", timeout=15) == "2"

    auth_needed = []
    if not js_ok:
        return False, auth_needed, ["Chrome CDP JS evaluation failed on Tab 4"]

    portal_checks = {
        "LinkedIn": """(() => {
            const u = location.href.toLowerCase();
            if (!u.includes('linkedin.com')) return 'WRONG_TAB';
            const t = (document.body?.innerText || '').toLowerCase();
            if (u.includes('/login') || u.includes('/authwall') || u.includes('/checkpoint')) return 'LOGIN';
            if (document.querySelector('a[href*="/login"], button[data-tracking-control-name*="sign-in"]') && !document.querySelector('img.global-nav__me-photo, .global-nav__me')) return 'LOGIN';
            if (t.includes('verify you are human') || t.includes('security verification')) return 'CAPTCHA';
            return 'OK';
        })()""",
        "Cutshort": """(() => {
            const u = location.href.toLowerCase();
            if (!u.includes('cutshort.io')) return 'WRONG_TAB';
            if (u.includes('/login')) return 'LOGIN';
            const btn = Array.from(document.querySelectorAll('a,button')).find(el => /^(candidate login|login|sign in)$/i.test((el.innerText||'').trim()));
            return btn ? 'LOGIN' : 'OK';
        })()""",
        "Wellfound": """(() => {
            const u = location.href.toLowerCase();
            if (!u.includes('wellfound.com')) return 'WRONG_TAB';
            const t = (document.body?.innerText || '').toLowerCase();
            if (u.includes('/login')) return 'LOGIN';
            if (t.includes('verify you are human') || t.includes('just a moment')) return 'CAPTCHA';
            const btn = Array.from(document.querySelectorAll('a,button')).find(el => /^(log in|sign in)$/i.test((el.innerText||'').trim()));
            return btn ? 'LOGIN' : 'OK';
        })()""",
        "Unstop": """(() => {
            const u = location.href.toLowerCase();
            if (!u.includes('unstop.com')) return 'WRONG_TAB';
            if (u.includes('/auth/login') || u.includes('/login')) return 'LOGIN';
            const btn = Array.from(document.querySelectorAll('header a, header button, header span, nav a, nav button, nav span')).find(el => /^(login|sign in)$/i.test((el.innerText||'').trim()));
            return btn ? 'LOGIN' : 'OK';
        })()""",
        "Indeed": """(() => {
            const u = location.href.toLowerCase();
            if (!u.includes('indeed.com')) return 'WRONG_TAB';
            const t = (document.body?.innerText || '').toLowerCase();
            if (u.includes('secure.indeed.com/auth') || u.includes('/login')) return 'LOGIN';
            if (t.includes('verify you are human') || t.includes('additional verification required')) return 'CAPTCHA';
            const btn = Array.from(document.querySelectorAll('a,button')).find(el => /^sign in$/i.test((el.innerText||'').trim()));
            return btn ? 'LOGIN' : 'OK';
        })()""",
        "Naukri": """(() => {
            const u = location.href.toLowerCase();
            if (!u.includes('naukri.com')) return 'SHARED_TAB';
            if (u.includes('nlogin') || u.includes('/login')) return 'LOGIN';
            const btn = document.querySelector('#login_Layer, a[title*="Jobseeker Login" i]');
            return btn ? 'LOGIN' : 'OK';
        })()""",
        "Foundit": """(() => {
            const u = location.href.toLowerCase();
            if (!u.includes('foundit.in')) return 'WRONG_TAB';
            if (u.includes('/login')) return 'LOGIN';
            const btn = Array.from(document.querySelectorAll('a,button')).find(el => /^(login|sign in)$/i.test((el.innerText||'').trim()));
            return btn ? 'LOGIN' : 'OK';
        })()""",
        "Internshala": """(() => {
            const u = location.href.toLowerCase();
            if (!u.includes('internshala.com')) return 'WRONG_TAB';
            if (u.includes('/login')) return 'LOGIN';
            const btn = Array.from(document.querySelectorAll('a,button')).find(el => /^(login|login with google|sign in)$/i.test((el.innerText||'').trim()));
            return btn ? 'LOGIN' : 'OK';
        })()""",
    }

    for name, tab_idx, login_url in PORTAL_TABS:
        title, url = ctm.get_tab_info(tab_idx)
        if not url or url == "about:blank":
            if auto_fix:
                ctm.set_tab_url(tab_idx, ctm.INITIAL_URLS[tab_idx - 1])
                time.sleep(2.5)
                status = ctm.run_tab_js(tab_idx, portal_checks[name], timeout=15) or "TAB_BLANK"
            else:
                status = "TAB_BLANK"
            if status in ("LOGIN", "CAPTCHA", "TIMEOUT", "TAB_BLANK", "WRONG_TAB"):
                auth_needed.append((name, tab_idx, login_url, status))
            continue
        status = ctm.run_tab_js(tab_idx, portal_checks[name], timeout=15) or "TIMEOUT"
        if status == "TIMEOUT":
            status = ctm.run_tab_js(tab_idx, portal_checks[name], timeout=18) or "TIMEOUT"
        if status == "WRONG_TAB" and auto_fix:
            ctm.set_tab_url(tab_idx, ctm.INITIAL_URLS[tab_idx - 1])
            time.sleep(2.5)
            status = ctm.run_tab_js(tab_idx, portal_checks[name], timeout=15) or "TIMEOUT"
        if status in ("LOGIN", "CAPTCHA", "TIMEOUT", "WRONG_TAB"):
            auth_needed.append((name, tab_idx, login_url, status))

    return True, auth_needed, []


def _applied_summary():
    today = datetime.now().strftime("%Y-%m-%d")
    applied_total = 0
    applied_today = 0
    needs_manual = 0
    needs_answer = 0
    if os.path.exists(config.APPLIED_CSV):
        with open(config.APPLIED_CSV, "r", encoding="utf-8", errors="ignore") as f:
            for r in csv.reader(f):
                if len(r) < 6:
                    continue
                st = r[5].strip()
                if st == "applied":
                    applied_total += 1
                    if r[0].startswith(today):
                        applied_today += 1
                elif st == "needs_manual":
                    needs_manual += 1
                elif st == "needs_answer":
                    needs_answer += 1
    return {
        "applied_total": applied_total,
        "applied_today": applied_today,
        "needs_manual": needs_manual,
        "needs_answer": needs_answer,
    }


def main():
    parser = argparse.ArgumentParser(description="Find-apply blockage & health checker")
    parser.add_argument("--no-fix", action="store_true", help="Report blockers without auto-fixing")
    parser.add_argument("--auto-restart", action="store_true", help="Restart orchestrator if down and ready")
    parser.add_argument("--harvest", action="store_true", help="Refresh Ashby/Greenhouse/Lever/Workable queues if missing/stale")
    parser.add_argument("--open-logins", action="store_true", help="Open login pages in unauthenticated portal tabs and bring Chrome forward")
    args = parser.parse_args()
    auto_fix = not args.no_fix

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    fixes_applied = []
    blockers = []

    dep_ok, dep_msg = _check_dependencies(auto_fix=auto_fix)
    if not dep_ok:
        blockers.append(dep_msg)
    elif dep_msg != "OK":
        fixes_applied.append(dep_msg)

    blockers.extend(_check_config_and_resume())

    corrupted, rt_fixed = _repair_runtime_json(auto_fix=auto_fix)
    fixes_applied.extend(f"Repaired runtime state: {x}" for x in rt_fixed)
    if corrupted and not auto_fix:
        blockers.append(f"Corrupted runtime JSONs: {', '.join(corrupted)}")

    script_errors = _check_scripts_and_filters()
    blockers.extend(script_errors)

    chrome_ok, auth_needed, chrome_errors = _check_chrome_and_portals(auto_fix=auto_fix)
    blockers.extend(chrome_errors)

    if args.open_logins and chrome_ok:
        import chrome_tab_manager as ctm
        for name, tab_idx, login_url, state in auth_needed:
            ctm.set_tab_url(tab_idx, login_url)
        try:
            t1 = ctm._cdp_target_for_tab(1)
            if t1 and t1.get("webSocketDebuggerUrl"):
                ctm._cdp_send(t1["webSocketDebuggerUrl"], "Page.bringToFront")
        except Exception:
            pass
        if auth_needed:
            fixes_applied.append(f"Opened login pages in dedicated Chrome for {len(auth_needed)} portal(s)")

    # Check ATS harvester queues (only run full harvest synchronously when --harvest is passed)
    queue_files = [
        ("Ashby", config.tmp_path("vetted_ashby_today.json")),
        ("Greenhouse", config.tmp_path("vetted_greenhouse_today.json")),
        ("Lever", config.tmp_path("lever_batch16_queue.json")),
        ("Workable", config.tmp_path("vetted_workable_today.json")),
    ]
    missing_queues = [name for name, qp in queue_files if not os.path.exists(qp)]
    if args.harvest:
        harvester = config.script_path("harvest_ashby_and_greenhouse.py")
        if os.path.exists(harvester):
            res = subprocess.run([sys.executable, harvester], cwd=config.BASE_DIR, capture_output=True, text=True, timeout=180)
            if res.returncode == 0:
                fixes_applied.append("Refreshed ATS queues (Ashby/Greenhouse/Lever/Workable)")
            else:
                blockers.append(f"Harvester error: {(res.stderr or res.stdout).strip()[:200]}")
    elif missing_queues:
        fixes_applied.append(f"Initial ATS queues will populate on first Harvester run ({', '.join(missing_queues)})")

    orch_running, orch_pids = watchdog_1hr.check_orchestrator_running()
    stats = _applied_summary()

    restart_allowed = (
        config.AUTOMATION.get("application_start_enabled", False)
        and config.AUTOMATION.get("auto_restart_orchestrator", False)
    )
    if args.auto_restart and not restart_allowed:
        fixes_applied.append("Skipped orchestrator restart: application execution is disabled in config")
    elif args.auto_restart and not blockers and not orch_running and stats["applied_total"] < config.TARGET_TOTAL:
        new_pid = watchdog_1hr.restart_orchestrator()
        fixes_applied.append(f"Restarted orchestrator (PID {new_pid})")
        orch_running = True
        orch_pids = [str(new_pid)]

    report = {
        "timestamp": now_str,
        "chrome_cdp_ok": chrome_ok,
        "orchestrator_running": orch_running,
        "orchestrator_pids": orch_pids,
        "stats": stats,
        "blockers": blockers,
        "auth_needed": [
            {"portal": p, "tab": t, "login_url": u, "state": s}
            for p, t, u, s in auth_needed
        ],
        "fixes_applied": fixes_applied,
    }

    history = config.load_json(HEALTH_LOG, [])
    if not isinstance(history, list):
        history = []
    history.append(report)
    config.write_json_atomic(HEALTH_LOG, history[-100:])

    print("=" * 68)
    print(f"FIND-APPLY BLOCKER & HEALTH CHECK | {now_str}")
    print("=" * 68)
    print(f"Chrome CDP:      {'OK (port ' + str(os.environ.get('JOB_APPLY_CDP_PORT', 9229)) + ')' if chrome_ok else 'BLOCKED'}")
    print(f"Orchestrator:    {'RUNNING (PID ' + ', '.join(orch_pids) + ')' if orch_running else 'STOPPED'}")
    print(f"Applied Stats:   total={stats['applied_total']}/{config.TARGET_TOTAL} | today={stats['applied_today']} | needs_manual={stats['needs_manual']} | needs_answer={stats['needs_answer']}")
    print(f"Fixes Applied:   {len(fixes_applied)}")
    for fx in fixes_applied:
        print(f"  [FIXED] {fx}")
    print(f"Hard Blockers:   {len(blockers)}")
    for bl in blockers:
        print(f"  [BLOCKER] {bl}")
    print(f"Portal Sign-In:  {len(auth_needed)} portal(s) need login/verification")
    for p, t, u, s in auth_needed:
        print(f"  [Tab {t:2d}] {p:12s} ({s}) -> {u}")
    print("=" * 68)
    return 0 if not blockers else 1


if __name__ == "__main__":
    raise SystemExit(main())
