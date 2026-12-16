#!/usr/bin/env python3
"""Cross-platform orchestrator health check and auto-restart helper."""
import csv
import json
import os
import subprocess
import sys
import time
from datetime import datetime

import psutil

import config

APPLIED_CSV = config.APPLIED_CSV
HISTORY_FILE = config.HISTORY_FILE
ORCHESTRATOR_SCRIPT = config.script_path('orchestrator_to_3000.py')
LOG_FILE = config.LOG_FILE
TARGET_TOTAL = config.TARGET_TOTAL


def get_applied_count():
    count = 0
    if os.path.exists(APPLIED_CSV):
        with open(APPLIED_CSV, 'r', encoding='utf-8', errors='ignore') as f:
            for r in csv.reader(f):
                if len(r) >= 6 and r[5].strip() == 'applied':
                    count += 1
    return count


def _find_matching_pids(fragment):
    my_pid = os.getpid()
    pids = []
    frag = fragment.lower()
    for proc in psutil.process_iter(['pid', 'cmdline']):
        try:
            pid = proc.info['pid']
            if pid == my_pid:
                continue
            args = proc.info['cmdline'] or []
            # Require an actual script argument; shell/IDE prompts can contain
            # the same filename without that job process being active.
            if any(os.path.basename(arg.strip('"')).lower() == frag for arg in args):
                pids.append(pid)
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    return pids


def check_orchestrator_running():
    pids = _find_matching_pids('orchestrator_to_3000.py')
    return len(pids) > 0, [str(p) for p in pids]


def restart_orchestrator():
    print("Restarting orchestrator_to_3000.py in background...")
    from orchestrator_to_3000 import STAGES
    for _, script, _ in STAGES:
        name = os.path.basename(script)
        for pid in _find_matching_pids(name):
            try:
                psutil.Process(pid).terminate()
            except Exception:
                pass
    time.sleep(2)
    kwargs = {
        "stdin": subprocess.DEVNULL,
        "cwd": config.BASE_DIR,
    }
    if sys.platform.startswith("win"):
        kwargs["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    with open(LOG_FILE, 'a', encoding='utf-8') as log:
        proc = subprocess.Popen(
            [sys.executable, '-u', ORCHESTRATOR_SCRIPT],
            stdout=log,
            stderr=subprocess.STDOUT,
            **kwargs,
        )
    print(f"Launched new orchestrator PID: {proc.pid}")
    return proc.pid


def run_health_check():
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    current_count = get_applied_count()
    remaining = TARGET_TOTAL - current_count

    history = []
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, 'r', encoding='utf-8') as f:
                history = json.load(f)
        except Exception:
            history = []

    last_record = history[-1] if history else None
    diff_last_check = current_count - last_record['count'] if last_record else 0

    is_running, pids = check_orchestrator_running()
    action = "NONE"

    if current_count >= TARGET_TOTAL:
        status_msg = f"TARGET REACHED: {current_count} >= {TARGET_TOTAL}"
    elif not is_running:
        restart_allowed = (
            config.AUTOMATION.get("application_start_enabled", False)
            and config.AUTOMATION.get("auto_restart_orchestrator", False)
        )
        if restart_allowed:
            status_msg = "ORCHESTRATOR_STALLED_OR_DOWN: Restarting now"
            new_pid = restart_orchestrator()
            action = f"RESTARTED (PID: {new_pid})"
            is_running = True
            pids = [str(new_pid)]
        else:
            status_msg = "APPLICATION_PAUSED_BY_CONFIG: Restart skipped"
            action = "NOT RESTARTED (application execution is disabled in config)"
    else:
        status_msg = "ORCHESTRATOR_ACTIVE"

    report = {
        "timestamp": now_str,
        "count": current_count,
        "target": TARGET_TOTAL,
        "remaining": remaining,
        "diff_from_last": diff_last_check,
        "is_running": is_running,
        "pids": pids,
        "status": status_msg,
        "action": action,
    }

    history.append(report)
    history = history[-100:]
    with open(HISTORY_FILE, 'w', encoding='utf-8') as f:
        json.dump(history, f, indent=2)

    return report


if __name__ == '__main__':
    rep = run_health_check()
    print("=" * 60)
    print("AUTOMATED HEALTH CHECK REPORT")
    print("=" * 60)
    print(f"Timestamp:       {rep['timestamp']}")
    print(f"Applied Count:   {rep['count']} / {rep['target']} (Remaining: {rep['remaining']})")
    print(f"Velocity:        +{rep['diff_from_last']} applications since last check")
    print(f"Orchestrator:    {'RUNNING (PID: ' + ', '.join(rep['pids']) + ')' if rep['is_running'] else 'STOPPED'}")
    print(f"Status:          {rep['status']}")
    print(f"Action Taken:    {rep['action']}")
    print("=" * 60)
