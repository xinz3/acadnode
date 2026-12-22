"""Owner-only local CLI. Prefer JSON stdin for private fields."""
import argparse
import json
import sqlite3
import sys
from contextlib import closing
from datetime import datetime
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent/'backend'))
from acadnode import agenda, fees, rollover

from acadnode.settings import DB
ACTIONS = ('add-deadline','complete-deadline','add-class','update-zoom','sync-fees','summary')


def execute(path, action, payload=None):
    if not path.is_file():
        raise ValueError('Missing database')
    if action in rollover.FIELDS:
        return rollover.update(path, action, payload)
    agenda.init(path)
    if action=='sync-fees':
        return fees.sync(path)
    with closing(agenda.connect(path)) as db, db:
        if action=='summary':
            now=datetime.now(agenda.SG)
            tasks=db.execute("SELECT id,module_code,title,category,due_at,weight_pct FROM deadlines WHERE status='pending' ORDER BY due_at,id")
            classes=db.execute("SELECT id,module_code,title,session_date,start_time,end_time,mode FROM classes WHERE session_date||'T'||end_time>? ORDER BY session_date,start_time,id",(now.strftime('%Y-%m-%dT%H:%M'),))
            return {'timezone':'SGT','deadlines':[dict(r) for r in tasks],'classes':[dict(r) for r in classes]}
        db.execute('BEGIN IMMEDIATE')
        if action in ('complete-deadline','update-zoom'):
            if not isinstance(payload,dict) or type(payload.get('id'))!=int:
                raise ValueError('Specify item ID')
            key=payload['id']
            if action=='complete-deadline':
                if set(payload)!={'id'} or not db.execute("UPDATE deadlines SET status='done' WHERE id=?",(key,)).rowcount:
                    raise ValueError('Invalid deadline')
            else:
                current=db.execute('SELECT * FROM classes WHERE id=?',(key,)).fetchone()
                if not current or not payload.get('location_or_url') or set(payload)-{'id','location_or_url','passcode'}:
                    raise ValueError('Invalid Zoom update')
                code=payload.get('passcode',current['passcode'] if current['location_or_url']==payload['location_or_url'] else '')
                row=agenda.validate('classes',dict(mode='zoom',location_or_url=payload['location_or_url'],passcode=code),dict(current))
                db.execute("UPDATE classes SET mode='zoom',location_or_url=?,passcode=? WHERE id=?",(row['location_or_url'],row['passcode'],key))
            return {'updated':key}
        if action not in ('add-class','add-deadline'):
            raise ValueError('Invalid action')
        kind='classes' if action=='add-class' else 'deadlines'
        entries=payload if isinstance(payload,list) else [payload]
        if not 1<=len(entries)<=250:
            raise ValueError('Invalid batch')
        saved,existing=[],[]
        for data in entries:
            row=agenda.validate(kind,data)
            identity=('module_code','session_date','start_time') if kind=='classes' else ('module_code','title','due_at')
            conditions=' AND '.join(k+'=? COLLATE NOCASE' for k in identity)
            found=db.execute(f'SELECT * FROM {kind} WHERE {conditions}',tuple(row[k] for k in identity)).fetchall()
            if found:
                if len(found)!=1 or any(found[0][k]!=v for k,v in row.items() if k!='status'):
                    raise ValueError('Conflicting schedule')
                existing.append(found[0]['id'])
                continue
            marks=','.join('?' for _ in row)
            saved.append(db.execute(f"INSERT INTO {kind} ({','.join(row)}) VALUES ({marks})",tuple(row.values())).lastrowid)
        return {'added':saved,'existing':existing}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='action', required=True)
    for name in ACTIONS:
        commands.add_parser(name)
    for name, fields in rollover.FIELDS.items():
        sub = commands.add_parser(name, allow_abbrev=False)
        for field in fields:
            sub.add_argument('--' + field, action='append')
    args = parser.parse_args()
    try:
        if args.action in rollover.FIELDS:
            flags = {k: v for k, v in vars(args).items() if k != 'action' and v is not None}
            if any(len(v) != 1 for v in flags.values()):
                parser.error('Do not repeat fields')
            payload = {k: v[0] for k, v in flags.items()} if flags else json.load(sys.stdin)
        else:
            payload = None if args.action in ('summary', 'sync-fees') else json.load(sys.stdin)
        print(json.dumps(execute(DB, args.action, payload), ensure_ascii=False))
    except rollover.Conflict as exc:
        sys.exit('AcadNode: ' + str(exc))
    except (ValueError,TypeError,OverflowError,OSError,sqlite3.Error,KeyError,AttributeError,RecursionError):
        sys.exit('AcadNode: check fields, backup location and local database. No batch committed.')
