import unittest
from windoctor import render_report


class ReportTests(unittest.TestCase):
    def test_report_contains_data(self):
        report = render_report({"CPU": {"logical_cores": 8}})
        self.assertIn("CPU", report)
        self.assertIn("logical_cores", report)
        self.assertIn("8", report)

    def test_escapes_html(self):
        report = render_report({"<script>": "<img>"})
        self.assertNotIn("<script>", report)
        self.assertNotIn("<img>", report)
        self.assertIn("&lt;script&gt;", report)
        self.assertIn("&lt;img&gt;", report)


if __name__ == "__main__":
    unittest.main()
