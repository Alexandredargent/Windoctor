import unittest
from diagnostics import findings

class DiagnosticTests(unittest.TestCase):
    def test_high_memory(self):
        self.assertEqual(findings({"Memory": {"used_percent": 95}})[0]["level"], "warning")

    def test_smart_failure(self):
        data = {"Windows checks": {"SMART prediction": {"status": "ok", "items": [{"PredictFailure": True, "InstanceName": "disk"}]}}}
        self.assertEqual(findings(data)[0]["level"], "critical")

    def test_unavailable_is_not_healthy(self):
        data = {"Windows checks": {"SMART prediction": {"status": "unavailable", "items": []}}}
        self.assertEqual(findings(data)[0]["level"], "info")

    def test_empty(self):
        self.assertEqual(findings({}), [])
