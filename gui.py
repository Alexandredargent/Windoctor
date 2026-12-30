"""WinDoctor desktop dashboard."""
import ctypes
import json
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal, QUrl, QSize, QTimer, QEvent
from PySide6.QtGui import QDesktopServices, QIcon, QPixmap, QShortcut, QKeySequence
from PySide6.QtWidgets import (QApplication,QCheckBox,QFileDialog,QFrame,QMainWindow,
                               QMessageBox,QPlainTextEdit,QScrollArea,QStackedWidget,QWidget)

from diagnostics import COMMANDS, findings
from history import compare, save_snapshot
from monitor import Overview, hardware, progress_bar
from storage_view import StoragePage
from storage import local_path
from system_views import HardwarePage, StartupPage, EventsPage
from insights_view import InsightsPage
from repairs import flush_dns
from visuals import ART, Waves, box, button, card, glyph, icon, line, text, title, BLUE, MUTED
from windoctor import collect, render_report


def read_snapshot(path):
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(data,dict) or not any(key in data for key in ("CPU","Disks","Memory","Windows checks")):
        raise ValueError("Select a WinDoctor snapshot from a windoctor-history folder.")
    return data


def write_report(target, online, progress, gpu=None):
    data = collect(progress, online)
    if gpu is not None and gpu.percent is not None:
        data["GPU"] = {"name":gpu.name, "used_percent":round(gpu.percent,1),
                       "temperature_c":gpu.temperature,"vram_used_bytes":gpu.used,
                       "vram_total_bytes":gpu.total}
    target.write_text(render_report(data),encoding="utf-8")
    snapshot = save_snapshot(data, target.parent / "windoctor-history")
    return data,target,snapshot


class Task(QThread):
    progress = Signal(str,int)
    success = Signal(object)
    failure = Signal(str)

    def __init__(self,parent,job):
        super().__init__(parent)
        self.job = job

    def run(self):
        try:
            result = self.job(self.progress.emit)
        except Exception as exc:
            self.failure.emit(str(exc))
        else:
            self.success.emit(result)


class Window(QMainWindow):
    sections = [("Overview","overview"),("Storage","disk"),("Insights","ideas"),("Hardware","gpu"),
                ("Startup apps","launch"),("Event history","events"),("Diagnostics","scan"),
                ("Snapshots","history"),("Tools","tool")]

    def __init__(self):
        super().__init__()
        self.setWindowTitle("WinDoctor")
        self.setAcceptDrops(True)
        self.setWindowIcon(QIcon(str(ART / "WinDoctor.ico")))
        self.setMinimumSize(902,550)
        available = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1170,available.width()-52),min(800,available.height()-66))
        self.system,self.cpu_name = hardware()
        self.paths = [None,None]
        self.last = self.worker = self.changes = None
        root = QWidget()
        self.setCentralWidget(root)
        main = box(root,gap=0,row=True)
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(214)
        main.addWidget(sidebar)
        side = box(sidebar,gap=0)
        brand = box(row=True,gap=10,pad=(20,20,12,26))
        mark = text("")
        mark.setPixmap(QPixmap(str(ART/"WinDoctor.png")).scaled(76,76,Qt.KeepAspectRatio,Qt.SmoothTransformation))
        mark.setScaledContents(True)
        mark.setFixedSize(38,38)
        brand.addWidget(mark)
        brand.addWidget(text("WinDoctor","brand"))
        brand.addStretch()
        side.addLayout(brand)
        menu = box(gap=4,pad=(13,0,13,0))
        cap = text("WORKSPACE","section")
        self.cap = cap
        cap.setContentsMargins(15,0,0,9)
        menu.addWidget(cap)
        side.addLayout(menu)
        self.nav = []
        self.pages = QStackedWidget()
        main.addWidget(self.pages,1)
        for i,(label,key) in enumerate(self.sections):
            b = button("  "+label,lambda checked=False,n=i:self.select(n),key,"nav")
            b.setIconSize(QSize(20,20))
            b.setCheckable(True)
            b.setShortcut(QKeySequence(f"Ctrl+{i+1}"))
            b.setToolTip(f"{label}    Ctrl+{i+1}")
            b.setAutoDefault(False)
            menu.addWidget(b)
            self.nav.append(b)
        side.addStretch()
        wave = Waves()
        self.wave = wave
        wave.setMaximumHeight(135)
        wave.setMinimumHeight(0)
        side.addWidget(wave)
        local = box(gap=7,pad=(22,4,22,20))
        line(local)
        local.addSpacing(8)
        row = box(row=True,gap=10)
        row.addWidget(glyph("desktop",BLUE,18))
        row.addWidget(text(self.system,"strong"))
        row.addStretch()
        local.addLayout(row)
        self.clock = text("","small")
        local.addWidget(self.clock)
        side.addLayout(local)
        self.overview = Overview(self,self.page())
        self.storage = StoragePage(self)
        self.insights = InsightsPage(self)
        self.hardware = HardwarePage(self)
        self.startup = StartupPage(self)
        self.events = EventsPage(self)
        self.lazy = {"Hardware":self.hardware,"Startup apps":self.startup,"Event history":self.events}
        self.diagnostic_page()
        self.snapshot_page()
        self.tools_page()
        QShortcut(QKeySequence("Ctrl+O"),self,activated=self.pick_storage)
        QShortcut(QKeySequence("F5"),self,activated=self.refresh_view)
        self.select(0)
        if sys.platform=="win32":
            flag = ctypes.c_int(1)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(int(self.winId())),20,
                                                       ctypes.byref(flag),ctypes.sizeof(flag))

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,"wave"):
            self.cap.setVisible(self.height()>=616)
            self.wave.setFixedHeight(min(self.height()-615,135) if self.height()>=675 else 0)

    def changeEvent(self,event):
        super().changeEvent(event)
        if event.type()==QEvent.ActivationChange and self.isActiveWindow() and hasattr(self,"startup"):
            if self.startup.returning:
                self.startup.returning = False
                self.startup.start()

    def refresh_view(self):
        name = self.sections[self.pages.currentIndex()][0]
        if name in self.lazy:
            self.lazy[name].start()
        elif name=="Insights":
            self.insights.refresh()
        elif name in ("Storage","Overview"):
            self.overview.refresh()

    def pick_storage(self):
        self.go_to("Storage")
        if not self.storage.job:
            self.storage.choose()

    def dragEnterEvent(self,event):
        urls = event.mimeData().urls()
        if not self.storage.job and len(urls)==1 and urls[0].isLocalFile():
            event.setDropAction(Qt.CopyAction)
            event.accept()

    def dropEvent(self,event):
        urls = event.mimeData().urls()
        if self.storage.job or len(urls)!=1 or not urls[0].isLocalFile():
            return
        try:
            target = local_path(urls[0].toLocalFile())
        except (ValueError,OSError) as exc:
            QMessageBox.information(self,"Choose a local folder",str(exc))
            return
        self.storage.target(str(target))
        event.setDropAction(Qt.CopyAction)
        event.accept()

    def page(self, heading=None, description=None):
        pane = QScrollArea()
        pane.setWidgetResizable(True)
        pane.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        pane.setFrameShape(QFrame.NoFrame)
        view = QWidget()
        view.setObjectName("page")
        layout = box(view,gap=19,pad=(29,24,29,25))
        if heading:
            head = box(gap=4)
            head.addWidget(text(heading,"heading"))
            head.addWidget(text(description,"muted",True))
            layout.addLayout(head)
        pane.setWidget(view)
        self.pages.addWidget(pane)
        return layout

    def go_to(self,name):
        self.select(next(i for i,(section,_) in enumerate(self.sections) if section==name))

    def select(self,index):
        for i,control in enumerate(self.nav):
            control.setChecked(i==index)
            control.setIcon(QIcon(icon(self.sections[i][1],"#82bdff" if i==index else MUTED)))
        self.pages.setCurrentIndex(index)
        if self.sections[index][0]=="Insights":
            self.insights.visit()
        panel = self.lazy.get(self.sections[index][0])
        if panel:
            panel.visit()

    def diagnostic_page(self):
        page = self.page("Diagnostics","Check Windows and save a detailed report on this PC.")
        block = card(page,pad=23,gap=15)
        top = title(block,"scan","System scan")
        self.scan_button = button(" Start scan",self.start_scan,"scan","primary")
        top.addWidget(self.scan_button)
        block.addWidget(text("Checks storage, devices, system events, network settings, updates, battery and Windows security. Some checks require administrator access or supported hardware.","muted",True))
        self.online = QCheckBox("Include DNS and HTTPS connectivity tests to example.com")
        block.addWidget(self.online)
        line(block)
        self.scan_status = text("Ready for a local scan","strong",True)
        block.addWidget(self.scan_status)
        self.progress = progress_bar()
        block.addWidget(self.progress)
        self.summary = text("Choose where to save the HTML report. A JSON snapshot will be stored beside it in windoctor-history. Reports can include IP addresses and device details.","muted",True)
        block.addWidget(self.summary)
        self.results = card(page,pad=22,gap=14)
        top = title(self.results,"file","Latest scan")
        self.open_report = button("Open report",self.open_last,kind="link")
        top.addWidget(self.open_report)
        self.open_report.hide()
        self.result_note = text("Run a scan to see findings here. No system settings will be changed.","muted",True)
        self.results.addWidget(self.result_note)
        page.addStretch()

    def start_scan(self):
        name,_ = QFileDialog.getSaveFileName(self,"Save diagnostic report","WinDoctor report.html","HTML report (*.html)")
        if not name:
            return
        path = Path(name)
        if path.suffix.lower() not in (".htm",".html"):
            QMessageBox.warning(self,"Report format","Choose an .html file for your report.")
            return
        self.progress.setValue(0)
        self.scan_status.setText("Collecting system readings…")
        self.summary.setText("You can keep using Overview while the scan runs.")
        gpu = self.overview.gpu
        self.run_task(lambda progress:write_report(path,self.online_flag,progress,gpu),self.completed)

    def run_task(self,job,done):
        if self.worker and self.worker.isRunning():
            return
        self.online_flag = self.online.isChecked()
        self.worker = Task(self,job)
        self.worker.progress.connect(self.update_progress)
        self.worker.success.connect(done)
        self.worker.failure.connect(self.failed)
        self.worker.finished.connect(self.finished)
        self.scan_button.setEnabled(False)
        self.online.setEnabled(False)
        self.dns.setEnabled(False)
        self.worker.start()

    def update_progress(self,name,index):
        self.scan_status.setText(f"{index+1} of {len(COMMANDS)}   ·   {name}")
        self.progress.setValue(round(1000*index/len(COMMANDS)))

    def failed(self,message):
        if self.dns_running:
            self.dns_status.setText("Could not clear the cache. Administrator access may be required.")
        else:
            self.scan_status.setText("Scan could not finish")
            self.summary.setText(message)
        QMessageBox.warning(self,"WinDoctor",message)

    def finished(self):
        self.dns_running = False
        for control in (self.online,self.scan_button,self.dns):
            control.setEnabled(True)
        if self.worker:
            self.worker.deleteLater()
            self.worker = None

    def completed(self,result):
        data,self.last,snapshot = result
        checks = data["Windows checks"]
        self.progress.setValue(1000)
        self.scan_status.setText("Report and snapshot saved")
        self.summary.setText("    ·    ".join(f"{sum(v['status']==s for v in checks.values())} {label}"
                                           for s,label in [("ok","completed"),("unavailable","unavailable"),("skipped","skipped")]))
        self.open_report.show()
        self.open_report.setToolTip(str(self.last))
        items = sorted(findings(data), key=lambda x: ["critical","warning","info"].index(x["level"]))
        for i in reversed(range(2,self.results.count())):
            self.results.takeAt(i).widget().deleteLater()
        noun = "finding" if len(items)==1 else "findings"
        self.result_note.setText(f"{len(items)} {noun}    ·    {self.last.name}" if items else
                                 "No findings from available checks. See the report for coverage.")
        for item in items[:4]:
            line(self.results)
            self.results.addWidget(text(item["title"],item["level"],True))
            self.results.addWidget(text(item["action"],"muted",True))
        self.set_paths([self.paths[1],snapshot])
        self.open_last()

    def open_last(self):
        if self.last and (not self.last.exists() or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.last)))):
            QMessageBox.information(self,"Open report",f"Could not open {self.last}.")

    def snapshot_page(self):
        page = self.page("Snapshots","Compare two WinDoctor scans to see which readings and settings changed.")
        panel = card(page,pad=22,gap=15)
        head = title(panel,"history","Compare snapshots")
        head.addWidget(button(" Swap",lambda:self.set_paths(self.paths[::-1]),"swap","link"))
        self.files = []
        for i,label in enumerate(("Earlier snapshot","Later snapshot")):
            line(panel)
            row = box(row=True)
            stack = box(gap=3)
            stack.addWidget(text(label,"strong"))
            value = text("Choose a JSON file","muted",True)
            stack.addWidget(value)
            self.files.append(value)
            row.addLayout(stack,1)
            row.addWidget(button(" Browse",lambda checked=False,n=i:self.browse(n),"folder"))
            panel.addLayout(row)
        line(panel)
        actions = box(row=True)
        self.compare_button = button(" Compare",self.compare_files,"swap","primary")
        self.export = button(" Save changes",self.export_diff,"file")
        actions.addWidget(self.compare_button)
        actions.addWidget(self.export)
        actions.addStretch()
        panel.addLayout(actions)
        self.diff_status = text("Each report creates a JSON file in its windoctor-history folder.","muted",True)
        panel.addWidget(self.diff_status)
        self.diff_toggle = button("Show technical details", self.toggle_details,kind="link")
        self.diff_toggle.hide()
        panel.addWidget(self.diff_toggle,0,Qt.AlignLeft)
        self.diff = QPlainTextEdit()
        self.diff.setReadOnly(True)
        self.diff.setMinimumHeight(180)
        page.addWidget(self.diff)
        self.set_paths([None,None])
        page.addStretch()

    def set_paths(self,paths):
        self.paths = paths
        self.changes = None
        self.export.setEnabled(False)
        self.diff.hide()
        self.diff_toggle.hide()
        self.diff_status.setText("Choose two different snapshots from a windoctor-history folder.")
        self.compare_button.setEnabled(all(paths) and paths[0]!=paths[1])
        for path,label in zip(paths,self.files):
            label.setText(path.name if path else "Choose a JSON file")
            label.setToolTip(str(path) if path else "")

    def browse(self,index):
        other = self.paths[1-index]
        name,_ = QFileDialog.getOpenFileName(self,"Select snapshot",str(other.parent) if other else "","JSON snapshots (*.json)")
        if name:
            paths = self.paths[:]
            paths[index] = Path(name)
            self.set_paths(paths)

    def toggle_details(self):
        show = self.diff.isHidden()
        self.diff.setVisible(show)
        self.diff_toggle.setText("Hide technical details" if show else "Show technical details")

    def compare_files(self):
        try:
            before,after = map(read_snapshot,self.paths)
            self.changes = compare(before,after)
            self.diff.setPlainText(json.dumps(self.changes,indent=2,ensure_ascii=False))
            self.diff.hide()
            self.diff_toggle.setVisible(bool(self.changes))
            self.diff_toggle.setText("Show technical details")
            self.export.setEnabled(True)
            summary = []
            for name,change in self.changes.items():
                a,b = change["before"],change["after"]
                if name in ("Memory","CPU","GPU") and all(isinstance(v,dict) and isinstance(v.get("used_percent"),(float,int)) for v in (a,b)):
                    summary.append(f"{name} usage     {a['used_percent']}%   →   {b['used_percent']}%")
                elif name=="Windows checks" and isinstance(a,dict) and isinstance(b,dict):
                    count = sum(a.get(k)!=b.get(k) for k in set(a)|set(b))
                    summary.append(f"Windows checks with changes     {count}")
                else:
                    summary.append(f"{name}     ·     Changed")
            self.diff_status.setText("\n".join(summary) if summary else "No changes found.")
        except (OSError,ValueError,RecursionError) as e:
            self.export.setEnabled(False)
            self.diff.hide()
            self.diff_toggle.hide()
            self.diff_status.setText(str(e))

    def export_diff(self):
        name,_ = QFileDialog.getSaveFileName(self,"Save comparison","WinDoctor changes.json","JSON file (*.json)")
        if not name:
            return
        try:
            path = Path(name)
            if path.resolve() in [p.resolve() for p in self.paths]:
                raise ValueError("Save the comparison separately from your original snapshots.")
            path.write_text(json.dumps(self.changes,indent=2,ensure_ascii=False),encoding="utf-8")
            self.diff_status.setText(f"Comparison saved to {path.name}")
        except (ValueError,OSError) as exc:
            QMessageBox.warning(self,"Save comparison",str(exc))

    def tools_page(self):
        page = self.page("Tools","Windows maintenance actions run only after you confirm.")
        panel = card(page,pad=23,gap=16)
        title(panel,"network","DNS cache")
        panel.addWidget(text("Clear cached name lookups if Windows is still using an outdated address. The next request for each site will fetch a fresh address.","muted",True))
        line(panel)
        row = box(row=True)
        self.dns = button(" Clear DNS cache…",self.repair,"tool")
        row.addWidget(self.dns)
        self.dns_status = text("Administrator access may be required.","small",True)
        row.addWidget(self.dns_status,1)
        panel.addLayout(row)
        self.dns_running = False
        panel = card(page,pad=23,gap=12)
        title(panel,"lock","Privacy")
        panel.addWidget(text("Overview and Insights process readings on this PC. Reports, snapshots and storage lists stay where you save them. Review them for private paths, addresses and device details before sharing.","muted",True))
        panel.addWidget(text("Storage reads file sizes by default. Find duplicates reads matching file contents locally. WinDoctor never deletes files or changes startup entries.","muted",True))
        panel.addWidget(text("The optional connectivity tests contact example.com. WinDoctor does not upload your report.","muted",True))
        page.addWidget(text("WinDoctor 0.3.0    ·    Ctrl + 1–9   Navigate    ·    Ctrl + O   Choose folder    ·    F5   Refresh readings","small",True))
        page.addStretch()

    def repair(self):
        if QMessageBox.question(self,"Clear DNS cache?",
                                "Run ipconfig /flushdns to clear the Windows DNS resolver cache?",
                                QMessageBox.Yes | QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
            self.dns_running = True
            self.dns_status.setText("Clearing the cache…")
            self.run_task(lambda progress:flush_dns(),lambda _:self.dns_status.setText("DNS cache cleared."))

    def closeEvent(self,event):
        pending = [panel.job for panel in self.lazy.values() if panel.job]
        if pending:
            for job in pending:
                job.stop.set()
            event.ignore()
            QTimer.singleShot(180,self.close)
            return
        if self.storage.job:
            self.storage.cancel()
            event.ignore()
            QTimer.singleShot(250,self.close)
            return
        if (self.worker and self.worker.isRunning()) or self.overview.reader.isRunning():
            event.ignore()
            if self.worker and self.worker.isRunning():
                QMessageBox.information(self,"WinDoctor","Wait for the current task to finish before closing.")
            else:
                QTimer.singleShot(300,self.close)
            return
        self.overview.graphics.stop.set()
        if not self.overview.graphics.wait(250):
            event.ignore()
            QTimer.singleShot(200,self.close)
            return
        super().closeEvent(event)


def application():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName("WinDoctor")
    css = (ART.parent / "theme.qss").read_text(encoding="utf-8")
    app.setStyleSheet(css.replace("ASSET_DIR", ART.as_posix()))
    return app


def main():
    if sys.platform == "win32":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Alexandredargent.WinDoctor")
    app = application()
    window = Window()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
