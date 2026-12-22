"""Planner records only. All wall times use Singapore time."""
import sqlite3
import re
from contextlib import closing
from datetime import datetime, date, timezone, timedelta
from urllib.parse import urlsplit

SG = timezone(timedelta(hours=8))
FIELDS = {
    'deadlines': dict(module_code='', title='', category='OTHER', weight_pct=None, due_at='', status='pending', notes=''),
    'classes': dict(module_code='', title='', session_date='', start_time='', end_time='', mode='', location_or_url='', passcode='')
}


def connect(path):
    db = sqlite3.connect(str(path), timeout=8)
    db.row_factory = sqlite3.Row
    return db


def init(path):
    with closing(connect(path)) as db, db:
        if db.execute('PRAGMA journal_mode=WAL').fetchone()[0] != 'wal':
            raise RuntimeError('WAL unavailable')
        db.execute('BEGIN IMMEDIATE')
        db.execute("""CREATE TABLE IF NOT EXISTS deadlines(
            id INTEGER PRIMARY KEY AUTOINCREMENT, module_code TEXT NOT NULL, title TEXT NOT NULL,
            category TEXT NOT NULL CHECK(category IN ('TMA','GBA','QUIZ','ECA','OTHER')),
            weight_pct REAL CHECK(weight_pct BETWEEN 0 AND 100), due_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','done')), notes TEXT NOT NULL DEFAULT '')""")
        db.execute("""CREATE TABLE IF NOT EXISTS classes(
            id INTEGER PRIMARY KEY AUTOINCREMENT, module_code TEXT NOT NULL, title TEXT NOT NULL,
            session_date TEXT NOT NULL, start_time TEXT NOT NULL, end_time TEXT NOT NULL,
            mode TEXT NOT NULL CHECK(mode IN ('zoom','campus')), location_or_url TEXT NOT NULL, passcode TEXT NOT NULL DEFAULT '')""")


def validate(kind, data, previous=None):
    defaults = FIELDS[kind]
    if not isinstance(data, dict) or not data or data.keys()-defaults.keys():
        raise ValueError('Unknown or missing fields')
    row = {**defaults, **(previous or {}), **data}
    row.pop('id', None)
    for k,v in row.items():
        if k == 'weight_pct':
            if v is not None and (type(v) not in (int,float) or not 0 <= v <= 100):
                raise ValueError('Weight must be between 0 and 100')
            continue
        if not isinstance(v,str) or len(v)>dict(notes=4000,location_or_url=2048,module_code=32).get(k,240):
            raise ValueError('Invalid field: '+k)
        v.encode('utf8')
        row[k] = v.strip()
        if not row[k] and k not in ('notes','passcode') and not (k=='location_or_url' and row.get('mode')=='zoom'):
            raise ValueError('Required field: '+k)
    if kind == 'deadlines':
        if row['category'] not in ('TMA','GBA','QUIZ','ECA','OTHER') or row['status'] not in ('pending','done'):
            raise ValueError('Invalid category or status')
        d = datetime.fromisoformat(row['due_at'].replace('Z','+00:00'))
        if 'T' not in row['due_at']:
            raise ValueError('Include a due time')
        row['due_at'] = (d if d.tzinfo else d.replace(tzinfo=SG)).astimezone(SG).isoformat(timespec='seconds')
    else:
        row['session_date'] = date.fromisoformat(row['session_date']).isoformat()
        if not all(re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]',row[k]) for k in ('start_time','end_time')) or row['start_time']>=row['end_time']:
            raise ValueError('Use HH:MM and end after start')
        if row['mode']=='zoom':
            link = row['location_or_url']
            if not link and not row['passcode']:
                return row
            u = urlsplit(link)
            if u.scheme!='https' or not re.fullmatch(r'(?:[a-z0-9-]+[.])*zoom[.](?:us|com)(?::443)?',u.netloc.lower()) or not u.path.strip('/') or any(ord(c)<=32 or c==chr(92) for c in link):
                raise ValueError('Enter a secure Zoom meeting URL')
        elif row['mode']=='campus':
            row['passcode']=''
        else:
            raise ValueError('Invalid class mode')
    return row


def crud(path, kind, method, item=None, data=None):
    if kind not in FIELDS:
        raise KeyError(kind)
    with closing(connect(path)) as db, db:
        if method!='GET':
            db.execute('BEGIN IMMEDIATE')
        if item is None and method=='GET':
            order = 'due_at,id' if kind=='deadlines' else 'session_date,start_time,id'
            return [dict(r) for r in db.execute(f'SELECT * FROM {kind} ORDER BY {order}')]
        def fetch():
            result = db.execute(f'SELECT * FROM {kind} WHERE id=?',(item,)).fetchone()
            if not result:
                raise KeyError(item)
            return dict(result)
        if item is None and method=='POST':
            row = validate(kind,data)
            marks = ','.join('?' for _ in row)
            item = db.execute(f"INSERT INTO {kind} ({','.join(row)}) VALUES ({marks})",tuple(row.values())).lastrowid
        elif item is not None and method=='PATCH':
            row = validate(kind,data,fetch())
            assignments = ','.join(k+'=?' for k in row)
            db.execute(f'UPDATE {kind} SET {assignments} WHERE id=?',(*row.values(),item))
        elif item is not None and method=='DELETE':
            if not db.execute(f'DELETE FROM {kind} WHERE id=?',(item,)).rowcount:
                raise KeyError(item)
            return {'deleted':item}
        elif method!='GET':
            raise ValueError('Invalid method for resource')
        return fetch()
