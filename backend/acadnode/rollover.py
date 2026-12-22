"""Append owner-confirmed academic snapshots without replacing imported history."""
import json
import os
import re
import sqlite3
import tempfile
from contextlib import closing
from decimal import Decimal
from pathlib import Path

from .records import count, normalize

GRADES = frozenset('A+ A A- B+ B B- C+ C D+ D F P'.split())
FIELDS = {'record-grade': ('semester', 'module', 'grade'),
          'enroll-module': ('semester', 'code', 'title', 'cu')}


class Conflict(ValueError):
    pass


def semester(value):
    match = re.fullmatch(r'(Jan(?:uary)?|Jul(?:y)?)\s+((?:20)?[0-9]{2})', value.strip(), re.I)
    if match:
        month = '01' if match[1].lower().startswith('jan') else '07'
        return '20' + match[2][-2:] + '-' + month
    if re.fullmatch(r'20[0-9]{2}-(01|07)', value):
        return value
    raise Conflict('Specify Jan or Jul and a two or four digit year.')


def final(row):
    return (row.get('grade') or '').strip().upper().replace('−', '-') not in {
        '', 'IP', 'PENDING', 'IN PROGRESS', '-', '—'}


def backup(path):
    folder = path.parent / 'backups'
    folder.mkdir(mode=0o700, exist_ok=True)
    if folder.is_symlink() or folder.stat().st_uid != os.getuid():
        raise Conflict('Unsafe backup directory.')
    fd, filename = tempfile.mkstemp(prefix='before-academic-', suffix='.sqlite3', dir=folder)
    os.close(fd)
    try:
        # A separate reader sees the last commit while the writer holds its reservation.
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as src, \
                closing(sqlite3.connect(filename)) as dst:
            src.backup(dst)
            if dst.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
                raise Conflict('Backup verification failed.')
    except Exception:
        Path(filename).unlink(missing_ok=True)
        raise


def apply(data, action, args):
    if not isinstance(args, dict) or set(args) != set(FIELDS[action]):
        raise Conflict('Missing or unexpected academic fields.')
    if any(not isinstance(v, str) and not (k == 'cu' and type(v) in (float, int)) for k, v in args.items()):
        raise Conflict('Invalid academic field types.')
    start = semester(args['semester'])
    code = args['module' if action == 'record-grade' else 'code'].strip().upper()
    if not re.fullmatch(r'[A-Z]{2,5}[0-9]{3,4}[A-Z]?', code):
        raise Conflict('Invalid module code.')
    terms = data['terms']
    active = data.setdefault('enrollments', [])
    term = next((t for t in terms if t['start'] == start), None)
    rows = term['modules'] if term else []
    attempt = next((m for m in rows if m['code'] == code), None)
    enrolled = [m for m in active if m['start'] == start and m['code'] == code]
    if len(enrolled) > 1:
        raise Conflict('Multiple sessions match. Review the source record.')
    registration = enrolled[0] if enrolled else None
    passed = any(m['code'] == code and (m.get('grade') or '').replace('−', '-') in GRADES - {'F'}
                 for t in terms for m in t['modules'])
    changed = False
    if action == 'record-grade':
        grade = args['grade'].strip().upper().replace('−', '-')
        if grade not in GRADES:
            raise Conflict('Invalid final grade.')
        if attempt and final(attempt):
            if attempt['grade'].replace('−', '-') != grade or registration:
                raise Conflict('Existing result conflicts. No overwrite allowed.')
        else:
            if not registration and not attempt:
                raise Conflict('Module not registered for this semester.')
            if attempt and registration and attempt['credits'] != registration['credits']:
                raise Conflict('Credit mismatch.')
            if not attempt:
                assert registration is not None
                attempt = {k: registration[k] for k in ('code', 'title', 'credits')}
                if term is None:
                    terms.append(dict(start=start, sgpa=None, modules=rows))
                rows.append(attempt)
            attempt['grade'] = grade
            if registration:
                active.remove(registration)
            if grade != 'F' and not passed:
                total = Decimal(data['credits_earned']) + Decimal(attempt['credits'])
                data['credits_earned'] = count(str(total), 'earned CU')
            changed = True
    else:
        title = args['title'].strip()
        cu = count(str(args['cu']), 'module CU')
        if not title or not title.isprintable() or len(title) > 200 or not 0 < Decimal(cu) <= 100:
            raise Conflict('Invalid title or CU.')
        if registration:
            if registration['credits'] != cu or registration['title'] != title:
                raise Conflict('Registration conflicts with existing title or CU.')
        else:
            if passed or attempt or any(m['code'] == code for m in active):
                raise Conflict('Already passed, attempted or registered.')
            if any(t['start'] >= start and t['modules'] and all(map(final, t['modules']))
                   and not any(m['start'] == t['start'] for m in active) for t in terms):
                raise Conflict('Cannot reopen past semesters.')
            if term is None:
                terms.append(dict(start=start, sgpa=None, modules=[]))
            active.append(dict(start=start, code=code, title=title, credits=cu, session='Regular'))
            changed = True
    if changed:
        left = (Decimal(data['credits_required']) - Decimal(data['credits_earned'])
                - sum(Decimal(m['credits']) for m in active))
        if left < 0:
            data.pop('credits_outstanding', None)
        else:
            data['credits_outstanding'] = count(str(left), 'outstanding CU')
    complete = bool(rows) and all(map(final, rows)) and not any(m['start'] == start for m in active)
    return dict(changed=changed, semester=start, completed=complete)


def update(path, action, args):
    path = Path(path).resolve(strict=True)
    with closing(sqlite3.connect(path.as_uri() + '?mode=rw', uri=True)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT payload FROM snapshots ORDER BY as_of DESC,id DESC LIMIT 1').fetchone()
        if not row:
            raise Conflict('Import an initial snapshot first.')
        data = json.loads(row[0])
        result = apply(data, action, args)
        if not result['changed']:
            return result
        validated = normalize(data)
        validated['owner_updated'] = True
        payload = json.dumps(validated, sort_keys=True, separators=(',', ':'))
        backup(path)
        saved = db.execute('INSERT INTO snapshots(source,as_of,payload) VALUES(?,?,?)',
                           (validated['source'], validated['as_of'], payload))
        if db.execute('SELECT payload FROM snapshots WHERE id=?', (saved.lastrowid,)).fetchone() != (payload,):
            raise Conflict('Snapshot verification failed.')
        return dict(result, backup_verified=True, snapshot_id=saved.lastrowid)
