import tempfile
import unittest
import sqlite3
from pathlib import Path
from acadnode_cli import execute
from acadnode import fees

class IntakeTests(unittest.TestCase):
    def test_actions(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'scratch.sqlite3'
            p.touch()
            run=lambda cmd,data=None: execute(p,cmd,data)
            task=dict(module_code='EX',title='Test',category='TMA',due_at='2099-03-01T20:00')
            self.assertEqual(run('add-deadline',task)['added'],[1])
            self.assertEqual(run('add-deadline',task)['existing'],[1])
            sessions=[dict(module_code='EX',title='Test Seminar',mode='zoom',start_time='19:00',end_time='22:00',session_date='2099-03-0'+str(n)) for n in (1,2)]
            self.assertEqual(run('add-class',sessions)['added'],[1,2])
            self.assertEqual(run('add-class',sessions)['existing'],[1,2])
            with self.assertRaises(ValueError):
                run('add-class',[dict(sessions[0],session_date='2099-04-01'),dict(sessions[1],end_time='18:00')])
            run('update-zoom',dict(id=1,location_or_url='https://example.zoom.us/j/123',passcode='fictional'))
            self.assertEqual(len(run('summary')['classes']),2)
            self.assertNotIn('fictional',str(run('summary')))
            run('complete-deadline',dict(id=1))
            self.assertFalse(run('summary')['deadlines'])
            with sqlite3.connect(p) as db:
                self.assertEqual(db.execute('SELECT passcode FROM classes WHERE id=1').fetchone()[0],'fictional')

    def test_pending_requires_balance(self):
        source='TAX INVOICE\nInvoice No.: EX123\nInvoice Date : 01/01/2087\n(2087/01)\nOutstanding Balance S$ 100.00'
        self.assertEqual(fees.parse(source)[-1],'Pending')
        with self.assertRaises(ValueError):
            fees.parse(source.replace('Outstanding Balance','Amount'))


class LabelTests(unittest.TestCase):
    def test_private_labels_are_opt_in(self):
        from unittest.mock import patch
        from acadnode.settings import matches
        with patch.dict('os.environ', ACADNODE_SFC_TOPUP='2081-03-04:1234'):
            self.assertTrue(matches('sfc_topup', '2081-03-04', 1234))
            self.assertFalse(matches('sfc_topup', '2081-03-04', 1235))
            self.assertFalse(matches('sfc_topup', '2081-03-05', 1234))
