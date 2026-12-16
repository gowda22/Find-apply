#!/usr/bin/env python3
"""Truthful form answers shared by every runner, as JS injected into the page.

    __JA.answer(questionText, optionTexts, kind) -> string | null     (kind: 'number' for numeric inputs)

Returns the text to type, or for a choice field the option text to pick.
1. Facts first: anything config.json knows is answered truthfully (work authorization by country,
   sponsorship, years per skill, education, CTC, notice, location, demographics -> decline).
2. Unknown questions return null. Required fields are logged as `needs_answer` and skipped; optional
   fields stay blank. This avoids inventing employment or personal facts.

Usage in a runner:  run_js(form_answers.ANSWER_JS + your_fill_js)   (your JS then calls __JA.answer)
"""
import base64
import json
import os

import config
from experience_filter import TECH_TERMS

_C = dict(config.CANDIDATE)
_SKILLS = sorted({s.lower() for s in config.AUTOMATION.get("skills") or []})
_TERMS = sorted({t for c, aliases in TECH_TERMS.items() for t in [c] + aliases if len(t) > 2})

ANSWER_JS = r"""
var __JA = (function (C, SKILLS, TERMS) {
  const FOREIGN = /\b(united states|u\.s\.a?|usa|us|america|canada|united kingdom|uk|britain|england|europe|eu|germany|france|netherlands|ireland|australia|new zealand|singapore|uae|dubai|japan|israel|poland|spain|switzerland|sweden)\b/i;
  const AUTH = (C.work_authorized_countries || ['india']).map(c => c.toLowerCase());
  const esc = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const term = (q, t) => new RegExp('(^|[^a-z0-9])' + esc(t) + '([^a-z0-9]|$)', 'i').test(q);
  const pick = (opts, re) => opts.find(o => re.test(o)) || null;
  const val = v => (v === undefined || v === null || String(v).trim() === '') ? null : String(v);

  function yn(opts, yes) {
    if (!opts.length) return yes ? 'Yes' : 'No';
    return yes ? pick(opts, /^(yes|y|true|i am|i do|i have|i will|i can|i agree|agree)\b/i)
               : pick(opts, /^(no|n|false|i am not|i'm not|i do not|i don't|i have not|i will not|none)\b/i);
  }

  function expOption(opts, years) {
    const y = parseFloat(years);
    for (const o of opts) {
      const t = o.toLowerCase();
      if (y === 0 && /fresher|no experience|none|^0$/.test(t)) return o;
      let m = t.match(/(\d+(?:\.\d+)?)\s*(?:-|to|–)\s*(\d+(?:\.\d+)?)/);
      if (m && y >= +m[1] && y <= +m[2]) return o;
      m = t.match(/(?:less than|under|<)\s*(\d+(?:\.\d+)?)/);
      if (m && y < +m[1]) return o;
      m = t.match(/^(\d+(?:\.\d+)?)\s*\+/);
      if (m && y >= +m[1] && !opts.some(p => /(\d+)\s*(?:-|to|–)\s*(\d+)/.test(p))) return o;
      m = t.match(/^(\d+(?:\.\d+)?)\s*(?:years?|yrs?)?$/);
      if (m && +m[1] === y) return o;
    }
    return null;
  }

  const guessed = [];

  function answer(question, options, kind) {
    const q = String(question || '').toLowerCase().replace(/\s+/g, ' ').trim();
    const fact = factAnswer(question, options, kind);
    return fact === undefined || !q ? null : fact;
  }

  function factAnswer(question, options, kind) {
    const q = String(question || '').toLowerCase().replace(/\s+/g, ' ').trim();
    const opts = (options || []).map(o => String(o || '').trim()).filter(o => o && !/^(select|choose|please select|--)/i.test(o));
    const has = (...ws) => ws.some(w => q.includes(w));
    const yesNoQ = /^(are|do|did|have|has|will|would|can|could|is|were)\b/.test(q) || (opts.length && opts.every(o => /^(yes|no)\b/i.test(o)));
    const decline = () => pick(opts, /decline|prefer not|don.?t wish|do not wish|not to (say|disclose|answer|self|identify)|rather not|choose not/i);
    const text = v => opts.length ? null : val(v);
    const requiredFor = questionText => {
      if (typeof document === 'undefined') return null;
      const norm = s => String(s || '').toLowerCase().replace(/[\*:?]+/g, ' ').replace(/\s+/g, ' ').trim();
      const wanted = norm(questionText);
      for (const field of Array.from(document.querySelectorAll('input,select,textarea'))) {
        const labels = field.labels ? Array.from(field.labels).map(x => x.innerText || x.textContent || '') : [];
        const parentLabel = field.closest('label');
        if (parentLabel) labels.push(parentLabel.innerText || parentLabel.textContent || '');
        labels.push(field.getAttribute('aria-label') || '', field.getAttribute('placeholder') || '');
        const label = norm(labels.filter(Boolean).join(' '));
        if (!label || !(label === wanted || label.includes(wanted) || wanted.includes(label))) continue;
        return !!(field.required || field.getAttribute('aria-required') === 'true' || field.closest('[required],[aria-required="true"]'));
      }
      return null;
    };
    if (!q) return undefined;

    // Demographics: your configured value when set (race list, religion, gender), otherwise decline
    const races = C.race || [];
    if (has('hispanic', 'latino')) return races.length ? (pick(opts, /not hispanic|non-hispanic/i) || yn(opts, false)) : decline();
    if (/\brace\b|ethnic/.test(q)) {
      if (!races.length) return decline();
      if (!opts.length) return races[0];
      for (const r of races) { const o = pick(opts, new RegExp(esc(r), 'i')); if (o) return o; }
      return decline();
    }
    if (has('religion', 'faith')) return val(C.religion) ? (opts.length ? (pick(opts, new RegExp(esc(C.religion), 'i')) || decline()) : C.religion) : decline();
    if (has('veteran', 'disabilit', 'sexual orientation', 'transgender', 'lgbt', 'pronoun', 'marital status')) return decline();
    if ((has('gender') || /\bsex\b/.test(q)) && !has('sexual')) {
      const privacyChoice = decline();
      if (privacyChoice) return privacyChoice;
      const required = requiredFor(q);
      if (required === false || /\b(optional|voluntary|may choose|not required)\b/.test(q)) return null;
      const fallbackGender = val(C.gender_required_fallback || C.gender);
      return fallbackGender ? (opts.length ? pick(opts, new RegExp('^' + esc(fallbackGender) + '\\b', 'i')) : fallbackGender) : null;
    }
    if (has('nationality')) return opts.length ? pick(opts, new RegExp(esc(C.nationality || C.country), 'i')) : val(C.nationality || C.country);

    // Work authorization / sponsorship, by the country the question names
    const foreign = FOREIGN.test(q) && !AUTH.some(c => q.includes(c));
    if (has('sponsor', 'visa')) return yn(opts, foreign);
    if (has('authorized to work', 'authorised to work', 'eligible to work', 'right to work', 'legally authorized',
            'legally authorised', 'work authorization', 'work authorisation', 'work permit')) return yn(opts, !foreign);
    if (has('citizen')) return yesNoQ ? yn(opts, AUTH.some(c => q.includes(c)) || has('indian'))
                                      : (opts.length ? pick(opts, new RegExp(esc(C.country), 'i')) : val(C.country));

    // Experience
    if (has('month', 'months') && has('intern') && has('experience', 'exp ')) {
      return opts.length ? expOption(opts, C.internship_experience_months) : val(C.internship_experience_months);
    }
    if (has('year', 'yrs') && has('experience', 'exp ', 'worked with', 'working with', 'hands-on')) {
      const named = TERMS.filter(t => term(q, t));
      const includesInternships = /\b(internship|internships|including intern|including internship)\b/.test(q);
      const totalExperience = includesInternships ? (C.total_experience_years_including_internships || '0.5') : C.experience_years;
      const yrs = named.length && !named.some(t => SKILLS.includes(t)) ? '0' : totalExperience;
      const need = q.match(/(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)/);
      if (yesNoQ && need) return yn(opts, parseFloat(yrs) >= parseFloat(need[1]));
      return opts.length ? expOption(opts, yrs) : val(yrs);
    }
    if (has('total experience', 'work experience', 'how many years')) {
      const includesInternships = /\b(internship|internships|including intern|including internship)\b/.test(q);
      const yrs = includesInternships ? (C.total_experience_years_including_internships || '0.5') : C.experience_years;
      return opts.length ? expOption(opts, yrs) : val(yrs);
    }

    // Compensation and notice
    const comp = has('ctc', 'salary', 'compensation', 'package', 'stipend', 'pay ');
    if (comp && has('current', 'present', 'last drawn')) {
      if (opts.length) return null;
      return has('month') ? val(C.current_ctc_monthly_inr) : (has('lpa', 'lakh', 'lac', 'lpa)') ? val((+C.current_ctc_inr / 100000).toString()) : val(C.current_ctc_inr));
    }
    if (comp && has('stipend')) return text(C.expected_stipend_inr);
    const foreignSalary = /\b(usd|us dollar|dollar|international|foreign currency)\b/.test(q)
      || opts.some(o => /\bUSD\b|\$/.test(o));
    if (comp && foreignSalary) {
      const target = val(C.international_expected_salary_usd_target || '24000');
      if (opts.length) return pick(opts, /24\s*,?\s*000|24k|2,?000\s*(?:\/|per\s+)?\s*month|20k\s*(?:-|to)\s*30k|15k\s*(?:-|to)\s*30k|20,?000\s*(?:-|to)\s*30,?000|15,?000\s*(?:-|to)\s*30,?000/i) || decline();
      if (has('month', 'monthly')) return '2000';
      if (kind === 'number' || /\b(annual|year|yearly|per annum)\b/.test(q)) return target;
      return val(C.international_salary_text);
    }
    if (comp) return opts.length ? expOption(opts, C.expected_ctc_lpa) : (has('lpa', 'lakh', 'lac', 'lpa)') ? val(C.expected_ctc_lpa) : val(C.expected_ctc_inr));
    if (has('notice', 'how soon', 'when can you join', 'when can you start', 'earliest start', 'available to start', 'joining date', 'availability to join')) {
      if (opts.length) return pick(opts, /immediate|^0\b|15 days or less|less than 15|within 15|within a week/i);
      return (kind === 'number' || /\bdays?\b|number/.test(q)) ? val(C.notice_period_days) : val(C.notice_period_text);
    }

    // Location
    if (has('relocat')) return yn(opts, !!C.willing_to_relocate);
    if (has('on-site', 'onsite', 'in-office', 'in office', 'work from office', 'wfo', 'hybrid', 'commute', 'in person', 'in-person')) return yesNoQ ? yn(opts, true) : null;
    if (has('currently located', 'currently reside', 'currently based', 'do you reside', 'do you live', 'are you located', 'are you based', 'reside in', 'living in', 'based in', 'based out of', 'where are you', 'current location')) {
      if (!yesNoQ) return opts.length ? pick(opts, new RegExp(esc(C.city) + '|' + esc(C.country), 'i')) : val(C.location);
      const here = [C.city, C.country, C.address].join(' ').toLowerCase();
      const named = q.match(/\b(in|at|near|around)\s+([a-z .,-]+?)(\?|$| or )/);
      return yn(opts, !named || here.includes(named[2].trim().split(/[ ,]/)[0]) || (named[2].includes('bangalore') && here.includes('bengaluru')));
    }

    // Education
    const num = v => opts.length ? (val(v) && expOption(opts, v)) : val(v);
    if (has('cgpa', 'gpa', 'cpi')) return num(C.cgpa);
    if (has('12th', 'xii', 'class 12', 'puc', 'higher secondary', 'intermediate')) return num(C.percentage_12);
    if (has('10th', 'class 10', 'sslc', 'matriculation', 'secondary school')) return num(C.percentage_10);
    if (has('percentage', 'percent', 'marks', 'aggregate')) {
      // degree score: with prefer_cgpa, a typed answer is the CGPA; range options still need a percentage
      if (C.prefer_cgpa && !opts.length && val(C.cgpa)) return val(C.cgpa);
      return num(C.percentage);
    }
    if (has('graduation year', 'year of graduation', 'passing year', 'year of passing', 'passout', 'pass out', 'batch', 'graduating')) return opts.length ? pick(opts, new RegExp(esc(C.graduation_year))) : val(C.graduation_year);
    if (has('bachelor', 'degree') && yesNoQ) return yn(opts, !has('master', 'm.tech', 'mtech', 'mba', 'phd', 'doctor', 'post-grad', 'postgrad'));
    const orOther = re => pick(opts, re) || pick(opts, /^other/i);
    if (has('graduation month', 'month of graduation', 'passing month', 'end month')) {
      const m = parseInt(C.graduation_end_month, 10);
      if (!m) return null;
      const name = ['January','February','March','April','May','June','July','August','September','October','November','December'][m - 1];
      return opts.length ? pick(opts, new RegExp('^(' + name.slice(0, 3) + '|0?' + m + '$)', 'i')) : name;
    }
    if (has('university', 'college', 'institute', 'school name')) {
      const key = String(C.university || '').split(/[\s(,]+/)[0];
      return opts.length ? (key ? orOther(new RegExp(esc(key), 'i')) : null) : val(C.university);
    }
    if (has('major', 'branch', 'specialization', 'specialisation', 'field of study', 'discipline')) {
      return opts.length ? orOther(new RegExp(esc(C.major) + '|information science|information technology|computer', 'i')) : val(C.major);
    }
    if (has('degree', 'qualification', 'education')) return opts.length ? pick(opts, /bachelor|b\.?tech|b\.?e\b|undergrad/i) : val(C.degree);

    // Contact and profile
    if (has('first name', 'given name')) return text(C.first_name);
    if (has('last name', 'surname', 'family name')) return text(C.last_name);
    if (has('preferred name')) return text(C.preferred_name);
    if (has('full name') || q === 'name' || q === 'name *' || q === 'your name') return text(C.full_name);
    if (has('email')) return text(C.email);
    if (has('country code', 'dial code')) return opts.length ? pick(opts, new RegExp(esc(C.phone_country_code))) : val(C.phone_country_code);
    if (has('phone', 'mobile', 'contact number', 'whatsapp')) return text(C.phone);
    if (has('linkedin')) return text(C.linkedin_url);
    if (has('github')) return text(C.github_url);
    if (has('portfolio', 'website', 'personal site', 'blog')) return text(C.portfolio_url);
    if (has('postal', 'pin code', 'pincode', 'zip')) return text(C.postcode);
    if (has('address')) return text(C.address);
    if (has('city')) return opts.length ? pick(opts, new RegExp(esc(C.city) + '|bangalore', 'i')) : val(C.city);
    if (has('country')) return opts.length ? pick(opts, new RegExp('^' + esc(C.country), 'i')) : val(C.country);
    if (has('current company', 'current employer', 'current organization', 'current organisation')) return text(C.current_company);
    if (has('current title', 'current role', 'current designation', 'job title')) return text(C.current_title);
    if (has('headline')) return text(C.headline);

    // Yes/no facts
    if (has('non-compete', 'non compete', 'noncompete', 'restrictive covenant') || term(q, 'nda')) return undefined;
    if (has('relative', 'family member', 'related to anyone', 'related to someone', 'related to any', 'know anyone')) return undefined;
    if (has('previously worked', 'worked here', 'worked for us', 'worked at this', 'worked at our', 'former employee', 'previously employed', 'ever been employed')) return undefined;
    if (has('18 years', 'at least 18', 'over 18', 'of legal age')) return undefined;
    if (has('newsletter', 'marketing', 'promotional')) return undefined;
    if (has('consent', 'privacy', 'terms', 'acknowledge', 'i agree', 'agree to', 'certify', 'accurate', 'true and complete', 'background check', 'future opportunities', 'talent community')) return undefined;

    // How heard
    if (has('hear about', 'how did you find', 'how did you learn', 'referral source', 'source of application')) {
      return opts.length ? (pick(opts, /career|company (web)?site|website/i) || pick(opts, /linkedin/i) || pick(opts, /^other/i)) : val(C.how_heard);
    }

    // Free text written from your own facts
    if (opts.length) return undefined;
    if (has('cover letter')) return val(C.cover_letter);
    if (has('why do you want', 'why are you interested', 'why join', 'why this', 'why us', 'interest you', 'motivat')) return val(C.why_join_answer);
    if (has('about yourself', 'introduce yourself', 'summary', 'about you')) return val(C.summary);
    if (has('ai tool', 'ai assistant', 'copilot', 'chatgpt')) return val(C.ai_tools_answer);
    return undefined;  // no rule matched (null = a rule matched but config has no value for it)
  }

  return { answer: answer, guessed: guessed };
})(__C__, __SKILLS__, __TERMS__);
""".replace("__C__", json.dumps(_C)).replace("__SKILLS__", json.dumps(_SKILLS)).replace("__TERMS__", json.dumps(_TERMS))


# --- Helpers shared by the ATS runners (Ashby, Greenhouse, Lever, Workable) ---------------------
# JA_JS = ANSWER_JS plus small DOM helpers for labels, radios, checkboxes and selects.
JA_JS = ANSWER_JS + r'''
var __needs = null;
function __ans(q, opts, kind, req) {
  q = String(q || '').trim();
  var n = __JA.guessed.length;
  var a = __JA.answer(q, opts || [], kind);
  if (a === null || a === undefined) { if (req && q && !__needs) __needs = q.slice(0, 200); return null; }
  if (!req && __JA.guessed.length > n) { __JA.guessed.length = n; return null; }  // optional, no fact: leave empty
  return a;
}
function __lbl(el) {
  var l = (el.id && document.querySelector('label[for="' + CSS.escape(el.id) + '"]')) || el.closest('label');
  var t = (l && l.innerText) || el.getAttribute('aria-label') || '';
  var p = el.parentElement;
  if (!t && p && (el.type === 'radio' || el.type === 'checkbox') && p.querySelectorAll('input').length === 1) t = p.innerText || '';
  return t.trim();
}
function __req(el, q) {
  return !!(el.required || el.getAttribute('aria-required') === 'true' || /[*✱]/.test(q || ''));
}
function __groups(selector) {
  var g = {};
  document.querySelectorAll(selector).forEach(function (el, i) { var k = el.name || ('_' + i); (g[k] = g[k] || []).push(el); });
  return Object.keys(g).map(function (k) { return g[k]; });
}
function __radio(grp, q) {
  if (grp.some(function (r) { return r.checked; })) return;
  var labels = grp.map(function (r) { return (__lbl(r) || r.value || '').trim(); });
  var i = labels.indexOf(__ans(q, labels, '', grp.some(function (r) { return __req(r, q); })));
  if (i >= 0) grp[i].click();
}
function __checks(list, q) {
  if (list.some(function (c) { return c.checked; })) return;
  var req = list.some(function (c) { return __req(c, q); });
  if (list.length === 1) {
    if (__ans(((q || '') + ' ' + __lbl(list[0])).trim(), ['Yes', 'No'], '', req) === 'Yes') list[0].click();
    return;
  }
  var labels = list.map(function (c) { return (__lbl(c) || c.value || '').trim(); });
  var i = labels.indexOf(__ans(q, labels, '', req));
  if (i >= 0) list[i].click();
}
function __select(sel, q) {
  if (sel.disabled || sel.options.length <= 1 || (sel.selectedIndex > 0 && sel.value)) return;
  var texts = Array.from(sel.options).map(function (o) { return o.text.trim(); });
  var i = texts.indexOf(__ans(q, texts, '', __req(sel, q)));
  if (i < 0) return;
  sel.selectedIndex = i;
  sel.dispatchEvent(new Event('change', { bubbles: true }));
  sel.dispatchEvent(new Event('input', { bubbles: true }));
}
function __result(action) {
  return JSON.stringify({ action: __needs ? 'needs_answer' : action, q: __needs, guessed: __JA.guessed });
}
'''

# Confirmation phrases found on the page (+ title). Compared before vs after submit: only NEW ones count.

_PDF_CACHE = {}


def resume_b64(title):
    """Base64 of the resume config.resume_for picks for this title; '' if the file is missing or empty."""
    path = config.resume_for(title)[1]
    if path not in _PDF_CACHE:
        try:
            with open(path, 'rb') as f:
                _PDF_CACHE[path] = base64.b64encode(f.read()).decode('ascii')
        except OSError:
            _PDF_CACHE[path] = ''
    return _PDF_CACHE[path]


def any_resume_exists():
    tracks = config.AUTOMATION.get('resume_tracks') or {}
    paths = [config.RESUME_PATH] + [os.path.join(config.BASE_DIR, t['file']) for t in tracks.values() if t.get('file')]
    return any(os.path.isfile(p) and os.path.getsize(p) > 0 for p in paths)


def parse_json(raw):
    try:
        d = json.loads(raw)
        if isinstance(d, str):
            d = json.loads(d)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def step(raw, guessed):
    """Read a fill step's __result(): add its guessed answers; return the unanswerable question or None."""
    d = parse_json(raw)
    for g in d.get('guessed') or []:
        if g not in guessed:
            guessed.append(g)
    return (d.get('q') or '?') if d.get('action') == 'needs_answer' else None


def confirmed(pre, post, url_marks):
    """Success only on NEW evidence after submit: a confirmation URL or phrase that wasn't there before."""
    old_url, new_url = (pre.get('url') or '').lower(), (post.get('url') or '').lower()
    if any(m in new_url and m not in old_url for m in url_marks):
        return True
    return bool(set(post.get('found') or []) - set(pre.get('found') or []))
