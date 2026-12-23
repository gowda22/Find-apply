# Autonomous Job Application Automation (macOS + Chrome)

Automated job discovery, strict early-career filtering (`0-2 YOE`, tech roles only, `<=48h` recency, paid only, early-stage startups & product companies), and multi-portal Chrome application runners.

## Prerequisites

- **macOS** (uses `osascript` / AppleScript to drive tabs in Google Chrome)
- **Google Chrome** with **View → Developer → Allow JavaScript from Apple Events** enabled
- **Python 3.10+**

## Setup for a New User

1. **Install Python dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

2. **Create your personal config** (gitignored):
   ```bash
   cp config.example.json config.json
   cp profile.example.md profile.md
   ```
   Edit `config.json`:
   - `candidate`: your facts (name, contact, education, CTC, notice, work authorization). Forms are answered from these.
   - `automation.skills`: your skills (names from `TECH_TERMS` in `experience_filter.py`). Jobs are scored by how much of their JD's tech stack you have; below `min_match_score` they are skipped, and the queues are sorted best match first.
   - `automation.resume_tracks`: one resume per role track (keywords matched against the job title); `general` is the fallback.
   - `automation.max_min_years`, `allowed_locations`, `skip_stacks`, `daily_caps` / `default_daily_cap`, `extra_applied_logs` (TSV logs of jobs you applied to by hand, so they are never applied to again).

3. **Add your resume PDF** (gitignored):
   Place your resume at `resume.pdf` in the repository root (or update `resume_filename` in `config.json`).

4. **Initialize Chrome window & sign into portals**:
   ```bash
   python3 chrome_tab_manager.py
   ```
   This opens a dedicated 10-tab Google Chrome window. Log into your accounts on LinkedIn (Tab 1), Wellfound (Tab 3), Unstop (Tab 5), Naukri (Tab 8), Foundit (Tab 9), and Internshala/Cutshort/Indeed as needed. Direct ATS portals (Ashby, Greenhouse, Lever, Workable) work without portal login.

5. **Run the orchestrator** (or individual platform scripts):
   ```bash
   python3 orchestrator_to_3000.py
   ```
   Individual runners can also be invoked directly:
   - `python3 harvest_ashby_and_greenhouse.py` (populates `/tmp/vetted_*_today.json` queues from `extra_startup_boards.json` + built-in boards)
   - `python3 run_ashby_today.py`
   - `python3 apply_vetted_greenhouse.py`
   - `python3 lever_batch16_runner.py`
   - `python3 run_workable_today.py`
   - `python3 run_wellfound_today.py`
   - `python3 unstop_perfect_harvester.py`
   - `python3 run_internshala_today.py`
   - `python3 run_foundit_today.py`
   - `python3 run_naukri_today.py`
   - `python3 linkedin_fast_batch15.py`
   - `python3 run_cutshort_today.py`
   - `python3 run_indeed_today.py`
   - `python3 watchdog_1hr.py` (health check / auto-restart helper)

   Check the filters, matching, form answers and OTP parsing (no browser needed): `python3 test_filters.py`

## Output & Personal Files (All Gitignored)

- `applied.csv` / `applied_canonical.csv` — Application tracking log (`date,company,title,url,score,status,source,note`). `note` lists any form answers that were not facts from your config.
- `config.json` & `profile.md` — Your private candidate profile
- `resume.pdf` — Your resume
- `orchestrator_watchdog.log` & `watchdog_history.json` — Runtime logs

## Optional OTP Helper

`otp_helper.py` checks email OTP codes via a configured `gmail` CLI (`automation.gmail_cli` in `config.json`). If not configured or signed in, it skips OTP polling cleanly without blocking.


## Windows version and upgrade

- [Windows job preparation agent](windows-job-agent/): source, fictional example profile and tests.
- [Windows agent upgrade v2](windows-job-agent-upgrade-v2/): patch package.

Both the base Windows code and local upgrade overlay passed 13 unit tests in the recovery session. The actual candidate profile, sessions, resumes, credentials and job-application records are excluded. No automatic application was executed during testing.
