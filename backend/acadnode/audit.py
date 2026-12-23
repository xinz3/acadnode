"""SUSS part-time Accountancy direct-honours degree audit."""
from decimal import Decimal as D
from html import escape
import json
import re
from .settings import CONFIG, STATE, setting

TITLE = 'Part-Time Bachelor of Accountancy (Direct Honours)'
PROGRAM = 'https://www.suss.edu.sg/programmes/detail/pt-bachelor-of-accountancy'
CATALOG = {
    'NCO101': ('Living with Community', '5'),
    'NCO201': ('Learn to Learn, Learn for Life', '5'),
    'NIE201': ('Interdisciplinary Processes for a Better World', '5'),
    'BUS105': ('Statistics', '5'),
    'NCO111': ('Work and Learning in a Changing World', '2.5'),
    'NCO112': ('Peak Performance', '2.5'),
    'NCO205': ('User-Centred Design: Human Factors and Design Thinking', '5'),
    'ACC202': ('Financial and Managerial Accounting', '5'),
    'ACC206': ('Financial Reporting', '5'),
    'ACC210': ('Accounting for Decision Making and Control', '5'),
    'ACC302': ('Advanced Financial Reporting', '5'),
    'ACC305': ('Assurance and Attestation', '5'),
    'ACC306': ('Advanced Assurance and Attestation', '5'),
    'ACC311': ('Strategic Management Accounting', '5'),
    'ACC403': ('Accountancy Major Course ACC403', '5'),
    'ACC407': ('Financial Statement Analysis and Valuation', '5'),
    'BUS100': ('Business Skills and Management', '5'),
    'BUS201': ('Contract and Agency Law', '5'),
    'ECO202': ('Economic Ideas and Models for Business', '5'),
    'FIN203': ('Finance Major Course FIN203', '5'),
    'MKT202': ('Marketing Major Course MKT202', '5'),
    'ACC201': ('Financial Accounting', '5'),
    'ACC203': ('Managerial Accounting', '5'),
    'ACC205': ('Accountancy Major Course ACC205', '5'),
    'ACC301': ('Accountancy Major Course ACC301', '5'),
    'ACC303': ('Accountancy Major Course ACC303', '5'),
    'ACC307': ('Taxation of Companies and Partnerships', '5'),
    'ACC401': ('Accountancy Major Course ACC401', '5'),
    'ACC405': ('Assurance Major Course ACC405', '5'),
    'GSP100': ('General / Free Elective', '5'),
}
CODES = (
    ('NCO101', 'NCO201', 'NIE201', 'BUS105', 'NCO111', 'NCO112', 'NCO205'),
    ('ACC202', 'ACC206', 'ACC210', 'ACC302', 'ACC305', 'ACC306', 'ACC311',
     'ACC403', 'ACC407', 'BUS100', 'BUS201', 'ECO202', 'FIN203', 'MKT202',
     'ACC201', 'ACC203', 'ACC205', 'ACC301', 'ACC303', 'ACC307', 'ACC401', 'ACC405'),
    (),
)
NAMES = ('SUSS Core', 'Major Compulsory', 'Free Electives / Minor')
TARGETS = (30, 110, 30)

# Owner-only local curriculum settings may override these public defaults.
profile = STATE / 'curriculum.json'
custom = CONFIG == STATE / 'settings.json' and profile.is_file()
WAIVED_CODES = set()
CANCELLED_CODES = set()
RECOGNISED_CU = setting('recognised_cu', '0')
if custom:
    rules = json.loads(profile.read_text(encoding='utf-8'))
    TITLE, PROGRAM = rules['TITLE'], rules['PROGRAM']
    CATALOG, CODES = rules['CATALOG'], rules['CODES']
    NAMES, TARGETS = rules['NAMES'], rules['TARGETS']
    WAIVED_CODES = {str(code).strip().upper() for code in rules.get('WAIVED_CODES', [])}
    CANCELLED_CODES = {str(code).strip().upper() for code in rules.get('CANCELLED_CODES', [])}
    RECOGNISED_CU = str(rules.get('RECOGNISED_CU', RECOGNISED_CU))
else:
    TITLE = setting('programme', TITLE)
    if int(setting('credits_required', str(sum(TARGETS)))) != sum(TARGETS):
        raise ValueError('Audit group targets must match credits_required')


def fmt(n):
    return format(D(str(n)).normalize(), 'f')


def plan(data):
    passed, active = {}, {}
    for term in sorted(data['terms'],key=lambda t:t['start']):
        for r in term['modules']:
            grade = (r.get('grade') or '').strip()
            if re.fullmatch(r'[ABCD][+−-]?|P',grade) and D(str(r['credits']))>0:
                passed[r['code'].strip().upper()] = r
    # Explicit recognition/exemption entries are curriculum configuration,
    # not fabricated transcript rows. They are shown as completed so a
    # compulsory requirement is never rendered as an elective choice.
    for code in WAIVED_CODES:
        if code in CATALOG and code not in passed and code not in CANCELLED_CODES:
            passed[code] = dict(code=code, title=CATALOG[code][0],
                                credits=CATALOG[code][1], grade='CR')
    for r in data.get('enrollments') or []:
        code = r['code'].strip().upper()
        if code not in passed and D(str(r['credits']))>0:
            active[code] = r
    # A private configuration can confirm credit reported without a
    # module code. Only reconcile that gap, never assign a fictional pass.
    gap = D(str(data['credits_earned'])) - sum(D(str(r['credits'])) for r in passed.values())
    groups = []
    for name,required,options in zip(NAMES,TARGETS,CODES):
        label = name.lower()
        fixed = 'compulsory' in label or label == 'suss core'
        free = 'free elective' in label
        codes = options
        if free and not options:
            assigned = {code for group in CODES for code in group}
            codes = sorted(k for k in (passed.keys() | active.keys()) - assigned
                           if k not in CATALOG or re.fullmatch(r'GSP[0-9]+', k))
        rows = []
        for code in codes:
            record = passed.get(code) or active.get(code)
            if record:
                done = code in passed
                cu = D(str(record['credits']))
                if code in CATALOG:
                    cu = min(cu,D(CATALOG[code][1]))
                rows.append((code,record['title'],cu,'Completed' if done else 'In Progress',record['grade'] if done else ''))
            elif code in CANCELLED_CODES and code in CATALOG:
                rows.append((code, CATALOG[code][0], D(CATALOG[code][1]), 'Cancelled', ''))
            elif fixed:
                title,cu = CATALOG[code]
                rows.append((code,title,D(cu),'Remaining',''))
        earned = sum(r[2] for r in rows if r[3]=='Completed')
        current = sum(r[2] for r in rows if r[3]=='In Progress')
        if free and gap>0 and gap==D(RECOGNISED_CU) and earned+current+gap<=required:
            rows.append(('', 'Recognised free elective credit',gap,'Completed',''))
            earned += gap
        earned = min(earned, required)
        current = min(current,required-earned)
        left = required-earned-current
        missing = left-sum(r[2] for r in rows if r[3]=='Remaining')
        if missing>0:
            title = ('Free elective credits' if free else
                     'Additional major requirements' if 'major compulsory' in label else
                     'Additional major elective requirements' if 'major elective' in label else
                     'Additional SUSS Core requirements')
            rows.append(('',title,missing,'Remaining',''))
        groups.append((name,required,earned,current,left,rows))
    return groups


def render(data):
    if D(str(data['credits_required']))!=sum(TARGETS):
        return ''
    groups = plan(data)
    earned,active,left = (sum(g[i] for g in groups) for i in (2,3,4))
    warning = ''
    if earned!=D(str(data['credits_earned'])) or (data.get('credits_outstanding') is not None and left!=D(str(data['credits_outstanding']))):
        warning = '<p class="audit-warn">Mapped CU differ from the official totals. Check credit recognition and exemptions.</p>'
    cards=[]
    for idx,(name,target,done,now,need,rows) in enumerate(groups):
        body=[]
        for code,title,cu,status,grade in rows:
            kind={'Completed':'done','In Progress':'active','Remaining':'todo','Cancelled':'cancelled'}[status]
            body.append(f'<tr class="{kind}"><th scope="row">{escape(code) or ("Credit" if status=="Completed" else "Requirement")}</th>'
                        f'<td>{escape(title)}</td><td>{fmt(cu)}</td><td><span class="badge">{status}</span></td>'
                        f'<td><span class="audit-grade">{escape(grade) or "&mdash;"}</span></td></tr>')
        cards.append(f'<article class="card audit-group {"needed" if need else "covered"}">'
                     f'<div class="line"><h3 id="group-{idx}">{escape(name)}</h3><b>{fmt(done+now)} / {target} CU</b></div>'
                     f'<table aria-labelledby="group-{idx}"><thead><tr>'
                     '<th>Module Code</th><th>Course Title</th><th>CU</th><th>Status</th><th><span class="audit-grade">Grade</span></th>'
                     '</tr></thead><tbody>'+''.join(body)+'</tbody></table></article>')
    return (f'<section id="graduation-audit"><h2>Graduation Audit · {escape(TITLE)} ({sum(TARGETS)} CU)</h2>'
            f'<p><strong>{fmt(left)} CU remaining</strong> if current modules are passed · {fmt(earned)} CU earned · {fmt(active)} CU in progress</p>'
            f'<p>Group totals include current enrolments. <a href="{escape(PROGRAM)}" target="_blank" rel="noopener">SUSS curriculum</a></p>{warning}'
            '<fieldset class="audit-list"><legend class="visually-hidden">Filter graduation audit</legend>'
            '<input class="visually-hidden" type="radio" id="audit-all" name="audit" checked><label for="audit-all">All Modules</label>'
            '<input class="visually-hidden" type="radio" id="audit-left" name="audit"><label for="audit-left">Remaining Only</label>'
            + ''.join(cards) + ('<p>No further modules required after current enrolments.</p>' if not left else '') + '</fieldset></section>')
