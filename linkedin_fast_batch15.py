import subprocess
import json
import time
import os
import re
import csv
import unicodedata
import random
from datetime import datetime, timedelta
from experience_filter import is_valid_fresher_job, is_big_famous_company, is_allowed_location
import chrome_tab_manager
import config
import form_answers

C = config.CANDIDATE
FAILED_FILE = config.tmp_path("failed_linkedin_jobs.json")

def record_failed_id(jid):
    FAILED_JOB_IDS.add(jid)
    config.record_failed(FAILED_FILE, jid)

FAILED_JOB_IDS = config.load_failed(FAILED_FILE)

APPLIED_CSV = config.APPLIED_CSV
JS_TMP_FILE = config.tmp_path("li_fast_exec.js")
MAX_LI_PER_DAY = int((config.AUTOMATION.get('daily_caps') or {}).get('linkedin', config.AUTOMATION.get('default_daily_cap', 30)))
TARGET_TOTAL = config.TARGET_TOTAL
TAB_IDX = 1
RUN_START = time.time()
START_BUDGET = 100  # don't start a new application after this many seconds (stage timeout 175s)

QUERIES = [
    # Priority 1: Low-Traffic Early-Applicant (<10 Applicants, f_JIYN=true, <=48h)
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=full%20stack&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=backend%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=frontend%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=python%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=react%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=node%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=ai%20engineer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=android%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=qa%20engineer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer%20intern&location=India&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=Bengaluru&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=Worldwide&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=full%20stack&location=Worldwide&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=ai%20engineer&location=Worldwide&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=generative%20ai&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=llm%20engineer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=machine%20learning&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=data%20engineer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=devops%20engineer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=cloud%20engineer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=sdet&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=java%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=fastapi%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=next.js%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=django%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=flutter%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=golang%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=typescript%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=react%20native%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=associate%20software%20engineer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=graduate%20software%20engineer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=ai%20engineer&location=Bengaluru&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=backend%20developer&location=Worldwide&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=frontend%20developer&location=Worldwide&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=python%20developer&location=Worldwide&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=react%20developer&location=Worldwide&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=node%20developer&location=Worldwide&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=junior%20software%20engineer&location=Worldwide&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=full%20stack&location=Bengaluru&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=backend%20developer&location=Bengaluru&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=Hyderabad&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=Pune&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=Chennai&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=Mumbai&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=Delhi%20NCR&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=India&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=python%20developer&location=Bengaluru&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=data%20analyst&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=web%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=mern%20stack&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    # Priority 2: Top 48-Hour Fresh Engineering Roles (India + Remote)
    "https://www.linkedin.com/jobs/search/?keywords=junior%20software%20engineer&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=associate%20software%20engineer&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=entry%20level%20software%20engineer&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=fresher%20software%20engineer&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=software%20trainee&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer%20trainee&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=junior%20full%20stack%20developer&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=junior%20backend%20developer&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=junior%20frontend%20developer&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=junior%20python%20developer&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=junior%20react%20developer&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=junior%20node%20developer&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=junior%20web%20developer&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=junior%20qa%20engineer&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=junior%20sdet&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=junior%20data%20analyst&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=junior%20ai%20engineer&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=junior%20android%20developer&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=junior%20cloud%20engineer&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=junior%20devops%20engineer&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=software%20developer%20intern&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=react%20developer%20intern&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=python%20intern&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=full%20stack%20intern&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=frontend%20intern&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=backend%20intern&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=ai%20intern&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=qa%20intern&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=cyber%20security%20intern&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer%20entry%20level&location=Worldwide&f_WT=2&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=junior%20software%20engineer%20remote&location=Worldwide&f_WT=2&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer%202026&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=software%20developer%20fresher&location=Bengaluru&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=full%20stack%20developer%20fresher&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=backend%20developer%20fresher&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=frontend%20developer%20fresher&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=ai%20ml%20engineer%20fresher&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=generative%20ai%20intern&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=typescript%20developer%20junior&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=kotlin%20android%20developer&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=react%20native%20developer&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=fastapi%20developer&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=graduate%20software%20engineer&location=India&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer%20fresher&location=India&f_AL=true&f_TPR=r172800&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=junior%20software%20engineer&location=India&f_AL=true&f_TPR=r172800&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=software%20developer%20intern&location=India&f_AL=true&f_TPR=r172800&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=full%20stack%20developer%20fresher&location=India&f_AL=true&f_TPR=r172800&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=python%20developer%20fresher&location=India&f_AL=true&f_TPR=r172800&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=react%20developer%20fresher&location=India&f_AL=true&f_TPR=r172800&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=ai%20engineer%20fresher&location=India&f_AL=true&f_TPR=r172800&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=Bengaluru&f_E=1%2C2&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=Hyderabad&f_E=1%2C2&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=Pune&f_E=1%2C2&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=Mumbai&f_E=1%2C2&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=Delhi%20NCR&f_E=1%2C2&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=full%20stack&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=python%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=ai%20engineer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer%20intern&location=India&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&start=50",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&start=75",
    "https://www.linkedin.com/jobs/search/?keywords=developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=backend%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=frontend%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=node%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=java%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=qa%20engineer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=devops%20engineer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=data%20engineer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=machine%20learning&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=full%20stack&location=Bengaluru&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20developer&location=Bengaluru&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=United%20States&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=European%20Union&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=ai%20engineer&location=Worldwide&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=full%20stack%20developer&location=Worldwide&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=full%20stack&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=full%20stack&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD&start=50",
    "https://www.linkedin.com/jobs/search/?keywords=backend%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=frontend%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=python%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=java%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=ai%20engineer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=software%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=software%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD&start=50",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=Noida&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=Gurugram&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=Chennai&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=United%20Kingdom&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=Canada&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=Singapore&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=flutter%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=next.js%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=django%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=golang%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=sdet&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=sre&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=associate%20software%20engineer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=associate%20software%20engineer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=intern&location=Bengaluru&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=backend%20developer&location=Bengaluru&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=frontend%20developer&location=Bengaluru&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=ai%20ml&location=Bengaluru&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=typescript&location=Worldwide&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=next.js&location=Worldwide&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=fastapi&location=Worldwide&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=django&location=Worldwide&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=golang&location=Worldwide&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=flutter&location=Worldwide&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=react%20native&location=Worldwide&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=mlops&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=genai&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=ai%20agent&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=qa%20automation&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=playwright&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=full%20stack&location=United%20States&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=backend%20engineer&location=United%20States&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=python%20developer&location=United%20States&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=ai%20engineer&location=United%20States&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=full%20stack&location=European%20Union&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=backend%20developer&location=European%20Union&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=Australia&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=United%20Arab%20Emirates&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=Worldwide&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=Worldwide&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD&start=50",
    "https://www.linkedin.com/jobs/search/?keywords=full%20stack&location=Worldwide&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=backend%20developer&location=Worldwide&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=frontend%20developer&location=Worldwide&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=python%20developer&location=Worldwide&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=ai%20engineer&location=Worldwide&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=United%20States&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=United%20States&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=full%20stack&location=United%20States&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=ai%20engineer&location=United%20States&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=European%20Union&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=European%20Union&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=United%20Kingdom&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=Canada&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=data%20engineer&location=Worldwide&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=devops%20engineer&location=Worldwide&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=qa%20engineer&location=Worldwide&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer%20intern&location=Worldwide&f_WT=2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=ai%20intern&location=Worldwide&f_WT=2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=full%20stack&location=Bengaluru&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=Bengaluru&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=python%20developer&location=Bengaluru&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=backend%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD&start=50",
    # Extra Priority Low-Traffic (<10 Applicants, f_JIYN=true, <=48h) across India + Global Remote
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=Hyderabad&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=Pune&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=Chennai&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=Noida&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=Gurugram&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=Delhi%20NCR&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=full%20stack&location=Bengaluru&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=backend%20developer&location=Bengaluru&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=frontend%20developer&location=Bengaluru&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=python%20developer&location=Bengaluru&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=typescript&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=next.js&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=fastapi&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=flutter&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=golang&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=rust%20developer&location=Worldwide&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=langchain&location=Worldwide&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=rag%20engineer&location=Worldwide&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=ai%20agent&location=Worldwide&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=platform%20engineer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=sde%201&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=graduate%20software%20engineer&location=India&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=Germany&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=Singapore&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=Australia&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=United%20Arab%20Emirates&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=full%20stack&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=Worldwide&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=python%20developer&location=Worldwide&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD&start=25",
    # Deep Pagination & Startup Keyword Expansion (escape repeated page-1 results)
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD&start=50",
    "https://www.linkedin.com/jobs/search/?keywords=full%20stack&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD&start=50",
    "https://www.linkedin.com/jobs/search/?keywords=backend%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=frontend%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=ai%20engineer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=python%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=java%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=qa%20engineer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=devops%20engineer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=United%20States&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=full%20stack&location=United%20States&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=European%20Union&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=United%20Kingdom&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=Canada&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD&start=25",
    "https://www.linkedin.com/jobs/search/?keywords=founding%20engineer&location=Worldwide&f_WT=2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=founding%20engineer&location=India&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=product%20engineer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=product%20engineer&location=Worldwide&f_WT=2&f_E=1%2C2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=full%20stack%20ai&location=India&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=full%20stack%20ai&location=Worldwide&f_WT=2&f_AL=true&f_TPR=r172800&f_JIYN=true&sortBy=DD",
    "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD&start=100",
    "https://www.linkedin.com/jobs/search/?keywords=software%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD&start=75",
    "https://www.linkedin.com/jobs/search/?keywords=full%20stack&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD&start=75",
    "https://www.linkedin.com/jobs/search/?keywords=python%20developer&location=India&f_E=1%2C2&f_AL=true&f_TPR=r172800&sortBy=DD&start=50"
]

def run_js(js_code, timeout=15):
    return chrome_tab_manager.run_tab_js(TAB_IDX, js_code, timeout=timeout)

GENERIC_COMPANIES = {'confidential', 'companynameconfidential', 'techstartup', 'companyname', 'clientof', 'hiringfor', 'startup'}

def get_stats():
    applied_urls = set()
    total_applied = 0
    li_today_count = 0
    today_str = datetime.now().strftime("%Y-%m-%d")
    recent_companies = set()
    cutoff_date = datetime.now() - timedelta(days=7)
    if os.path.exists(APPLIED_CSV):
        with open(APPLIED_CSV, mode='r', encoding='utf-8') as f:
            reader = list(csv.DictReader(f))
            applied_rows = [r for r in reader if r.get('status') == 'applied']
            total_applied = len(applied_rows)
            for r in applied_rows:
                u = r.get('url', '').strip().rstrip('/')
                applied_urls.add(u)
                m = re.search(r'/view/(\d+)', u)
                if m: applied_urls.add(m.group(1))
                ct = f"{r.get('company', '').strip().lower()}--{r.get('title', '').strip().lower()}"
                if ct != '--': applied_urls.add(ct)
                if r.get('date', '').startswith(today_str) and 'linkedin.com' in u:
                    li_today_count += 1
                try:
                    app_date = datetime.strptime(r.get('date', '').strip(), "%Y-%m-%d")
                    if app_date >= cutoff_date:
                        c_name = re.sub(r'[^a-z0-9]', '', r.get('company', '').strip().lower())
                        if c_name and c_name not in GENERIC_COMPANIES:
                            recent_companies.add(c_name)
                except Exception:
                    pass
    return applied_urls, li_today_count, total_applied, recent_companies

def append_csv(company, title, url, note=""):
    if config.log_application(company, title, url, 95.0, "applied", "linkedin_easy_apply", note=note):
        print(f"\n>>> LOGGED: [{company} - {title}] in applied.csv! <<<\n")

# Fill one Easy Apply step from __JA.answer (form_answers.ANSWER_JS is prepended at run time).
# Returns {action, guessed[, q]}; action "needs_answer" means a required field has no truthful answer.
STEP_AUTOFILL_JS = r"""
(() => {
    const C = __CANDIDATE_JSON__;
    const RESUME = __RESUME_NAME__;
    const out = (o) => { o.guessed = __JA.guessed; return JSON.stringify(o); };
    try {
        const dialog = document.querySelector('dialog, [role="dialog"], .jobs-easy-apply-modal');
        if (!dialog) return out({ action: "no_dialog" });

        const scrollable = dialog.querySelector('.jobs-easy-apply-modal__content, .artdeco-modal__content, [class*="content"]') || dialog;
        scrollable.scrollTop = scrollable.scrollHeight;

        // 1. Submit application
        const submitBtn = Array.from(dialog.querySelectorAll("button, [role='button']")).find(b => {
            const t = (b.innerText || '').trim().toLowerCase();
            const aria = (b.getAttribute('aria-label') || '').toLowerCase();
            return (t === "submit application" || t.includes("submit application") || t === "submit" || aria.includes("submit application")) && b.offsetHeight > 0;
        });
        if (submitBtn && !submitBtn.disabled) {
            submitBtn.scrollIntoView({ behavior: "instant", block: "center" });
            submitBtn.click();
            return out({ action: "submitted" });
        }

        // 2. City / Location typeahead
        const typeaheadInp = dialog.querySelector('input[data-testid="typeahead-input"], input[placeholder*="city" i], input[placeholder*="location" i]');
        if (typeaheadInp && (!typeaheadInp.value || typeaheadInp.value.trim() === '')) {
            const nativeSetter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')?.set;
            if (nativeSetter) nativeSetter.call(typeaheadInp, C.city);
            else typeaheadInp.value = C.city;
            typeaheadInp.dispatchEvent(new Event('input', { bubbles: true }));
        }
        const cityOption = document.querySelector('div[role="option"], [role="listbox"] [role="option"]');
        if (cityOption) cityOption.click();

        const txt = el => ((el && (el.innerText || el.textContent)) || '').replace(/\s+/g, ' ').trim();
        const box = el => el.closest('.fb-dash-form-element, [data-test-form-element], .jobs-easy-apply-form-element');
        const labelOf = el => {
            const l = txt(el.labels && el.labels[0]) || (el.getAttribute('aria-label') || '').trim();
            if (l) return l;
            const fs = el.closest('fieldset');
            const lg = fs && fs.querySelector('legend');
            if (lg) return txt(lg);
            const b = box(el);
            return txt(b && b.querySelector('label, legend, span[aria-hidden="true"]')) || el.placeholder || '';
        };
        const isReq = (el, q) => el.required || el.getAttribute('aria-required') === 'true' ||
            (el.closest('fieldset') && el.closest('fieldset').getAttribute('aria-required') === 'true') || /\*/.test(q || '');
        let needs = null;
        const need = (el, q) => { if (!needs && isReq(el, q)) needs = q || 'unlabelled required field'; };
        const optLabel = r => txt((r.id && dialog.querySelector('label[for="' + CSS.escape(r.id) + '"]')) || r.closest('label')) || (r.getAttribute('aria-label') || '').trim() || r.value || '';
        const groupQ = g => {
            const fs = g[0].closest('fieldset');
            if (fs) return txt(fs.querySelector('legend')) || (fs.getAttribute('aria-label') || '').trim() || txt(fs);
            return txt(box(g[0]));
        };

        // 3. Inputs
        const inputs = Array.from(dialog.querySelectorAll("input, textarea")).filter(i => i.type !== "hidden" && i.type !== "radio" && i.type !== "checkbox" && i.type !== "file");
        inputs.forEach(inp => {
            if (inp.value && inp.value.trim() !== "") return;
            const q = labelOf(inp);
            const kind = (inp.type === "number" || inp.inputMode === "numeric" || /numeric/i.test(inp.id || '')) ? 'number' : undefined;
            const val = __JA.answer(q, [], kind);
            if (val === null) { need(inp, q); return; }

            const nativeSetter = Object.getOwnPropertyDescriptor(
                inp instanceof HTMLTextAreaElement ? window.HTMLTextAreaElement.prototype : window.HTMLInputElement.prototype,
                "value"
            )?.set;
            if (nativeSetter) nativeSetter.call(inp, val);
            else inp.value = val;

            inp.dispatchEvent(new Event('input', { bubbles: true }));
            inp.dispatchEvent(new Event('change', { bubbles: true }));
        });

        // 4. Dropdowns
        const selects = Array.from(dialog.querySelectorAll("select"));
        selects.forEach(sel => {
            if (sel.value && sel.value !== "" && !sel.value.toLowerCase().includes("select")) return;
            const opts = Array.from(sel.options);
            const q = labelOf(sel);
            const a = __JA.answer(q, opts.map(o => o.text.trim()));
            const opt = a === null ? null : opts.find(o => o.text.trim() === a);
            if (!opt) { need(sel, q); return; }
            sel.value = opt.value;
            sel.dispatchEvent(new Event('change', { bubbles: true }));
        });

        // 5. Radios
        const allRadios = Array.from(dialog.querySelectorAll("input[type='radio']"));
        const radioGroups = {};
        allRadios.forEach(r => {
            const name = r.name || 'unnamed';
            if (!radioGroups[name]) radioGroups[name] = [];
            radioGroups[name].push(r);
        });
        Object.values(radioGroups).forEach(group => {
            if (group.some(r => r.checked)) return;
            if (group[0].closest('.jobs-resume-picker__resume-list-item, [data-test-jobs-resume-picker], [class*="resume-card"], [class*="document-upload"]')) return;
            const labels = group.map(optLabel);
            const q = groupQ(group);
            const a = __JA.answer(q, labels);
            const target = a === null ? null : group[labels.indexOf(a)];
            if (!target) { need(group[0], q); return; }
            target.click();
            if (!target.checked) {
                const lbl = target.id && dialog.querySelector('label[for="' + CSS.escape(target.id) + '"]');
                if (lbl) lbl.click();
            }
        });

        // 6. Checkboxes: tick only when the answer to the label is Yes
        const cbs = Array.from(dialog.querySelectorAll("input[type='checkbox']:not(:checked)"));
        cbs.forEach(cb => {
            const fs = cb.closest('fieldset');
            const legend = fs ? txt(fs.querySelector('legend')) : '';
            const q = ((legend ? legend + ' ' : '') + optLabel(cb)).trim();
            const a = __JA.answer(q, ["Yes", "No"]);
            if (a === "Yes") cb.click();
            else if (a === null) need(cb, q);
        });

        // 6b. Resume: pick the card whose file name matches this job's track resume; else keep LinkedIn's preselection
        if (RESUME) {
            const want = RESUME.toLowerCase(), stem = want.replace(/\.pdf$/, '');
            const resumeCards = Array.from(dialog.querySelectorAll('.jobs-resume-picker__resume-list-item, [data-test-jobs-resume-picker] li, [class*="resume-card"], [class*="document-upload-redesign-card"]'));
            const hit = resumeCards.find(c => { const t = (c.innerText || '').toLowerCase(); return t.includes(want) || (stem.length > 3 && t.includes(stem)); });
            if (hit) {
                const radio = hit.querySelector('input[type="radio"], [role="radio"]');
                const selected = radio ? (radio.checked || radio.getAttribute('aria-checked') === 'true') : /selected/.test(hit.className || '');
                if (!selected) (radio || hit).click();
            }
        }

        if (needs) return out({ action: "needs_answer", q: needs });
        return out({ action: "filled" });
    } catch(e) {
        return out({ action: "error", msg: e.message });
    }
})();
""".replace("__CANDIDATE_JSON__", json.dumps(C))

ADVANCE_MODAL_JS = r"""
(() => {
    try {
        const dialog = document.querySelector('dialog, [role="dialog"], .jobs-easy-apply-modal');
        if (!dialog) return JSON.stringify({ action: "no_dialog" });

        const submitBtn = Array.from(dialog.querySelectorAll("button, [role='button']")).find(b => {
            const t = (b.innerText || '').trim().toLowerCase();
            const aria = (b.getAttribute('aria-label') || '').toLowerCase();
            return (t === "submit application" || t.includes("submit application") || t === "submit" || aria.includes("submit application")) && b.offsetHeight > 0;
        });
        if (submitBtn && !submitBtn.disabled) {
            submitBtn.scrollIntoView({ behavior: "instant", block: "center" });
            submitBtn.click();
            return JSON.stringify({ action: "submitted" });
        }

        const nextBtn = Array.from(dialog.querySelectorAll("button")).find(b => {
            const t = b.innerText.trim().toLowerCase();
            return (t === "next" || t.includes("next") || t === "review" || t.includes("review")) && !b.disabled && b.offsetHeight > 0;
        });
        if (nextBtn) {
            nextBtn.scrollIntoView({ behavior: "instant", block: "center" });
            nextBtn.click();
            const errEl = dialog.querySelector('.artdeco-inline-feedback--error, [aria-invalid="true"]');
            return JSON.stringify({ action: "advanced", btn: nextBtn.innerText.trim(), hasError: !!errEl });
        }
        return JSON.stringify({ action: "blocked_validation" });
    } catch(e) {
        return JSON.stringify({ action: "error", msg: e.message });
    }
})();
"""

def close_dialog_if_open():
    run_js("""
    (() => {
        const dialog = document.querySelector('dialog, [role="dialog"], .jobs-easy-apply-modal');
        if (dialog) {
            const dismissBtn = dialog.querySelector('button[aria-label*="Dismiss"], button[data-test-modal-close-btn], .artdeco-modal__dismiss');
            if (dismissBtn) dismissBtn.click();
            setTimeout(() => {
                const discardBtn = Array.from(document.querySelectorAll('button')).find(b => b.innerText.toLowerCase().includes('discard'));
                if (discardBtn) discardBtn.click();
            }, 400);
        }
    })()
    """)

# Post-submit evidence for THIS job only: the post-apply modal says the application was sent, or the
# job-details pane (not the search list) of the current job id shows Applied / Application submitted.
CONFIRM_APPLIED_JS = r"""
(() => {
    const jid = __JOB_ID__;
    const dlg = document.querySelector('dialog, [role="dialog"], .jobs-easy-apply-modal, .artdeco-modal');
    const dt = ((dlg && dlg.innerText) || '').toLowerCase();
    if (/application (was )?sent|your application was sent|application submitted/.test(dt)) return 'CONFIRMED';
    const u = location.href;
    const cur = (u.match(/currentJobId=(\d+)/) || u.match(/\/jobs\/view\/(\d+)/) || [])[1];
    if (cur !== jid) return 'OTHER_JOB';
    const outside = Array.from(document.querySelectorAll('button, a, span'))
        .filter(e => e.offsetHeight > 0 && !e.closest('[data-testid="lazy-column"]') && !e.closest('.jobs-search-results-list, .scaffold-layout__list'));
    const own = e => (e.innerText || '').trim();
    const applied = outside.some(e => { const t = own(e); return /^applied(\s+(now|just now|\d+\s+\w+\s+ago))?$/i.test(t) || /^application submitted/i.test(t); });
    const stillEA = outside.some(e => (e.tagName === 'BUTTON' || e.tagName === 'A') && (own(e) === 'Easy Apply' || (e.getAttribute('aria-label') || '').includes('Easy Apply')));
    return applied && !stillEA ? 'CONFIRMED' : 'NO';
})()
"""

def confirm_applied(job_id, tries=3):
    js = CONFIRM_APPLIED_JS.replace("__JOB_ID__", json.dumps(str(job_id)))
    for i in range(tries):
        if run_js(js) == "CONFIRMED":
            return True
        if i < tries - 1:
            time.sleep(1.5)
    return False

def _modal_step(js):
    """Run a modal step that may click Submit. Stays inside config's protected submit window only
    when it reports a submit click (the caller then ends it after logging)."""
    config.begin_submit()
    raw = run_js(js)
    try:
        obj = json.loads(raw)
    except Exception:
        obj = {}
    if not isinstance(obj, dict):
        obj = {}
    if obj.get("action") != "submitted":
        config.end_submit()
    return obj

def solve_easy_apply_modal(company, title, job_id):
    """True = applied (logged), False = failed (caller records it), None = transient (not recorded)."""
    clean_url = f"https://www.linkedin.com/jobs/view/{job_id}/"
    _, resume_path = config.resume_for(title)
    step_js = form_answers.ANSWER_JS + STEP_AUTOFILL_JS.replace("__RESUME_NAME__", json.dumps(os.path.basename(resume_path)))
    guessed = []

    def add_guessed(obj):
        for g in obj.get("guessed") or []:
            if g not in guessed:
                guessed.append(g)

    def finish_submitted():
        try:
            time.sleep(2.5)
            if confirm_applied(job_id):
                append_csv(company, title, clean_url, note="; ".join(guessed)[:500])
                close_dialog_if_open()
                return True
            print(f"    [Modal] Submit clicked but no confirmation for job {job_id}; not logging.")
            close_dialog_if_open()
            return False
        finally:
            config.end_submit()

    for step in range(1, 9):
        res_obj = _modal_step(step_js)
        add_guessed(res_obj)
        action = res_obj.get("action")
        if action == "no_dialog":
            if step <= 2:
                time.sleep(1.5)
                continue
            if confirm_applied(job_id, tries=1):
                append_csv(company, title, clean_url, note="; ".join(guessed)[:500])
                return True
            print(f"    [Modal debug] step={step} no_dialog url={run_js('location.href')[:90]}")
            close_dialog_if_open()
            return None

        if action == "submitted":
            return finish_submitted()

        if action == "needs_answer":
            q = res_obj.get("q", "")
            print(f"    [NEEDS-ANSWER] [{company}] {title}: {q}")
            config.log_application(company, title, clean_url, 95.0, "needs_answer", "linkedin_easy_apply", note=q[:500])
            close_dialog_if_open()
            return False

        # Wait for React state flush, then advance/submit
        time.sleep(0.5)
        adv_obj = _modal_step(ADVANCE_MODAL_JS)
        adv_act = adv_obj.get("action")

        if adv_act == "submitted":
            return finish_submitted()
        elif adv_act == "advanced":
            time.sleep(1.2)
        elif adv_act == "blocked_validation":
            diag = run_js(r'''(() => {
                const d = document.querySelector('dialog, [role="dialog"], .jobs-easy-apply-modal');
                if (!d) return 'NO_DIALOG';
                const errs = Array.from(d.querySelectorAll('.artdeco-inline-feedback--error, [aria-invalid="true"]')).map(e => (e.innerText||e.getAttribute('aria-label')||'invalid').trim()).slice(0,3);
                const btns = Array.from(d.querySelectorAll('button')).filter(b => b.offsetHeight>0).map(b => (b.innerText||'').trim() + (b.disabled?':DIS':'')).filter(Boolean);
                return JSON.stringify({errs, btns: btns.slice(-5), snip: (d.innerText||'').replace(/\s+/g,' ').slice(0,220)});
            })()''')
            print(f"    [Modal debug] step={step} blocked_validation diag={diag}")
            if step == 1:
                time.sleep(1.0)
                continue
            close_dialog_if_open()
            return False
        elif adv_act == "no_dialog":
            if confirm_applied(job_id, tries=1):
                append_csv(company, title, clean_url, note="; ".join(guessed)[:500])
                return True
            close_dialog_if_open()
            return None
        time.sleep(1.0)

    close_dialog_if_open()
    return False

def is_vetted_job(title, company, full_text):
    """Title/domain/experience checks live in experience_filter.is_valid_fresher_job (called first);
    this only adds the MNC check and the stale-card recency check."""
    norm_full = unicodedata.normalize('NFKD', full_text).lower()

    is_big, big_reason = is_big_famous_company(company)
    if is_big:
        return False, f"MNC blacklist: {company} ({big_reason})"

    # Recency check: reject only explicit stale cards (>48h); '&f_TPR=r172800' enforces <=48h even when LinkedIn replaces date with 'Viewed'
    if any(old in norm_full for old in ['week ago', 'weeks ago', 'month ago', 'months ago', 'year ago', '30+ days', '3 days ago', '4 days ago', '5 days ago', '6 days ago']):
        return False, f"Not recent (<48h)"

    return True, "OK"

def process_search_query(search_url):
    applied_urls, li_count, total_applied, recent_companies = get_stats()
    print(f"\n==========================================")
    print(f"Navigating to LinkedIn query: {search_url}")
    print(f"LinkedIn Applied Today: {li_count} / {MAX_LI_PER_DAY}")
    print(f"Total Applied: {total_applied} / {TARGET_TOTAL}")
    print(f"==========================================\n")

    chrome_tab_manager.set_tab_url(TAB_IDX, search_url)
    for _ in range(10):
        time.sleep(0.5)
        if run_js("!!document.querySelector('[data-testid=\"lazy-column\"]')") == "true":
            break
    auth_chk = run_js(r'''(() => {
        const u = window.location.href.toLowerCase();
        const t = (document.body.innerText || "").slice(0, 1000);
        const col = !!document.querySelector('[data-testid="lazy-column"]');
        const loggedOut = !col && (u.includes('/login') || u.includes('authwall') || u.includes('checkpoint') || t.includes('Sign in to create job alert') || (t.includes('Join now') && t.includes('Sign in')));
        return loggedOut ? 'AUTH_REQUIRED' : 'OK';
    })()''')
    if auth_chk == "AUTH_REQUIRED":
        return "AUTH_REQUIRED"
    time.sleep(0.8)

    # Scroll lazy column
    run_js("""
    (() => {
        const col = document.querySelector('[data-testid="lazy-column"]');
        if (col) {
            col.scrollTop = col.scrollHeight / 2;
            setTimeout(() => { col.scrollTop = col.scrollHeight; }, 700);
        }
    })()
    """)
    time.sleep(1.2)

    raw_cards = run_js("""
    (() => {
        const col = document.querySelector('[data-testid="lazy-column"]');
        if (!col) return JSON.stringify([]);
        const cards = [];
        for (let i = 0; i < col.children.length; i++) {
            const child = col.children[i];
            const text = child.innerText || "";
            if (!text.trim()) continue;
            const lines = text.split("\\n").map(l => l.trim()).filter(Boolean);
            const isApplied = lines.some(l => l === "Applied" || /^Applied\\s/i.test(l)) || text.includes("application submitted");
            const hasEasyApply = text.includes("Easy Apply");
            cards.push({
                index: i,
                lines: lines,
                fullText: text,
                isApplied: isApplied,
                hasEasyApply: hasEasyApply
            });
        }
        return JSON.stringify(cards);
    })()
    """)
    try: cards = json.loads(raw_cards)
    except: cards = []

    print(f"Found {len(cards)} items on this page.")

    pending_view_jobs = []
    for c in cards:
        if time.time() - RUN_START > START_BUDGET:
            return True
        applied_urls, li_count, total_applied, recent_companies = get_stats()
        if li_count >= MAX_LI_PER_DAY or total_applied >= TARGET_TOTAL:
            print("Target reached for LinkedIn batch or total!")
            return True

        if c.get("isApplied") or not c.get("hasEasyApply"):
            continue

        lines = c.get("lines", [])
        if len(lines) < 2:
            continue

        title = lines[0]
        if "Selected," in title:
            title = lines[1] if len(lines) > 1 else title
        
        company = "Startup"
        for l in lines[1:]:
            ll = l.strip().lower()
            if not ll or ll in ["·", "•", "|", "-", "promoted", "actively recruiting", "be an early applicant"]:
                continue
            if any(k in ll for k in ["bengaluru", "posted", "easy apply", "applicant", "ago", "india", "on-site", "hybrid", "remote", "division", "district", "city", "area"]):
                continue
            if ll != title.lower():
                company = l
                break
        # Location line (e.g. "Bengaluru, Karnataka, India (On-site)", "United States (Remote)"); None = not found, not checked
        locs = [l for l in lines[1:] if l.strip().lower() != title.lower() and not re.search(r'\d', l) and (
            re.search(r'\((on-site|remote|hybrid)\)', l, re.I) or ',' in l or is_allowed_location(l))]
        location = next((l for l in locs if re.search(r'\((on-site|remote|hybrid)\)', l, re.I)), locs[-1] if locs else None)

        comp_clean = re.sub(r'[^a-z0-9]', '', company.lower().strip())
        if comp_clean and comp_clean not in GENERIC_COMPANIES and comp_clean in recent_companies:
            print(f"[SKIP-7DAY-COMPANY-LIMIT] Already applied to '{company}' in past 7 days.")
            continue

        comp_title = f"{company.strip().lower()}--{title.strip().lower()}"
        if comp_title in applied_urls or comp_title in FAILED_JOB_IDS:
            continue

        is_fresher, r_fresher = is_valid_fresher_job(title, "", "", company_name=company, location=location)
        if not is_fresher:
            continue

        is_valid, reason = is_vetted_job(title, company, c.get("fullText", ""))
        if not is_valid:
            continue

        print(f"\nProcessing: [{company}] {title}")
        idx = c.get("index")
        click_card_js = f"""
        (() => {{
            const col = document.querySelector('[data-testid="lazy-column"]');
            if (!col || !col.children[{idx}]) return "no child";
            const child = col.children[{idx}];
            const btn = child.querySelector('[role="button"]') || child;
            ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click'].forEach(evt => {{
                btn.dispatchEvent(new MouseEvent(evt, {{ bubbles: true, cancelable: true, view: window }}));
            }});
            return "clicked";
        }})()
        """
        run_js(click_card_js)
        time.sleep(0.9)

        info_js = """
        (() => {
            const url = window.location.href;
            const m = url.match(/currentJobId=(\\d+)/);
            const jid = m ? m[1] : "";
            const els = Array.from(document.querySelectorAll('button, a, [class*="jobs-apply-button"]'))
                .filter(b => b.offsetHeight > 0 && !b.closest('[data-testid="lazy-column"]'));
            const eaBtn = els.find(b => {
                const t = (b.innerText || '').trim();
                const aria = (b.getAttribute('aria-label') || '').trim();
                return t === 'Easy Apply' || aria.includes('Easy Apply');
            });
            const descEl = document.querySelector('.jobs-description, .jobs-box__html-content, #job-details, .jobs-search__job-details--wrapper');
            const desc = descEl ? (descEl.innerText || '').slice(0, 4000) : '';
            return JSON.stringify({ jid: jid, hasEA: !!eaBtn, desc: desc, w: window.innerWidth });
        })()
        """
        raw_info = run_js(info_js)
        try:
            info = json.loads(raw_info)
            if isinstance(info, str):
                info = json.loads(info)
            if isinstance(info, list) and len(info) > 0 and isinstance(info[0], dict):
                info = info[0]
            if not isinstance(info, dict):
                info = {}
        except Exception:
            info = {}

        job_id = info.get("jid")
        if not job_id:
            continue

        if job_id in applied_urls or f"https://www.linkedin.com/jobs/view/{job_id}/" in applied_urls or job_id in FAILED_JOB_IDS:
            print(f"Job ID {job_id} already applied or previously failed. Skipping.")
            record_failed_id(comp_title)
            continue

        if not info.get("hasEA"):
            # On narrow viewports (e.g. w=854), split-pane Easy Apply button is hidden; queue direct /jobs/view/{job_id}/
            if info.get("w", 1200) < 1050 or not info.get("desc"):
                pending_view_jobs.append((job_id, company, title, comp_title, location))
            else:
                record_failed_id(comp_title)
            continue

        jd_text = info.get("desc", "")
        if not jd_text:
            print(f"[SKIP-NO-JD] [{company}] {title}: job description not read; not applying unfiltered.")
            continue
        jd_ok, jd_reason = is_valid_fresher_job(title, "", f"https://www.linkedin.com/jobs/view/{job_id}/", body_text=jd_text, company_name=company, location=location)
        if not jd_ok:
            print(f"[SKIP-JD-FILTER] [{company}] {title}: {jd_reason}")
            record_failed_id(job_id)
            record_failed_id(comp_title)
            continue

        print(f"Clicking Easy Apply for [{company}] {title}...")
        run_js("""
        (() => {
            const els = Array.from(document.querySelectorAll('button, a, [class*="jobs-apply-button"]'))
                .filter(b => b.offsetHeight > 0 && !b.closest('[data-testid="lazy-column"]'));
            const eaBtn = els.find(b => {
                const t = (b.innerText || '').trim();
                const aria = (b.getAttribute('aria-label') || '').trim();
                return t === 'Easy Apply' || aria.includes('Easy Apply');
            });
            if (eaBtn) {
                ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click'].forEach(evt => {
                    try { eaBtn.dispatchEvent(new MouseEvent(evt, { bubbles: true, cancelable: true, view: window })); } catch(e) {}
                });
                try { eaBtn.click(); } catch(e) {}
            }
        })()
        """)
        time.sleep(1.5)

        success = solve_easy_apply_modal(company, title, job_id)
        if success:
            print(f"SUCCESS: Applied to [{company}] {title}!")
            time.sleep(random.uniform(20, 45))  # pace submissions; the account hit a checkpoint after ~165 fast actions
        elif success is None:
            print(f"Modal did not open / no result for [{company}] {title}; will retry later.")
            time.sleep(1.0)
        else:
            print(f"Modal could not be submitted for [{company}] {title}")
            record_failed_id(job_id)
            record_failed_id(comp_title)
            time.sleep(1.0)

    # Direct /jobs/view/{job_id}/ fallback when split-pane right panel is hidden at narrow viewport widths
    for job_id, company, title, comp_title, location in pending_view_jobs:
        if time.time() - RUN_START > START_BUDGET:
            return True
        applied_urls, li_count, total_applied, recent_companies = get_stats()
        if li_count >= MAX_LI_PER_DAY or total_applied >= TARGET_TOTAL:
            return True
        comp_clean = re.sub(r'[^a-z0-9]', '', company.lower().strip())
        if comp_clean and comp_clean not in GENERIC_COMPANIES and comp_clean in recent_companies:
            print(f"[SKIP-7DAY-COMPANY-LIMIT] Already applied to '{company}' in past 7 days.")
            continue
        if job_id in applied_urls or f"https://www.linkedin.com/jobs/view/{job_id}/" in applied_urls or job_id in FAILED_JOB_IDS or comp_title in FAILED_JOB_IDS:
            continue

        view_url = f"https://www.linkedin.com/jobs/view/{job_id}/"
        chrome_tab_manager.set_tab_url(TAB_IDX, view_url)
        for _ in range(12):
            time.sleep(0.5)
            has_btn = run_js("!!Array.from(document.querySelectorAll('button, a')).find(b => b.offsetHeight>0 && ((b.innerText||'').trim()==='Easy Apply' || (b.getAttribute('aria-label')||'').includes('Easy Apply')))")
            if has_btn == "true" or has_btn is True:
                break
        time.sleep(0.6)

        v_raw = run_js("""
        (() => {
            const btns = Array.from(document.querySelectorAll('button, a')).filter(b => b.offsetHeight > 0);
            const eaBtn = btns.find(b => ((b.innerText || '').trim() === 'Easy Apply') || ((b.getAttribute('aria-label') || '').includes('Easy Apply')));
            const desc = (document.body.innerText || '').slice(0, 5000);
            const applied = desc.includes('Application submitted') || btns.some(b => (b.innerText||'').trim() === 'Applied');
            return JSON.stringify({ hasEA: !!eaBtn, applied: applied, desc: desc });
        })()
        """)
        try:
            vinfo = json.loads(v_raw)
        except Exception:
            vinfo = {}
        if not isinstance(vinfo, dict) or not vinfo:
            continue  # run_js failed / page not loaded: transient, don't record
        if vinfo.get("applied") or not vinfo.get("hasEA"):
            print(f"[SKIP-VIEW] [{company}] {title}: applied={vinfo.get('applied')}, hasEA={vinfo.get('hasEA')}")
            record_failed_id(job_id)
            record_failed_id(comp_title)
            continue
        jd_text = vinfo.get("desc", "")
        if not jd_text:
            continue
        jd_ok, jd_reason = is_valid_fresher_job(title, "", view_url, body_text=jd_text, company_name=company, location=location)
        if not jd_ok:
            print(f"[SKIP-JD-FILTER] [{company}] {title}: {jd_reason}")
            record_failed_id(job_id)
            record_failed_id(comp_title)
            continue

        print(f"Clicking Easy Apply (direct view) for [{company}] {title}...")
        run_js("""
        (() => {
            const btns = Array.from(document.querySelectorAll('button, a')).filter(b => b.offsetHeight > 0);
            const eaBtn = btns.find(b => ((b.innerText || '').trim() === 'Easy Apply') || ((b.getAttribute('aria-label') || '').includes('Easy Apply')));
            if (eaBtn) {
                ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click'].forEach(evt => {
                    try { eaBtn.dispatchEvent(new MouseEvent(evt, { bubbles: true, cancelable: true, view: window })); } catch(e) {}
                });
                try { eaBtn.click(); } catch(e) {}
            }
        })()
        """)
        time.sleep(1.5)
        success = solve_easy_apply_modal(company, title, job_id)
        if success:
            print(f"SUCCESS: Applied to [{company}] {title}!")
            time.sleep(random.uniform(20, 45))  # pace submissions; the account hit a checkpoint after ~165 fast actions
        elif success is None:
            print(f"Modal did not open / no result for [{company}] {title}; will retry later.")
            time.sleep(1.0)
        else:
            print(f"Modal could not be submitted for [{company}] {title}")
            record_failed_id(job_id)
            record_failed_id(comp_title)
            time.sleep(1.0)

    return False

QUERY_COOLDOWN_FILE = config.tmp_path("linkedin_query_cooldown.json")

def load_query_cooldown():
    return config.load_json(QUERY_COOLDOWN_FILE, {})

def save_query_cooldown(cd):
    try:
        with open(QUERY_COOLDOWN_FILE, "w") as f:
            json.dump(cd, f)
    except Exception:
        pass

def main():
    pause_file = config.LINKEDIN_PAUSE_FILE
    if os.path.exists(pause_file):
        try:
            with open(pause_file, "r") as pf:
                until_ts = float(pf.read().strip())
            if time.time() < until_ts:
                resume_str = datetime.fromtimestamp(until_ts).strftime("%Y-%m-%d %H:%M:%S")
                print(f"[PAUSED] LinkedIn is paused per user request until {resume_str}. Skipping.")
                return
        except Exception:
            pass
    start_ts = time.time()
    applied_urls, li_count, total, recent_companies = get_stats()
    print("=== LinkedIn Fast Runner (Strictly 0-2 YOE <=48h) ===")
    print(f"Current Applied Total: {total} / {TARGET_TOTAL}")
    print(f"LinkedIn Today: {li_count} / {MAX_LI_PER_DAY}")

    cooldowns = load_query_cooldown()
    now_ts = time.time()
    active_queries = [q for q in QUERIES if now_ts - cooldowns.get(q, 0) > 900]
    if not active_queries:
        print("All LinkedIn queries are cooling down; exiting.")
        return
    low_traffic = sorted([q for q in active_queries if 'f_JIYN=true' in q], key=lambda q: cooldowns.get(q, 0))
    general = sorted([q for q in active_queries if 'f_JIYN=true' not in q], key=lambda q: cooldowns.get(q, 0))
    # Interleave 1 low-traffic (<10 applicants) + 1 global/remote/India general query so neither starves
    interleaved = []
    for a, b in zip(low_traffic, general):
        interleaved.extend([a, b])
    interleaved.extend(low_traffic[len(general):])
    interleaved.extend(general[len(low_traffic):])
    active_queries = interleaved
    print(f"Active uncooled LinkedIn queries: {len(active_queries)} / {len(QUERIES)} (Under-10-Applicants priority: {len(low_traffic)}, General: {len(general)})")

    for q in active_queries:
        if time.time() - start_ts > 165:
            print("Reached 165s soft rotation budget for LinkedIn; exiting cleanly.")
            break
        _, before_cnt, _, _ = get_stats()
        done = process_search_query(q)
        if done == "AUTH_REQUIRED":
            print("⚠️ [LINKEDIN AUTH REQUIRED] LinkedIn session expired in Chrome Tab 1. Skipping remaining LinkedIn queries cleanly until signed back in.")
            break
        _, after_cnt, _, _ = get_stats()
        if after_cnt == before_cnt:
            cooldowns[q] = time.time()
            save_query_cooldown(cooldowns)
        if done:
            break

    applied_urls, li_count, total, recent_companies = get_stats()
    print(f"\n==========================================")
    print(f"LinkedIn Fast Runner Completed.")
    print(f"LinkedIn Submissions: {li_count}")
    print(f"Grand Total Applied: {total} / {TARGET_TOTAL}")
    print(f"==========================================\n")

if __name__ == "__main__":
    main()
