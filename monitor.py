"""Read-only live counters. No external probes or report files."""
import os
import platform
import time
import threading
from collections import deque

import psutil
from PySide6.QtCore import QObject, QTimer, Qt, QThread, Signal
from PySide6.QtWidgets import QWidget, QProgressBar

from visuals import box, text, glyph, line, button, card, title, Chart, rate, BLUE, PURPLE
from sensors import GPU, open_gpu


class GPUReader(QThread):
    ready = Signal(object)

    def __init__(self,parent):
        super().__init__(parent)
        self.stop = threading.Event()

    def run(self):
        reader = open_gpu()
        if reader is None:
            self.ready.emit(GPU("GPU counters unavailable"))
            return
        try:
            while not self.stop.is_set():
                try:
                    self.ready.emit(reader.read())
                except (OSError,AttributeError,ValueError):
                    self.ready.emit(GPU(reader.name))
                self.stop.wait(1)
        finally:
            reader.close()


def hardware():
    cpu = platform.processor().split(" Family")[0]
    system = platform.system()+" "+platform.release()
    if platform.system()=="Windows":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as reg:
                cpu = winreg.QueryValueEx(reg, "ProcessorNameString")[0].strip()
        except OSError:
            pass
        try:
            import sys
            if sys.getwindowsversion().build >= 22000:
                system = "Windows 11"
        except AttributeError:
            pass
    return system, cpu


def uptime():
    mins = max(0, int((time.time()-psutil.boot_time())/60))
    days, minutes = divmod(mins,1440)
    return (f"{days}d " if days else "") + f"{minutes//60}h {minutes%60:02}m"


class DiskReader(QThread):
    ready = Signal(list)

    def run(self):
        volumes = []
        try:
            for d in psutil.disk_partitions():
                if not d.fstype or "cdrom" in d.opts or "remote" in d.opts:
                    continue
                try:
                    usage = psutil.disk_usage(d.mountpoint)
                    if usage.total:
                        volumes.append((d.mountpoint, usage.percent, usage.free/2**30, usage.total/2**30))
                except OSError:
                    continue
        except OSError:
            pass
        self.ready.emit(volumes)


def progress_bar():
    widget = QProgressBar()
    widget.setTextVisible(False)
    widget.setRange(0,1000)
    widget.setFixedHeight(8)
    return widget


class Overview(QObject):
    def __init__(self, owner, layout):
        super().__init__(owner)
        self.owner = owner
        self.samples = deque(maxlen=320)
        self.seconds = 60
        self.previous = None
        self.disks = None
        self.expanded = False
        head = box(row=True, gap=10)
        names = box(gap=4)
        row = box(row=True, gap=14)
        row.addWidget(text("System overview","heading"))
        self.live = text("●  Live","live")
        row.addWidget(self.live,0,Qt.AlignVCenter)
        row.addStretch()
        names.addLayout(row)
        names.addWidget(text(owner.cpu_name,"muted",True))
        head.addLayout(names,1)
        head.addWidget(button(" Run diagnostics",lambda:owner.go_to("Diagnostics"),"scan","primary"))
        layout.addLayout(head)

        performance = card(layout,(22,16,22,14),10)
        layout.setStretch(layout.count()-1,1)
        top = title(performance,"pulse","Resource usage")
        self.ranges = {}
        for sec in (60,300):
            control = button(f"{sec//60} min",lambda checked=False,n=sec:self.range(n),kind="switch")
            control.setCheckable(True)
            control.setChecked(sec == self.seconds)
            self.ranges[sec] = control
            top.addWidget(control)
        metrics = box(row=True, gap=18)
        self.values = []
        self.details = []
        for label, style, note in [("CPU","blue",f"{psutil.cpu_count() or '—'} logical cores"),
                                    ("Memory","purple",""),("GPU","green","Reading graphics…")]:
            column = box(gap=1)
            column.addWidget(text("●  "+label,style))
            value = text("—","metric")
            column.addWidget(value)
            detail = text(note,"small")
            column.addWidget(detail)
            metrics.addLayout(column,1)
            self.values.append(value)
            self.details.append(detail)
        self.memory = self.details[1]
        self.gpu = GPU("Reading graphics…")
        self.graphics = GPUReader(owner)
        self.graphics.ready.connect(self.update_graphics)
        self.graphics.start()
        performance.addLayout(metrics)
        self.graph = Chart()
        performance.addWidget(self.graph,1)

        lower = box(row=True,gap=18)
        layout.addLayout(lower)
        storage = card(lower,(20,16,20,18),12)
        top = title(storage,"disk","Storage")
        top.addWidget(button("Analyze",lambda:owner.go_to("Storage"),kind="link"))
        self.more = button("All drives",self.toggle,kind="link")
        self.more.hide()
        top.addWidget(self.more)
        self.list = box(gap=13)
        storage.addLayout(self.list)
        self.list.addWidget(text("Reading local drives…","muted"))
        storage.addStretch()
        network = card(lower,(20,16,20,17),12)
        title(network,"network","Network")
        flows = box(row=True,gap=8)
        self.speeds = []
        for name, sym, tint in [("Download","down",BLUE),("Upload","up",PURPLE)]:
            group = box(gap=2)
            desc = box(row=True,gap=4)
            desc.addWidget(glyph(sym,tint,16))
            desc.addWidget(text(name,"small"))
            desc.addStretch()
            group.addLayout(desc)
            speed = text("—","rate")
            group.addWidget(speed)
            self.speeds.append(speed)
            flows.addLayout(group,1)
        network.addLayout(flows)
        self.net = Chart(True)
        network.addWidget(self.net,1)
        for i in range(2):
            lower.setStretch(i,1)
        self.reader = DiskReader(owner)
        self.reader.ready.connect(self.update_disks)
        self.timer = QTimer(owner)
        self.timer.timeout.connect(self.tick)
        self.timer.start(1000)
        self.disk_timer = QTimer(owner)
        self.disk_timer.timeout.connect(self.refresh)
        self.disk_timer.start(30000)
        psutil.cpu_percent()
        self.tick()
        self.refresh()

    def update_graphics(self,gpu):
        self.gpu = gpu
        self.values[2].setText("—" if gpu.percent is None else f"{gpu.percent:.0f}%")
        self.values[2].setToolTip(gpu.name)
        self.details[2].setToolTip(gpu.name)
        parts = []
        if gpu.temperature is not None:
            parts.append(f"{gpu.temperature} °C")
        if gpu.used is not None:
            parts.append(f"{gpu.used/2**30:.1f} GiB VRAM")
        self.details[2].setText("   ·   ".join(parts) or ("Busiest engine" if gpu.percent is not None else "Unavailable"))

    def refresh(self):
        if not self.reader.isRunning():
            self.reader.start()

    def toggle(self):
        self.expanded = not self.expanded
        self.update_disks(self.disks, True)

    def update_disks(self, volumes, force=False):
        if volumes == self.disks and not force:
            return
        self.disks = volumes
        if hasattr(self.owner,"storage"):
            self.owner.storage.set_volumes(volumes)
        self.more.setVisible(len(volumes)>3)
        self.more.setText("Less" if self.expanded else f"All {len(volumes)}")
        while self.list.count():
            old = self.list.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        if not volumes:
            self.list.addWidget(text("No readable local volumes","muted"))
        for mount, used, free, total in (volumes if self.expanded else volumes[:3]):
            item = QWidget()
            group = box(item, gap=6)
            info = box(row=True,gap=6)
            label = mount.rstrip("\\") or mount
            if os.environ.get("SystemDrive","").lower()==label.lower():
                label = "System ("+label+")"
            info.addWidget(text(label,"strong"))
            info.addStretch()
            info.addWidget(text(f"{free:,.1f} GiB free", "small"))
            info.addWidget(text(f" ·  {used:.0f}% used", "warning" if used>=90 else "muted"))
            group.addLayout(info)
            bar = progress_bar()
            if used>=90:
                bar.setObjectName("full")
            bar.setValue(round(used*10))
            item.setToolTip(f"{mount}    {total-free:,.1f} of {total:,.1f} GiB used")
            group.addWidget(bar)
            self.list.addWidget(item)

    def range(self, seconds):
        self.seconds = seconds
        for n,b in self.ranges.items():
            b.setChecked(n==seconds)
        self.redraw()

    def redraw(self):
        if not self.samples:
            return
        end = self.samples[-1][0]
        self.graph.series = [(s[0],s[1],s[2],s[5]) for s in self.samples if end-s[0]<=self.seconds]
        self.net.series = [(s[0],s[3],s[4]) for s in self.samples if end-s[0]<=60 and s[3] is not None]
        self.graph.update()
        self.net.update()

    def tick(self):
        now = time.monotonic()
        try:
            memory = psutil.virtual_memory()
            cpu = psutil.cpu_percent()
            self.owner.clock.setText("Uptime   "+uptime())
        except (OSError,psutil.Error):
            self.live.setText("Paused")
            return
        self.live.setText("●  Live")
        try:
            net = psutil.net_io_counters()
        except (OSError,psutil.Error):
            net = None
        incoming = outgoing = None
        if self.previous:
            then, prev = self.previous
            delay = now-then
            if delay>5:
                self.samples.clear()
            if net and prev and 0<delay<=5:
                incoming = max(0,net.bytes_recv-prev.bytes_recv)/delay
                outgoing = max(0,net.bytes_sent-prev.bytes_sent)/delay
            self.samples.append((now,cpu,memory.percent,incoming,outgoing,self.gpu.percent))
            self.values[0].setText(f"{cpu:.1f}%")
        self.previous = now,net
        self.values[1].setText(f"{memory.percent:.1f}%")
        self.memory.setText(f"{(memory.total-memory.available)/2**30:.1f} / {memory.total/2**30:.1f} GiB")
        for label,val in zip(self.speeds,(incoming,outgoing)):
            label.setText(rate(val) if val is not None else "—")
        self.redraw()
