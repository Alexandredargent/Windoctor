"""Desktop smoke checks. No system scans, browser launches or DNS changes."""
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

import gui
import diagnostics
from history import save_snapshot
from windoctor import render_report
from sensors import GPU
from windows_data import Startup
from storage import MIB


def fixture(progress=None, online=False):
    if progress:
        progress("Physical disks", 1)
    return {
        "CPU": {"logical_cores": 12, "used_percent": 23},
        "Memory": {"used_percent": 52, "total_gib": 32},
        "Operating system": "Windows 11",
        "Generated (UTC)": "2026-01-01T10:00:00.000Z",
        "Disks": [{"mount": "C:\\", "used_percent": 92, "free_gib": 45}],
        "Network": {"Wi-Fi":["192.0.2.1"]},
        "Windows checks": {
            "System events":{"status":"ok","items":[{"Id":5}]},
            "Physical disks":{"status":"ok","items":[]},
            "SMART prediction":{"status":"unavailable","items":[]},
            "Connectivity":{"status":"skipped","items":[]},
        }
    }


class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = gui.application()
        cls.window = gui.Window()
        cls.window.setAttribute(Qt.WA_DontShowOnScreen)
        cls.window.show()
        cls.app.processEvents()

    @classmethod
    def tearDownClass(cls):
        cls.window.overview.reader.wait(5000)
        cls.window.close()

    def test_read_only_default(self):
        with patch.dict(diagnostics.COMMANDS,{"Connectivity":"probe","DNS resolution":"probe"},clear=True), \
             patch("diagnostics.platform.system",return_value="Windows"), \
             patch("diagnostics.subprocess.run") as run:
            results = diagnostics.windows_checks(online=False)
            run.assert_not_called()
            self.assertTrue(all(v["status"]=="skipped" for v in results.values()))
            self.assertFalse(diagnostics.findings({"Windows checks":results}))
        self.assertFalse(self.window.online.isChecked())

    def test_navigation(self):
        w = self.window
        for panel in w.lazy.values():
            stub = patch.object(panel,"visit")
            stub.start()
            self.addCleanup(stub.stop)
        self.assertFalse(w.windowIcon().isNull())
        for size in [(902,580),(1160,780)]:
            w.resize(*size)
            for i,control in enumerate(w.nav):
                control.click()
                self.app.processEvents()
                self.assertEqual(w.pages.currentIndex(),i)
                self.assertTrue(control.isChecked())
                self.assertEqual(w.pages.currentWidget().horizontalScrollBar().maximum(),0)
        w.select(0)
        w.overview.ranges[300].click()
        self.assertEqual(w.overview.seconds,300)
        w.overview.ranges[60].click()
        self.assertEqual(w.overview.seconds,60)

    def test_repair_cancel(self):
        with patch.object(gui.QMessageBox,"question",return_value=gui.QMessageBox.No), \
             patch("gui.flush_dns") as flush:
            self.window.repair()
            flush.assert_not_called()
            self.assertFalse(self.window.dns_running)

    def test_graphics_in_reports(self):
        gpu = GPU("Test <GPU>",18.5,4*1024**3,8*1024**3,52)
        with tempfile.TemporaryDirectory() as temp, patch("gui.collect",side_effect=fixture):
            report = Path(temp)/"report.html"
            data,_,snapshot = gui.write_report(report,False,None,gpu)
            self.assertEqual(json.loads(snapshot.read_text())["GPU"]["temperature_c"],52)
            body = report.read_text(encoding="utf-8")
            self.assertIn("Test &lt;GPU&gt;",body)
            self.assertIn("4.0 GiB VRAM",body)
            self.assertIn("GPU utilization",body)

    def test_events_and_startup_filters(self):
        page = self.window.events
        page.present({"events":[{"When":"2026-01-08 09:00:00","Source":"Fixture","Detail":"Event message",
                                 "Log":"System","Id":3,"Level":1}],"unavailable":[]})
        page.table.selectRow(0)
        self.assertEqual(page.message.toPlainText(),"Event message")
        page.level.setCurrentIndex(2)
        self.assertEqual(page.table.proxy.rowCount(),0)
        self.assertEqual(page.message.toPlainText(),"")
        page.level.setCurrentIndex(0)
        start = self.window.startup
        start.present(([Startup("Chat","All users","Registry","Disabled"),
                        Startup("Player","Current user","Startup folder","Enabled")],0))
        start.mode.setCurrentIndex(1)
        self.assertEqual(start.table.proxy.rowCount(),1)
        start.search.setText("Chat")
        self.assertEqual(start.table.proxy.rowCount(),0)
        start.search.clear()
        start.mode.setCurrentIndex(0)
        self.assertEqual(start.table.proxy.rowCount(),2)

    def test_storage_ui(self):
        s = self.window.storage
        def wait():
            end = time.monotonic()+8
            while s.job and time.monotonic()<end:
                self.app.processEvents()
                time.sleep(.015)
            self.assertIsNone(s.job)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            (path/"subfolder").mkdir()
            (path/"big.txt").write_bytes(b"x"*MIB)
            (path/"subfolder"/"same.dat").write_bytes(b"x"*MIB)
            s.target(str(path))
            self.assertIsNone(s.job)
            s.go.click()
            wait()
            self.assertEqual(s.result.total,2*MIB)
            s.tab(1)
            s.query.setText("same.dat")
            self.assertEqual(s.tables[1].proxy.rowCount(),1)
            s.tab(2)
            s.threshold.setCurrentIndex(0)
            s.verify.click()
            wait()
            self.assertEqual(s.result.extra,MIB)
            old = s.result
            s.go.click()
            s.pause_button.click()
            s.go.click()
            wait()
            self.assertIs(s.result,old)
            export = path/"analysis.json"
            with patch.object(gui.QFileDialog,"getSaveFileName",return_value=(str(export),"")):
                s.save()
            self.assertEqual(json.loads(export.read_text())["logical_bytes"],2*MIB)
            self.assertTrue((path/"big.txt").exists())
            s.reset()
            self.window.select(0)

    def test_scan_compare_and_export(self):
        w = self.window
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/"report.html"
            with patch.object(gui.QFileDialog,"getSaveFileName",return_value=(str(path),"")), \
                 patch("gui.collect",side_effect=fixture), patch.object(w,"open_last") as opened:
                w.start_scan()
                deadline = time.monotonic()+8
                while w.worker and time.monotonic()<deadline:
                    QTest.qWait(20)
                self.assertIsNone(w.worker)
                opened.assert_called_once()
            self.assertIn("1 skipped",w.summary.text())
            self.assertIn("data:image/png",path.read_text(encoding="utf-8"))
            new = w.paths[1]
            self.assertTrue(new.is_file())
            sample = fixture()
            sample["CPU"]["used_percent"] = 10
            old = save_snapshot(sample,new.parent)
            w.set_paths([old,new])
            w.compare_button.click()
            self.assertEqual(w.changes["CPU"]["before"]["used_percent"],10)
            self.assertIn("10%   →   23%", w.diff_status.text())
            self.assertTrue(w.diff.isHidden())
            w.diff_toggle.click()
            self.assertFalse(w.diff.isHidden())
            save = Path(temp)/"difference.json"
            with patch.object(gui.QFileDialog,"getSaveFileName",return_value=(str(save),"")):
                w.export.click()
            self.assertEqual(json.loads(save.read_text(encoding="utf-8")),w.changes)
            w.set_paths([new,old])
            self.assertFalse(w.export.isEnabled())
            w.compare_files()
            self.assertEqual(w.changes["CPU"]["before"]["used_percent"],23)
            w.set_paths([old,old])
            self.assertFalse(w.compare_button.isEnabled())

    def test_invalid_snapshot(self):
        with tempfile.TemporaryDirectory() as temp:
            bad = Path(temp)/"bad.json"
            bad.write_text("[]",encoding="utf-8")
            with self.assertRaises(ValueError):
                gui.read_snapshot(bad)

    def test_report_safety(self):
        data = fixture()
        data["Operating system"] = '<script>alert(0)</script>'
        html = render_report(data)
        self.assertNotIn("<script>",html)
        self.assertIn("1 skipped", html)
        self.assertIn("System events: 1 entry",html)
        self.assertIn("Low free space", html)
        self.assertNotIn("Connectivity unavailable",html)
