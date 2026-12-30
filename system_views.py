"""Lazy Windows views. Opening Overview does not query logs or startup entries."""
from collections import Counter
import os
import threading
import time
from pathlib import Path

import psutil
from PySide6.QtCore import QObject, QThread, QUrl, QTimer, Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QComboBox, QPlainTextEdit

from monitor import progress_bar
from storage import size_text
from tables import Row, Table
from visuals import box, text, title, button, card, line, BLUE, GREEN, PURPLE
from windows_data import inventory, recent_events, startup_entries


class Fetch(QThread):
    def __init__(self,parent,query):
        super().__init__(parent)
        self.query = query
        self.stop = threading.Event()
        self.value = self.error = None

    def run(self):
        try:
            self.value = self.query(self.stop)
        except Exception as exc:
            self.error = str(exc)


class SystemPage(QObject):
    def __init__(self,owner,name,caption):
        super().__init__(owner)
        self.owner = owner
        self.page = page = owner.page()
        self.job = None
        self.last = None
        header = box(row=True)
        words = box(gap=4)
        words.addWidget(text(name,"heading"))
        words.addWidget(text(caption,"muted",True))
        header.addLayout(words,1)
        self.refresh = button(" Refresh",self.start,"refresh")
        header.addWidget(self.refresh)
        page.addLayout(header)
        self.status = text("","small",True)
        self.status.setTextInteractionFlags(Qt.TextSelectableByMouse)

    def visit(self):
        if self.last is None or time.monotonic()-self.last>120:
            self.start()

    def start(self):
        if self.job:
            return
        self.status.setText("Reading Windows information…")
        self.refresh.setEnabled(False)
        self.refresh.setText(" Reading…")
        self.job = Fetch(self,self.query())
        self.job.finished.connect(self.finished)
        self.job.start()

    def finished(self):
        job = self.job
        self.job = None
        self.refresh.setText(" Refresh")
        self.refresh.setEnabled(True)
        job.deleteLater()
        if job.stop.is_set():
            return
        if job.error:
            self.status.setText(f"Couldn’t refresh. {job.error}")
            return
        self.last = time.monotonic()
        self.present(job.value)


def part(v):
    return str(v or "Unknown").strip()


def battery_text(battery):
    if battery is None:
        return "No battery detected","Windows has no charge reading for this PC."
    if battery.power_plugged:
        power = "Plugged in"
    else:
        power = "On battery"
        if battery.secsleft>=0:
            hours,rem = divmod(int(battery.secsleft),3600)
            power += f"  ·  About {hours}h {rem//60:02}m left"
    return f"{battery.percent:.0f}% charged",power


class HardwarePage(SystemPage):
    def __init__(self,owner):
        super().__init__(owner,"Hardware","Live graphics and battery readings with local component details.")
        upper = box(row=True,gap=16)
        self.page.addLayout(upper)
        graphics = card(upper,pad=18,gap=8)
        title(graphics,"gpu","Graphics")
        self.adapter = text("Reading graphics…","strong",True)
        self.load = text("","muted",True)
        self.ram = text("","small",True)
        self.bar = progress_bar()
        for item in (self.adapter,self.load,self.bar,self.ram):
            graphics.addWidget(item)
        graphics.addStretch()
        battery = card(upper,pad=18,gap=8)
        title(battery,"battery","Battery")
        self.charge = text("","strong",True)
        self.power = text("","muted",True)
        self.battery_bar = progress_bar()
        self.battery_name = text("","small",True)
        for item in (self.charge,self.power,self.battery_bar,self.battery_name):
            battery.addWidget(item)
        battery.addStretch()
        upper.setStretch(0,1)
        upper.setStretch(1,1)
        details = card(self.page,pad=18)
        self.page.setStretch(self.page.count()-1,1)
        top = title(details,"desktop","Components")
        self.table = Table([("Component",156),("Model",0),("Details",215)],220)
        self.table.setAccessibleName("Hardware details")
        top.addWidget(self.table.search("Filter hardware"),1)
        details.addWidget(self.table,1)
        details.addWidget(self.status)
        self.table.fill(self.base_rows())
        self.poll = QTimer(self)
        self.poll.timeout.connect(self.live)
        self.poll.start(1000)

    def base_rows(self):
        mem = psutil.virtual_memory()
        return [Row(("Processor",self.owner.cpu_name,f"{psutil.cpu_count(logical=False) or '—'} cores   ·   {psutil.cpu_count() or '—'} threads"),symbol="gpu"),
                Row(("Usable RAM",size_text(mem.total),"Reported by Windows"),symbol="pulse",color=PURPLE)]

    def query(self):
        return inventory

    def visit(self):
        self.live()
        super().visit()

    def live(self):
        if not self.page.parentWidget().isVisible():
            return
        gpu = self.owner.overview.gpu
        self.adapter.setText(gpu.name)
        parts = []
        if gpu.percent is not None:
            parts.append(f"{gpu.percent:.0f}% load")
        if gpu.temperature is not None:
            parts.append(f"{gpu.temperature} °C")
        self.load.setText("    ·    ".join(parts) or "No live GPU data")
        has_mem = gpu.total is not None and gpu.used is not None
        self.bar.setVisible(has_mem)
        if has_mem:
            self.ram.setText(f"{size_text(gpu.used)} of {size_text(gpu.total)} VRAM in use")
            self.bar.setValue(round(1000*gpu.used/gpu.total))
        else:
            self.ram.setText("VRAM details unavailable")
        try:
            reading = psutil.sensors_battery()
        except (OSError,psutil.Error,AttributeError):
            reading = None
        heading,detail = battery_text(reading)
        self.charge.setText(heading)
        self.power.setText(detail)
        self.battery_bar.setVisible(reading is not None)
        if reading:
            self.battery_bar.setValue(round(10*reading.percent))

    def present(self,info):
        rows = self.base_rows()
        for item in info.get("Board",[]):
            rows.append(Row(("Mainboard",part(item.get("Product")),part(item.get("Manufacturer"))),symbol="gpu"))
        for item in info.get("OS",[]):
            rows.append(Row(("OS",part(item.get("Caption")),f"Build {part(item.get('BuildNumber'))}   ·   {part(item.get('OSArchitecture'))}"),symbol="desktop"))
        for i,item in enumerate(info.get("Memory",[]),1):
            speed = item.get("ConfiguredClockSpeed")
            detail = size_text(int(item.get("Capacity") or 0)) if item.get("Capacity") else "Unknown capacity"
            if speed:
                detail += f"   ·   {speed} MT/s"
            rows.append(Row((f"RAM module {i}",part(item.get("Manufacturer")),detail),symbol="pulse",color=PURPLE))
        for item in info.get("Graphics",[]):
            rows.append(Row(("Display",part(item.get("Name")),"Driver "+part(item.get("DriverVersion"))),symbol="gpu",color=GREEN))
        for item in info.get("Disks",[]):
            kind = item.get("Media")
            kind = "Disk" if not kind or kind=="Unspecified" else kind
            capacity = size_text(int(item["Size"])) if item.get("Size") else "Unknown size"
            rows.append(Row((kind,part(item.get("FriendlyName")),capacity+"   ·   "+part(item.get("Health"))),symbol="disk"))
        self.battery_name.setText(", ".join(part(row.get("Name")) for row in info.get("Battery",[])))
        self.table.fill(rows)
        missing = [k for k in ("Board","Memory","OS","Graphics","Disks") if k not in info]
        self.status.setText("Unavailable sources   ·   "+", ".join(missing) if missing else
                            "Physical disks may contain multiple volumes. Driver readings vary by device.")


class StartupPage(SystemPage):
    def __init__(self,owner):
        super().__init__(owner,"Startup apps","Review sign-in entries. Use Windows Settings to enable or disable apps.")
        panel = card(self.page,pad=18)
        self.page.setStretch(self.page.count()-1,1)
        self.table = Table([("Application",0),("State",124),("Scope",122),("Source",150)],244)
        self.table.setAccessibleName("Registered startup applications")
        head = title(panel,"launch","Sign-in list")
        head.addWidget(button(" Manage in Windows",self.settings,"arrow","primary"))
        filters = box(row=True,gap=8)
        self.search = self.table.search("Search apps or sources")
        filters.addWidget(self.search,1)
        self.mode = QComboBox()
        self.mode.setAccessibleName("Startup state")
        self.mode.addItems(["All states","Enabled","Disabled","Registered"])
        self.mode.currentIndexChanged.connect(self.render)
        filters.addWidget(self.mode)
        panel.addLayout(filters)
        panel.addWidget(self.table,1)
        panel.addWidget(self.status)
        line(panel)
        panel.addWidget(text("Includes Run entries and startup folders. Registered means the state couldn’t be confirmed. Windows may list additional apps. Refresh after changing a setting.","small",True))
        self.rows = []
        self.skipped = 0
        self.returning = False

    def query(self):
        return startup_entries

    def present(self,data):
        self.rows,self.skipped = data
        self.render()

    def render(self):
        rows = [r for r in self.rows if not self.mode.currentIndex() or r.status==self.mode.currentText()]
        colors = {"Enabled":GREEN,"Disabled":"#9bacc3","Registered":BLUE}
        self.table.fill(Row((r.name,r.status,r.scope,r.source),symbol="launch",color=colors[r.status]) for r in rows)
        counts = Counter(r.status for r in self.rows)
        summary = f"{len(self.rows)} entries    ·    {counts['Enabled']} enabled    ·    {counts['Disabled']} disabled    ·    {counts['Registered']} registered"
        if self.skipped:
            summary += f"    ·    {self.skipped} sources unavailable"
        self.status.setText(summary)

    def settings(self):
        self.returning = True
        if not QDesktopServices.openUrl(QUrl("ms-settings:startupapps")):
            self.returning = False
            self.status.setText("Open Windows Settings → Apps → Startup.")


class EventsPage(SystemPage):
    def __init__(self,owner):
        super().__init__(owner,"Event history","The latest 200 critical and error events from Windows System and Application logs.")
        panel = card(self.page,pad=17,gap=10)
        self.page.setStretch(self.page.count()-1,1)
        self.table = Table([("Severity",108),("Local time",159),("Provider",0),("ID",76),("Log",106)],188)
        self.table.setAccessibleName("Critical and error events")
        self.table.selectionModel().selectionChanged.connect(self.detail)
        filters = box(row=True,gap=9)
        filters.addWidget(self.table.search("Provider or event ID"),1)
        self.when = QComboBox()
        self.when.setAccessibleName("Event period")
        for label,n in [("24 hours",1),("7 days",7),("30 days",30)]:
            self.when.addItem(label,n)
        self.when.setCurrentIndex(1)
        self.when.currentIndexChanged.connect(self.start)
        self.level = QComboBox()
        self.level.setAccessibleName("Event severity")
        self.level.addItems(["All severities","Critical","Error"])
        self.level.currentIndexChanged.connect(self.render)
        filters.addWidget(self.when)
        filters.addWidget(self.level)
        panel.addLayout(filters)
        panel.addWidget(self.table,1)
        panel.addWidget(self.status)
        self.detail_title = text("Select an event to read its message","strong",True)
        panel.addWidget(self.detail_title)
        self.message = QPlainTextEdit()
        self.message.setReadOnly(True)
        self.message.setPlaceholderText("Historical events can describe issues that have already been resolved.")
        self.message.setAccessibleName("Event message")
        self.message.setFixedHeight(105)
        panel.addWidget(self.message)
        bottom = box(row=True)
        bottom.addWidget(text("Event messages may contain private details.","small",True),1)
        bottom.addWidget(button(" Event Viewer",self.open_viewer,"arrow","compact"))
        panel.addLayout(bottom)
        self.rows = []
        self.unavailable = []

    def query(self):
        days = self.when.currentData()
        self.when.setEnabled(False)
        self.level.setEnabled(False)
        self.table.fill([])
        self.rows = []
        self.detail()
        return lambda stop:recent_events(stop,days)

    def finished(self):
        self.when.setEnabled(True)
        self.level.setEnabled(True)
        super().finished()

    def present(self,data):
        self.rows = data["events"]
        self.unavailable = data["unavailable"]
        self.render()

    def render(self):
        selected = self.level.currentIndex()
        items = []
        critical = 0
        for record in self.rows:
            level = record["Level"]
            critical += int(level==1)
            if selected and level!=selected:
                continue
            label = "Critical" if level==1 else "Error"
            color = "#ff919e" if level==1 else "#ffc580"
            values = (label, record["When"], record["Source"], record["Id"], record["Log"])
            items.append(Row(values,record,(level,*values[1:]),"alert",color=color))
        self.table.fill(items)
        self.detail()
        message = f"{len(self.rows)} loaded    ·    {critical} critical    ·    {len(self.rows)-critical} errors"
        if not self.rows:
            message = "No matching events in available logs."
        if self.unavailable:
            message += "    ·    Unavailable logs: "+", ".join(self.unavailable)
        self.status.setText(message)

    def detail(self,*args):
        row = self.table.selected()
        self.detail_title.setText(f"{row['Source']}    ·    Event {row['Id']}" if row else "Select an event to read its message")
        self.message.setPlainText((row.get("Detail") or "No message available") if row else "")

    def open_viewer(self):
        try:
            os.startfile(str(Path(os.environ["SystemRoot"])/"System32"/"eventvwr.msc"))
        except OSError:
            self.status.setText("Open Event Viewer from the Windows Start menu.")
