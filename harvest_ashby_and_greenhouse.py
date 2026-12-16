#!/usr/bin/env python3
import json
import time
import re
import requests
import os
import csv
import html
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from experience_filter import is_valid_fresher_job, is_big_famous_company, match_score, posting_priority_score
import config


def _plain(text):
    return re.sub(r'<[^>]+>', ' ', html.unescape(text or ''))


def _scored(item, title, desc):
    score, _, _ = match_score(title, desc)
    item['score'] = score if score is not None else ''
    item['track'] = config.resume_for(title)[0]
    item['priority'] = posting_priority_score(
        item.get('date') or item.get('posted_at') or item.get('published_at'),
        score if score is not None else 50,
        item.get('location') or item.get('loc') or ''
    )
    return item


def _save_queue(path, jobs):
    jobs.sort(key=lambda j: (j.get('priority') or 0, j.get('score') or 0), reverse=True)
    config.write_json_atomic(path, jobs)

APPLIED_CSV = config.APPLIED_CSV
ASHBY_QUEUE = '/tmp/vetted_ashby_today.json'
GH_QUEUE = '/tmp/vetted_greenhouse_today.json'
LEVER_QUEUE = '/tmp/lever_batch16_queue.json'
WORKABLE_QUEUE = '/tmp/vetted_workable_today.json'

ASHBY_COMPANIES = [
    'SigNoz', 'Supabase', 'Linear', 'Perplexity', 'Tavus',
    'Deepgram', 'Cerebras', 'Baseten', 'Gradera', 'Suno', 'LangChain',
    'ElevenLabs', 'Headout', 'Ema', 'Airbound', 'Modal',
    'Resend', 'Railway', 'Replit', 'Runway', 'Synthesia',
    'Harvey', 'Dust', 'Fireworks', 'AnyScale', 'Pinecone',
    'Cohere', 'LlamaIndex', 'Render', 'Neon', 'Vercel',
    'Pika', 'Midjourney', 'Cartesia', 'Exa', 'Writer', 'Vapi', 'LiveKit',
    'Warp', 'Zed', 'Weaviate', 'LanceDB', 'Prefect', 'Airbyte',
    'Cube', 'Sanity', 'Inngest', 'Axiom',
    'posthog', 'clerk', 'firecrawl', 'plane', 'attio', 'mintlify', 'temporal', 'tldraw',
    'clickhouse', 'cognition', 'cursor', 'lovable', 'n8n', 'factory', 'twenty', 'amplitude',
    'sentry', 'workos', 'hyperbolic', 'astronomer', 'runpod', 'magic', 'zapier',
    'hex', 'deepnote', 'drata', 'oyster', 'speakeasy', 'knock', 'black-forest-labs', 'dagster',
    'motherduck', 'braintrust', 'krea', 'notion', 'glide', 'reform', 'feathery',
    'bland', 'lightning', 'encord', 'roboflow', 'seldon', 'skypilot', 'crusoe', 'd-matrix', 'etched', 'poolside', 'sweep', 'genspark', 'vantage', 'neptune',
    'authzed', 'chalk', 'checkly', 'coalesce', 'cube', 'databook', 'datafold', 'doppler', 'envoy', 'flock', 'ghost', 'gitbook', 'glitch', 'kestra', 'kong', 'nylas', 'ollama', 'orbit', 'plasma', 'redis', 'rerun', 'restate', 'rivet', 'stream', 'twelve', 'unstructured', 'vector', 'vultr', 'zilliz',
    'fal-ai', 'coder', 'ideogram', 'mem0', 'lightdash',
    'openrouter', 'infisical', 'smallstep', 'matter-labs', 'apollo', 'plaid', 'ramp', 'vanta', 'socket', 'secureframe',
    'vastai', 'paradigm', 'uniswap', 'alchemy', 'astronomer', 'docker', 'webflow', 'factory',
    'scout-ai', 'benchling', 'hyphenate', 'range', 'quora', 'pylon', 'aurelian', 'valon', 'close', 'owner', 'fanvue', 'brm',
    'patreon', 'geniusai', 'first-resonance', 'integrate', 'ctgt', 'amplify', 'n1', 'afterquery',
    'canals', 'character', 'mux', 'synthetic', 'kira', 'vibe', 'baseten', 'parallel', 'sentilink', 'cohere', 'glide',
    'aiprise', 'aisle', 'aspora', 'atlan', 'atlys', 'avoca', 'bolna', 'browserbase', 'bureau', 'commure',
    'composio', 'cynlr', 'diagrid', 'e2b', 'genera', 'metaforms', 'navi', 'sarvam', 'secfix', 'smallest',
    'emergent', 'atomicwork', 'kognitos', 'nurix', 'sprinto', 'plivo', 'hasura', 'appsmith', 'cal', 'tooljet',
    'superops', 'zluri', 'spendflo', 'topmate',
    'atomic', 'codat', 'coderabbit', 'column', 'depot', 'finch', 'greptile', 'incident',
    'letta', 'mastra', 'materialize', 'merge', 'method', 'moderntreasury', 'namespace',
    'nango', 'novel', 'numeric', 'omni', 'paddle', 'paragon', 'patronus', 'persona',
    'polar', 'rho', 'rillet', 'sardine', 'scalar', 'steel', 'stigg', 'triggerdev', 'unit', 'zero',
    'even', 'rescale', 'scaler', 'spotdraft', 'sugarai', 'clickup', 'hedra', 'parspec', 'speechmatics'
]

GREENHOUSE_COMPANIES = [
    'figma', 'retool', 'webflow', 'miro', 'loom', 'rippling', 'gusto',
    'carta', 'ramp', 'plaid', 'checkr', 'scaleai', 'docker', 'hashicorp', 'dbtlabs',
    'cockroachlabs', 'confluent', 'elastic', 'automattic', 'zapier', 'canva',
    'lattice', 'samsara', 'toast', 'duolingo', 'brex', 'benchling', 'affirm',
    'snyk', 'contentful', 'vanta', 'ironclad', 'airtable', 'asana', 'monzo',
    'revolut', 'n26', 'klarna', 'chime', 'gitlab', 'pinterest',
    'reddit', 'instacart', 'dropbox', 'postman', 'browserstack', 'hasura',
    'clevertap', 'moengage', 'chargebee', 'whatfix', 'yellowai',
    'launchdarkly', 'planetscale', 'tailscale', 'remote',
    'datadog', 'togetherai', 'descript', 'warp', 'vercel',
    'coreweave', 'lightningai', 'starburst', 'cribl', 'chainguard', 'island', 'axonius', 'mercury', 'tripactions', 'blend', 'adyen', 'slice',
    'dremio', 'singlestore', 'neo4j', 'snorkelai', 'labelbox',
    'cultureamp', 'gemini', 'spire',
    'circleci', 'clever', 'faire', 'fastly', 'klaviyo', 'netskope', 'newrelic', 'pagerduty', 'tanium', 'verkada', 'workato', 'algolia', 'betterment', 'branch', 'fivetran', 'hootsuite', 'mattermost', 'mixpanel', 'nextdoor', 'pendo', 'salesloft', 'zuora',
    'assemblyai', 'bitwarden', 'buildkite', 'dashlane', 'fingerprint', 'fleet', 'goodnotes', 'instawork', 'nebius', 'shadow', 'stackline', 'tollbit', 'typeform', 'yugabyte',
    'justworks', 'honeycomb', 'braze', 'intercom', 'fireblocks',
    'tenstorrent', 'brex', 'mercury', 'chainguard', 'zoominfo', 'customerio', 'superset', 'porter', 'reflex', 'comet',
    'aptoslabs', 'make', 'island', 'netlify', 'axiom', 'axonius',
    'courierhealth', 'atoms', 'relativity', 'anthropic', 'flexport', 'coinbase', 'robinhood',
    'speechify', 'graphcore', 'otter', 'abnormalsecurity', 'kodiak', 'udio', 'cortex',
    'cleo', 'cleoindia', 'cloudsek', 'commerceiq', 'cresta', 'devrev', 'druva', 'enterpret',
    'eudia', 'glance', 'gleanwork', 'hackerrank', 'observeai', 'postman', 'browserstack',
    'chargebee', 'leadsquared', 'moengage', 'clevertap', 'webengage', 'gupshup', 'superapp',
    'alloy', 'beam', 'descope', 'encore', 'galileo', 'knock', 'lithic', 'method', 'tavily', 'treasuryprime',
    'heygen', 'karbon', 'nurix', 'range', 'springboard', 'tide', 'truefoundry', 'canonical', 'smartsheet', 'speechmatics'
]

LEVER_COMPANIES = []
WORKABLE_COMPANIES = []

EXTRA_BOARDS_FILE = config.EXTRA_BOARDS_FILE
if os.path.exists(EXTRA_BOARDS_FILE):
    try:
        with open(EXTRA_BOARDS_FILE, 'r', encoding='utf-8') as _ef:
            _extra = json.load(_ef)
        _seen_a = {c.lower() for c in ASHBY_COMPANIES}
        for _s in _extra.get('ashby', []):
            if _s and _s.lower() not in _seen_a:
                ASHBY_COMPANIES.append(_s)
                _seen_a.add(_s.lower())
        _seen_g = {c.lower() for c in GREENHOUSE_COMPANIES}
        for _s in _extra.get('gh', []):
            if _s and _s.lower() not in _seen_g:
                GREENHOUSE_COMPANIES.append(_s)
                _seen_g.add(_s.lower())
        _seen_l = set()
        for _s in _extra.get('lever', []):
            if _s and _s.lower() not in _seen_l:
                LEVER_COMPANIES.append(_s)
                _seen_l.add(_s.lower())
        _seen_w = set()
        for _s in _extra.get('workable', []):
            if _s and _s.lower() not in _seen_w:
                WORKABLE_COMPANIES.append(_s)
                _seen_w.add(_s.lower())
    except Exception:
        pass

_SESSION = requests.Session()
_ADAPTER = requests.adapters.HTTPAdapter(pool_connections=130, pool_maxsize=130)
_SESSION.mount('https://', _ADAPTER)
_SESSION.headers.update({'User-Agent': 'Mozilla/5.0'})

def get_already_applied():
    applied = set()
    if os.path.exists(APPLIED_CSV):
        with open(APPLIED_CSV, 'r', encoding='utf-8', errors='ignore') as f:
            for r in csv.reader(f):
                if len(r) >= 4:
                    u = r[3].strip()
                    applied.add(u)
                    applied.add(u.rstrip('/'))
                    applied.add(f"{u.rstrip('/')}/application")
                    comp_title = f"{r[1].strip().lower()}--{r[2].strip().lower()}"
                    applied.add(comp_title)
                    for m in re.finditer(r'([a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12})', u):
                        applied.add(m.group(1))
                    if 'greenhouse.io' in u:
                        for m in re.finditer(r'/jobs/(\d+)', u):
                            applied.add(m.group(1))
                    if 'workable.com' in u:
                        for m in re.finditer(r'/j/([A-Z0-9]+)', u, re.IGNORECASE):
                            applied.add(m.group(1).upper())
    return applied

def fetch_ashby_board(comp, applied):
    vetted = []
    if is_big_famous_company(comp)[0]:
        return vetted
    url = f"https://api.ashbyhq.com/posting-api/job-board/{comp}"
    try:
        resp = _SESSION.get(url, timeout=3.5)
        if resp.status_code != 200:
            return vetted
        data = resp.json()
        if True:
            jobs = data.get('jobs', [])
            for j in jobs:
                title = j.get('title', '')
                job_url = j.get('applyUrl') or j.get('jobUrl') or ''
                jid = j.get('id', '')
                desc = j.get('descriptionPlain', '')
                loc = j.get('location', '') or ''
                country = ((j.get('address') or {}).get('postalAddress') or {}).get('addressCountry') or ''
                extra = ' '.join((x or {}).get('location', '') for x in j.get('secondaryLocations') or [])
                loc_all = f"{loc} {country} {extra}"
                pub = j.get('publishedAt', '')

                if not title or not job_url:
                    continue

                comp_title = f"{comp.lower()}--{title.lower()}"
                if job_url in applied or jid in applied or comp_title in applied:
                    continue

                is_fresher, reason = is_valid_fresher_job(
                    title=title,
                    exp_str="",
                    url=job_url,
                    date_str=pub,
                    body_text=desc,
                    company_name=comp,
                    location=loc_all
                )

                if is_fresher:
                    print(f"  [ASHBY MATCH] [{comp}] {title} ({loc})")
                    vetted.append(_scored({
                        'company': comp,
                        'title': title,
                        'url': job_url,
                        'id': jid,
                        'location': loc,
                        'date': pub
                    }, title, desc))
    except Exception:
        pass
    return vetted

def harvest_ashby():
    applied = get_already_applied()
    vetted_jobs = []
    print(f"--- Harvesting Ashby Boards ({len(ASHBY_COMPANIES)} Companies) [Concurrent] ---")

    with ThreadPoolExecutor(max_workers=120) as executor:
        futures = {executor.submit(fetch_ashby_board, comp, applied): comp for comp in ASHBY_COMPANIES}
        for future in as_completed(futures):
            res = future.result()
            if res:
                vetted_jobs.extend(res)

    print(f"Total Vetted Ashby Jobs Found: {len(vetted_jobs)}")
    _save_queue(ASHBY_QUEUE, vetted_jobs)
    return len(vetted_jobs)

def fetch_greenhouse_board(comp, applied):
    vetted = []
    is_big, _ = is_big_famous_company(comp)
    if is_big:
        return vetted

    url = f"https://boards-api.greenhouse.io/v1/boards/{comp}/jobs?content=true"
    try:
        resp = _SESSION.get(url, timeout=3.5)
        if resp.status_code != 200:
            return vetted
        data = resp.json()
        if True:
            jobs = data.get('jobs', [])
            for j in jobs:
                title = j.get('title', '')
                job_url = j.get('absolute_url', '')
                jid = str(j.get('id', ''))
                desc = _plain(j.get('content', ''))
                loc = (j.get('location') or {}).get('name', '') or ''
                offices = ' '.join(f"{o.get('name') or ''} {o.get('location') or ''}" for o in j.get('offices') or [])
                pub = j.get('first_published') or j.get('updated_at') or ''

                if not title or not job_url:
                    continue

                comp_title = f"{comp.lower()}--{title.lower()}"
                if job_url in applied or jid in applied or comp_title in applied:
                    continue

                is_fresher, reason = is_valid_fresher_job(
                    title=title,
                    exp_str="",
                    url=job_url,
                    date_str=pub,
                    body_text=desc,
                    company_name=comp,
                    location=f"{loc} {offices}"
                )

                if is_fresher:
                    print(f"  [GH MATCH] [{comp}] {title} ({loc})")
                    vetted.append(_scored({
                        'company': comp,
                        'title': title,
                        'url': job_url,
                        'id': jid,
                        'location': loc,
                        'date': pub
                    }, title, desc))
    except Exception:
        pass
    return vetted

def harvest_greenhouse():
    applied = get_already_applied()
    vetted_jobs = []
    print(f"\n--- Harvesting Greenhouse Boards ({len(GREENHOUSE_COMPANIES)} Companies) [Concurrent] ---")

    with ThreadPoolExecutor(max_workers=120) as executor:
        futures = {executor.submit(fetch_greenhouse_board, comp, applied): comp for comp in GREENHOUSE_COMPANIES}
        for future in as_completed(futures):
            res = future.result()
            if res:
                vetted_jobs.extend(res)

    print(f"Total Vetted Greenhouse Jobs Found: {len(vetted_jobs)}")
    _save_queue(GH_QUEUE, vetted_jobs)
    return len(vetted_jobs)

def fetch_lever_board(comp, applied):
    vetted = []
    if is_big_famous_company(comp)[0]:
        return vetted
    url = f"https://api.lever.co/v0/postings/{comp}?mode=json"
    try:
        resp = _SESSION.get(url, timeout=3.5)
        if resp.status_code != 200:
            return vetted
        jobs = resp.json()
        if not isinstance(jobs, list):
            return vetted
        for j in jobs:
            title = j.get('text', '')
            job_url = j.get('hostedUrl') or ''
            apply_url = j.get('applyUrl') or (job_url.rstrip('/') + '/apply' if job_url else '')
            jid = str(j.get('id', ''))
            desc = j.get('descriptionPlain', '') or ''
            loc = (j.get('categories') or {}).get('location', '') or ''
            all_locs = ' '.join((j.get('categories') or {}).get('allLocations') or [])
            loc_all = f"{loc} {all_locs} {'india' if (j.get('country') or '').upper() == 'IN' else ''}"
            ca = j.get('createdAt')
            pub = datetime.fromtimestamp(ca / 1000.0, tz=timezone.utc).isoformat() if ca else ''
            if not title or not job_url:
                continue
            comp_title = f"{comp.lower()}--{title.lower()}"
            if job_url in applied or apply_url in applied or jid in applied or comp_title in applied:
                continue
            is_fresher, _ = is_valid_fresher_job(
                title=title,
                exp_str="",
                url=job_url,
                date_str=pub,
                body_text=desc,
                company_name=comp,
                location=loc_all
            )
            if is_fresher:
                print(f"  [LEVER MATCH] [{comp}] {title} ({loc})")
                vetted.append(_scored({
                    'company': comp,
                    'title': title,
                    'hosted_url': job_url,
                    'apply_url': apply_url,
                    'id': jid,
                    'location': loc,
                    'date': pub
                }, title, desc))
    except Exception:
        pass
    return vetted

def harvest_lever():
    applied = get_already_applied()
    vetted_jobs = []
    print(f"\n--- Harvesting Lever Boards ({len(LEVER_COMPANIES)} Companies) [Concurrent] ---")
    with ThreadPoolExecutor(max_workers=120) as executor:
        futures = {executor.submit(fetch_lever_board, comp, applied): comp for comp in LEVER_COMPANIES}
        for future in as_completed(futures):
            res = future.result()
            if res:
                vetted_jobs.extend(res)
    print(f"Total Vetted Lever Jobs Found: {len(vetted_jobs)}")
    _save_queue(LEVER_QUEUE, vetted_jobs)
    return len(vetted_jobs)

def fetch_workable_board(comp, applied):
    vetted = []
    if is_big_famous_company(comp)[0]:
        return vetted
    url = f"https://apply.workable.com/api/v1/widget/accounts/{comp}"
    try:
        time.sleep(0.25)
        resp = _SESSION.get(url, timeout=4.0)
        if resp.status_code == 429:
            return None
        if resp.status_code != 200:
            return vetted
        for j in resp.json().get('jobs', []):
            title = j.get('title', '')
            sc = j.get('shortcode', '')
            if not title or not sc:
                continue
            job_url = f"https://apply.workable.com/{comp}/j/{sc}/"
            pub = j.get('published_on') or j.get('created_at') or ''
            comp_title = f"{comp.lower()}--{title.lower()}"
            if job_url.rstrip('/') in applied or job_url in applied or sc.upper() in applied or comp_title in applied:
                continue
            loc_all = ' '.join(str(j.get(k) or '') for k in ('city', 'state', 'country'))
            is_fresher, _ = is_valid_fresher_job(
                title=title,
                exp_str=j.get('experience') or "",
                url=job_url,
                date_str=pub,
                body_text="",
                company_name=comp,
                location=loc_all
            )
            if is_fresher:
                loc = j.get('country') or j.get('city') or ('Remote' if j.get('telecommuting') else '')
                print(f"  [WORKABLE MATCH] [{comp}] {title} ({loc})")
                vetted.append(_scored({
                    'company': comp,
                    'title': title,
                    'url': job_url,
                    'shortcode': sc,
                    'location': loc,
                    'date': pub
                }, title, ""))
    except Exception:
        pass
    return vetted

def harvest_workable():
    applied = get_already_applied()
    vetted_jobs = []
    rate_limited = 0
    print(f"\n--- Harvesting Workable Boards ({len(WORKABLE_COMPANIES)} Companies) [Concurrent] ---")
    with ThreadPoolExecutor(max_workers=3) as executor:
        futures = {executor.submit(fetch_workable_board, comp, applied): comp for comp in WORKABLE_COMPANIES}
        for future in as_completed(futures):
            res = future.result()
            if res is None:
                rate_limited += 1
                if rate_limited >= 15:
                    print("  [Workable] Hit 429 rate-limit; saving partial matches.")
                    break
            elif res:
                vetted_jobs.extend(res)
    print(f"Total Vetted Workable Jobs Found: {len(vetted_jobs)}")
    if vetted_jobs or rate_limited < 15 or not os.path.exists(WORKABLE_QUEUE):
        _save_queue(WORKABLE_QUEUE, vetted_jobs)
    else:
        print("  [Workable] Rate-limited with 0 new results; preserving previous Workable queue.")
    return len(vetted_jobs)

if __name__ == '__main__':
    print("==================================================")
    print("FAST CONCURRENT HARVESTING (Ashby, Greenhouse, Lever & Workable)")
    print("==================================================")
    t0 = datetime.now()
    n_ashby = harvest_ashby()
    n_gh = harvest_greenhouse()
    n_lever = harvest_lever()
    n_wk = harvest_workable()
    dt = (datetime.now() - t0).total_seconds()
    print(f"\nCompleted in {dt:.1f}s! Generated {n_ashby} Ashby, {n_gh} Greenhouse, {n_lever} Lever, and {n_wk} Workable jobs.")
