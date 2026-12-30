"""Controlled temporary file trees only. Never scan a user's volumes in tests."""
import os
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import storage
from storage import analyze, Cancelled, Control, MIB, size_text


class StorageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).absolute()

    def create(self,name,blob):
        path = self.root/name
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(blob)
        return path

    def test_rollup_and_order(self):
        self.create("drafts/subfolder/photo.JPG",b"a"*13)
        self.create("drafts/empty",b"")
        self.create("other/movie.mkv",b"x"*19)
        self.create("top.txt",b"abc")
        r = analyze(self.root)
        self.assertEqual((r.count,r.total,r.directories),(4,35,4))
        self.assertEqual(r.folders[str(self.root/"drafts")].count,2)
        self.assertEqual(r.folders[str(self.root/"drafts")].size,13)
        self.assertEqual(r.folders[str(self.root)].size,3)
        self.assertEqual(sum(v.size for v in r.folders.values()),r.total)
        self.assertEqual(r.categories["Images"],13)
        self.assertEqual(r.categories["Video"],19)
        self.assertEqual([v for v,_ in r.largest],[19,13,3,0])

    def test_no_content_reads_without_opt_in(self):
        self.create("one",b"A")
        self.create("two",b"A")
        with patch.object(Path,"open",side_effect=AssertionError("unexpected file read")):
            self.assertFalse(analyze(self.root).groups)
            self.assertFalse(analyze(self.root,minimum=2).groups)

    def test_exact_groups_and_edge_collisions(self):
        a,b = b"abc"*25000, b"xyz"*25000
        shared = a + b"A" + b
        other = a + b"B" + b
        for name in ("alpha/file.bin","beta/two","three"):
            self.create(name,shared)
        self.create("delta/file.bin",other)
        self.create("short",b"A")
        self.create("short2",b"A")
        r = analyze(self.root,minimum=10)
        self.assertEqual(len(r.groups),1)
        self.assertEqual(len(r.groups[0][1]),3)
        self.assertEqual(r.extra,2*len(shared))
        self.assertNotIn(str(self.root/"delta/file.bin"),r.groups[0][1])

    def test_hard_links_excluded(self):
        a = self.create("primary",b"data")
        try:
            os.link(a,self.root/"link")
        except OSError:
            self.skipTest("Hard links not supported on this volume")
        self.create("copy",b"data")
        r = analyze(self.root,minimum=1)
        self.assertEqual(r.hardlinks,2)
        self.assertEqual(r.extra,0)

    def test_exclude_directory_link(self):
        self.create("original/item",b"1234")
        path = self.root/"indirect"
        try:
            path.symlink_to(self.root/"original",target_is_directory=True)
        except OSError:
            if os.name!="nt":
                raise
            import subprocess
            subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",
                            "New-Item -ItemType Junction -Path indirect -Target (Resolve-Path original).Path -ErrorAction Stop"],
                           cwd=self.root,check=True,capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW)
        r = analyze(self.root)
        self.assertEqual(r.directories,2)
        self.assertEqual(r.total,4)
        self.assertEqual(r.skipped,1)
        with self.assertRaises(ValueError):
            analyze(path)

    def test_windows_link_and_cloud_flags(self):
        for flags in (0x400,0x1000,0x40000,0x400000):
            self.assertTrue(storage.excluded(SimpleNamespace(st_mode=0o100644,st_file_attributes=flags)))

    def test_changed_during_verification(self):
        a = self.create("A",b"a"*10)
        self.create("B",b"a"*10)
        original = storage.digest
        def change(item,sample,control,progress):
            if not sample and item.path==str(a):
                a.write_bytes(b"modified")
            return original(item,sample,control,progress)
        with patch("storage.digest",side_effect=change):
            r = analyze(self.root,minimum=1)
        self.assertEqual(r.changed,1)
        self.assertFalse(r.groups)

    def test_unreadable_directory(self):
        self.create("private/x",b"a")
        self.create("public/y",b"b")
        scan = os.scandir
        def blocked(path):
            if Path(path).name=="private":
                raise PermissionError()
            return scan(path)
        with patch.object(os,"scandir",side_effect=blocked):
            r = analyze(self.root)
        self.assertEqual((r.unreadable,r.count),(1,1))

    def test_pause_resume_and_cancel(self):
        control = Control()
        control.running.clear()
        done = threading.Event()
        t = threading.Thread(target=lambda:(control.check(),done.set()),daemon=True)
        t.start()
        self.assertFalse(done.wait(.075))
        control.running.set()
        self.assertTrue(done.wait(2))
        t.join()
        control.running.clear()
        control.cancel()
        with self.assertRaises(Cancelled):
            analyze(self.root,control=control)

    def test_cancel_during_hash(self):
        path = self.create("sample",b"x"*(MIB+1))
        item = storage.Candidate(str(path),MIB+1,path.stat().st_mtime_ns)
        c = Control()
        with self.assertRaises(Cancelled):
            storage.digest(item,False,c,c.cancel)

    def test_memory_limits_do_not_truncate_totals(self):
        for i in range(10):
            self.create(str(i),b"z"*(i+1))
        with patch.object(storage,"LARGEST",3),patch.object(storage,"CANDIDATE_LIMIT",5):
            r = analyze(self.root,minimum=1)
        self.assertTrue(r.limited)
        self.assertEqual(r.total,55)
        self.assertEqual([size for size,_ in r.largest],[10,9,8])

    def test_invalid_and_empty_scopes(self):
        self.assertEqual(analyze(self.root).total,0)
        with self.assertRaises(ValueError):
            analyze(".")
        with self.assertRaises(ValueError):
            analyze(self.create("file",b""))
        with self.assertRaises(OSError):
            analyze(self.root/"absent")

    def test_units(self):
        self.assertEqual(size_text(0),"0 B")
        self.assertEqual(size_text(10*MIB),"10.0 MiB")
        self.assertEqual(size_text(1024**4),"1.0 TiB")
