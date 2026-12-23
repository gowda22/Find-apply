"""Import employer ATS identifiers from a permitted company-careers CSV export.

Only known ATS host URL patterns are accepted. A generic company website is
not guessed to be an ATS board. Does not scrape StartupArena or third parties.
"""
import csv
from pathlib import Path
from urllib.parse import urlparse

def parse_board_url(url):
    try:p=urlparse(str(url).strip())
    except ValueError:return None
    host=(p.hostname or '').lower()
    bits=[x for x in p.path.split('/') if x]
    if host in ('jobs.lever.co','api.lever.co'):
        if host=='jobs.lever.co' and bits:return 'lever',bits[0]
        if len(bits)>=3 and bits[0]=='v0' and bits[1]=='postings':return 'lever',bits[2]
    if host in ('boards.greenhouse.io','job-boards.greenhouse.io','boards-api.greenhouse.io'):
        if host=='boards-api.greenhouse.io' and len(bits)>=4 and bits[0]=='v1' and bits[1]=='boards':return 'greenhouse',bits[2]
        if bits:return 'greenhouse',bits[0]
    if host=='jobs.ashbyhq.com' and bits:return 'ashby',bits[0]
    if host=='api.ashbyhq.com' and len(bits)>=3 and bits[0]=='posting-api' and bits[1]=='job-board':return 'ashby',bits[2]
    if host=='jobs.smartrecruiters.com' and bits:return 'smartrecruiters',bits[0]
    if host=='api.smartrecruiters.com' and len(bits)>=4 and bits[0]=='v1' and bits[1]=='companies':return 'smartrecruiters',bits[2]
    if host.endswith('.recruitee.com') and host.count('.')==2:return 'recruitee',host.split('.')[0]
    return None

def import_company_csv(csv_path,boards_path):
    csv_path=Path(csv_path);boards_path=Path(boards_path)
    with boards_path.open(newline='',encoding='utf-8-sig') as f:
        rows=list(csv.DictReader(f))
    existing={(r['provider'].strip().lower(),r['slug'].strip().lower()) for r in rows}
    added=[];unknown=[]
    with csv_path.open(newline='',encoding='utf-8-sig') as f:
        for row in csv.DictReader(f):
            vals=[]
            for k,v in row.items():
                if v and ('url' in k.lower() or 'link' in k.lower() or 'website' in k.lower()):vals.append(v.strip())
            parsed=next((found for value in vals if (found:=parse_board_url(value))),None)
            if parsed is None:
                unknown.append(row);continue
            provider,slug=parsed
            if (provider,slug.lower()) not in existing:
                company=row.get('company') or row.get('company_name') or row.get('name') or ''
                rows.append({'provider':provider,'slug':slug,'notes':f'Imported: {company}'})
                existing.add((provider,slug.lower()));added.append((provider,slug))
    with boards_path.open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=['provider','slug','notes']);w.writeheader();w.writerows(rows)
    return {'added':added,'already_present':len(existing)-len(added),'unsupported_rows':len(unknown),'total_rows':len(rows)}
