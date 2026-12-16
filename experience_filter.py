#!/usr/bin/env python3
import re
from datetime import datetime, timedelta, timezone

import config

STRICT_SENIOR_BLACKLIST = [
    'senior', 'sr', 'sr.', 'sr ', 'lead', 'principal', 'staff', 'director', 
    'manager', 'head of', 'architect', 'expert', 'mid level', 'mid-level',
    'intermediate', 'experienced', 'sde 2', 'sde 3', 'sde 4', 'sde 5', 'sde2', 'sde3', 'sde4', 'sde5',
    'sde ii', 'sde iii', 'sde iv', 'sde v', 'sde-2', 'sde-3', 'sde-4', 'sde-iv',
    'l2', 'l3', 'l4', 'l5', 'level 2', 'level 3', 'level 4', 'level 5',
    'cto', 'chief', 'vp', 'vice president', 'head', 'distinguished', 
    'fellow', 'engineer ii', 'engineer iii', 'engineer iv', 'engineer 2', 
    'engineer 3', 'engineer 4', 'developer ii', 'developer iii', 'developer iv', 'phd', 'doctorate', 'postdoc'
]

DOMAIN_BLACKLIST = [
    'account executive', 'sales', 'presales', 'pre-sales', 'growth', 'seo', 'content', 'telecall', 
    'customer success', 'customer support', 'support engineer', 'support', 'help desk', 'helpdesk', 'service desk', 'customer care', 'call center',
    'recruiter', 'recruiting', 'sourcer', 'hr', 'talent acquisition', 'talent',
    'human resources', 'marketing', 'market research', 'branding', 'pr', 'public relations',
    'mechanical', 'civil', 'manufacturing', 'industrial', 'product manager', 'product owner', 'technical support',
    'technician', 'field executive', 'back office', 'cad', 'autocad', 'cam', 'telecom',
    'non voice', 'voice process', 'bpo', 'telecaller', 'taxation', 'accountant', 'rcm', 'revenue cycle', 'denials', 'medical billing',
    'auditor', 'audit', 'buyer', 'residential', 'finance', 'accounting', 'tally', 'data entry',
    'trainer', 'teaching', 'mentor', 'instructor', 'hardware', 'electrical', 'mep', 'petroleum', 'geoscientist', 'geophysics',
    'real estate', 'benefits analyst', 'legal', 'counsel', 'compliance', 'people technology',
    'business development', 'business developer', 'operations', 'logistics', 'procurement', 'supply chain', 'campus ambassador', 'ambassador',
    'strategist', 'creative', 'social media', 'copywriter', 'writer', 'technical writer', 'content writer', 'designer', 'communications designer', 'graphic', 'animator', 'marketer',
    'video editing', 'video editor', 'video creator', 'video production', 'videographer', 'video', 'content creator',
    'food', 'kitchen', 'cloud kitchen', 'culinary', 'restaurant', 'f&b', 'chef', 'baker', 'bakery', 'catering', 'dining',
    'hospitality', 'hotel', 'retail', 'store manager', 'merchandiser', 'inventory', 'warehouse', 'cashier', 'housekeeping', 'driver', 'security guard',
    'facilities engineer', 'facilities', 'bms', 'dwdm', 'hvac', 'chiller', 'chillers', 'plumbing', 'construction', 'piping', 'welding', 'fabrication', 'draftsman', 'instrumentation', 'site engineer', 'maintenance', 'commissioning', 'structural analysis', 'structural engineer', 'water resources',
    'chemist', 'chemistry', 'chemical', 'recycling', 'laboratory', 'lab tech', 'lab testing', 'air testing', 'water testing', 'food testing', 'environmental', 'pharma', 'biotech', 'clinical', 'ndt', 'qc', 'iqc', 'qa qc', 'qa/qc',
    'geology', 'geologist', 'microbiologist', 'pathology', 'paramedical', 'nursing', 'nurse', 'mental health', 'therapist', 'physician', 'ai training', 'data annotation', 'annotator', 'paid study', 'paid interview', 'interview on ', 'paid testing', 'crowdtesting',
    'offshore', 'rig', 'drilling', 'refinery', 'avionics', 'uav', 'drone', 'aerospace', 'aeronautical', 'propulsion', 'materials and process', 'hydrodynamics', 'vehicle validation', 'vehicle technical', 'vehicle dynamics', 'power validation', 'metrology', 'radiation', 'battery', 'cell modelling', 'cell modeling', 'product design engineer', 'pcb', 'powertrain', 'electronic warfare', 'engine test', 'gnc', 'rtl', 'soc design', 'asic', 'fpga', 'verilog', 'systemverilog',
    'sap abap', 'sap hana', 'abap', 'salesforce', 'servicenow', 'hubspot', 'scrum master', 'wordpress', 'shopify', 'wix', 'plc', 'cnc', 'scada', 'qpu design'
]

TECH_ALLOWLIST = [
    'software', 'developer', 'engineer', 'sde', 'full stack', 'fullstack', 
    'frontend', 'front end', 'backend', 'back end', 'web developer', 'web development', 'android', 'ios',
    'mobile developer', 'mobile engineer', 'mobile app', 'flutter', 'react native',
    'react', 'python', 'java', 'node', 'django', 'golang', 'c++', 'c#', 'rust', 'typescript', 'kotlin', 'next.js',
    'machine learning', 'artificial intelligence', 'data analyst', 'data engineer',
    'data scientist', 'qa engineer', 'quality assurance', 'sdet', 'programmer', 'cloud engineer', 'cloud developer', 'cloud devops', 'devops', 'sre', 'cyber',
    'ai', 'ml', 'research scientist', 'research engineer', 'platform engineer', 'qa', 'automation engineer', 'test automation',
    'deep learning', 'nlp', 'computer vision', 'llm'
]

BIG_FAMOUS_COMPANIES_BLACKLIST = [
    # FAANG / US Big Tech
    'google', 'amazon', 'microsoft', 'apple', 'meta', 'netflix', 'facebook', 'alphabet inc',
    # Wall Street / Global Banking Giants
    'goldman sachs', 'jpmorgan', 'jpmorganchase', 'jp morgan', 'morgan stanley', 'barclays',
    'standard chartered', 'hsbc', 'citi', 'citigroup', 'wells fargo', 'bank of america',
    'deutsche bank', 'bny mellon', 'ubs', 'credit suisse', 'american express', 'amex',
    'visa', 'mastercard', 'paypal', 'blackrock', 'chubb',
    # Global Hardware, Telecom & Enterprise Tech
    'cisco', 'intel', 'nvidia', 'amd', 'qualcomm', 'oracle', 'sap', 'salesforce',
    'adobe', 'ibm', 'vmware', 'broadcom', 'servicenow', 'texas instruments', 'palantir',
    'stripe', 'coinbase', 'robinhood', 'roblox', 'rubrik', 'bytedance', 'tiktok', 'uber', 'airbnb', 'lyft', 'doordash',
    'atlassian', 'snowflake', 'databricks', 'openai', 'anthropic', 'tesla', 'spacex',
    'walgreens', 'walmart', 'target', 'cvs', 'costco', 'bosch', 'siemens', 'schneider', 'honeywell',
    'united airlines', 'delta air lines', 'american airlines', 'fedex', 'ups', 'boeing', 'lockheed martin', 'general motors', 'ford motor', 'toyota', 'general electric', 'arcelormittal', 'airbus', 'caterpillar', 'thermo fisher', 'ericsson', 'voya financial',
    'samsung', 'sony', 'dell', 'hewlett packard', 'hpe', 'workday', 'spotify', 'netflix',
    'zoom', 'slack', 'dropbox', 'twilio', 'crowdstrike', 'palo alto networks', 'zscaler', 'datadog', 'splunk', 'pinterest', 'reddit', 'instacart', 'asana', 'airtable', 'miro', 'figma', 'canva', 'duolingo', 'affirm', 'klarna', 'revolut', 'chime', 'cloudflare', 'deliveroo', 'doordash', 'anduril', 'nasdaq', 'scopely', 'zoox', 'xpeng', 'horace mann', 'horacemann', 'redwood materials', 'redwoodmaterials', 'toshiba', 'xero', 'smartsheet', 'wpp', 'wppmedia', 'capco', 'mthree', 'qube research', 'quberesearch', 'lucid motors', 'lucidmotors', 'thorlabs', 'rocketlab', 'rocket lab', 'gitlab', 'purestorage', 'pure storage', 'rivian', 'rivianvw', 'scaleai', 'scale ai', 'patreon', 'notion', 'amplitude', 'nice ltd', 'nice systems', 'sonyinteractive', 'sony interactive', 'cerebras', 'lgelectronics', 'lg electronics',
    # Indian IT Giants & Mass Consultancies
    'tcs', 'tata consultancy', 'infosys', 'wipro', 'cognizant', 'accenture',
    'capgemini', 'deloitte', 'pwc', 'ey', 'ernst & young', 'kpmg', 'hcl', 'hcltech',
    'hclsoftware', 'tech mahindra', 'lti', 'ltim', 'ltm', 'ltimindtree', 'mphasis', 'hexaware',
    'genpact', 'mindtree', 'birlasoft', 'zensar', 'kpith', 'kpit', 'cyient', 'ntt',
    'globallogic', 'sopra steria', 'virtusa', 'cgi', 'dxc', 'atos', 'nagarro',
    'sonata software', 'persistent systems', 'sandvik', 'associative', 'ust global', 'coforge', 'l&t',
    # Mega Indian Unicorns / Scale-ups (slim chances via public blast)
    'flipkart', 'swiggy', 'zomato', 'zepto', 'meesho', 'paytm', 'cred', 'phonepe',
    'zoho', 'freshworks', 'razorpay', 'ola', 'groww', 'upstox', 'nykaa', 'lenskart', 'myntra', 'makemytrip', 'reliance', 'jio', 'airtel', 'godrej', 'exl',
    'eurofins', 'infinite computer', 'varun beverages', 'rws', 'epam', 'luxoft', 'altran', 'quest global', 'sutherland', 'teleperformance', 'concentrix', 'wns', 'genpact', 'quess corp', 'ciel hr', 'teamlease', 'randstad', 'adecco', 'manpower',
    # Giant Public Sector PSUs & Energy Conglomerates
    'ongc', 'oil and natural gas', 'iocl', 'hpcl', 'bpcl', 'gail', 'bhel', 'ntpc', 'sail'
]

def _has_term(text, term):
    """Whole-term match that also works for terms like 'c++', '.net', 'l&t', 'node.js'."""
    return re.search(r'(?<![a-z0-9])' + re.escape(term) + r'(?![a-z0-9])', text) is not None


# Tech terms recognised in job text, as canonical -> aliases. Used to measure how much of what a job
# asks for is in your skills list (automation.skills uses the canonical names).
TECH_TERMS = {
    'python': [], 'java': [], 'javascript': ['js'], 'typescript': ['ts'], 'kotlin': [], 'swift': [],
    'c++': ['cpp'], 'c#': [], '.net': ['dotnet', 'asp.net'], 'golang': ['go lang'], 'rust': [], 'ruby': [],
    'rails': ['ruby on rails'], 'php': [], 'laravel': [], 'scala': [], 'dart': [], 'sql': [],
    'react': ['react.js', 'reactjs'], 'react native': [], 'angular': ['angularjs'], 'vue': ['vue.js', 'vuejs'],
    'next.js': ['nextjs'], 'svelte': [], 'redux': [], 'html': ['html5'], 'css': ['css3'], 'tailwind': [],
    'node': ['node.js', 'nodejs'], 'express': ['express.js', 'expressjs'], 'nestjs': ['nest.js'],
    'django': [], 'flask': [], 'fastapi': [], 'spring': ['spring boot', 'springboot'], 'graphql': [],
    'socket.io': ['websocket', 'websockets'], 'webrtc': [], 'microservices': [],
    'android': [], 'ios': [], 'flutter': [],
    'postgresql': ['postgres'], 'mysql': [], 'mongodb': ['mongo'], 'redis': [], 'elasticsearch': [],
    'dynamodb': [], 'oracle': [], 'kafka': [], 'rabbitmq': [], 'bullmq': [],
    'docker': [], 'kubernetes': ['k8s'], 'terraform': [], 'ansible': [], 'jenkins': [], 'ci/cd': ['gitlab ci', 'github actions'],
    'aws': [], 'azure': [], 'gcp': ['google cloud'], 'linux': [], 'bash': ['shell scripting'], 'git': [],
    'jest': [], 'playwright': [], 'selenium': [], 'cypress': [], 'appium': [],
    'machine learning': ['ml'], 'deep learning': [], 'pytorch': [], 'tensorflow': [], 'scikit-learn': ['sklearn'],
    'pandas': [], 'numpy': [], 'llm': ['llms', 'large language model', 'genai', 'generative ai'], 'langchain': [],
    'rag': [], 'nlp': [], 'computer vision': ['opencv'], 'spark': ['pyspark'], 'hadoop': [], 'airflow': [],
    'snowflake': [], 'tableau': [], 'power bi': [], 'whisper': [],
    'penetration testing': ['pentesting', 'vapt'], 'owasp': [], 'burp suite': [], 'nmap': [], 'wireshark': [],
    'metasploit': [], 'siem': ['splunk'], 'oauth': ['oauth2', 'oauth 2.0'], 'jwt': [],
    'salesforce': [], 'sap': [], 'embedded': ['firmware', 'rtos'], 'verilog': ['vlsi'], 'unity': [], 'solidity': [],
}


def match_score(title="", body_text=""):
    """(score 0-100, matched, missing): share of the tech terms a job mentions that are in your skills.
    Returns (None, [], []) when automation.skills is empty (matching disabled)."""
    skills = {s.lower() for s in config.AUTOMATION.get("skills") or []}
    if not skills:
        return None, [], []
    text = f"{title} {body_text}".lower()
    mentioned = [c for c, aliases in TECH_TERMS.items() if any(_has_term(text, t) for t in [c] + aliases)]
    have = [c for c in mentioned if c in skills]
    missing = [c for c in mentioned if c not in skills]
    if not mentioned:
        return 50, [], []
    score = 100 * len(have) / len(mentioned)
    t = (title or "").lower()
    if any(_has_term(t, c) or any(_has_term(t, a) for a in TECH_TERMS[c]) for c in have):
        score += 15  # the title itself names one of your skills
    return min(100, round(score)), have, missing


FOREIGN_PLACES = [
    'united states', 'usa', 'us', 'u.s.', 'canada', 'united kingdom', 'uk', 'london', 'europe', 'emea', 'germany',
    'france', 'netherlands', 'ireland', 'spain', 'poland', 'portugal', 'australia', 'new zealand', 'japan',
    'singapore', 'philippines', 'indonesia', 'vietnam', 'malaysia', 'korea', 'china', 'hong kong', 'taiwan',
    'uae', 'dubai', 'israel', 'brazil', 'mexico', 'latam', 'americas', 'san francisco', 'new york', 'seattle',
]


def is_allowed_location(location="", title=""):
    """True if the job location mentions one of automation.allowed_locations, and neither the location
    nor the title limits it to foreign countries (e.g. "Remote, APAC" + "(Australia/Japan)")."""
    loc = (location or "").lower()
    allowed = config.AUTOMATION.get("allowed_locations") or []
    if not any(_has_term(loc, a) for a in allowed):
        return False
    both = f"{loc} {(title or '').lower()}"
    india = any(_has_term(both, a) for a in allowed if a not in ('apac', 'asia', 'anywhere', 'worldwide', 'global'))
    return india or not any(_has_term(both, f) for f in FOREIGN_PLACES)


UNPAID_TITLE_KEYWORDS = ['unpaid', 'un-paid', 'volunteer', 'voluntary', 'no stipend', 'zero stipend', '0 stipend']

UNPAID_BODY_KEYWORDS = [
    'unpaid internship', 'unpaid position', 'unpaid role', 'unpaid opportunity', 'unpaid job', 'unpaid training',
    'stipend: unpaid', 'salary: unpaid', 'this is an unpaid', 'strictly unpaid',
    'no stipend', 'without stipend', '0 stipend', 'zero stipend', 'stipend: nil', 'stipend: none', 'stipend: ₹0', 'stipend: rs 0', 'stipend: 0',
    'no salary', 'without salary', 'without pay', 'no pay', 'zero pay', '0 pay', 'expenses only', 'commission only', '0 salary',
    'training period without stipend', 'initial two months – training no stipend',
    'volunteer role', 'volunteer position', 'volunteer opportunity', 'volunteer work'
]

def is_unpaid_or_low_salary(title="", salary_str="", body_text=""):
    """
    Validates that a job is NOT unpaid or zero-stipend / zero-salary.
    Rejects any job explicitly mentioning unpaid, zero stipend, no salary, or token/zero compensation.
    """
    t_sal = f"{title} {salary_str}".lower()
    for kw in UNPAID_TITLE_KEYWORDS:
        if re.search(r'\b' + re.escape(kw) + r'\b', t_sal):
            return True, f"Unpaid title/salary keyword matched: '{kw}'"

    sal_clean = (salary_str or "").lower().strip()
    if sal_clean:
        # Reject explicit zero salary like '0 - 0', '₹ 0', 'rs 0', '0 lpa', '0/month'
        if re.match(r'^(?:₹|rs\.?|inr|\$)?\s*0+(?:\.0+)?\s*(?:/\s*(?:mo|month|yr|year)|lpa|lacs?)?$', sal_clean):
            return True, f"Zero salary/stipend string: '{salary_str}'"
        # Reject very low monthly stipends explicitly listed below Rs 2000/month
        m_mo = re.search(r'(?:₹|rs\.?|inr)\s*([\d,]+)(?:\s*-\s*([\d,]+))?\s*(?:/\s*mo|/\s*month|per month)', sal_clean)
        if m_mo:
            try:
                low_amt = int(m_mo.group(1).replace(',', ''))
                high_amt = int(m_mo.group(2).replace(',', '')) if m_mo.group(2) else low_amt
                if high_amt < 2000 or low_amt < 1500:
                    return True, f"Sub-minimum stipend detected: ₹{low_amt}/month"
            except Exception:
                pass

    b_text = (body_text or "").lower()
    for kw in UNPAID_BODY_KEYWORDS:
        if re.search(r'(?<![\w₹])' + re.escape(kw) + r'(?!\w)', b_text):
            return True, f"Unpaid body keyword matched: '{kw}'"
    # Check isolated 'unpaid' in body when referring to role/internship/compensation
    if re.search(r'\b(?:this|position|role|internship|opportunity|stipend|compensation|job)\b[^.\n]{0,40}\bunpaid\b', b_text):
        return True, "Body text indicates unpaid opportunity"

    fee_patterns = (
        r'\bregistration\s+fee\b', r'\brecruitment\s+fee\b', r'\bplacement\s+fee\b',
        r'\btraining\s+fee\b', r'\bapplication\s+fee\b', r'\bcandidate\s+must\s+pay\b',
        r'\bpay\s+(?:a\s+)?(?:fee|charges?)\b', r'\bcharges?\s+(?:are\s+)?applicable\b'
    )
    fee_exempt = any(phrase in b_text for phrase in ('no registration fee', 'no recruitment fee', 'no application fee', 'no training fee', 'no fees'))
    if not fee_exempt:
        for pattern in fee_patterns:
            if re.search(pattern, b_text):
                return True, "Listing appears to require a candidate-paid fee"

    return False, "Paid role"


def is_below_candidate_minimum(title="", salary_str=""):
    """Reject a listed India salary range only when its lowest published amount is below the user's floor."""
    sal = (salary_str or '').lower().replace(',', '')
    if not sal or re.search(r'\b(usd|eur|gbp|cad|aed|sgd|dollar|euro|pound)\b|\$', sal):
        return False, "Salary not comparable to India floor"
    non_it = any(term in (title or '').lower() for term in
                 ('business analyst', 'product analyst', 'operations analyst', 'mis analyst', 'data analyst', 'reporting analyst'))
    floor = float(config.CANDIDATE.get('minimum_ctc_non_it_inr' if non_it else 'minimum_ctc_it_inr', 480000 if non_it else 300000))
    floor_lpa = floor / 100000
    m = re.search(r'(\d+(?:\.\d+)?)\s*(?:-|to|–)\s*(\d+(?:\.\d+)?)\s*(?:lpa|lakhs?|lacs?)', sal)
    if m:
        low_lpa = float(m.group(1))
        if low_lpa < floor_lpa:
            return True, f"Published salary starts below candidate minimum ({low_lpa:g} < {floor_lpa:g} LPA)"
        return False, "Published salary meets candidate minimum"
    m = re.search(r'(\d+(?:\.\d+)?)\s*(?:lpa|lakhs?|lacs?)', sal)
    if m and float(m.group(1)) < floor_lpa:
        return True, f"Published salary is below candidate minimum ({m.group(1)} < {floor_lpa:g} LPA)"
    m = re.search(r'(?:₹|rs\.?|inr)\s*(\d+)\s*(?:-|to|–)?\s*(\d+)?\s*(?:/\s*(?:month|mo)|per\s+month|monthly)\b', sal)
    if m:
        low_monthly = int(m.group(1))
        if low_monthly * 12 < floor:
            return True, f"Published monthly salary is below candidate minimum (₹{low_monthly}/month)"
    return False, "Published salary meets or may meet candidate minimum"

def is_big_famous_company(company_name=""):
    """Optional company-size filter; personalized profiles can include all employers."""
    if not config.AUTOMATION.get('exclude_big_companies', False):
        return False, "Company-size exclusions disabled"
    if not company_name:
        return False, "No company name provided"
    comp_clean = company_name.lower().strip()
    for mnc in BIG_FAMOUS_COMPANIES_BLACKLIST:
        if len(mnc) <= 4 or ' ' not in mnc and len(mnc) <= 5:
            if _has_term(comp_clean, mnc):
                return True, f"Big company matched: '{mnc}'"
        elif mnc in comp_clean:
            return True, f"Big company matched: '{mnc}'"
    return False, "Company allowed"


def _target_role_matches(title):
    text = re.sub(r'[^a-z0-9+#.]+', ' ', (title or '').lower()).strip()
    roles = (config.AUTOMATION.get('target_roles') or []) + (config.AUTOMATION.get('target_role_aliases') or [])
    return any(re.search(r'(?<![a-z0-9])' + re.escape(re.sub(r'[^a-z0-9+#.]+', ' ', role.lower()).strip()) + r'(?![a-z0-9])', text)
               for role in roles if role)


def posting_age_days(date_str):
    """Return a best-effort age in days, or None when the posting age is unknown."""
    if not date_str:
        return None
    s = str(date_str).lower().strip()
    if any(k in s for k in ('just now', 'today', 'few hours', 'hour ago', 'hours ago', 'min ago', 'mins ago', 'minute ago', 'minutes ago')):
        m = re.search(r'(\d+(?:\.\d+)?)\s*(?:h|hour|hours)', s)
        return float(m.group(1)) / 24 if m else 0.0
    m = re.search(r'(\d+)\s*(?:d|day|days)\b', s)
    if m:
        return float(m.group(1))
    m = re.search(r'(\d+)\s*(?:w|week|weeks)\b', s)
    if m:
        return float(m.group(1)) * 7
    m = re.search(r'(\d+)\s*(?:mo|month|months)\b', s)
    if m:
        return float(m.group(1)) * 30
    m_iso = re.search(r'(\d{4}-\d{2}-\d{2}(?:[t ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:z|[+-]\d{2}:?\d{2})?)?)', s)
    if m_iso:
        raw = m_iso.group(1).replace(' ', 'T').replace('z', '+00:00')
        try:
            if 't' in raw.lower():
                dt = datetime.fromisoformat(raw.upper())
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return max(0.0, (datetime.now(timezone.utc) - dt).total_seconds() / 86400)
            dt = datetime.strptime(raw, '%Y-%m-%d').date()
            return max(0.0, (datetime.now().date() - dt).days)
        except Exception:
            pass
    # Calendar dates without a year, including 'Dec 5' and '5 Dec'.
    for fmt in ('%b %d', '%B %d', '%d %b', '%d %B'):
        try:
            dt = datetime.strptime(re.sub(r'\b(\d)(st|nd|rd|th)\b', r'\1', s.title()), fmt)
            dt = dt.replace(year=datetime.now().year)
            age = (datetime.now().date() - dt.date()).days
            if age < -1:
                dt = dt.replace(year=dt.year - 1)
                age = (datetime.now().date() - dt.date()).days
            return max(0.0, float(age))
        except Exception:
            pass
    if any(k in s for k in ('30+', 'year ago', 'years ago')):
        return 30.0
    return None


def is_posted_within_48_hours(date_str):
    """Compatibility wrapper: accept jobs through the configured age window (up to 30 days)."""
    age = posting_age_days(date_str)
    if age is None:
        return True, "Posting age unknown; keep for source-query validation"
    max_days = float(config.AUTOMATION.get('max_posting_age_days', 2))
    if age <= max_days:
        return True, f"Posting age {age:.1f} days (within {max_days:g}-day window)"
    return False, f"Posting age {age:.1f} days exceeds {max_days:g}-day window"


def posting_priority_score(date_str, resume_match=0, location=""):
    """Order preferred locations first, then recency tier and verified resume fit."""
    loc = (location or '').lower()
    if _has_term(loc, 'bengaluru') or _has_term(loc, 'bangalore'):
        loc_score = 500
    elif _has_term(loc, 'karnataka'):
        loc_score = 400
    elif 'remote' in loc and any(k in loc for k in ('india', 'from india', 'work from india')):
        loc_score = 300
    elif _has_term(loc, 'india'):
        loc_score = 200
    elif 'remote' in loc:
        loc_score = 100
    else:
        loc_score = 0
    age = posting_age_days(date_str)
    if age is None:
        age_score = 0
    elif age <= 1:
        age_score = 50
    elif age <= 2:
        age_score = 40
    elif age <= 7:
        age_score = 30
    elif age <= 15:
        age_score = 20
    else:
        age_score = 10
    return loc_score + age_score + max(0, float(resume_match or 0)) / 10


def is_allowed_location(location="", title="", body_text=""):
    """Accept prioritized India locations and international remote roles explicitly open to India."""
    loc = (location or '').lower()
    text = f"{loc} {(title or '').lower()} {(body_text or '').lower()}"
    if not loc:
        return True
    if any(_has_term(loc, place) for place in ('bengaluru', 'bangalore', 'karnataka')):
        return True
    if _has_term(loc, 'india') or 'remote india' in loc or 'work from india' in text:
        return True
    if 'remote' not in text and not any(_has_term(loc, x) for x in ('worldwide', 'global', 'anywhere')):
        return False
    india_terms = ('from india', 'in india', 'india-based', 'india based', 'india applicants',
                   'candidates in india', 'work from india', 'remote - india', 'remote, india',
                   'worldwide', 'global remote', 'anywhere in the world')
    international_remote = any(term in text for term in india_terms)
    if international_remote:
        return True
    # Ambiguous remote listings do not prove that employees may work from India.
    return False

def is_valid_experience(title, exp_str="", url="", body_text=""):
    """
    Validates that:
    1. Minimum required experience is at most automation.max_min_years (default 1).
    2. No senior/lead/intermediate keywords or incompatible graduation-batch restriction.
    """
    title_lower = (title or "").lower()
    max_min = int(config.AUTOMATION.get("max_min_years", 1))

    # 1. Reject any senior / mid-level title keywords
    for sb in STRICT_SENIOR_BLACKLIST:
        if re.search(r'\b' + re.escape(sb) + r'\b', title_lower):
            return False, f"Senior title keyword matched: '{sb}'"

    # Reject explicit non-candidate-year passout restrictions (defaults to 2026 batch)
    grad_year = str(config.CANDIDATE.get("graduation_year", "2026")).strip()
    gy = int(grad_year) if grad_year.isdigit() and len(grad_year) == 4 else 2026
    others = "|".join(str(y) for y in range(gy - 4, gy + 4) if y != gy)
    later = "|".join(str(y) for y in range(gy + 1, gy + 4))
    later2 = "|".join(str(y)[2:] for y in range(gy + 1, gy + 4))
    combined_title_exp = f"{title} {exp_str}".lower()
    if re.search(rf'\bonly\s*(?:{others})\s*(?:pass\s*out|batch|grad)', combined_title_exp) or \
       re.search(rf'(?:{others})\s*(?:pass\s*out|batch)\s*only', combined_title_exp) or \
       re.search(rf'\b(?:summer|spring|fall|winter)\s*(?:{later})\b|\b(?:{later})\s*[–-]?\s*(?:summer\s*)?(?:intern|internship|co-op)\b', combined_title_exp) or \
       re.search(rf"\b(?:new\s*grad(?:uate)?|class\s*of|batch)\s*(?:'|’|20)?(?:{later2})\b|(?:^|[\s(])(?:'|’)\s*(?:{later2})\b", combined_title_exp):
        return False, f"Restricted to non-{grad_year} graduation batch"

    # 2. Extract ranges from text and exp_str
    clean_text = f"{title} {exp_str} {body_text}".lower()
    ranges_found = []

    text_patterns = [
        r'(?<![a-z0-9])(\d{1,2})\s*(?:to|-|–)\s*(\d{1,2})\s*(?:years?|yrs?|yoe)\b',
        r'(?<![a-z0-9])(\d{1,2})\s*(?:to|-|–)\s*(\d{1,2})(?![a-z0-9])' if (exp_str and not body_text) else None
    ]
    # Also catch bare numeric ranges directly in job titles (e.g. "React Native Developer _2 to 4")
    title_bare_ranges = re.findall(r'(?<![a-z0-9])(\d{1,2})\s*(?:to|-|–)\s*(\d{1,2})(?![a-z0-9])', title_lower)
    for s_str, e_str in title_bare_ranges:
        try:
            s_i, e_i = int(s_str), int(e_str)
            if s_i <= 15 and e_i <= 20 and e_i >= s_i:
                ranges_found.append((s_i, e_i))
        except Exception:
            pass
    for pat in text_patterns:
        if not pat: continue
        target = exp_str.lower() if pat == text_patterns[1] else clean_text
        matches = re.findall(pat, target)
        for s_str, e_str in matches:
            try:
                ranges_found.append((int(s_str), int(e_str)))
            except:
                pass

    if url:
        url_matches = re.findall(r'(\d+)-to-(\d+)-years', url.lower()) + re.findall(r'(\d+)-(\d+)-years', url.lower())
        for s_str, e_str in url_matches:
            try:
                ranges_found.append((int(s_str), int(e_str)))
            except:
                pass

    if ranges_found:
        for start, end in ranges_found:
            if start > max_min:
                return False, f"Minimum experience too high: requires {start}-{end} YOE (max min {max_min})"
        return True, f"Valid entry-level range ({', '.join(f'{a}-{b}' for a, b in sorted(set(ranges_found)))} YOE)"

    # 3. Plus patterns like '1+ years', '3+ years'
    combined = f"{clean_text} {url}".lower()
    for m_plus in re.finditer(r'\b(\d+)\s*\+\s*(?:years?|yrs?)', combined):
        if int(m_plus.group(1)) > max_min:
            return False, f"Plus pattern requires minimum {m_plus.group(1)} YOE"

    # 4. Standalone 'N years' -- only in title/exp field/url; in a JD body it is usually not a requirement
    #    ("4 year degree", "grew 3x in 2 years"). Body requirements are checked in step 5.
    short = f"{title} {exp_str} {url}".lower()
    for s in re.findall(r'\b(\d+)\s*(?:years?|yrs?)\b', short):
        if int(s) > max_min:
            return False, f"Requires {s} years"

    # 5. Body text: 'N years of experience' or a requirements line naming N years
    if body_text:
        body_snippet = body_text[:5000].lower()
        for m in re.finditer(r'\b(\d+)\s*(?:years?|yrs?)\s*(?:of\s*)?(?:[\w-]+\s*){0,4}?(?:experience|exp\b)', body_snippet):
            if int(m.group(1)) > max_min:
                return False, f"Body requires {m.group(1)} years experience"
        m = re.search(r'(?:requirements|qualifications|experience required|minimum experience)[^.\n]{1,120}?\b(\d+)\+?\s*(?:years?|yrs?)\b(?!\s*(?:degree|course|program))', body_snippet)
        if m and int(m.group(1)) > max_min:
            return False, f"Body requires {m.group(1)} years experience"

    return True, "Valid Fresher / Entry Level Role"

def is_valid_fresher_job(title, exp_str="", url="", date_str="", body_text="", company_name="", salary_str="", location=None):
    """
    Combined validation:
    1. User-selected target role (or generic tech allowlist when no target list is configured)
    2. Domain exclusions, except roles explicitly selected by the user
    3. Not unpaid
    4. Minimum experience <= automation.max_min_years
    5. Recency (posted <= 48 hours)
    6. Location (only when `location` is passed) in automation.allowed_locations
    7. Resume match score >= automation.min_match_score (only when body_text is given)
    """
    t_lower = (title or "").lower()
    target_match = _target_role_matches(title)

    for st in config.AUTOMATION.get("skip_stacks") or []:
        if _has_term(t_lower, st.lower()):
            return False, f"Stack you skip: {st}"

    # 1. Respect the user's explicit role list when present.
    configured_roles = config.AUTOMATION.get('target_roles') or []
    if configured_roles and not target_match:
        return False, "Title does not match a selected target role"

    # 2. Reject unrelated domains, except explicitly selected role titles.
    t_clean = t_lower.replace("recruiter recently active", "").replace("recruiter active", "")
    if not target_match:
        for db in DOMAIN_BLACKLIST:
            if re.search(r'\b' + re.escape(db) + r'\b', t_clean):
                return False, f"Non-tech / Blacklisted domain: {db}"

    # 3. Targeted non-tech roles are allowed when explicitly selected.
    has_tech = False
    for ta in TECH_ALLOWLIST:
        if re.search(r'\b' + re.escape(ta) + r'\b', t_lower):
            has_tech = True
            break
    if not has_tech and not target_match:
        return False, "Title does not match software/tech engineering allowlist"

    # 4. Apply company-size exclusions only when enabled in config.
    is_big, big_reason = is_big_famous_company(company_name)
    if is_big:
        return False, big_reason

    # 5. Reject unpaid listings, candidate-paid fees, and zero-pay roles.
    is_unpaid, unpaid_reason = is_unpaid_or_low_salary(f"{title} {url}", salary_str, body_text)
    if is_unpaid:
        return False, unpaid_reason
    low_salary, salary_reason = is_below_candidate_minimum(title, salary_str)
    if low_salary:
        return False, salary_reason

    # 6. Check experience
    exp_ok, exp_reason = is_valid_experience(title, exp_str, url, body_text)
    if not exp_ok:
        return False, exp_reason

    # 7. Prioritize the first 48 hours, then retain suitable open postings up to 30 days.
    if date_str:
        rec_ok, rec_reason = is_posted_within_48_hours(date_str)
        if not rec_ok:
            return False, rec_reason
        age = posting_age_days(date_str)
        if age is not None and age > 7:
            if not body_text:
                return False, f"Posting age {age:.0f} days; full description is needed to verify fit"
            score, _, _ = match_score(title, body_text)
            threshold = 85 if age > 15 else 65
            if score is not None and score < threshold:
                return False, f"Older posting requires a highly suitable match ({threshold}+); got {score}"

    # 8. Location; international remote jobs must explicitly allow working from India.
    if location is not None and not is_allowed_location(location, title, body_text):
        return False, f"Location not allowed: '{location}'"

    # 9. Resume match (needs the JD text; card-level checks without a body skip this)
    score_note = ""
    if body_text:
        score, have, missing = match_score(title, body_text)
        if score is not None:
            if score < int(config.AUTOMATION.get("min_match_score", 35)):
                sap_entry = ('sap' in t_lower and any(term in t_lower for term in ('trainee', 'associate', 'graduate', 'junior')))
                sap_experience_required = bool(re.search(r'\b(?:\d+\+?\s*years?|prior|previous)\b[^.\n]{0,50}\b(?:sap|abap)\b', body_text.lower()))
                if not (sap_entry and not sap_experience_required):
                    return False, f"Low resume match {score} (have {have}, missing {missing})"
            score_note = f", Match: {score}"

    return True, f"Valid Tech Fresher Job (Company: {company_name or 'OK'}, Exp: {exp_reason}, Recency: {date_str or '<=48h query'}{score_note})"

if __name__ == '__main__':
    tests = [
        ("Software Engineer", "0-3 Yrs", "url-0-to-3-years", "1 day ago", "", "TechStartup Labs", "₹6 LPA"),
        ("Python Developer", "0-2 Yrs", "url-0-to-2-years", "Today", "", "Google", "₹20 LPA"),
        ("Unpaid Web Development Intern", "0-1 Yrs", "url-intern", "Today", "", "SmallFirm", "Unpaid"),
        ("Frontend Developer", "0-1 Yrs", "url-0-to-1-years", "Few Hours Ago", "", "InnovateTech", "₹8 LPA"),
        ("Senior Developer", "0-3 Yrs", "url-senior", "Today", "", "NextGen AI", "₹12 LPA"),
        ("AI / ML Intern", "Fresher", "url-intern", "Today", "", "VentureScale", "₹25,000/month")
    ]
    for t in tests:
        res, reason = is_valid_fresher_job(t[0], t[1], t[2], t[3], "", t[5], t[6])
        print(f"[{res}] {t[0]} at {t[5]} ({t[1]} | {t[3]} | {t[6]}) -> {reason}")
