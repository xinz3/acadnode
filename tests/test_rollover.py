import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from acadnode.records import Records
from acadnode.dashboard import render
from acadnode_cli import execute


class Rollover(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'demo.db'
        self.store = Records(self.path)
        self.store.import_snapshot(dict(version=1, source='demo', as_of='2080-10-01', cgpa='3.50',
            credits_required=170, credits_earned=0, credits_outstanding=160,
            terms=[dict(start='2081-01', sgpa=None, modules=[])],
            enrollments=[dict(start='2081-01', session='Regular', code=code, credits=5, title='Demo')
                         for code in ('DEMO101','DEMO102')]))
        self.args = dict(semester='Jan 81', module='DEMO101', grade='P')
        self.new = dict(semester='Jul 81', code='DEMO201', title='Course & Lab', cu='2.5')

    def cli(self, action, data, stdin=False):
        args = [sys.executable, str(Path(__file__).resolve().parents[1]/'acadnode_cli.py'), action]
        if not stdin:
            for key, value in data.items():
                args.extend(['--'+key, value])
        return json.loads(subprocess.run(args, input=json.dumps(data) if stdin else '',
            env=dict(os.environ, ACADNODE_DB=str(self.path)), check=True, text=True,
            capture_output=True, timeout=10).stdout)

    def test_rollover(self):
        with sqlite3.connect(self.path) as conn:
            conn.execute('PRAGMA journal_mode=WAL')
            conn.execute('CREATE TABLE unrelated(v TEXT)')
            conn.execute("INSERT INTO unrelated VALUES('ok')")
        before = self.store.latest()
        first = self.cli('record-grade',self.args)
        self.assertTrue(first['backup_verified'])
        self.assertFalse(first['completed'])
        copy, = (self.path.parent/'backups').glob('*.sqlite3')
        self.assertEqual(copy.stat().st_mode & 0o777, 0o600)
        self.assertEqual(Records(copy).latest(), before)
        with sqlite3.connect(copy) as backup:
            self.assertEqual(backup.execute('SELECT * FROM unrelated').fetchone(),('ok',))
        self.assertFalse(self.cli('record-grade',self.args,True)['changed'])
        self.assertFalse(self.cli('enroll-module',self.new)['completed'])
        self.assertFalse(self.cli('enroll-module',self.new,True)['changed'])
        current = self.store.latest()
        self.assertIn('Jul 2081',render(current,'/'))
        self.assertNotIn('DEMO102',render(current,'/'))
        self.assertIn('DEMO102',render(current,'/results'))
        self.assertTrue(self.cli('record-grade',dict(self.args,module='DEMO102',grade='F'),True)['completed'])
        after = self.store.latest()
        self.assertEqual(after['credits_earned'],5)
        self.assertEqual(after['credits_outstanding'],'162.5')
        self.assertEqual(after['cgpa'],before['cgpa'])
        self.assertEqual(len(after['enrollments']),1)
        self.assertIn('2081 Jan',render(after,'/results').split('id="results-history"')[1])
        self.assertEqual(len(list(copy.parent.glob('*.sqlite3'))),3)
        conn.close()

    def test_refuse(self):
        before = self.store.latest()
        for change in [dict(grade='E'),dict(grade='99'),dict(module='DEMO999'),dict(semester='Spring')]:
            with self.assertRaises(ValueError):
                execute(self.path,'record-grade',dict(self.args,**change))
        for change in [dict(cu='-5'),dict(cu='NaN'),dict(title=''),dict(code='DEMO101')]:
            with self.assertRaises(ValueError):
                execute(self.path,'enroll-module',dict(self.new,**change))
        with patch('acadnode.rollover.backup',side_effect=OSError), self.assertRaises(OSError):
            execute(self.path,'record-grade',self.args)
        self.assertEqual(before,self.store.latest())
        execute(self.path,'record-grade',self.args)
        with self.assertRaises(ValueError):
            execute(self.path,'record-grade',dict(self.args,grade='B+'))
        self.assertEqual(self.store.latest()['credits_earned'],5)
