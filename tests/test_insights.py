from types import SimpleNamespace
import unittest
from unittest.mock import patch
from threading import Event

from insights import novelty, tight_drives, suggestions
from sensors import GPU, busiest_engine
from system_views import battery_text
from windows_data import startup_status, recent_events


def history(n=90):
    return [(t,15+(t%4),55,4096,1024,23) for t in range(n)]


class InsightsTests(unittest.TestCase):
    def test_baseline_requires_history(self):
        with self.assertRaises(ValueError):
            novelty(history(64))

    def test_stable_and_transient_load(self):
        data = history()
        self.assertEqual(novelty(data),[])
        data[-1] = (89,100,98,1e9,1e9,100)
        self.assertEqual(novelty(data),[])

    def test_steady_high_load(self):
        self.assertEqual(novelty([(t,95,96,0,0,90) for t in range(90)]),[])

    def test_recent_cpu_increase(self):
        data = history()
        for t in range(85,90):
            data[t] = (t,94,55,4096,1024,23)
        output = novelty(data)
        self.assertEqual([x.feature for x in output],["CPU"])
        self.assertEqual(output[0].current,94)

    def test_recent_upload_and_missing_gpu(self):
        data = [(t,14,64,200,30 if t<90 else 2**23,None) for t in range(95)]
        self.assertEqual([x.feature for x in novelty(data)],["Upload"])

    def test_lower_utilization_not_a_spike(self):
        data = [(t,88 if t<90 else 0,64,None,None,None) for t in range(95)]
        self.assertFalse(novelty(data))

    def test_drive_priority(self):
        with patch.dict("os.environ",{"SystemDrive":"C:"}):
            drives = [("D:\\",95,10,200),("F:\\",40,6,10),("C:\\",90,20,200)]
            self.assertEqual([disk[0] for disk in tight_drives(drives)],["C:\\","D:\\"])

    def test_actions_from_readings(self):
        data = [(t,20,94,0,0,12) for t in range(30)]
        apps = [SimpleNamespace(status="Enabled")]*6
        events = [{"Source":"Sample","Id":32}]*4
        report = SimpleNamespace(extra=15000,groups=[1])
        tips = suggestions(data,GPU("Demo",40,95,100),apps,events,report)
        self.assertEqual({t.destination for t in tips},{"Storage","taskmgr","Hardware","Startup apps","Event history"})

    def test_unavailable_gpu(self):
        self.assertIsNone(busiest_engine([]))
        self.assertIsNone(busiest_engine([("unknown",-1)]))

    def test_busiest_engine(self):
        data = [("pid_11_luid_0x10_0x100_phys_0_eng_0_engtype_3D",40),
                ("pid_22_luid_0x10_0x100_phys_0_eng_0_engtype_3D",32),
                ("pid_22_luid_0x10_0x100_phys_0_eng_1_engtype_Video",30)]
        self.assertEqual(busiest_engine(data),72)
        self.assertEqual(busiest_engine(data+data),100)

    def test_power(self):
        self.assertIn("No battery",battery_text(None)[0])
        reading = SimpleNamespace(power_plugged=False,percent=51,secsleft=3900)
        self.assertIn("1h 05m",battery_text(reading)[1])
        reading.power_plugged = True
        self.assertIn("Plugged",battery_text(reading)[1])

    def test_startup_unknown_status(self):
        self.assertEqual(startup_status(b""),"Registered")
        self.assertEqual(startup_status(b"\x09\x00\x00\x00"),"Registered")
        self.assertEqual(startup_status(b"\x02\x00\x00\x00"),"Enabled")
        self.assertEqual(startup_status(b"\x03\x00\x00\x00"),"Disabled")

    def test_event_window_restricted(self):
        with patch("windows_data.powershell") as call:
            for n in (1,7,30):
                recent_events(Event(),n)
                self.assertIn(f"AddDays(-{n})",call.call_args.args[0])
            with self.assertRaises(ValueError):
                recent_events(Event(),"other")
            self.assertEqual(call.call_count,3)
