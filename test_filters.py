#!/usr/bin/env python3
"""Self-check for the job filter, matching and OTP parsing. Run: python3 test_filters.py"""
import config
config.AUTOMATION.update({
    "skills": ["python", "react", "node", "typescript", "postgresql", "docker"],
    "skip_stacks": ["flutter", ".net"], "max_min_years": 1, "min_match_score": 35,
})
import experience_filter as ef
import otp_helper as otp

U = ef.is_unpaid_or_low_salary
assert not U("SDE Intern", "", "We offer a 10000 stipend per month")[0]
assert not U("SDE Intern", "", "Trusted by 100 paying customers, no paywall")[0]
assert U("SDE Intern", "", "This is an unpaid internship")[0]
assert U("SDE Intern", "", "There is no stipend for this role")[0]

V = ef.is_valid_experience
assert V("Software Engineer", "", "", "Bachelor's or a 4 year degree in CS")[0]
assert V("Software Engineer", "", "", "We grew 3x in 2 years.")[0]
assert V("Software Engineer", "", "", "1+ years of experience with Python")[0]
assert V("Software Engineer", "1-3 Yrs")[0]
assert not V("Software Engineer", "", "", "2+ years of experience required")[0]
assert not V("Software Engineer", "", "", "Minimum 3 years of hands-on experience")[0]
assert not V("Software Engineer", "2-5 Yrs")[0]
assert not V("Senior Software Engineer")[0]
assert not V("Software Engineer Intern - Summer 2027")[0]

F = ef.is_valid_fresher_job
assert not F("Product Owner - Software", company_name="X")[0]
assert not F("Flutter Developer", company_name="X")[0]
assert not F("Backend Engineer", company_name="L&T Technology Services")[0]
assert F("Backend Engineer", company_name="Lattice Labs")[0]
assert not F("Backend Engineer", company_name="X", location="Remote - US")[0]
assert not F("Backend Engineer", company_name="X", location="Remote")[0]
assert F("Backend Engineer", company_name="X", location="Bengaluru, Karnataka")[0]
assert F("Backend Engineer", company_name="X", location="Remote - India")[0]
assert not F("SecOps Engineer (New Zealand/Australia/Japan)", company_name="X", location="Remote, APAC")[0]
assert F("Backend Engineer", company_name="X", location="Remote, APAC")[0]
assert F("Backend Engineer", company_name="X", location="Bengaluru; London")[0]
good_jd = "You will build APIs in Python and Node with PostgreSQL, React frontends, Docker."
bad_jd = "Work on our Angular and .NET stack with Azure, Kubernetes, Terraform and C#."
assert F("Backend Engineer", body_text=good_jd, company_name="X")[0]
assert not F("Backend Engineer", body_text=bad_jd, company_name="X")[0]
assert ef.match_score("Python Developer", good_jd)[0] > ef.match_score("Python Developer", bad_jd)[0]

P = ef.is_posted_within_48_hours
assert not P("2020-01-01 10:00:00")[0]
assert not P("2020-01-01T10:00:00.000Z")[0]
assert P("2 days ago")[0] and not P("3 days ago")[0]

E = otp.extract_code
assert E("<p>Hi</p><b>Welcome</b><p>Your verification code is 482913</p>") == "482913"
assert E("Your verification code expires soon: 482913") == "482913"
assert E("Use code <strong>A7K2Q9XB</strong> to verify") == "A7K2Q9XB"
assert E("Copy this code into the security code field on your application: qXbTzRwa") == "qXbTzRwa"
assert E("Order #55821 shipped to 560001") is None
assert E("Security code: 2025") is None  # looks like a year
# Form answers (JS) -- needs node; skipped if node isn't installed
import json, shutil, subprocess
config.CANDIDATE.update({"expected_ctc_inr": "800000", "expected_ctc_lpa": "8", "notice_period_days": "0", "notice_period_text": "Immediate", "graduation_end_month": "08", "major": "Computer Science & Engineering", "race": ["East Asian", "Asian"], "religion": "Sikh", "nationality": "Indian", "prefer_cgpa": True, "cgpa": "8.5", "percentage": "80", "percentage_12": "80", "gender": "Male", "city": "Bengaluru", "country": "India", "experience_years": "1"})
import importlib, form_answers
importlib.reload(form_answers)
cases = [
    ("Are you legally authorized to work in the United States?", ["Yes", "No"], "No"),
    ("Will you now or in the future require visa sponsorship to work in the US?", ["Yes", "No"], "Yes"),
    ("Are you authorized to work in India?", ["Yes", "No"], "Yes"),
    ("Do you require sponsorship?", ["Yes", "No"], "No"),
    ("Gender", ["Female", "Male", "Decline to self-identify"], "Male"),
    ("Race", ["White", "Asian (Not Hispanic or Latino)", "East Asian", "Decline"], "East Asian"),
    ("Ethnicity", ["White", "Asian", "Decline"], "Asian"),
    ("Are you Hispanic or Latino?", ["Yes", "No", "Decline"], "No"),
    ("Religion", ["Christian", "Sikh", "Muslim", "Prefer not to say"], "Sikh"),
    ("Nationality", ["American", "Indian"], "Indian"),
    ("Do you have experience with distributed tracing?", ["Yes", "No"], "Yes"),
    ("Gender", ["Female", "Male"], "Male"),
    ("How many years of experience do you have with Kubernetes?", [], "0"),
    ("How many years of experience do you have with Python?", [], "1"),
    ("Years of experience", ["0-1 years", "1-3 years", "3+ years"], "0-1 years"),
    ("Total expected CTC per year (in INR)", [], "800000"),
    ("Notice period (in days)", [], "0"),
    ("Notice period", [], "Immediate"),
    ("Are you currently located in Pune?", ["Yes", "No"], "No"),
    ("Are you currently located in Bangalore?", ["Yes", "No"], "Yes"),
    ("Do you have 3+ years of Python experience?", ["Yes", "No"], "No"),
    ("Do you have 1+ years of experience with React?", ["Yes", "No"], "Yes"),
    ("Rate your Java skills from 1-10", [], "7"),
    ("Are you comfortable working night shifts?", ["Yes", "No"], "Yes"),
    ("Have you ever been convicted of a crime?", ["Yes", "No"], "No"),
    ("Do you have a valid passport?", [], "Yes"),
    ("Describe a challenging project", [], config.CANDIDATE["fallback_text"]),
    ("Are you a protected veteran?", ["Yes", "No"], None),
    ("Expected CTC (in lacs)", [], "8"),
    ("Which of these have you used?", ["Kubernetes", "Python", "Go"], "Python"),
    ("12th percentage", ["Below 60%", "60-75%", "75-90%", "Above 90%"], "75-90%"),
    ("Graduation percentage", [], "8.5"),
    ("Aggregate marks in B.Tech", ["60-75%", "75-90%"], "75-90%"),
    ("Graduation month", ["January", "July", "August"], "August"),
    ("Field of study", ["Mechanical", "Computer Science", "Other"], "Computer Science"),
    ("University", ["IIT Bombay", "Other"], "Other"),
    ("Are you comfortable with our standard working hours?", ["Yes", "No"], "Yes"),
    ("Do you have experience related to REST APIs?", ["Yes", "No"], "Yes"),
    ("Have you worked at a startup before?", ["Yes", "No"], "Yes"),
    ("Do you have a master's degree?", ["Yes", "No"], "No"),
    ("Do you have a bachelor's degree?", ["Yes", "No"], "Yes"),
    ("Are you related to anyone working here?", ["Yes", "No"], "No"),
    ("Have you signed a non-compete?", ["Yes", "No"], "No"),
]
if shutil.which("node"):
    js = form_answers.ANSWER_JS + "\nconst cases = " + json.dumps(cases) + ";\n" + \
        "console.log(JSON.stringify(cases.map(c => __JA.answer(c[0], c[1]))));" + \
        "if (__JA.answer('Notice period', [], 'number') !== '0') throw new Error('numeric notice');"
    got = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)
    bad = [(c[0], c[2], g) for c, g in zip(cases, got) if g != c[2]]
    assert not bad, bad
else:
    print("(node not installed: skipped form-answer checks)")
print("all checks passed")
