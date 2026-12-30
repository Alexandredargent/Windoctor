"""Render the site previews with fictional data and no live readers."""
import sys
from math import sin, exp
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from gui import Window, application, Qt
from sensors import GPU
from storage import GIB, Results, Totals
from visuals import rate


def samples():
    for t in range(120):
        def peak(x, width):
            return exp(-((t-x)/width)**2)

        cpu = 28 + 6*sin(t*.4) + 4*sin(t*2) + 23*peak(71, 3) + 42*peak(95, 2) + 16*peak(112, 3)
        memory = 56 + 2*sin(t*.18) + sin(t*.7) + 6*peak(100, 11)
        gpu = 12 + 4*sin(t*.5) + 2*sin(t*1.7) + 24*peak(82, 4) + 32*peak(103, 3)
        down = 2.8 + sin(t*.7) + 6*peak(73, 4) + 9*peak(92, 3) + 4*peak(111, 6)
        up = 0.8 + 0.4*sin(t*.4) + 3*peak(80, 2) + 2*peak(104, 5)
        yield t, cpu, memory, down*2**20, up*2**20, gpu


def render():
    app = application()
    window = Window()
    window.setAttribute(Qt.WA_DontShowOnScreen)
    window.resize(1120, 760)
    panel = window.overview
    panel.timer.stop()
    panel.disk_timer.stop()
    window.insights.clock.stop()
    window.clock.setText("Uptime   3h 25m")
    panel.update_disks([("C:\\", 92, 40, 500), ("D:\\", 62, 380, 1000), ("E:\\", 38, 620, 1000)])
    panel.samples.extend(samples())
    _, cpu, mem, down, up, gpu = panel.samples[-1]
    panel.update_graphics(GPU("NVIDIA GeForce RTX 4070", gpu, int(4.5*GIB), 12*GIB, 54))
    panel.values[0].setText(f"{cpu:.1f}%")
    panel.values[1].setText(f"{mem:.1f}%")
    panel.memory.setText(f"{mem*.32:.1f} / 32.0 GiB")
    for label, amount in zip(panel.speeds, (down, up)):
        label.setText(rate(amount))
    panel.redraw()
    window.show()

    def save(name):
        for _ in range(3):
            app.processEvents()
        if not window.grab().save(str(ROOT / "docs" / f"{name}.png")):
            raise OSError(name)

    save("overview")
    window.go_to("Storage")
    data = Results("C:\\", directories=3215, elapsed=4.8)
    folders = [("Projects", 168, 8052), ("Games", 94, 7301), ("Media", 83, 1640),
               ("Windows", 46, 84232), ("Program Files", 37, 9843), ("Archives", 24, 180),
               ("Downloads", 8, 320)]
    for name, size, count in folders:
        data.folders[data.root+name] = Totals(size*GIB, count)
        data.count += count
        data.total += size*GIB
    data.categories = {"Video": 192*GIB, "Apps": 114*GIB, "Images": 95*GIB, "Other": 59*GIB}
    window.storage.present(data)
    window.storage.home.show()
    window.storage.export.show()
    window.storage.go.setText(" Rescan")
    save("storage")
    panel.samples.extend((t, 94, 60, down, up, 18) for t in range(120, 125))
    window.go_to("Insights")
    window.insights.refresh()
    window.insights.run.click()
    save("insights")
    window.close()


if __name__ == "__main__":
    with (patch("monitor.GPUReader.start", lambda self: None),
          patch("monitor.DiskReader.start", lambda self: None),
          patch("monitor.Overview.tick", lambda self: None), patch("monitor.psutil.cpu_count", return_value=16),
          patch("monitor.psutil.cpu_percent", return_value=0),
          patch("gui.hardware", return_value=("Windows 11", "AMD Ryzen 7 7700X 8-Core Processor")),
          patch("insights_view.time.strftime", return_value="14:26:10")):
        render()
