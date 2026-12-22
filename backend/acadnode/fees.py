"""Private local receipt ingestion; never retain source text or student identifiers."""
import hashlib
import re
import subprocess
from contextlib import closing
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from .agenda import connect

from .settings import HEALTH, INBOX, PDFTOTEXT, matches
MONEY = r'[0-9][0-9,]*\.\d{2}\b'


def init(path):
    with closing(connect(path)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS fees(
            invoice_key TEXT PRIMARY KEY NOT NULL, semester TEXT NOT NULL,
            kind TEXT NOT NULL, issued TEXT NOT NULL,
            net_cents INTEGER NOT NULL CHECK(net_cents>=0),
            credit_cents INTEGER NOT NULL CHECK(credit_cents>=0),
            subsidy_included INTEGER NOT NULL, status TEXT NOT NULL CHECK(status IN ('Paid','Pending')))""")


        db.execute("""CREATE TABLE IF NOT EXISTS psea_ns(
            id INTEGER PRIMARY KEY CHECK(id=1), budget INTEGER NOT NULL CHECK(budget>=0),
            applied INTEGER NOT NULL CHECK(applied BETWEEN 0 AND budget))""")
        db.execute("""CREATE TABLE IF NOT EXISTS confirmed_ns_refund(
            id INTEGER PRIMARY KEY CHECK(id=1), invoice_key TEXT UNIQUE NOT NULL REFERENCES fees(invoice_key))""")
        db.execute('INSERT OR IGNORE INTO psea_ns VALUES(1,0,0)')


def psea(path):
    with closing(connect(path)) as db:
        return db.execute('SELECT budget FROM psea_ns WHERE id=1').fetchone()[0]


def one(pattern, text):
    values = set(re.findall(pattern,text,re.I|re.M))
    if len(values)!=1:
        raise ValueError('Missing or conflicting field')
    return values.pop()


def cents(token):
    return int(Decimal(token.replace(',',''))*100)


def parse(text):
    paid = bool(re.search('official receipt', text, re.I))
    excess = paid and re.search(r'(?im)^\s*Excess Payment\s+',text) and not re.search(r'Invoice No\.',text,re.I)
    if excess:
        term = ''  # Account credit, not semester tuition.
    else:
        invoice = one(r'Invoice No\.:\s*([\w/-]+)',text)
        term = one(r'\((20\d\d/(?:01|07))\)',text).replace('/','-')
    if paid:
        receipt = one(r'Receipt Number\s*:\s*([\w/-]+)',text)
        issued = one(r'Receipt Date\s*:\s*(\d\d/\d\d/\d{4})',text)
        totals = [l for l in text.splitlines() if re.match(r'\s*Total Amount Paid\b',l,re.I)]
        if len(totals)!=1:
            raise ValueError('Ambiguous total')
        total = cents(re.findall(MONEY,totals[0])[-1])
        if total!=cents(one(r'Paid by\s*:\s*S\$\s*('+MONEY+')',text)) or total!=cents(one(r'^\s*Amount S\$\s*('+MONEY+')',text)):
            raise ValueError('Payment mismatch')
        items = text.split(totals[0])[0].splitlines()
        amounts = [(l,cents(re.findall(MONEY,l)[-1])) for l in items if re.search(MONEY,l)]
        if sum((-v if 'skillsfuture credit' in l.lower() else v) for l,v in amounts)!=total:
            raise ValueError('Unreconciled receipt')
    else:
        if not re.search(r'(?im)^\s*(?:tax )?invoice\s*$',text) or re.search(r'(?i)paid|partial|cancelled|refund',text):
            raise ValueError('Unknown document')
        issued = one(r'Invoice Date\s*:\s*(\d\d/\d\d/\d{4})',text)
        total = cents(one(r'^\s*(?:Total Amount Due|Outstanding Balance)\s*:?\s*(?:S\$)?\s*('+MONEY+r')\s*$',text))
    credit = sum(cents(n) for n in re.findall(r'SkillsFuture Credit\s*\(('+MONEY+r')\)',text,re.I))
    if excess:
        if len(amounts)!=1 or not amounts[0][0].strip().lower().startswith('excess payment') or total<=0 or credit:
            raise ValueError('Ambiguous credit')
        invoice = 'excess:' + receipt
    key = hashlib.sha256(invoice.encode()).hexdigest()
    day = datetime.strptime(issued,'%d/%m/%Y').date().isoformat()
    kind = 'Course fees' if re.search(r'course fees?\b',text,re.I) else 'Other fees'
    if excess:
        kind = 'Excess Payment'
    if paid and kind == 'Other fees' and (
            re.search(r'\bapplication\s+fee\b', text, re.I) or matches('application_fee', day, total)):
        kind='Application Fee'
    return (key,term,kind,day,total,credit,
            int('after government subsidy' in text.lower()),'Paid' if paid else 'Pending')


def sync(path,folder=INBOX):
    if not folder.is_dir() or folder.is_symlink():
        raise ValueError('Invoice folder unavailable')
    check = subprocess.run(['bash',str(HEALTH)],capture_output=True,timeout=12)
    if check.returncode or b'healthy' not in check.stdout or b'unhealthy' in check.stdout:
        raise ValueError('PII checks unavailable')
    records = {}
    skipped = 0
    for pdf in sorted(folder.iterdir()):
        if pdf.suffix.lower()!='.pdf' or pdf.name.startswith('.'):
            continue
        try:
            if pdf.is_symlink() or not pdf.is_file() or pdf.stat().st_size>20000000:
                raise ValueError('Unsupported input')
            text = subprocess.run([PDFTOTEXT,'-layout',str(pdf),'-'],capture_output=True,timeout=10,check=True).stdout.decode()
            row = parse(text)
        except (ValueError,IndexError,subprocess.SubprocessError,OSError):
            skipped += 1
            continue
        prev = records.get(row[0])
        if prev and prev!=row:
            if prev[1]!=row[1] or prev[-1]==row[-1]:
                raise ValueError('Conflicting documents')
            if prev[-1]=='Paid':
                continue
        records[row[0]]=row
    init(path)
    changed=0
    with closing(connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        for key,row in records.items():
            old = db.execute('SELECT * FROM fees WHERE invoice_key=?',(key,)).fetchone()
            if not old:
                db.execute('INSERT INTO fees VALUES(?,?,?,?,?,?,?,?)',row)
                changed+=1
            elif old['semester']!=row[1] or (old['status']==row[-1] and tuple(old)!=row):
                raise ValueError('Invoice mismatch')
            elif old['status']=='Pending' and row[-1]=='Paid':
                db.execute('UPDATE fees SET kind=?, issued=?, net_cents=?, credit_cents=?, subsidy_included=?, status=? WHERE invoice_key=?',(*row[2:],key))
                changed+=1
    return dict(matched=len(records),changed=changed,review=skipped)


def rows(path):
    with closing(connect(path)) as db:
        return [dict(r) for r in db.execute('SELECT f.*, (n.id IS NOT NULL) AS ns_refund FROM fees f LEFT JOIN confirmed_ns_refund n USING(invoice_key) ORDER BY f.issued DESC, f.invoice_key')]
