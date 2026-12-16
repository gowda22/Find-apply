#!/usr/bin/env python3
import csv
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime

try:
    sys.stdout.reconfigure(line_buffering=True)
except Exception:
    pass

import config

APPLIED_CSV = config.APPLIED_CSV
CANONICAL_CSV = config.CANONICAL_CSV
TARGET_TOTAL = config.TARGET_TOTAL  # 0 means unlimited

# (name, script, stage timeout seconds). The name's lowercase is the portal key for daily caps and
# the prefix of the source column the runner writes.
STAGES = [
    ('Wellfound', config.script_path('run_wellfound_today.py'), 240),
    ('Harvester', config.script_path('harvest_ashby_and_greenhouse.py'), 150),
    ('Ashby', config.script_path('run_ashby_today.py'), 240),
    ('Greenhouse', config.script_path('apply_vetted_greenhouse.py'), 180),
    ('Lever', config.script_path('lever_batch16_runner.py'), 150),
    ('Workable', config.script_path('run_workable_today.py'), 150),
    ('Unstop', config.script_path('unstop_perfect_harvester.py'), 120),
    ('Internshala', config.script_path('run_internshala_today.py'), 150),
    ('Foundit', config.script_path('run_foundit_today.py'), 70),
    ('Naukri', config.script_path('run_naukri_today.py'), 75),
    ('LinkedIn', config.script_path('linkedin_fast_batch15.py'), 175),
    ('Cutshort', config.script_path('run_cutshort_today.py'), 150),
    ('Indeed', config.script_path('run_indeed_today.py'), 150),
]
if config.AUTOMATION.get('official_company_career_portals_only'):
    direct_ats = {'Harvester', 'Ashby', 'Greenhouse', 'Lever', 'Workable'}
    STAGES = [stage for stage in STAGES if stage[0] in direct_ats]
STOP_GRACE = 100  # seconds a runner gets after SIGTERM to finish logging a submission in progress


def _applied_rows():
    if not os.path.exists(APPLIED_CSV):
        return []
    with open(APPLIED_CSV, 'r', encoding='utf-8', errors='ignore') as f:
        return [r for r in csv.reader(f) if len(r) >= 6 and r[5].strip() == 'applied']


def count_applied():
    return len(_applied_rows())


def applied_today(portal):
    today = datetime.now().strftime('%Y-%m-%d')
    return sum(1 for r in _applied_rows()
               if r[0].startswith(today) and len(r) > 6 and r[6].lower().startswith(portal))


def daily_cap(portal):
    if not config.AUTOMATION.get('daily_cap_enabled', True):
        return None
    caps = config.AUTOMATION.get('daily_caps') or {}
    return int(caps.get(portal, config.AUTOMATION.get('default_daily_cap', 30)))


def target_reached(total):
    return TARGET_TOTAL > 0 and total >= TARGET_TOTAL


def sync_extra_logs():
    """Copy SUBMITTED rows from your manual job-hunt TSV logs into applied.csv, so every runner's
    dedupe and 7-day company rule also covers jobs you applied to by hand."""
    seen = set()
    if os.path.exists(APPLIED_CSV):
        with open(APPLIED_CSV, 'r', encoding='utf-8', errors='ignore') as f:
            for r in csv.reader(f):
                if len(r) >= 4:
                    seen.add(r[3].strip().rstrip('/'))
                    seen.add(f"{r[1].strip().lower()}--{r[2].strip().lower()}")
    added = 0
    for path in config.AUTOMATION.get('extra_applied_logs') or []:
        path = os.path.join(config.BASE_DIR, os.path.expanduser(path))  # relative = from repo folder
        if not os.path.exists(path):
            print(f"[Sync] Extra log not found, skipped: {path}")
            continue
        with open(path, 'r', encoding='utf-8', errors='ignore') as f:
            for r in csv.reader(f, delimiter='\t'):
                if len(r) < 7 or r[1].strip().upper() != 'SUBMITTED':
                    continue
                date, company, role, portal, url = r[0], r[2].strip(), r[3].strip(), r[4].strip(), r[6].strip()
                key_u, key_ct = url.rstrip('/'), f"{company.lower()}--{role.lower()}"
                if (url and key_u in seen) or key_ct in seen:
                    continue
                with open(APPLIED_CSV, 'a', encoding='utf-8', newline='') as out:
                    csv.writer(out).writerow([date, company, role, url, '', 'applied', f'manual_log:{portal}'])
                seen.update({key_u, key_ct})
                added += 1
    if added:
        print(f"[Sync] Imported {added} manually submitted applications into applied.csv")


def run_stage(script, timeout):
    """Run a runner; at the timeout send SIGTERM (the runner finishes logging an in-flight
    submission), then SIGKILL after STOP_GRACE."""
    proc = subprocess.Popen([sys.executable, '-u', script], cwd=config.BASE_DIR)
    try:
        proc.wait(timeout=timeout)
        return False
    except subprocess.TimeoutExpired:
        proc.terminate()
        try:
            proc.wait(timeout=STOP_GRACE)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        return True


def main():
    print("=" * 70)
    print(f"🚀 JOB ORCHESTRATOR ({'unlimited eligible applications' if TARGET_TOTAL <= 0 else f'target {TARGET_TOTAL} applied'})")
    print(f"🎯 Filters: min experience <= {config.AUTOMATION.get('max_min_years', 2)} yr | selected roles | paid | <= {config.AUTOMATION.get('max_posting_age_days', 30)} days | allowed locations | resume match >= {config.AUTOMATION.get('min_match_score', 20)}")
    print(f"🛡️ Applications: {'official company career portals only' if config.AUTOMATION.get('official_company_career_portals_only') else 'configured portals'}")
    print(f"⏰ Start Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 70)

    try:
        import chrome_tab_manager
        wid = chrome_tab_manager.get_job_window_id()
        print(f"🖥️ Connected to Dedicated Chrome Job Window ID: {wid}")
    except Exception as e:
        print(f"⚠️ Warning initializing Chrome Window: {e}")

    sync_extra_logs()

    round_num = 1
    last_harvest_ts = 0
    while True:
        round_start_total = count_applied()
        total = count_applied()
        remaining = max(0, TARGET_TOTAL - total) if TARGET_TOTAL > 0 else 'unlimited eligible'
        print(f"\n{'#'*70}")
        print(f" ROUND {round_num} | Current Applied: {total} / {TARGET_TOTAL} | Remaining: {remaining}")
        print(f"{'#'*70}\n")

        if target_reached(total):
            print(f"\n🎉 Target reached: {total} applied jobs.")
            break

        for name, script_path, stage_timeout in STAGES:
            total = count_applied()
            if target_reached(total):
                break

            if name == 'Harvester':
                if time.time() - last_harvest_ts < 720:
                    continue
                last_harvest_ts = time.time()
            if name == 'LinkedIn':
                pause_file = config.LINKEDIN_PAUSE_FILE
                if os.path.exists(pause_file):
                    try:
                        with open(pause_file) as pf:
                            if time.time() < float(pf.read().strip()):
                                continue
                    except Exception:
                        pass

            if name != 'Harvester':
                portal = name.lower()
                done_today, cap = applied_today(portal), daily_cap(portal)
                if cap is not None and done_today >= cap:
                    print(f">>> [Stage: {name}] Daily cap reached ({done_today}/{cap}); skipping.")
                    continue

            print(f"\n>>> [Stage: {name}] Invoking {os.path.basename(script_path)} (timeout {stage_timeout}s)...")
            try:
                if run_stage(script_path, stage_timeout):
                    print(f"⚠️ Stage {name} reached rotation limit ({stage_timeout}s); advancing to next platform.")
            except Exception as e:
                print(f"⚠️ Stage {name} encountered error: {e}")

            new_total = count_applied()
            diff = new_total - total
            print(f">>> [Stage: {name}] Finished. Batch Added: +{diff}. Cumulative Total: {new_total} / {TARGET_TOTAL}\n")
            try:
                shutil.copyfile(APPLIED_CSV, CANONICAL_CSV)
            except Exception:
                pass
            time.sleep(2)

        round_num += 1
        if count_applied() == round_start_total:
            # ponytail: fixed 15-min backoff when a whole round finds nothing; portals post new jobs slowly
            print("No new applications this round; waiting 15 minutes before the next round.")
            time.sleep(900)
        else:
            time.sleep(3)


if __name__ == '__main__':
    main()
