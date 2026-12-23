JOBPILOT V2 - SIMPLE WINDOWS UPGRADE
====================================

ALREADY HAVE THE OLD AGENT INSTALLED? YES, THIS IS AN UPDATE.
Do NOT delete the old folder. Do NOT create another Windows Task Scheduler task.

1. Close Chrome's localhost:8501 tab and the old CMD dashboard window.
2. Right-click Job_Agent_Upgrade_v2.zip > Extract All (or 'Extract to ...').
3. Open the extracted Job_Agent_Upgrade_v2 folder.
4. Double-click INSTALL_UPGRADE.bat.
5. If asked to select a folder, choose your ORIGINAL Fresher_IT_Job_Agent folder
   (the folder that contains run_dashboard.bat and private).
6. The installer backs up old program files and replaces only application code.
7. Open ORIGINAL Fresher_IT_Job_Agent folder and double-click run_dashboard.bat.
8. Open http://localhost:8501 in Chrome. You will see the updated JobPilot dashboard.

THE NEW FOUR SCREENS
1 Find jobs: 'Scan configured employers', then 'Prepare matching resumes'.
2 Check REVIEW jobs: verify the official employer JD, then mark freshers eligible or not.
3 Fill & apply: pick an eligible job; click 'Fill form and attach resume' to launch
  a separate Windows CMD + Chromium session. Review mandatory answers, submit
  only when accurate, then retain an employer confirmation.
4 Track & daily schedule: if you submitted without confirmation, save
  'I clicked Submit but have no confirmation'; don't reapply blindly.

AUTOMATIC SUBMISSION IS NOT ENABLED BY THIS UPDATE.
For later opt-in, after a successful end-to-end real test, change
'auto_submit: false' to 'auto_submit: true' in the ORIGINAL config.yaml.
Only explicitly verified recent, fresh-graduate jobs on supported official ATS
pages are candidates. Jobs needing login, answers, consent or CAPTCHA still stop.
Your existing Windows task 'job_hunt' at 9 PM still runs scan + resume prep.

REVIEW != ELIGIBLE. PREPARED != APPLIED. NO EMAIL != FAILED.
Only mark APPLIED with a real employer success page, receipt ID or confirmed status.

This agent does not yet search all 700 StartupArena companies and does not
support every company's application page. It does not bypass any employer checks.
