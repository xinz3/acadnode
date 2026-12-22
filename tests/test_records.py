import copy
import tempfile
import unittest
from pathlib import Path
from typing import Any

from acadnode.records import Records


class RecordTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Records(Path(tmp.name) / "records.sqlite3")
        def module(code, title, grade):
            return dict(code=code, title=title, credits=5, grade=grade)

        self.demo: dict[str, Any] = dict(version=1, source='demo', as_of='2087-02-18', cgpa='3.93',
                         credits_earned=15, credits_required=120, terms=[
                             dict(start='2086-07', sgpa='4.00', modules=[
                                 module('DEM101', 'Information Systems', 'A-'),
                                 module('DEM102', 'Business Process Design', 'B+')]),
                             dict(start='2086-01', sgpa='3.80', modules=[
                                 module('DEM100', 'Business Data Essentials', 'B+')])])

    def test_history_and_progression(self):
        self.assertIsNone(self.store.latest())
        self.assertTrue(self.store.import_snapshot(self.demo))
        snapshot = self.store.latest()
        self.assertEqual([t["start"] for t in snapshot["terms"]], ["2086-07", "2086-01"])
        self.assertEqual(snapshot["credits_remaining"], 105)
        self.assertEqual(snapshot["cgpa"], self.demo["cgpa"])

    def test_reimport_is_order_independent(self):
        self.store.import_snapshot(self.demo)
        self.demo["terms"].reverse()
        self.assertFalse(self.store.import_snapshot(self.demo))

    def test_incomplete_or_older_import_keeps_existing_record(self):
        self.store.import_snapshot(self.demo)
        previous = self.store.latest()
        partial = copy.deepcopy(self.demo)
        partial["terms"][0]["modules"].pop()
        with self.assertRaisesRegex(ValueError, "drop existing history"):
            self.store.import_snapshot(partial)
        self.demo["as_of"] = "2087-01-18"
        with self.assertRaisesRegex(ValueError, "older"):
            self.store.import_snapshot(self.demo)
        self.assertEqual(self.store.latest(), previous)

    def test_correction_and_missing_values(self):
        self.store.import_snapshot(self.demo)
        self.demo["terms"][0]["sgpa"] = None
        self.assertTrue(self.store.import_snapshot(self.demo))
        self.assertIsNone(self.store.latest()["terms"][0]["sgpa"])
        self.demo["cgpa"] = "5.01"
        with self.assertRaises(ValueError):
            self.store.import_snapshot(self.demo)

    def test_reject_mixed_sources(self):
        self.store.import_snapshot(self.demo)
        self.demo["source"] = "eservices_manual"
        with self.assertRaisesRegex(ValueError, "separate databases"):
            self.store.import_snapshot(self.demo)

    def test_repeat_module_in_different_terms(self):
        self.demo["terms"][1]["modules"].append(copy.deepcopy(self.demo["terms"][0]["modules"][0]))
        self.assertTrue(self.store.import_snapshot(self.demo))
        self.demo["terms"][0]["modules"].append(copy.deepcopy(self.demo["terms"][0]["modules"][0]))
        with self.assertRaisesRegex(ValueError, "duplicate module"):
            self.store.import_snapshot(self.demo)
