"""Exact-match reusable job application answer bank.

Only explicit user-provided answers are reused. Privacy/consent, EEO and
attestations are NEVER auto-checked from a cross-employer answer bank.
"""
import json,re
from pathlib import Path

DO_NOT_AUTOFILL=('consent','agree to','attest','certify','terms of service','privacy policy','disability','veteran status','race','ethnicity','gender')

def normalized_label(s):
    return re.sub(r'\s+',' ',re.sub(r'[^a-z0-9 ]+',' ',(s or '').lower())).strip()

def load_bank(root):
    p=Path(root)/'private/question_bank.json'
    try:return json.loads(p.read_text(encoding='utf-8'))
    except FileNotFoundError:return {}

def save_bank(root,bank):
    p=Path(root)/'private/question_bank.json';p.parent.mkdir(exist_ok=True)
    p.write_text(json.dumps(bank,indent=2,ensure_ascii=False),encoding='utf-8')

def safe_answer(label,bank):
    name=normalized_label(label)
    if not name or any(x in name for x in DO_NOT_AUTOFILL):return None
    return bank.get(name)
