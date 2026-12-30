"""Actionable insights based solely on local readings."""
import os
from pathlib import Path
import subprocess
import time

from PySide6.QtCore import QObject, QTimer, Qt
from PySide6.QtWidgets import QComboBox

from insights import REQUIRED, novelty, suggestions, tight_drives
from storage_view import scope_combo
from visuals import box, card, text, title, button, line, rate


class InsightsPage(QObject):
    def __init__(self,owner):
        super().__init__(owner)
        self.owner = owner
        self.page = page = owner.page()
        page.setSpacing(15)
        header = box(row=True)
        words = box(gap=3)
        words.addWidget(text("Insights","heading"))
        words.addWidget(text("Recommendations based on your readings in this session.","muted",True))
        header.addLayout(words,1)
        header.addWidget(button(" Refresh",self.refresh,"refresh","compact"))
        page.addLayout(header)

        self.storage = card(page,pad=18,gap=11)
        top = title(self.storage,"disk","Storage priorities")
        self.warning = text("","warning")
        top.addWidget(self.warning)
        self.volumes = scope_combo()
        self.volumes.setAccessibleName("Drive to review")
        self.volumes.currentIndexChanged.connect(self.calculate)
        header = box(row=True,gap=9)
        header.addWidget(self.volumes,1)
        self.goal = QComboBox()
        self.goal.setAccessibleName("Target percentage of free space")
        for value in (10,15,20,25):
            self.goal.addItem(f"Target  {value}% free",value)
        self.goal.setCurrentIndex(1)
        self.goal.currentIndexChanged.connect(self.calculate)
        header.addWidget(self.goal)
        self.open = button(" Review drive",self.open_storage,"disk","primary")
        header.addWidget(self.open)
        self.storage.addLayout(header)
        self.space = text("","muted",True)
        self.storage.addWidget(self.space)

        analysis = card(page,pad=18,gap=10)
        head = title(analysis,"spark","Local anomaly check")
        self.run = button("Check for spikes",self.run_check,kind="compact")
        head.addWidget(self.run)
        analysis.addWidget(text("Compare your last five readings against up to five minutes of CPU, memory, GPU and network activity. The nearest-neighbor model runs entirely on this PC.","muted",True))
        self.model = text("","small",True)
        analysis.addWidget(self.model)
        self.answer = text("","blue",True)
        analysis.addWidget(self.answer)
        self.answer.hide()
        self.actions = card(page,pad=18,gap=9)
        title(self.actions,"ideas","Suggested actions")
        page.addStretch()
        self.clock = QTimer(self)
        self.clock.timeout.connect(self.tick)
        self.clock.start(1000)
        self.tips = None
        self.run.setEnabled(False)
        self.run_at = None
        self.last = 0

    def visit(self):
        self.refresh()

    def tick(self):
        if self.page.parentWidget().isVisible():
            if time.monotonic()-self.last>10:
                self.refresh()
            else:
                self.update_model()

    def refresh(self):
        self.last = time.monotonic()
        monitor = self.owner.overview
        selection = self.volumes.currentData()
        disks = monitor.disks or []
        low = tight_drives(disks)
        self.volumes.blockSignals(True)
        self.volumes.clear()
        for disk in low+[x for x in disks if x not in low]:
            drive,used,free,_ = disk
            self.volumes.addItem(f"{drive}    {free:,.1f} GiB free   ·   {used:.0f}% used",drive)
        if selection and self.volumes.findData(selection)>=0:
            self.volumes.setCurrentIndex(self.volumes.findData(selection))
        self.volumes.blockSignals(False)
        self.open.setEnabled(bool(disks) and not self.owner.storage.job)
        count = len(low)
        self.warning.setText(f"{count} drive{'s' if count!=1 else ''} at 90% or more" if count else "")
        self.calculate()
        self.update_model()
        tips = suggestions(monitor.samples,monitor.gpu,self.owner.startup.rows,
                           self.owner.events.rows,self.owner.storage.result)
        if tips==self.tips:
            return
        self.tips = tips
        while self.actions.count()>1:
            el = self.actions.takeAt(1).widget()
            el.hide()
            el.deleteLater()
        from PySide6.QtWidgets import QWidget
        for tip in tips:
            line(self.actions)
            item = QWidget()
            row = box(item,row=True,gap=16)
            content = box(gap=3)
            content.addWidget(text(tip.title,"strong",True))
            content.addWidget(text(tip.body,"muted",True))
            row.addLayout(content,1)
            row.addWidget(button(tip.action,lambda checked=False,n=tip.destination:self.navigate(n),kind="link"))
            self.actions.addWidget(item)

    def update_model(self):
        readings = self.owner.overview.samples
        n = len(readings)
        ready = n>=REQUIRED
        self.run.setEnabled(ready)
        if not ready:
            self.answer.hide()
            self.model.setText(f"Collecting a baseline    ·    {n} of {REQUIRED} readings. Leave WinDoctor open for about a minute.")
        else:
            self.model.setText(f"{min(300,n)-5} baseline readings available. A spike alone does not establish a fault.")

    def calculate(self):
        disk = next((v for v in self.owner.overview.disks or [] if v[0]==self.volumes.currentData()),None)
        if not disk:
            self.space.setText("Waiting for local drives.")
            return
        drive,used,free,total = disk
        target = total*self.goal.currentData()/100
        if free>=target:
            self.space.setText(f"{drive} already meets this target. It has {free:,.1f} GiB free.")
        else:
            self.space.setText(f"To reach this target, free about {target-free:,.1f} GiB on {drive.rstrip(chr(92))}. "
                               "Start by reviewing large files and old exports you recognize.")

    def open_storage(self):
        if self.volumes.currentData() and not self.owner.storage.job:
            self.owner.storage.target(self.volumes.currentData())

    def navigate(self,key):
        if key=="taskmgr":
            try:
                subprocess.Popen([str(Path(os.environ["SystemRoot"])/"System32"/"Taskmgr.exe")])
            except OSError:
                self.model.setText("Press Ctrl + Shift + Esc to open Task Manager.")
        else:
            self.owner.go_to(key)
            if key=="Storage":
                self.owner.storage.tab(2)

    def run_check(self):
        def fmt(key,value):
            return rate(value) if key in ("Download","Upload") else f"{value:.1f}%"
        self.run_at = time.strftime("%H:%M:%S")
        try:
            changes = novelty(self.owner.overview.samples)
            lines = [f"{s.feature}   {fmt(s.feature,s.baseline)} typical   →   {fmt(s.feature,s.current)} recently"
                     for s in changes]
            result = "\n".join(lines) or "No unusual increases detected in the available readings."
        except ValueError as exc:
            result = str(exc)
        self.answer.setText(f"{self.run_at}    ·    {result}")
        self.answer.show()
