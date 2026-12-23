import unittest
from unittest.mock import patch
from acadnode import audit


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.rows=[]
        self.data=dict(credits_required=170,credits_earned=0,
                       terms=[dict(start='2086-01',modules=self.rows)],enrollments=[])

    def add(self,code,cu,grade):
        row=dict(code=code,title='A & B',credits=cu,grade=grade)
        (self.rows if grade else self.data['enrollments']).append(row)

    def test_exact_170_cu_groups_and_required_codes(self):
        self.assertEqual(audit.TARGETS,(30,110,30))
        self.assertEqual(sum(audit.TARGETS),170)
        self.assertEqual(len(audit.CODES[1])*5,110)
        self.assertEqual(sum(float(audit.CATALOG[c][1]) for c in audit.CODES[0]),30)
        self.assertEqual(audit.CATALOG['NCO111'][1],'2.5')
        self.assertEqual(audit.CATALOG['NCO112'][1],'2.5')
        self.assertIn('ACC403',audit.CODES[1]);self.assertIn('ACC407',audit.CODES[1])

    def test_retries_and_credit_allocation(self):
        self.add('ACC202',5,'F');self.add('ACC202',5,'B+');self.add('ACC202',5,None)
        self.add('DEMO777',5,'P');self.add('SDE101',0,'P');self.data['credits_earned']=10
        groups=audit.plan(self.data)
        self.assertEqual(groups[1][2:5],(5,0,105))
        self.assertEqual(groups[2][2:5],(5,0,25))
        html=audit.render(self.data)
        self.assertEqual(html.count('>ACC202<'),1)
        self.assertIn('>B+<',html);self.assertIn('>P<',html)
        self.assertNotIn('SDE101',html);self.assertIn('A &amp; B',html)

    @patch.object(audit, 'RECOGNISED_CU', '5')
    def test_fractional_core_and_recognised_free_cu(self):
        self.add('NCO111','2.5','A-');self.add('ACC403',5,None)
        self.add('GSP100',5,'P');self.data['credits_earned']='12.5'
        groups=audit.plan(self.data)
        self.assertEqual(groups[0][2],2.5)
        self.assertEqual(groups[1][3],5)
        self.assertEqual(groups[2][2],10)
        self.assertIn('>A-<',audit.render(self.data))
        self.assertIn('Recognised free elective credit',audit.render(self.data))

    def test_layout_and_programme_title(self):
        from acadnode.dashboard import CSS
        html=audit.render(self.data)
        self.assertIn('Part-Time Bachelor of Accountancy (Direct Honours) (170 CU)',html)
        self.assertEqual(html.count('</b></div><table aria-labelledby='),3)
        self.assertEqual(html.count('<th><span class="audit-grade">Grade</span></th>'),3)
        for col,width in enumerate((12,54,10,16,8),1):
            self.assertIn(f'.audit-group tr>:nth-child({col}){{width:{width}%',CSS)

    @patch.multiple(audit, NAMES=('Core Electives', 'Major Compulsory', 'Free Electives'),
                    TARGETS=(10, 5, 5), CODES=(('DEMO101', 'DEMO102', 'DEMO103'), ('DEMO201',), ()),
                    CATALOG={code: (code, '5') for code in ('DEMO101', 'DEMO102', 'DEMO103', 'DEMO201')},
                    CANCELLED_CODES={'DEMO102', 'DEMO103'}, WAIVED_CODES=set(), RECOGNISED_CU='0')
    def test_custom_cancellations_preserve_real_passes_and_do_not_award_credit(self):
        self.data.update(credits_required=20, credits_earned=15)
        self.add('DEMO101', 5, 'P')
        self.add('DEMO102', 5, 'P')
        core, major, free = audit.plan(self.data)
        self.assertEqual(core[2:5], (10, 0, 0))
        self.assertEqual({row[0]: row[3] for row in core[-1]},
                         {'DEMO101': 'Completed', 'DEMO102': 'Completed', 'DEMO103': 'Cancelled'})
        self.assertEqual(major[-1][0][0:4], ('DEMO201', 'DEMO201', 5, 'Remaining'))
        self.assertEqual(free[2:5], (0, 0, 5))
        html = audit.render(self.data)
        self.assertIn('<tr class="cancelled"><th scope="row">DEMO103</th>', html)
        self.assertNotIn('Choose from', html)
        self.assertNotIn('Recognised free elective credit', html)
