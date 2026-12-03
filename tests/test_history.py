import unittest
from history import compare

class HistoryTests(unittest.TestCase):
    def test_compare(self):
        self.assertEqual(compare({"CPU": 1}, {"CPU": 2}), {"CPU": {"before": 1, "after": 2}})
    def test_ignore_timestamp(self):
        self.assertEqual(compare({"Generated (UTC)": "a"}, {"Generated (UTC)": "b"}), {})
