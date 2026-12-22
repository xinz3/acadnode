"""Map a locally reviewed eServices progression export into the records store."""
import json
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from .records import Records, count


def convert(raw):
    if raw.get('format') != 'acadnode-eservices-progression' or raw.get('version') != 1:
        raise ValueError('Unsupported progression export')
    captured = datetime.fromisoformat(raw['captured_at'].replace('Z', '+00:00'))
    if captured.tzinfo is None:
        raise ValueError('Capture timestamp must include timezone')
    sections = raw['sections']
    req = sections['requirements']
    if not req or len({r['Requirement ID'] for r in req}) != len(req):
        raise ValueError('Missing or duplicate requirement rows')
    cols = ('CU Required', 'CU Completed', 'CU Currently Pursuing', 'CU Outstanding')
    rows = [[Decimal(count(r[k], k)) for k in cols] for r in req]
    total, earned, pursuing, outstanding = map(sum, zip(*rows))
    if any(r[0] != sum(r[1:]) for r in rows) or total != Decimal(count(raw['summary']['required_cu'], 'required CU')):
        raise ValueError('Requirement totals do not reconcile')
    completed = sections['completed']
    if not completed:
        raise ValueError('Completed courses missing')
    cu = lambda entries, field: sum(Decimal(count(r[field], field)) for r in entries)
    if earned != cu(completed, 'Credit Units') + cu(sections['recognized_credit'], 'Credit Unit Recognized') or pursuing != cu(sections['pursuing'], 'Credit Units'):
        raise ValueError('Course and requirement credit totals differ; review source')

    def term(label):
        if not re.fullmatch(r'[0-9]{4}/(?:0[1-9]|1[0-2])', label):
            raise ValueError('Invalid semester label')
        return label.replace('/', '-')

    terms = {}
    for r in completed + sections['other_attempts']:
        if not r['Completion Semester']:
            continue  # A pending row has no completed semester.
        key = term(r['Completion Semester'])
        t = terms.setdefault(key, dict(start=key, sgpa=None, modules=[]))
        t['modules'].append(dict(code=r['Course Code'], title=r['Course Title'], credits=r['Credit Units'], grade=r['Grade Obtained']))
    history = {}
    for r in sections.get('gpa_history', []):
        key = term(r['Semester'])
        if key in history:
            raise ValueError('Duplicate GPA semester')
        history[key] = r['CGPA as at Semester']
        terms.setdefault(key, dict(start=key, sgpa=None, modules=[])).update(sgpa=r['SGPA'], cgpa=history[key])
    enrollments = [dict(start=term(r['Commencement Semester']), code=r['Course Code'],
                        title=r['Course Title'], credits=r['Credit Units'], session=r['Semester Type'])
                   for r in sections['pursuing']]
    return dict(version=1, source='eservices_manual',
                as_of=captured.astimezone(timezone(timedelta(hours=8))).date().isoformat(),
                credits_earned=str(earned), credits_required=str(total),
                cgpa=next((history[k] for k in sorted(history, reverse=True) if history[k] is not None), None),
                enrollments=enrollments, credits_outstanding=str(outstanding),
                terms=list(terms.values()))


def main():
    import argparse
    import os
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('database', type=Path)
    parser.add_argument('--gpa', type=Path, help='Local JSON array of official GPA rows')
    args = parser.parse_args()
    raw = json.loads(args.source.read_text(encoding='utf-8'))
    if args.gpa:
        if raw['sections'].get('gpa_history'):
            parser.error('GPA already supplied in the export')
        raw['sections']['gpa_history'] = json.loads(args.gpa.read_text(encoding='utf-8'))
    snapshot = convert(raw)
    store = Records(args.database)
    added = store.import_snapshot(snapshot)
    saved = store.latest()
    print(('Imported' if added else 'Already imported') + f'; verified {len(saved["terms"])} semester records from SQLite.')


if __name__ == '__main__':
    main()
