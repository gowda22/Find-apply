#!/usr/bin/env python3
"""Shared configuration and path loader for job application runners."""
import copy
import csv
import json
import os
import re
import signal
import time
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TMP_DIR = os.path.join(BASE_DIR, ".runtime")
os.makedirs(TMP_DIR, exist_ok=True)
CONFIG_PATH = os.environ.get("JOB_APPLY_CONFIG") or os.path.join(BASE_DIR, "config.json")

DEFAULT_CONFIG = {
    "candidate": {
        "first_name": "YourFirstName",
        "last_name": "YourLastName",
        "full_name": "YourFirstName YourLastName",
        "preferred_name": "YourFirstName",
        "email": "you@example.com",
        "phone": "9999999999",
        "phone_country_code": "+91",
        "address": "Bengaluru",
        "city": "Bengaluru",
        "country": "India",
        "location": "Bengaluru, India",
        "postcode": "560001",
        "linkedin_url": "https://www.linkedin.com/in/your-handle",
        "github_url": "https://github.com/your-handle",
        "portfolio_url": "https://github.com/your-handle",
        "university": "Your University / Institute of Technology",
        "degree": "Bachelor of Engineering",
        "major": "Computer Science & Engineering",
        "graduation_start_year": "2022",
        "graduation_start_month": "12",
        "graduation_year": "2026",
        "graduation_end_month": "08",
        "graduation_date": "08/01/2026",
        "cgpa": "8.5",
        "percentage": "85",
        "prefer_cgpa": False,  # answer degree percentage/marks fields with the CGPA instead
        "percentage_12": "",
        "percentage_10": "",
        "experience_years": "1",
        "current_company": "Student / Fresher",
        "current_title": "Software Engineering Intern",
        "headline": "Software Engineer | B.Tech CSE (2026)",
        "summary": (
            "B.Tech Computer Science graduate (Class of 2026) with ~1 year of software "
            "internship experience building Full-Stack, Python, TypeScript, React, Node.js, "
            "and AI systems. Available immediately."
        ),
        "cover_letter": (
            "I am a B.Tech Computer Science & Engineering student (Class of 2026) with "
            "hands-on internship experience in Python, TypeScript, React, Node.js, FastAPI, "
            "SQL, and AI/ML. I am available immediately and excited to contribute to your engineering team."
        ),
        "ai_tools_answer": (
            "I actively use AI coding assistants daily for full-stack engineering, API design, and automated testing."
        ),
        "why_join_answer": (
            "I am excited by your engineering standards, product mission, and the opportunity to build scalable systems."
        ),
        "expected_ctc_inr": "800000",
        "expected_ctc_display": "8,00,000 INR",
        "expected_ctc_lpa": "8",
        "expected_stipend_inr": "15000",
        "current_ctc_inr": "0",
        "notice_period_days": "0",
        "notice_period_text": "Immediate",
        "referral_source": "LinkedIn",
        "gender_preference": "decline",
        "gender": "",        # blank = pick "decline" on gender questions
        "race": [],          # options to look for, in order, e.g. ["Asian Indian", "South Asian", "Asian"]; empty = decline
        "religion": "",      # empty = decline
        "nationality": "",   # defaults to country
        "current_ctc_monthly_inr": "0",
        "work_authorized_countries": ["india"],
        "willing_to_relocate": True,
        "how_heard": "Company careers page",
        # typed into free-text questions config has no fact for (so the job isn't skipped)
        "fallback_text": "Yes. I am comfortable with this and keen to contribute; happy to discuss details in an interview.",
        "resume_filename": "resume.pdf",
        "resume_upload_name": "Candidate_Resume.pdf",
        "cover_letter_upload_name": "Candidate_Cover_Letter.pdf",
        "transcript_upload_name": "Candidate_Transcript.pdf",
    },
    "automation": {
        "target_total": 3000,
        "application_start_enabled": False,
        "auto_restart_orchestrator": False,
        "gmail_cli": ["gmail"],
        # Job location must mention one of these. "remote" alone is not enough (usually means US-remote).
        "allowed_locations": [
            "india", "bengaluru", "bangalore", "hyderabad", "pune", "chennai", "mumbai", "delhi",
            "gurugram", "gurgaon", "noida", "kolkata", "ahmedabad", "kochi", "jaipur", "coimbatore",
            "mysore", "mysuru", "chandigarh", "indore", "thiruvananthapuram", "trivandrum",
            "apac", "asia", "anywhere", "worldwide", "global",
        ],
        "max_min_years": 1,          # skip jobs whose minimum experience is above this
        "min_match_score": 35,       # 0-100 skill overlap with your resume; below this is skipped
        "skills": [],                # your skills (lowercase); empty = matching disabled
        "skip_stacks": [],           # title keywords for stacks you don't work in
        # resume per role track; the first track whose keywords appear in the title wins, else "general"
        "resume_tracks": {},
        "daily_caps": {},            # per-portal applied/day caps, e.g. {"linkedin": 25}
        "default_daily_cap": 30,
        "failed_ttl_hours": 72,      # failed jobs are retried after this
        "extra_applied_logs": [],    # TSV logs from manual applying (date,status,company,role,portal,track,url,...)
    },
}


def _deep_merge(base, override):
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config():
    """Load config.json merged over DEFAULT_CONFIG."""
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            user_cfg = json.load(f)
        return _deep_merge(DEFAULT_CONFIG, user_cfg)
    return copy.deepcopy(DEFAULT_CONFIG)


_CFG = load_config()
CANDIDATE = _CFG["candidate"]
AUTOMATION = _CFG["automation"]

APPLIED_CSV = os.path.join(BASE_DIR, "applied.csv")
CANONICAL_CSV = os.path.join(BASE_DIR, "applied_canonical.csv")
EXTRA_BOARDS_FILE = os.path.join(BASE_DIR, "extra_startup_boards.json")
HISTORY_FILE = os.path.join(BASE_DIR, "watchdog_history.json")
LOG_FILE = os.path.join(BASE_DIR, "orchestrator_watchdog.log")
LINKEDIN_PAUSE_FILE = os.path.join(BASE_DIR, ".linkedin_pause_until")
RESUME_PATH = os.path.join(BASE_DIR, CANDIDATE.get("resume_filename", "resume.pdf"))
TARGET_TOTAL = int(AUTOMATION.get("target_total", 3000))


def resume_for(title):
    """Pick the resume for a job title from automation.resume_tracks; falls back to resume_filename."""
    t = (title or "").lower()
    tracks = AUTOMATION.get("resume_tracks") or {}
    for name, spec in tracks.items():
        if name != "general" and any(re.search(r"(?<![a-z0-9])" + re.escape(k.lower()) + r"(?![a-z0-9])", t)
                                     for k in spec.get("keywords", [])):
            return name, os.path.join(BASE_DIR, spec["file"])
    if "general" in tracks:
        return "general", os.path.join(BASE_DIR, tracks["general"]["file"])
    return "general", RESUME_PATH


def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_json_atomic(path, data):
    tmp = f"{path}.tmp{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    for attempt in range(5):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt == 4:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
                return
            time.sleep(0.05)


def load_failed(path):
    """Failed-job keys that haven't expired. Old list-format files are treated as fresh."""
    data = load_json(path, {})
    if isinstance(data, list):
        return set(data)
    ttl = float(AUTOMATION.get("failed_ttl_hours", 72)) * 3600
    now = time.time()
    return {k for k, ts in data.items() if now - ts < ttl}


def record_failed(path, key):
    if not key:
        return
    data = load_json(path, {})
    if isinstance(data, list):
        data = {k: time.time() for k in data}
    data[key] = time.time()
    try:
        write_json_atomic(path, data)
    except Exception:
        pass


def log_application(company, title, url, score, status, source, note=""):
    """Append one row to applied.csv. Skips an 'applied' row whose URL is already logged as applied."""
    norm = (url or "").strip().rstrip("/")
    if status == "applied" and norm and os.path.exists(APPLIED_CSV):
        with open(APPLIED_CSV, "r", encoding="utf-8", errors="ignore") as f:
            for r in csv.reader(f):
                if len(r) >= 6 and r[5].strip() == "applied" and r[3].strip().rstrip("/") == norm:
                    return False
    row = [datetime.now().strftime("%Y-%m-%d"), company, title, url, score, status, source]
    if note:
        row.append(note)
    with open(APPLIED_CSV, "a", encoding="utf-8", newline="") as f:
        csv.writer(f).writerow(row)
    return True


# --- Protected submit window -------------------------------------------------------------
# The orchestrator stops a runner with SIGTERM at its stage timeout. Between clicking submit and
# logging the result, the runner calls begin_submit()/end_submit() so the stop waits until the row
# is written (otherwise the job is submitted but never logged, and gets applied to again).
_in_submit = False
_stop_requested = False


def _on_sigterm(signum, frame):
    global _stop_requested
    if _in_submit:
        _stop_requested = True
    else:
        raise SystemExit(143)


def begin_submit():
    global _in_submit
    _in_submit = True


def end_submit():
    global _in_submit
    _in_submit = False
    if _stop_requested:
        raise SystemExit(143)


try:
    signal.signal(signal.SIGTERM, _on_sigterm)
except ValueError:
    pass  # not in main thread


def script_path(filename):
    """Resolve a script path relative to the workspace root."""
    return os.path.join(BASE_DIR, filename)


def tmp_path(filename):
    """Resolve a runtime queue/state path inside the cross-platform .runtime directory."""
    os.makedirs(TMP_DIR, exist_ok=True)
    return os.path.join(TMP_DIR, filename)


def require_config():
    """Warn clearly if config.json has not been created yet."""
    if not os.path.exists(CONFIG_PATH):
        print(
            f"[Config] Warning: {CONFIG_PATH} not found. "
            "Copy config.example.json to config.json and fill in your details."
        )
