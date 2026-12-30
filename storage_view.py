"""Storage page. Files are only read, and only on a user-initiated scan."""
import json
import os
import subprocess
from dataclasses import asdict
from pathlib import Path

from PySide6.QtCore import Qt, QObject, QThread, Signal, QRectF
from PySide6.QtGui import QIcon, QPainter, QColor, QPainterPath
from PySide6.QtWidgets import (QApplication,QComboBox,QFileDialog,QLineEdit,QMessageBox,
                               QSizePolicy,QWidget,QStackedWidget)

from storage import MIB, LARGEST, Cancelled, Control, analyze, local_path, size_text
from monitor import progress_bar
from tables import Table, Row
from visuals import box, card, text, title, button, icon, BLUE, PURPLE, GREEN

COLORS = [BLUE, PURPLE, GREEN, "#ffc16b","#ff899f","#62d5fe","#7791bd"]


class Scan(QThread):
    progress = Signal(str,object,object,object,object)

    def __init__(self,parent,root,minimum):
        super().__init__(parent)
        self.root, self.minimum = root,minimum
        self.control = Control()
        self.result = self.error = None

    def run(self):
        try:
            self.result = analyze(self.root,self.minimum,self.control,self.progress.emit)
        except Cancelled:
            pass
        except Exception as exc:
            self.error = str(exc)


class Segments(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(15)
        self.shares = []
        self.setAccessibleName("File types by logical size")

    def paintEvent(self,event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        mask = QPainterPath()
        mask.addRoundedRect(r,6,6)
        p.setClipPath(mask)
        p.fillRect(r,QColor("#23334c"))
        start = 0
        for i,share in enumerate(self.shares):
            width = self.width()*share
            p.fillRect(QRectF(start,0,max(0,width-2),self.height()),QColor(COLORS[i]))
            start += width
        p.end()


def scope_combo():
    combo = QComboBox()
    combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    combo.setMinimumContentsLength(8)
    combo.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed)
    combo.setAccessibleName("Drive or selected folder")
    return combo


class StoragePage(QObject):
    def __init__(self,owner):
        super().__init__(owner)
        self.owner = owner
        self.result = self.job = None
        self.volumes = []
        self.trail = []
        page = owner.page()
        page.setSpacing(14)
        head = box(row=True)
        head.addWidget(text("Storage analyzer","heading"))
        head.addStretch()
        self.home = button(" Drives",self.reset,"disk","compact")
        self.home.hide()
        head.addWidget(self.home)
        self.export = button(" Save list",self.save,"file","compact")
        head.addWidget(self.export)
        self.export.hide()
        page.addLayout(head)

        control = card(page,(18,15,18,15),11)
        row = box(row=True,gap=10)
        self.scope = scope_combo()
        self.scope.activated.connect(self.select_scope)
        row.addWidget(self.scope,1)
        self.browse = button(" Folder…",self.choose,"folder")
        self.go = button(" Analyze",self.scan,"scan","primary")
        self.pause_button = button("Pause",self.pause)
        self.pause_button.hide()
        for b in (self.browse,self.go,self.pause_button):
            row.addWidget(b)
        control.addLayout(row)
        self.status = text("Choose a drive, browse or drop a local folder here. Analysis leaves files in place.","muted",True)
        control.addWidget(self.status)
        self.progress = progress_bar()
        self.progress.hide()
        control.addWidget(self.progress)

        self.before = card(page,19,12)
        top = title(self.before,"disk","Local volumes")
        top.addWidget(button(" Refresh",owner.overview.refresh,"refresh","link"))
        self.drive_list = Table([("Drive",0),("Used",148),("Free space",135),("Capacity",128)],244)
        self.drive_list.percentages(1,True)
        self.drive_list.clicked.connect(self.pick_drive)
        self.drive_list.activated.connect(self.pick_drive)
        self.drive_list.setAccessibleName("Local volumes")
        self.before.addWidget(self.drive_list,1)
        self.before.addWidget(text("Select a row to target that drive. Linked folders and online-only files are skipped.","small",True))
        page.setStretch(page.count()-1,1)

        self.stats = card(page,(18,14,18,14),9)
        self.stats.parentWidget().hide()
        summary = box(row=True,gap=16)
        self.total = text("","rate")
        self.count = text("","muted")
        self.back = button("Back",self.previous,"history","link")
        summary.addWidget(self.total)
        summary.addWidget(self.count)
        summary.addStretch()
        summary.addWidget(self.back)
        self.stats.addLayout(summary)
        self.stripe = Segments()
        self.stats.addWidget(self.stripe)
        self.legend = box(row=True,gap=14)
        self.stats.addLayout(self.legend)

        self.content = card(page,(16,14,16,14),10)
        page.setStretch(page.count()-1,1)
        self.content.parentWidget().hide()
        tabs = box(row=True,gap=4)
        self.tabs = []
        for i,caption in enumerate(("Folders","Largest files","Duplicates")):
            b = button(caption,lambda checked=False,n=i:self.tab(n),kind="tab")
            b.setCheckable(True)
            tabs.addWidget(b)
            self.tabs.append(b)
        tabs.addStretch()
        self.query = QLineEdit()
        self.query.setPlaceholderText("Filter paths")
        self.query.setAccessibleName("Filter results by path")
        self.query.setMaximumWidth(195)
        self.query.setMinimumWidth(94)
        self.query.setClearButtonEnabled(True)
        self.query.textChanged.connect(self.filter)
        tabs.addWidget(self.query,1)
        self.content.addLayout(tabs)
        dup_row = box(row=True,gap=9)
        self.dups = QWidget()
        self.dups.setLayout(dup_row)
        dup_row.addWidget(text("Minimum file size","muted"))
        self.threshold = QComboBox()
        self.threshold.setAccessibleName("Minimum duplicate size")
        for size in (1,10,50,100,500):
            self.threshold.addItem(f"{size} MiB",size*MIB)
        self.threshold.addItem("All non-empty",1)
        self.threshold.setCurrentIndex(1)
        dup_row.addWidget(self.threshold)
        dup_row.addStretch()
        self.verify = button(" Find duplicates",self.duplicates,"copy","compact")
        dup_row.addWidget(self.verify)
        self.content.addWidget(self.dups)
        self.note = text("","small",True)
        self.content.addWidget(self.note)
        self.stack = QStackedWidget()
        self.content.addWidget(self.stack,1)
        self.tables = []
        for columns in [
            [("Folder",0),("Files",88),("Share",90),("Size",118)],
            [("File",0),("Location",0),("Size",120)],
            [("Set",78),("File",0),("Location",0),("Size each",118)]
        ]:
            table = Table(columns,173)
            table.setAccessibleName(self.tabs[len(self.tables)].text())
            table.activated.connect(self.activate)
            table.selectionModel().selectionChanged.connect(self.update_buttons)
            self.stack.addWidget(table)
            self.tables.append(table)
        self.tables[0].percentages(2)
        bottom = box(row=True,gap=8)
        self.matches = text("","small")
        bottom.addWidget(self.matches)
        bottom.addStretch()
        self.dive = button("Analyze folder",self.drill,kind="compact")
        self.copy = button("Copy path",self.clipboard,kind="compact")
        self.reveal = button(" Show in Explorer",self.show_in_explorer,"folder","compact")
        for b in (self.dive,self.copy,self.reveal):
            bottom.addWidget(b)
        self.content.addLayout(bottom)
        self.set_volumes(owner.overview.disks or [])

    def set_volumes(self,volumes):
        self.volumes = list(volumes)
        selected = self.scope.currentData()
        self.scope.clear()
        for path,used,free,total in self.volumes:
            self.scope.addItem(f"{path}     {free:,.1f} GiB free",path)
        if selected:
            self.set_scope(selected)
        self.drive_list.fill(Row((path,f"{used:.1f}%",f"{free:,.1f} GiB",size_text(total*1024**3)),
                                 path,(path,used,free,total),"disk",color="#ffbd78" if used>=90 else BLUE)
                             for path,used,free,total in self.volumes)
        if not self.job:
            self.go.setEnabled(bool(self.scope.currentData()))

    def pick_drive(self,index):
        path = self.drive_list.selected()
        if path and not self.job:
            self.set_scope(path)
            self.select_scope()

    def set_scope(self,path):
        path = os.path.abspath(path)
        index = self.scope.findData(path)
        if index<0:
            while self.scope.count()>len(self.volumes):
                self.scope.removeItem(len(self.volumes))
            self.scope.addItem(path,path)
            index = self.scope.count()-1
        self.scope.setCurrentIndex(index)
        self.scope.setToolTip(path)
        self.go.setEnabled(True)

    def select_scope(self):
        self.scope.setToolTip(self.scope.currentData() or "")
        if self.result and self.scope.currentData()!=self.result.root:
            self.reset()

    def reset(self):
        if self.job:
            return
        self.trail.clear()
        self.result = None
        for table in self.tables:
            table.fill([])
        self.before.parentWidget().show()
        self.stats.parentWidget().hide()
        self.content.parentWidget().hide()
        self.export.hide()
        self.home.hide()
        self.go.setText(" Analyze")
        self.status.setText("Ready to analyze the selected location.")

    def target(self,path):
        if not self.job:
            self.set_scope(path)
            self.select_scope()
        self.owner.go_to("Storage")

    def choose(self):
        path = QFileDialog.getExistingDirectory(self.owner,"Choose a local folder",self.scope.currentData() or "")
        if path:
            self.set_scope(path)
            self.select_scope()

    def scan(self):
        if self.job:
            self.cancel()
        elif self.scope.currentData():
            self.start(self.scope.currentData(),0,[])

    def duplicates(self):
        if self.result:
            self.start(self.result.root,self.threshold.currentData(),self.trail)

    def start(self,path,minimum,trail):
        if self.job:
            return
        self.pending_trail = list(trail)
        self.job = Scan(self,path,minimum)
        self.job.progress.connect(self.update)
        self.job.finished.connect(self.finished)
        self.progress.setRange(0,0)
        self.progress.show()
        self.status.setText("Indexing local files…")
        self.scope.setEnabled(False)
        self.browse.hide()
        self.home.hide()
        self.export.hide()
        self.go.setText("Cancel")
        self.go.setIcon(QIcon())
        self.pause_button.setText("Pause")
        self.pause_button.setEnabled(True)
        self.pause_button.show()
        self.before.parentWidget().setEnabled(False)
        self.content.parentWidget().setEnabled(False)
        self.back.setEnabled(False)
        self.job.start()

    def update(self,phase,files,total,done,count):
        if not self.job or self.job.control.stopped.is_set() or not self.job.control.running.is_set():
            return
        if count:
            self.progress.setRange(0,1000)
            self.progress.setValue(round(done*1000/count))
            self.status.setText(f"{phase} duplicate candidates    ·    {done:,} of {count:,}    ·    {files:,} files indexed")
        else:
            self.status.setText(f"Indexing    ·    {files:,} files    ·    {size_text(total)}")

    def pause(self):
        if self.job:
            event = self.job.control.running
            if event.is_set():
                event.clear()
                self.pause_button.setText("Resume")
                self.status.setText("Paused. Resume to continue or cancel to stop.")
            else:
                event.set()
                self.pause_button.setText("Pause")
                self.status.setText("Resuming…")

    def cancel(self):
        if self.job:
            self.job.control.cancel()
            self.status.setText("Stopping scan…")
            self.go.setEnabled(False)
            self.pause_button.setEnabled(False)

    def finished(self):
        task = self.job
        self.job = None
        task.deleteLater()
        self.go.setEnabled(True)
        self.browse.show()
        self.pause_button.hide()
        self.progress.hide()
        self.scope.setEnabled(True)
        self.before.parentWidget().setEnabled(True)
        self.content.parentWidget().setEnabled(True)
        self.back.setEnabled(True)
        if task.error:
            self.status.setText(task.error)
        elif task.result is None or task.control.stopped.is_set():
            self.status.setText("Canceled. Previous results kept." if self.result else "Scan canceled.")
        else:
            self.trail = self.pending_trail
            self.present(task.result)
        self.export.setVisible(self.result is not None)
        self.home.setVisible(self.result is not None)
        self.go.setIcon(QIcon(icon("scan","#ffffff")))
        self.go.setText(" Rescan" if self.result else " Analyze")

    def present(self,result):
        self.result = result
        self.set_scope(result.root)
        self.before.parentWidget().hide()
        self.stats.parentWidget().show()
        self.content.parentWidget().show()
        self.back.setVisible(bool(self.trail))
        self.total.setText(size_text(result.total))
        duration = f"{result.elapsed:.1f}s" if result.elapsed>=0.1 else "<0.1s"
        self.count.setText(f"{result.count:,} files    ·    {result.directories:,} folders    ·    {duration}")
        notes = ["Logical file sizes",f"{result.skipped:,} skipped",f"{result.unreadable:,} unreadable"]
        if result.minimum:
            notes += [f"{result.hardlinks:,} hard links excluded",f"{result.changed:,} changed"]
        if result.limited:
            notes.append("Partial duplicate index. Try a higher minimum.")
        self.status.setText("   ·   ".join(notes))
        while self.legend.count():
            item = self.legend.takeAt(0).widget()
            if item:
                item.hide()
                item.deleteLater()
        groups = sorted(((k,v) for k,v in result.categories.items() if v),key=lambda kv:-kv[1])
        if len(groups)>4:
            major = [(k,v) for k,v in groups if k!="Other"][:3]
            groups = major+[("Other",result.total-sum(v for _,v in major))]
        self.stripe.shares = [v/result.total for _,v in groups]
        self.stripe.update()
        for n,(name,size) in enumerate(groups):
            item = text(f"● {name}  {size_text(size)}","small")
            item.setStyleSheet(f"color:{COLORS[n]}")
            item.setToolTip(f"{size/result.total:.1%} of logical file sizes")
            self.legend.addWidget(item)
        self.legend.addStretch()
        folder_rows = []
        for path,t in sorted(result.folders.items(), key=lambda pair:-pair[1].size):
            direct = path==result.root
            label = "Files in this folder" if direct else os.path.basename(path)
            share = 100*t.size/max(1,result.total)
            folder_rows.append(Row((label,f"{t.count:,}",f"{share:.1f}%",size_text(t.size)),path,
                                (label.casefold(),t.count,share,t.size),"file" if direct else "folder",path))
        self.tables[0].fill(folder_rows)
        self.tables[1].fill(Row((os.path.basename(p),os.path.dirname(p),size_text(size)),p,
                                  (os.path.basename(p).casefold(),os.path.dirname(p).casefold(),size),"file",p)
                              for size,p in result.largest)
        self.tables[2].fill(Row((str(n),os.path.basename(p),os.path.dirname(p),size_text(size)),p,
                                  (n,os.path.basename(p).casefold(),os.path.dirname(p).casefold(),size),"copy",p)
                              for n,(size,paths) in enumerate(result.groups,1) for p in paths)
        self.tab(2 if result.minimum else (0 if any(p!=result.root for p in result.folders) else 1))
        self.tables[self.stack.currentIndex()].setFocus()

    def tab(self,n):
        for i,b in enumerate(self.tabs):
            b.setChecked(i==n)
        self.stack.setCurrentIndex(n)
        self.query.setPlaceholderText("Filter folders" if n==0 else "Filter paths")
        self.dups.setVisible(n==2)
        self.dive.setVisible(n==0)
        self.query.clear()
        self.filter("")
        r = self.result
        if r is None:
            return
        if n==0:
            note = "Double-click a folder to analyze its contents. Totals include nested files."
        elif n==1:
            note = f"Up to the {LARGEST:,} largest files across all subfolders. Double-click to locate one."
        elif not r.minimum:
            note = "Find duplicates reads matching files and verifies their full contents locally. Nothing is deleted."
        else:
            label = "1 matching set" if len(r.groups)==1 else f"{len(r.groups):,} matching sets"
            note = (f"{label} from {size_text(r.minimum)}    ·    "
                    f"{size_text(r.extra)} in extra copies. Review before changing anything.")
        self.note.setText(note)

    def filter(self,value):
        table = self.stack.currentWidget()
        table.proxy.setFilterFixedString(value)
        self.matches.setText(f"{table.proxy.rowCount():,} shown")
        self.update_buttons()

    def update_buttons(self,*args):
        path = self.stack.currentWidget().selected()
        self.copy.setEnabled(bool(path))
        self.reveal.setEnabled(bool(path))
        self.dive.setEnabled(bool(path and self.result and path!=self.result.root))

    def activate(self,index):
        if self.job:
            return
        if self.stack.currentIndex()==0 and self.dive.isEnabled():
            self.drill()
        else:
            self.show_in_explorer()

    def drill(self):
        path = self.tables[0].selected()
        if path and path!=self.result.root:
            self.start(path,0,[*self.trail,self.result])

    def previous(self):
        if self.trail and not self.job:
            self.present(self.trail.pop())

    def clipboard(self):
        path = self.stack.currentWidget().selected()
        if path:
            QApplication.clipboard().setText(path)
            self.matches.setText("Path copied")

    def show_in_explorer(self):
        path = self.stack.currentWidget().selected()
        if not path:
            return
        try:
            local_path(path, directory=False)
            explorer = os.path.join(os.environ["SystemRoot"],"explorer.exe")
            if self.stack.currentIndex()==0:
                subprocess.Popen([explorer,path])
            else:
                subprocess.Popen([explorer,"/select,",path])
        except (ValueError,OSError) as exc:
            self.status.setText(str(exc))

    def save(self):
        target,_ = QFileDialog.getSaveFileName(self.owner,"Save analysis with local file paths",
                                              "WinDoctor storage.json","JSON file (*.json)")
        if not target:
            return
        try:
            data = self.result
            payload = dict(root=data.root,logical_bytes=data.total,files=data.count,
                           folders={k:asdict(v) for k,v in data.folders.items()},
                           categories=dict(data.categories),largest=data.largest,
                           minimum_duplicate_bytes=data.minimum,duplicate_groups=data.groups,
                           skipped=data.skipped,unreadable=data.unreadable,changed=data.changed,
                           hardlinks_excluded=data.hardlinks,partial_index=data.limited)
            with open(target,"x",encoding="utf-8") as file:
                json.dump(payload,file,indent=2)
            self.status.setText("List saved locally. Review private file paths before sharing.")
        except FileExistsError:
            self.status.setText("Choose a new file name to keep the existing file intact.")
        except OSError as exc:
            self.status.setText(str(exc))
