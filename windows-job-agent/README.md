# Fresher IT Job Application Agent (Windows, Python)

An operational **local-first starter agent**, built around a 2026 B.E. ISE fresher. It discovers public job postings from configured **official Lever, Ashby, Greenhouse, SmartRecruiters and Recruitee employer feeds**, ranks IT roles of many titles, creates a **separate truthful JD-specific DOCX + PDF** for each eligible job, tracks duplicates in SQLite, and fills supported employer forms using Playwright + a local Chromium browser.

> Important boundary: This is **NOT** a bot that has already applied to every IT company. It needs more company board URLs for wider coverage, and certain ATS forms require manual answers, sign-in, CAPTCHA, privacy declarations or approvals. Direct applications occur only after the browser verifies fields, uploads the PDF and sees employer confirmation. No false experience, stealth, CAPTCHA bypass or third-party Easy Apply.

## 1 — Install on Windows

1. Install Python 3.11 or newer from python.org and select *Add to PATH*.
2. Extract this ZIP into a folder (e.g., `D:\job-agent`).
3. Double-click **`setup_windows.bat`** (one-time setup).
4. Double-click **`run_dashboard.bat`**, then visit the local Streamlit URL shown, usually `http://localhost:8501`.
5. In the dashboard, click **Scan** then **Tailor resumes**. Download the correct PDF for each position.

All application data, generated resumes, your browser login and your local application log stay on your computer. `private/`, `output/` and `browser_session/` are excluded from Git.

## 2 — Add many employers

Edit `boards.csv`:

```csv
provider,slug,notes
lever,hevodata,Hevo Data
lever,Sprinto,Sprinto
greenhouse,exampleboard,replace-with-real-board-slug
ashby,aiprise,AiPrise
smartrecruiters,Eurofins,Eurofins
recruitee,exampletenant,replace-with-real-recruitee-subdomain
```

Replace the example with the real employer board handle. You can extract a handle from URLs such as `jobs.lever.co/<handle>`, `job-boards.greenhouse.io/<handle>` or `jobs.ashbyhq.com/<handle>` or `jobs.smartrecruiters.com/<handle>`. Add **as many official boards as desired**; for all 700 StartupArena companies, their employer URLs/board identifiers must first be collected and verified. Avoid collecting them through unauthorized bulk scraping. A free StartupArena login does not itself expose every company's career site to this program.

To bulk-onboard employers from a company/careers export, prepare a CSV with `company_name,career_url` columns and run:

```powershell
python -m agent.cli import-boards companies.csv
```

The importer recognizes official Lever, Ashby, Greenhouse, SmartRecruiters and Recruitee URLs, deduplicates board IDs and reports unsupported URLs instead of guessing. You can also upload the CSV inside the dashboard.

The agent fetches *public published feeds*, but an ATS **creation timestamp** (Lever) or **update timestamp** (Greenhouse) is not a verified employer posting date. The dashboard clearly labels each timestamp. Unknown dates are not fabricated as fresh.

## 3 — Understand matching

The program screens technology roles of any relevant title (software, backend/frontend, QA, data, MIS, support, cloud, SAP, implementation, junior IT operations, etc.). It rejects clear non-IT roles, internships and postings requiring over two years. It places unclear experience, graduation year or mandatory requirements in **REVIEW**, not auto-applied. The match number is a simple local heuristic, **not an official ATS score or a hiring probability**.

## 4 — Tailor a truthful resume for EACH JD

- Open `private/profile.json` and correct/complete your factual details first. For this public source checkout, copy the fictional `profile.example.json` into `private/profile.json` before replacing it with your verified details. Do not add unsupported skills or experience.
- `python -m agent.cli prepare` creates resumes for all relevant jobs.
- `python -m agent.cli prepare "lever:hevodata:JOB_ID"` generates just one.
- Files appear in `output/resumes/` with the employer, role and job ID in their names.
- JD keywords only change **priority/order of existing facts, summary focus and project order**. They NEVER create fabricated certificates, projects, professional experience or inflated skill levels.

If a job requires information not verified in the profile (e.g., notice period, work eligibility, relocation, compensation, gender or declarations), give the truthful answer through the relevant application form. Do not guess.

## 5 — Application submission

Use CLI to open the **local browser**, fill known fields and upload your generated PDF:

```powershell
.venv\Scripts\activate
python -m agent.cli list
python -m agent.cli apply "lever:hevodata:JOB_ID" --hold
```

Safe default stops without submitting. If all information is verified and you deliberately want autonomous submission, edit `config.yaml` to set `auto_submit: true` and use:

```powershell
python -m agent.cli apply "lever:hevodata:JOB_ID" --submit
```

Questions you have answered and saved in the dashboard question bank may be filled by exact matching labels. Site-specific unanswered questions, privacy declarations, absent upload controls, CAPTCHA and uncertain status still STOP the process. Supported form-filling adapters are **conservative and preliminary**: Lever and Greenhouse are the strongest, Ashby may require manual completion. Workday and employer-specific sites need dedicated adapters. If a submit click succeeds but no receipt can be verified, status is `PENDING_CONFIRMATION` and it will NOT automatically retry, preventing duplicate submissions.

**Caution:** A simple browser click can incur consent and legal representations. Only enable auto-submission when you have reviewed answer bank contents and employer site policies. The script does not bypass employer access controls or attempt to evade automation detection.

## 6 — Daily automation at 10 AM

Search `Task Scheduler` on Windows → **Create Basic Task** → Name: `Fresher IT Job Agent` → Daily → 10:00 AM → Start a program → Select the absolute path to **`run_daily.bat`**. In Properties, enable `Run whether user is logged on or not` only if appropriate for your security settings. The laptop must be powered on (and have internet). `run_daily.bat` runs discovery and resume preparation; only jobs with verified **published** dates are eligible for its autonomous submit mode, which defaults to OFF. It won't open browser applications reliably in non-interactive Windows desktop sessions.

For a genuine **24/7 server**, use a persistent Windows desktop VM or browser-automation service, plus secure account storage and upload support. The connected ChatGPT TinyFish plugin is **not automatically an API credential** for this standalone local app; using TinyFish programmatically would require its own developer API configuration and an upload-compatible workflow.

## 7 — Command list

```powershell
python -m agent.cli scan            # official ATS feeds
python -m agent.cli list            # sorted queue
python -m agent.cli list --all      # include rejected vacancies
python -m agent.cli prepare        # all matching tailored resumes
python -m agent.cli daily          # scan + prepare + optional carefully gated apply
python -m agent.cli apply "JOB_KEY" --hold       # fill & review
python -m agent.cli apply "JOB_KEY" --submit     # only if expressly enabled
streamlit run dashboard.py
```

## Known limitations and next improvements

1. Employer coverage initially includes ten configured ATS boards, not all 700 Bangalore startups or all global IT listings. Expand `boards.csv`, add other sources and verify official application URLs.
2. Posting dates from feeds may be missing or not equal to original publication date.
3. Every portal changes its form; no universal "apply to everything" workflow is reliable without supervision and portal-specific adapters. Support for more ATS portals, work authorization questions, employer questionnaires and official receipts can be added.
4. Local Task Scheduler can search while you are away, but background Playwright often needs a logged-in desktop; a persistent managed browser service is more reliable.
5. The local SQLite file provides duplicate protection on one computer. If you move to a server, migrate the ledger to persistent Postgres or managed storage.

## Security

Do **not** upload `private/profile.json`, `private/jobs.sqlite3`, `output/`, or `browser_session/` to a public repository. `.gitignore` protects them for Git; it does not prevent manually sharing them elsewhere. Do **not** put your passwords, OTPs or API keys in code. Avoid publishing generated tailored resumes with contact details. Employer sites' privacy policies and automation terms remain applicable.

## Public-source recovery

Private profiles, generated resumes, databases, sessions and application records were intentionally excluded. Unit tests use a fictional fixture rather than the actual candidate profile. The default is preparation without auto-submission. Respect each employer’s site terms and verify every answer before submission.

## Tests

Install the project requirements, plus `pytest pymupdf`. Run `python -m pytest -q tests/test_agent.py`. On 23 Dec 2026, all 13 tests passed using fictional profile data, temporary files and local fixtures. No job applications were submitted.
