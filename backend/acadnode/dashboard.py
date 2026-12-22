"""Server-rendered academic dashboard with a private study planner."""
from . import audit
from .settings import matches
from base64 import b64encode
from datetime import date
from decimal import Decimal
from hashlib import sha256
from html import escape
from pathlib import Path

ROOT = Path(__file__).parent
CSS = (ROOT / 'style.css').read_text(encoding='utf-8')
SCRIPT = (ROOT / 'home.js').read_text(encoding='utf-8')
FILE_SCRIPT = (ROOT / 'files.js').read_text(encoding='utf-8')
FILE_HASH = b64encode(sha256(FILE_SCRIPT.encode()).digest()).decode('ascii')
SCRIPT_HASH = b64encode(sha256(SCRIPT.encode()).digest()).decode('ascii')
FEE_SCRIPT = "document.getElementById('sync').onclick=async function(){\n  this.disabled=true;\n  const msg=document.getElementById('sync-msg');msg.textContent='Checking invoices…';\n  try {\n    const res=await fetch('/api/fees/sync',{method:'POST',headers:{'X-AcadNode':'planner','Content-Type':'application/json'},body:'{}'});\n    if(!res.ok) throw Error();\n    const result=await res.json();\n    if(result.review){msg.textContent=`${result.changed} changes. ${result.review} documents need review. Refresh to see saved records.`;}\n    else if(result.changed){sessionStorage.setItem('feeSyncCount',String(result.matched));location.reload();}\n    else msg.textContent=`Up to date · ${result.matched} verified documents · ${result.review} documents need review`;\n  }catch{msg.textContent='Sync failed. Check the inbox and local PDF service.';}finally{this.disabled=false;}\n};"
RESULT_SCRIPT = "window.addEventListener('pageshow',()=>document.querySelectorAll('.sem-card').forEach(card=>card.open=false));"
RESULT_HASH = b64encode(sha256(RESULT_SCRIPT.encode()).digest()).decode('ascii')
FEE_SCRIPT += "\nconst count=sessionStorage.getItem('feeSyncCount');if(count){sessionStorage.removeItem('feeSyncCount');document.getElementById('sync-msg').textContent=`${count} verified documents · 0 documents need review`; }"
FEE_HASH = b64encode(sha256(FEE_SCRIPT.encode()).digest()).decode("ascii")
BANDS = tuple((Decimal(n), label) for n, label in (
    ('2.00', 'Pass'), ('3.00', 'Honours'), ('3.50', 'Honours (Merit)'),
    ('4.00', 'Honours (Distinction)'), ('4.50', 'Honours (Highest Distinction)')))


def value(v):
    return '-' if v is None else escape(str(v).replace('\u2013','-').replace('\u2014','-'))


def gpa(v):
    return '-' if v is None else f'{Decimal(v):.2f}'


def semester(start):
    return date.fromisoformat(start + '-01').strftime('%Y %b')


def honours(score):
    if score is None:
        return '<p class="muted">No official CGPA reported.</p>'
    score = Decimal(score)
    band = 'Below Pass band'
    for threshold, label in BANDS:
        if score < threshold:
            break
        band = label
    return f'<span class="badge">{band}</span>'


def metrics(data):
    earned, required = (Decimal(data[key]) for key in ('credits_earned', 'credits_required'))
    meter = (f'<progress class="credit-meter" aria-label="Credit units earned" value="{min(earned, required)}" max="{required}"></progress>'
             if required > 0 else '')
    outstanding = data.get('credits_outstanding')
    remaining = f'<p class="muted">{value(outstanding)} CU still to take</p>' if outstanding is not None else ''
    return (f'<section class="kpi-grid" aria-label="Academic metrics"><article class="card">'
            f'<h2 class="kpi-label">Official CGPA</h2><p class="kpi-value">{gpa(data["cgpa"])} <small>/ 5.00</small></p>'
            f'{honours(data["cgpa"])}'
            f'</article><article class="card"><h2 class="kpi-label">Credit units earned</h2><p class="kpi-value">{earned} <small>/ {required} CU</small></p>'
            f'{meter}<p class="muted">Official degree progress, including counted P grades.</p>{remaining}</article></section>')


def current_modules(data):
    active = (data or {}).get('enrollments') or []
    latest = max((m['start'] for m in active), default=None)
    return [m for m in active if m['start'] == latest]


def progress(data):
    active = current_modules(data)
    earlier = [r for r in data.get('enrollments', []) if r not in active]
    cards = ''.join(f'<article class="card"><div class="line"><b class="code">{value(r["code"])}</b>'
                    f'<span class="badge">{value(r["credits"])} CU</span></div><h3>{value(r["title"])}</h3>'
                    '<span class="badge green">In Progress</span></article>' for r in active)
    labels = ', '.join(semester(s) for s in sorted({r['start'] for r in active}, reverse=True))
    pending = ''.join(f'<p>{semester(r["start"])} · {value(r["code"])} · Awaiting grade</p>' for r in earlier)
    for term in data['terms']:
        if any(r['start'] == term['start'] for r in active + earlier):
            pending += ''.join(f'<p>{semester(term["start"])} · {value(m["code"])} · {value(m["grade"])}</p>'
                               for m in term['modules'] if m.get('grade'))
    return f'<section id="in-progress"><h2>Current semester{(" · " + labels) if labels else ""}</h2><div class="modules-grid">' + (cards or 'No active modules on record.') + '</div>' + pending + '</section>'


def history(data):
    cards = []
    for term in data['terms']:
        label, rows = semester(term['start']), term['modules']
        if not rows or any(not (m.get('grade') or '').strip() or m['grade'].strip().upper() in {'IP','IN PROGRESS','PENDING','\u2014','-'} for m in rows) or any(r['start']==term['start'] for r in data.get('enrollments') or []):
            continue
        units = sum((Decimal(r['credits']) for r in rows), Decimal(0))
        stats = f'SGPA {gpa(term["sgpa"])} · CGPA {gpa(term.get("cgpa"))}' + (f' · {units} CU listed' if rows else '')
        cells = []
        for row in rows:
            raw = row['grade']
            flag = ' <span class="pf" title="Pass/fail; no GPA points">P/F</span>' if (raw or '').upper() in {'P', 'PASS', 'FAIL'} else ''
            cells.append(f'<tr><th scope="row">{value(row["code"])}<small>{value(row["title"])}</small></th>'
                         f'<td class="num">{value(row["credits"])}</td><td class="grade"><span class="grade-pill">{value(raw)}</span>{flag}</td></tr>')
        table = (f'<table class="term"><caption class="visually-hidden">Course results for {label}</caption>'
                 '<thead><tr><th scope="col" class="course-col">Course</th><th scope="col" class="num">CU</th>'
                 '<th scope="col" class="grade">Grade</th></tr></thead><tbody>' + ''.join(cells) + '</tbody></table>') if rows else '<p class="muted">No course grades reported for this semester.</p>'
        cards.append(f'<details class="sem-card"><summary><strong>{label}</strong><span class="sem-meta">{stats}</span></summary>{table}</details>')
    return ('<section id="results-history" aria-labelledby="archive-title"><header class="section-header">'
            '<h2 id="archive-title">Past semesters</h2></header><p class="muted">Official GPA and final grades by semester.</p>'
            f'<div class="archive" id="course-results">{"".join(cards) or "No archived semesters."}</div></section>')


def fee_page(rows, fund):
    def money(cents):
        return f'S${Decimal(cents)/100:,.2f}'
    paid, pending = [sum(r['net_cents'] for r in rows if r['status']==s and r['kind']!='Excess Payment') for s in ('Paid','Pending')]
    credit = sum(r['credit_cents'] for r in rows if r['status']=='Paid')
    def card(label,amount,note):
        return (f'<article class="card"><h2 class="kpi-label">{label}</h2>'
                f'<strong class="kpi-value">{money(amount)}</strong><p>{note}</p></article>')
    def is_refund(row):
        return row.get('ns_refund') and row['status']=='Paid' and row['kind']=='Excess Payment'
    refund = sum(r['net_cents'] for r in rows if is_refund(r))
    def compact(cents):
        return money(cents).removesuffix('.00')
    notes = []
    if refund:
        notes.append(f'-{compact(refund)} PSEA')
    def sfc_label(row):
        if matches('sfc_topup', row['issued'], row['credit_cents']):
            return 'SkillsFuture Credit (Age 25 Top-up)'
        return 'SkillsFuture Credit'
    if credit:
        notes.append(f'{compact(credit)} SkillsFuture')
    note = 'After ' + ' &amp; '.join(notes) if notes else 'Across official receipts'
    cards = (card('Net Out-of-Pocket Paid',paid-refund,note) +
             card('Outstanding Balance',pending,'Pending invoices'))
    items = []
    for r in rows:
        account = r['kind']=='Excess Payment'
        label = 'Account credit' if account else semester(r['semester'])
        status = 'Credit' if account else value(r['status'])
        amount = money(r['net_cents'])
        if is_refund(r):
            status = 'Credit / Refund'
            amount = '-' + amount
        settled = r['status']=='Paid'
        badge = 'badge green' if settled else 'badge'
        pill = ''
        if is_refund(r) or r['credit_cents']:
            if is_refund(r):
                full, short, credit_value = 'NS PSEA Top-up', 'PSEA', money(r['net_cents'])
            else:
                full, short, credit_value = sfc_label(r), 'SFC', money(r['credit_cents'])
            color = ' green' if is_refund(r) else ''
            pill = (f'<span class="badge fee-note{color}" title="{full}: {credit_value}">'
                    f'<span class="fee-long">{full}:</span><span class="fee-short" aria-hidden="true">{short}</span> '
                    f'{credit_value}</span>')
        items.append(f'<article class="card receipt"><div class="fee-line"><b>{label} · {value(r["kind"])}</b>'
                     f'<span class="{badge}">{status}</span></div>'
                     f'<div class="fee-line"><p>{"Receipt" if settled else "Invoice"} · {value(r["issued"])}</p>'
                     f'{pill}<strong>{amount}</strong></div></article>')
    return ('<div class="line"><h1>Fees &amp; Invoices</h1><button class="primary" id="sync">Sync folder</button></div>'
            '<p role="status" id="sync-msg">From acadnode-inbox · Not a live portal balance</p>'
            f'<section class="summary fee-grid">{cards}</section><section><h2>Semester fees &amp; account credits</h2><div class="archive">'
            + (''.join(items) or 'No verified records yet.') + '</div></section>')


def module_strip(data):
    active = current_modules(data)
    if not active:
        return ''
    terms = ', '.join(date.fromisoformat(s+'-01').strftime('%b %Y') for s in sorted({m['start'] for m in active}))
    modules = ''.join(f'<li><b class="code">{value(m["code"])}</b> · {value(m["title"])}</li>' for m in sorted(active, key=lambda m: (-Decimal(str(m["credits"])), m["code"])))
    return (f'<section class="active-strip"><h2>Current Semester Modules <small>{terms}</small></h2>'
            f'<ul>{modules}</ul></section>')


def render(data, path='/results', fund=None):
    pages = {'/':'Home','/results':'Results &amp; GPA','/fees':'Fees','/files':'Files'}
    nav = ''.join('<a href="'+url+'"'+(' aria-current="page"' if path==url else '')+'>'+name+'</a>' for url,name in pages.items())
    script = ''
    if path == '/':
        standing = 'No academic record yet.'
        if data:
            standing = (f'<p class="kpi-value">{gpa(data["cgpa"])} <small>/ 5.00</small></p>' + honours(data['cgpa']).split('<p')[0] +
                        f'<p>{value(data["credits_earned"])} / {value(data["credits_required"])} CU earned</p>')
        body = HOME.replace('@modules', module_strip(data)).replace('@standing', standing)
        script = f'<script>{SCRIPT}</script>'
    elif path == '/files':
        body = data
        script = f'<script>{FILE_SCRIPT}</script>'
    elif path == '/fees':
        body = fee_page(data or [], fund)
        script = f'<script>{FEE_SCRIPT}</script>'
    else:
        script = f'<script>{RESULT_SCRIPT}</script>'
        body = '<h1>Results &amp; GPA</h1>'
        if data:
            source = 'Fictional data' if data['source']=='demo' else 'Official eServices snapshot'
            if data.get('owner_updated'):
                source += ' with owner updates · GPA as of original snapshot'
            body += metrics(data) + progress(data) + history(data) + audit.render(data) + f'<footer>{source} · {value(data["as_of"])}</footer>'
        else:
            body += '<p>No academic record imported.</p>'
    return (f'<!doctype html><html lang="en-SG"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>AcadNode · {pages[path]}</title><style>{CSS}</style></head><body class="{"home" if path=="/" else "record"}"><header class="mast"><div class="line wrap">'
            f'<a class="brand" href="/" aria-label="AcadNode Home"><strong>AcadNode</strong></a><nav>{nav}</nav></div></header><main class="wrap">{body}</main>{script}</body></html>')


HOME = """
<div class="line"><div><h1>Home</h1><p id="today">Singapore time · SGT</p></div><button class="primary" id="add">+ Add Deadline / Class</button></div>
@modules
<noscript>Enable JavaScript to load and edit your planner.</noscript><p role="alert" id="alert" hidden></p>
<section class="summary">
<article class="card"><h2 class="kpi-label">Up next · Class</h2><div id="next">Loading…</div></article>
<a href="/results" class="card standing"><h2 class="kpi-label">Academic standing ↗</h2>@standing</a></section>
<div class="workspace"><section class="card"><h2>Upcoming deadlines &amp; quizzes</h2>
<div id="filters"><button aria-pressed="true">All</button><button>Assignments</button><button>Quizzes</button><button>Completed</button></div>
<div id="tasks" tabindex="0" aria-label="Deadline list">Loading…</div></section><section class="card"><div class="schedule-head"><h2>Class &amp; seminar schedule</h2><button id="schedule-more" aria-controls="schedule" aria-expanded="false" hidden>Show all</button></div><div id="schedule" tabindex="0" aria-label="Class sessions">Loading…</div></section></div>
<dialog aria-labelledby="heading"><form autocomplete="off">
<div class="line"><h2 id="heading">Add item</h2><button id="close" type="button" aria-label="Close">×</button></div>
<label>Type<select id="kind"><option value="deadlines">Deadline</option><option value="classes">Class</option></select></label>
<label>Module code<input name="module_code" maxlength="32" required></label><label>Title<input name="title" maxlength="240" required></label>
<fieldset id="deadlines"><div class="pair"><label>Category<select name="category"><option>TMA</option><option>GBA</option><option>QUIZ</option><option>ECA</option><option>OTHER</option></select></label>
<label>Weight (%)<input type="number" name="weight_pct" min="0" max="100" step="any"></label></div>
<label>Due (SGT)<input name="due_at" type="datetime-local" step="1" required></label><label>Notes<textarea name="notes" maxlength="4000"></textarea></label></fieldset>
<fieldset id="classes"><label>Date (SGT)<input name="session_date" type="date" required></label><div class="pair"><label>Start<input name="start_time" type="time" required></label><label>End<input name="end_time" type="time" required></label></div>
<label>Mode<select name="mode"><option value="zoom">Zoom</option><option value="campus">Campus</option></select></label>
<label><span id="where">Zoom link</span><input name="location_or_url" required maxlength="2048"></label><label id="pin">Passcode (optional)<input name="passcode" maxlength="240"></label></fieldset>
<p id="problem" role="alert"></p><div class="line"><button type="button" id="delete">Delete</button><button class="primary" id="save">Save</button></div></form></dialog>"""
