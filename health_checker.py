#!/usr/bin/env python3
"""Readiness checks and safe recovery for the job application automation."""
import argparse
import csv
import importlib.util
import json
import os
import platform
import subprocess
import sys
from datetime import datetime, timedelta

import config


RUNNER_SCRIPTS = {
    'run_wellfound_today.py', 'harvest_ashby_and_greenhouse.py', 'run_ashby_today.py',
    'apply_vetted_greenhouse.py', 'lever_batch16_runner.py', 'run_workable_today.py',
    'unstop_perfect_harvester.py', 'run_internshala_today.py', 'run_foundit_today.py',
    'run_naukri_today.py', 'linkedin_fast_batch15.py', 'run_cutshort_today.py', 'run_indeed_today.py',
}
REQUIRED_MODULES = {'requests': 'requests', 'bs4': 'beautifulsoup4', 'websocket': 'websocket-client', 'psutil': 'psutil'}


def _processes():
    try:
        import psutil
    except ImportError:
        return []
    found = []
    me = os.getpid()
    for proc in psutil.process_iter(['pid', 'name', 'cmdline']):
        try:
            if proc.info['pid'] == me:
                continue
            cmdline = ' '.join(proc.info.get('cmdline') or [])
            if cmdline:
                found.append((proc.info['pid'], proc.info.get('name') or '', cmdline))
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return found


def _running_processes(script_name):
    target = script_name.lower()
    return [(pid, name, cmd) for pid, name, cmd in _processes() if target in cmd.lower()]


def _active_runners():
    active = []
    for pid, name, cmd in _processes():
        low = cmd.lower()
        for script in RUNNER_SCRIPTS:
            if script.lower() in low:
                active.append({'pid': pid, 'script': script})
                break
    return active


def get_applied_count():
    count = 0
    path = config.APPLIED_CSV
    if os.path.exists(path):
        with open(path, 'r', encoding='utf-8', errors='ignore', newline='') as f:
            count = sum(1 for row in csv.reader(f) if len(row) >= 6 and row[5].strip().lower() == 'applied')
    return count


def recent_blocker_rows(hours=24):
    rows = []
    path = config.APPLIED_CSV
    cutoff = datetime.now() - timedelta(hours=hours)
    if not os.path.exists(path):
        return rows
    with open(path, 'r', encoding='utf-8', errors='ignore', newline='') as f:
        for row in csv.reader(f):
            if len(row) < 6 or row[5].strip().lower() not in {'needs_manual', 'needs_answer', 'failed'}:
                continue
            try:
                row_date = datetime.strptime(row[0][:10], '%Y-%m-%d')
            except Exception:
                continue
            if row_date >= cutoff.replace(hour=0, minute=0, second=0, microsecond=0):
                rows.append({'date': row[0], 'company': row[1] if len(row) > 1 else '',
                             'title': row[2] if len(row) > 2 else '',
                             'status': row[5], 'note': row[7] if len(row) > 7 else ''})
    return rows


def check_readiness():
    blockers, warnings = [], []
    if sys.version_info < (3, 10):
        blockers.append('Python 3.10 or newer is required.')
    if platform.system() not in {'Windows', 'Darwin', 'Linux'}:
        blockers.append(f"Unsupported operating system: {platform.system()}.")
    if not os.path.exists(config.CONFIG_PATH):
        blockers.append('config.json is missing.')
    else:
        try:
            with open(config.CONFIG_PATH, 'r', encoding='utf-8') as f:
                json.load(f)
        except Exception as exc:
            blockers.append(f'config.json cannot be read: {exc}')
    for module, package in REQUIRED_MODULES.items():
        if importlib.util.find_spec(module) is None:
            blockers.append(f'Missing dependency: {package} (install with pip install -r requirements.txt).')
    resume_paths = {config.RESUME_PATH}
    for spec in (config.AUTOMATION.get('resume_tracks') or {}).values():
        if spec.get('file'):
            resume_paths.add(os.path.join(config.BASE_DIR, spec['file']))
    missing_resumes = [p for p in sorted(resume_paths) if not os.path.isfile(p)]
    if missing_resumes:
        blockers.append('Resume file(s) missing: ' + ', '.join(os.path.basename(p) for p in missing_resumes))
    if not config.AUTOMATION.get('target_roles'):
        warnings.append('No target_roles configured; generic tech role filtering is active.')
    if config.AUTOMATION.get('official_company_career_portals_only'):
        warnings.append('Application stages are restricted to direct ATS platforms configured in the orchestrator.')
    if config.AUTOMATION.get('international_remote_only_if_work_from_india_allowed'):
        warnings.append('International remote jobs are accepted only when the listing confirms work from India.')
    if not config.AUTOMATION.get('application_start_enabled', False):
        warnings.append('Application execution is paused until the user confirms portal sign-in and enables it in the private config.')
    return blockers, warnings


def start_orchestrator():
    script = config.script_path('orchestrator_to_3000.py')
    log_path = config.LOG_FILE
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    log = open(log_path, 'a', encoding='utf-8')
    kwargs = {'creationflags': getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)} if os.name == 'nt' else {'start_new_session': True}
    proc = subprocess.Popen([sys.executable, '-u', script], stdin=subprocess.DEVNULL,
                            stdout=log, stderr=subprocess.STDOUT, cwd=config.BASE_DIR, **kwargs)
    return proc.pid


def run_health_check(fix=True):
    blockers, warnings = check_readiness()
    actions = []
    chrome_ready = False
    if not blockers:
        try:
            import chrome_tab_manager
            if fix:
                chrome_id = chrome_tab_manager.get_job_window_id()
            else:
                chrome_id = 'CDP' if platform.system() in {'Windows', 'Linux'} and chrome_tab_manager.check_window('CDP') == 'VALID' else None
            chrome_ready = bool(chrome_id)
            if not chrome_ready:
                blockers.append('Chrome automation window is not ready. Run chrome_tab_manager.py and sign in to the job sites in its dedicated profile.')
            elif fix:
                actions.append('Verified or repaired the dedicated Chrome automation tabs.')
        except Exception as exc:
            blockers.append(f'Chrome readiness check failed: {exc}')

    orchestrators = _running_processes('orchestrator_to_3000.py')
    active_runners = _active_runners()
    action = 'none'
    auto_restart = bool(config.AUTOMATION.get('auto_restart_orchestrator', False))
    application_enabled = bool(config.AUTOMATION.get('application_start_enabled', False))
    if not blockers and not orchestrators:
        if active_runners:
            warnings.append('Orchestrator is down but runner process(es) are active; no restart was attempted to avoid duplicate applications.')
        elif not application_enabled:
            warnings.append('Application execution remains paused until portal sign-in is complete and enabled by the user.')
        elif fix and auto_restart:
            pid = start_orchestrator()
            action = f'restarted orchestrator (PID {pid})'
            actions.append(action)
        else:
            warnings.append('Orchestrator is not running.')
    elif orchestrators:
        warnings.append('Orchestrator is running.')

    report = {
        'timestamp': datetime.now().isoformat(timespec='seconds'),
        'status': 'BLOCKED' if blockers else ('READY' if orchestrators or action != 'none' else 'READY_TO_START'),
        'applied_count': get_applied_count(),
        'chrome_ready': chrome_ready,
        'orchestrator_running': bool(orchestrators) or action != 'none',
        'recent_application_blockers': recent_blocker_rows(),
        'blockers': blockers,
        'warnings': warnings,
        'actions': actions,
    }
    history = config.load_json(config.HISTORY_FILE, [])
    if not isinstance(history, list):
        history = []
    history.append(report)
    config.write_json_atomic(config.HISTORY_FILE, history[-100:])
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Check job application automation readiness and safely restart it if blocked.')
    parser.add_argument('--no-fix', action='store_true', help='Report blockers without opening Chrome or restarting the orchestrator.')
    args = parser.parse_args()
    result = run_health_check(fix=not args.no_fix)
    print(json.dumps(result, indent=2, ensure_ascii=False))
