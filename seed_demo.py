"""Build a fictional AcadNode workspace without loading private preferences."""
import argparse
import ipaddress
import json
import os
import sqlite3
import sys
import tempfile
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo


def seed(root):
    # Exclusive directory creation also excludes stale SQLite sidecars and symlinks.
    root.mkdir(mode=0o700, exist_ok=False)
    db = root / 'demo_acadnode.db'
    school = root / 'school'
    (school / 'acadnode-inbox').mkdir(parents=True)
    config = root / 'config.json'
    # Demo-only top-ups in cents. Paid receipts already exclude SkillsFuture.
    example = Path(__file__).with_name('config.example.json')
    demo = json.loads(example.read_text(encoding='utf-8')).get('demo', {})
    psea = demo.get('ns_psea_cents', 300000)
    skillsfuture = demo.get('age_25_skillsfuture_cents', 50000)
    today = datetime.now(ZoneInfo('Asia/Singapore')).date()
    credit_date = (today - timedelta(days=181)).isoformat()
    config.write_text(json.dumps({'sfc_topup': f'{credit_date}:{skillsfuture}'}), encoding='utf-8')
    for key in list(os.environ):
        if key.startswith('ACADNODE_'):
            del os.environ[key]
    os.environ.update(ACADNODE_CONFIG=str(config), ACADNODE_DB=str(db),
                      ACADNODE_SCHOOL=str(school), ACADNODE_HEALTH=str(root / 'disabled'))
    from acadnode import audit, fees, settings
    from acadnode.records import Records
    from acadnode_cli import execute
    if settings.DB != db or settings.SCHOOL != school or fees.INBOX != school / 'acadnode-inbox':
        raise RuntimeError('Run the demo in a fresh Python process.')
    db.touch(mode=0o600, exist_ok=False)

    def day(offset):
        return (today + timedelta(days=offset)).isoformat()

    def term(back):
        year, half = divmod(today.year * 2 + (today.month > 6) - back, 2)
        return f'{year}-{1 + 6 * half:02d}'

    def module(code, grade):
        title, units = audit.CATALOG[code]
        credits = float(units) if '.' in units else int(units)
        return dict(code=code, title=title, grade=grade, credits=credits)

    active = [('ACC403', audit.CATALOG['ACC403'][0], 5),
              ('ACC407', audit.CATALOG['ACC407'][0], 5),
              ('ACC405', audit.CATALOG['ACC405'][0], 5)]
    snapshot = dict(version=1, source='demo', as_of=day(0), credits_required=170,
                    credits_earned=60, credits_outstanding=95, cgpa='4.00', terms=[
        dict(start=term(3), sgpa='4.00', cgpa='4.00', modules=[
            module('NCO101', 'B+'), module('NCO201', 'B'), module('NIE201', 'A-'),
            module('BUS105', 'B+')]),
        dict(start=term(2), sgpa='4.00', cgpa='4.00', modules=[
            module('ACC202', 'A-'), module('ACC206', 'B+'),
            module('ACC210', 'B'), module('BUS100', 'A-')]),
        dict(start=term(1), sgpa='4.00', cgpa='4.00', modules=[
            module('ACC302', 'A-'), module('ACC305', 'B+'),
            module('ACC306', 'B'), module('ACC311', 'B+')])],
        enrollments=[dict(start=term(0), session='Regular', code=code, title=title, credits=units)
                     for code, title, units in active])
    Records(db).import_snapshot(snapshot)
    for code, title, units in active:
        folder = school / 'y2-s2' / code
        folder.mkdir(parents=True)
        (folder / 'Project brief.txt').write_text(title + '\nDemo: analyse fictional customer feedback.\n', encoding='utf-8')
    execute(db, 'add-deadline', [
        dict(module_code=code, title=title, category=kind, due_at=day(days) + 'T21:00', weight_pct=weight)
        for code, title, kind, days, weight in [
            ('ACC403', 'PCQ01 · Pre-Class Quiz 1', 'QUIZ', 2, 10),
            ('ACC407', 'TMA01 · Financial statement case', 'TMA', 6, 25),
            ('ACC405', 'TMA01 · Assurance case', 'TMA', 13, 30)]])
    execute(db, 'add-class', [
        dict(module_code=code, title=title, session_date=day(days), start_time='19:00',
             end_time='21:00', mode=mode, location_or_url=room)
        for code, title, days, mode, room in [
            ('ACC407', 'Zoom Seminar 1 · Financial reporting', 1, 'zoom', ''),
            ('ACC403', 'Zoom Seminar 2 · Accountancy applications', 3, 'zoom', ''),
            ('ACC405', 'Zoom Seminar 2 · Assurance methods', 8, 'zoom', '')]])
    fees.init(db)
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.executemany('INSERT INTO fees VALUES (?,?,?,?,?,?,?,?)', [
            ('demo-first', term(2), 'Course fees', day(-365), 187530, 0, 0, 'Paid'),
            ('demo-second', term(1), 'Course fees', credit_date, 210245, skillsfuture, 0, 'Paid'),
            ('demo-third', term(0), 'Course fees', day(-8), 193060, 0, 0, 'Paid'),
            ('demo-offset', '', 'Excess Payment', day(-6), psea, 0, 0, 'Paid'),
            ('demo-lab', term(0), 'Lab materials', day(-1), 4250, 0, 0, 'Pending')])
        conn.execute('UPDATE psea_ns SET budget=?, applied=? WHERE id=1', (psea, psea))
        conn.execute("INSERT INTO confirmed_ns_refund(id,invoice_key) VALUES(1,'demo-offset')")
    return db


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--serve', action='store_true', help='Preview a disposable demo on a trusted network')
    parser.add_argument('--host', default='0.0.0.0', help='IPv4 bind address (default: all interfaces)')
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args()
    os.umask(0o077)
    project = Path(__file__).resolve().parent
    sys.path.insert(0, str(project / 'backend'))
    if not args.serve:
        try:
            seed(project / '.acadnode-demo')
        except FileExistsError:
            parser.exit(1, 'Demo already exists. Nothing overwritten. Use --serve for a fresh preview.\n')
        print('Created .acadnode-demo/demo_acadnode.db and fictional school files.')
        return
    try:
        host = str(ipaddress.IPv4Address(args.host))
    except ValueError:
        parser.error('Use an IPv4 address for --host.')
    if not 1024 <= args.port <= 65535:
        parser.error('Choose a free port between 1024 and 65535.')
    with tempfile.TemporaryDirectory(prefix='acadnode-preview-') as tmp:
        db = seed(Path(tmp).resolve() / 'preview')
        from acadnode.private_web import serve
        print(f'Unauthenticated demo listening on {host}:{args.port} (Ctrl+C to stop)', flush=True)
        if host == '0.0.0.0':
            print(f'LAN: http://<host-LAN-IPv4>:{args.port}/', flush=True)
        try:
            serve(db, args.port, bind=host, demo=True)
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
