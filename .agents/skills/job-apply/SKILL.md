---
name: job-apply
description: Find jobs matching the private profile and apply through configured company career portals.
---

# Job Search and Application Rules

Use `config.json` and `profile.md` as the source of truth. They are private, gitignored files. Never copy candidate contact information, resume contents, application logs, or Chrome profile data into tracked files.

## Role and profile fit

- Match titles against `automation.target_roles` and `automation.target_role_aliases`.
- Use the configured experience ceiling, skills, resume relevance rules, and per-role resume tracks. Apply only to entry-level roles that meet the candidate's education and transferable-skill eligibility; do not claim unverified skills or experience.
- Full-time trainee and graduate engineer trainee jobs are eligible when configured. Exclude temporary, internship, or contract roles unless the profile explicitly enables them.
- Count full-time experience and internship experience separately. Include internships in an experience total only when the application explicitly accepts internship experience.

## Location, compensation, and posting age

- Prefer locations in the order listed in `automation.location_priority`.
- International remote roles are eligible only when the posting clearly allows working remotely from India. A generic “remote” label is not enough.
- Use configured salary expectations and minimums. Do not reject international remote roles for not meeting an India salary floor.
- Apply the configured posting-age tiers. Prioritize the newest postings, and include older listings only when they are still open and their full description meets the required fit threshold.
- Reject unpaid work and any listing that requires a candidate-paid registration, recruitment, placement, or training fee.
- Apply company-size exclusions only if `automation.exclude_big_companies` is enabled.

## Application channels

- When `automation.official_company_career_portals_only` is true, submit only through direct company career pages or their official ATS page. Do not submit via aggregator or social-platform applications.
- Check `applied.csv` and configured manual logs for duplicate URLs and prior applications before applying.
- Respect the user's application-volume preference: prioritize quality, aim for the configured target range when enough suitable jobs exist, and do not use quotas to justify unsuitable applications.

## Form answers and privacy

- Answer using verified facts from the private profile. Never invent candidate details or claim unsupported qualifications.
- Follow the configured demographic preferences. Use an available privacy option for optional sensitive questions; leave optional fields blank when there is no privacy option. If a mandatory sensitive question has no authorized answer, record it as `needs_answer` and skip submission.
- Unknown required questions return `needs_answer` and block submission. Unknown optional questions stay blank. Do not guess legal work authorization, sponsorship, experience, education, compensation, or sensitive demographics.
- Skip login, CAPTCHA, OTP, and other blockers that need the candidate. Record them as `needs_manual` with a concise reason.
- Log only after confirmation evidence supports that the application was submitted. Record unresolved required answers as `needs_answer`.

## Health checks

- `health_checker.py` checks profile files, dependencies, Chrome connectivity, active runner processes, recent application blockers, and orchestrator status.
- The configured 30-minute heartbeat may restart the orchestrator only when it is stopped and no runner is active. Do not kill active runner processes to force recovery.
- If recovery requires new credentials, missing personal facts, CAPTCHA completion, or a manual account action, report the blocker and wait for the candidate.
