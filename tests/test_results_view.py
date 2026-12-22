from copy import deepcopy
import unittest

from acadnode.progression import convert
from acadnode.records import normalize
from acadnode.dashboard import honours, render


class ResultsViewTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = dict(version=1, source='demo', as_of='2086-12-22', cgpa='3.82',
                             credits_earned=75, credits_required=100, credits_outstanding='22.5',
                             terms=[dict(start='2086-07', sgpa='4.1', cgpa='3.82', modules=[])],
                             enrollments=[dict(start='2087-01', code='DEMO101', title='<Flight & Systems>',
                                               session='Special', credits='2.50')])

    def test_renders_current_enrollment_and_separate_official_gpa(self):
        data = normalize(self.snapshot)
        data['credits_remaining'] = 25
        data['terms'][0]['modules']=[dict(code='TEST',title='Course',credits=5,grade='A')]
        data['terms'].insert(0,dict(start='2087-01',sgpa=None,cgpa=None,modules=[]))
        html = render(data)
        self.assertIn('Current semester · 2087 Jan', html)
        self.assertNotIn('2087 Jan',html.split('id="results-history"')[1])
        self.assertIn('&lt;Flight &amp; Systems&gt;', html)
        self.assertIn('2.5 CU', html)
        self.assertIn('22.5 CU still to take', html)
        self.assertIn('SGPA 4.10 · CGPA 3.82', html)
        self.assertLess(html.index('id="in-progress"'), html.index('id="results-history"'))

    def test_grade_column_preserves_adjacent_signs(self):
        data = normalize(self.snapshot)
        data['credits_remaining'] = 25
        data['terms'][0]['modules'] = [dict(code=f'DEMO{i}', title='Long example course title', credits=5, grade=grade)
                                       for i, grade in enumerate(('A-', 'B+', 'A−', 'A', 'P'))]
        html = render(data)
        self.assertIn('<th scope="col" class="grade">Grade</th>', html)
        for grade in ('A-', 'B+', 'A−', 'A'):
            self.assertIn(f'<td class="grade"><span class="grade-pill">{grade}</span></td>', html)
        self.assertIn('title="Pass/fail; no GPA points">P/F</span>', html)

    def test_honours_band_edges(self):
        self.assertEqual(honours('3.99'),'<span class="badge">Honours (Merit)</span>')
        self.assertIn('>Honours (Distinction)</span>', honours('4.00'))
        self.assertIn('Honours (Highest Distinction)', honours('4.50'))

    def test_duplicate_and_inconsistent_enrollment_rejected(self):
        data = deepcopy(self.snapshot)
        data['enrollments'].extend(data['enrollments'])
        with self.assertRaisesRegex(ValueError, 'duplicate enrollment'):
            normalize(data)
        data = deepcopy(self.snapshot)
        data['credits_outstanding'] = 25
        with self.assertRaisesRegex(ValueError, 'do not reconcile'):
            normalize(data)

    def test_migrates_registered_courses_without_treating_them_as_results(self):
        row = {'Course Code': 'DEMO301', 'Course Title': 'Systems', 'Credit Units': '5',
               'Commencement Semester': '2087/01', 'Semester Type': 'Special'}
        source = {'format': 'acadnode-eservices-progression', 'version': 1, 'captured_at': '2086-12-22T12:00:00Z',
                  'summary': {'required_cu': '12.5'}, 'sections': {'pursuing': [row], 'other_attempts': [], 'recognized_credit': [],
                  'requirements': [{'Requirement ID': 'D1', 'CU Required': '12.5', 'CU Completed': '5',
                                    'CU Currently Pursuing': '5', 'CU Outstanding': '2.5'}],
                  'completed': [dict(row, **{'Course Code': 'DEMO101', 'Completion Semester': '2086/07', 'Grade Obtained': 'A'})]}}
        snapshot = normalize(convert(source))
        self.assertEqual(snapshot['enrollments'][0]['session'], 'Special')
        self.assertEqual(snapshot['enrollments'][0]['code'], 'DEMO301')
        self.assertEqual(snapshot['terms'][0]['modules'][0]['code'], 'DEMO101')
        self.assertEqual(snapshot['credits_outstanding'], '2.5')
