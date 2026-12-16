# Job Discovery and Application Automation

This project finds early-career jobs, checks them against a private candidate profile, and applies through configured job portals. Candidate facts, resumes, application logs, and browser profile data are kept outside Git.

## Requirements

- Python 3.10 or newer
- Google Chrome
- Windows or Linux: Chrome DevTools Protocol support uses a dedicated Chrome profile and a local-only debugging endpoint. It does not reuse the normal Chrome profile.
- macOS: Chrome is controlled with AppleScript; enable “Allow JavaScript from Apple Events” in Chrome.

## Private profile setup

1. Install dependencies:

   ```bash
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

2. Create private profile files:

   ```bash
   cp config.example.json config.json
   cp profile.example.md profile.md
   ```

3. Edit `config.json` with verified candidate facts and job preferences. Configure `automation.target_roles`, `automation.skills`, `automation.allowed_locations`, `automation.max_min_years`, posting-age limits, compensation, and `automation.resume_tracks`.

4. Add the general resume as `resume.pdf` and role-specific PDF resumes under `resumes/`. All of these files are gitignored.

## Browser setup

On Windows, run:

```bash
.\.venv\Scripts\python.exe chrome_tab_manager.py
```

On Windows or Linux this opens an isolated automation Chrome profile with its DevTools endpoint bound to `127.0.0.1`. Direct ATS applications open employer-specific Ashby, Greenhouse, Lever, or Workable pages; sign in only when an employer's form requests it. On macOS the current Chrome profile is controlled by AppleScript.

## Run the application workflow

```bash
.\.venv\Scripts\python.exe orchestrator_to_3000.py
```

Set `automation.official_company_career_portals_only` to `true` to submit through the direct ATS stages (Ashby, Greenhouse, Lever, and Workable) rather than aggregator portals. Discovery and applications are filtered by the configured roles, experience ceiling, location rules, compensation floor, posting age, and resume match. International remote listings must explicitly permit working from the candidate’s country.

`automation.target_total: 0` means no overall application-count limit. Set `automation.daily_cap_enabled` to `true` to apply per-portal daily caps.
Automatic application startup stays disabled until the user completes sign-in in the dedicated Chrome profile and explicitly enables `automation.application_start_enabled` and `automation.auto_restart_orchestrator` in the private config.

## Health checks

Run a readiness check and allow safe recovery (create/verify Chrome tabs and restart a stopped orchestrator when no runner is active):

```bash
.\.venv\Scripts\python.exe health_checker.py
```

Use `.\.venv\Scripts\python.exe health_checker.py --no-fix` to report blockers without opening Chrome or restarting the orchestrator. The legacy `watchdog_1hr.py` name still calls the same portable health checker.

## Private files and logs

- `config.json`, `profile.md`, `resume.pdf`, `resumes/*.pdf` — private candidate data
- `applied.csv`, `applied_canonical.csv` — application history
- `orchestrator_watchdog.log`, `watchdog_history.json` — runtime and health-check history
- `.linkedin_pause_until` — temporary pause marker

Do not commit these files or the dedicated Chrome profile.
