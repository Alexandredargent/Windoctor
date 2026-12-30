"""Read-only local storage analysis. No shell commands, writes or automatic scans."""
from __future__ import annotations

import hashlib
import heapq
import os
import stat
import time
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event

MIB = 1024**2
GIB = 1024**3
LARGEST = 1000
CANDIDATE_LIMIT = 200_000
# Reparse points, offline files and recall-on-open / recall-on-access placeholders.
SKIP_ATTRIBUTES = 0x400 | 0x1000 | 0x40000 | 0x400000
TYPES = {
    "Video": "mp4 mov mkv avi webm flv m4v mxf mts ts mpg wmv",
    "Images": "png jpg jpeg webp gif tiff tif bmp heic ico svg psd ai raw dng cr2 exr",
    "Audio": "wav mp3 flac aac ogg m4a opus wma",
    "Archives": "zip rar 7z tar gz bz2 iso cab xz vhd vhdx",
    "Apps": "exe msi dll sys appx msix bin pak",
    "Documents": "pdf docx doc xlsx xls pptx txt csv md epub",
}
BY_EXT = {ext: group for group, extensions in TYPES.items() for ext in extensions.split()}


def size_text(n: int | float) -> str:
    for unit in ("B", "KiB", "MiB", "GiB", "TiB", "PiB"):
        if n < 1024 or unit == "PiB":
            return f"{n:,} B" if unit=="B" else f"{n:,.1f} {unit}"
        n /= 1024


class Cancelled(Exception):
    pass


class Control:
    def __init__(self):
        self.stopped = Event()
        self.running = Event()
        self.running.set()

    def cancel(self):
        self.stopped.set()
        self.running.set()

    def check(self):
        while not self.running.is_set():
            if self.stopped.is_set():
                raise Cancelled
            self.running.wait(0.15)
        if self.stopped.is_set():
            raise Cancelled


@dataclass
class Totals:
    size: int = 0
    count: int = 0


@dataclass
class Results:
    root: str
    minimum: int = 0
    total: int = 0
    count: int = 0
    directories: int = 0
    skipped: int = 0
    unreadable: int = 0
    hardlinks: int = 0
    changed: int = 0
    limited: bool = False
    folders: dict[str, Totals] = field(default_factory=dict)
    categories: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    largest: list[tuple[int, str]] = field(default_factory=list)
    groups: list[tuple[int, list[str]]] = field(default_factory=list)
    elapsed: float = 0

    @property
    def extra(self):
        return sum(size*(len(paths)-1) for size,paths in self.groups)


@dataclass(frozen=True, slots=True)
class Candidate:
    path: str
    size: int
    stamp: int


def excluded(st):
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & SKIP_ATTRIBUTES)


def local_path(path, directory=True):
    """Reject remote roots and indirect paths, including explicit junction ancestors."""
    if not os.path.isabs(path):
        raise ValueError("Choose an absolute local path.")
    path = Path(os.path.abspath(path))
    if os.name == "nt":
        import ctypes
        if str(path).startswith("\\\\") or ctypes.windll.kernel32.GetDriveTypeW(str(path.anchor)) not in (2,3,6):
            raise ValueError("Choose a local fixed or removable drive.")
    for item in [*reversed(path.parents), path]:
        st = item.lstat()
        if excluded(st):
            raise ValueError("Choose a local path without links or cloud placeholders.")
    if directory and not stat.S_ISDIR(st.st_mode):
        raise ValueError("Choose a folder or drive.")
    return path


def same_file(st, item):
    return (stat.S_ISREG(st.st_mode) and not excluded(st) and st.st_size==item.size
            and st.st_mtime_ns==item.stamp and st.st_nlink==1)


def digest(item, sample, control, progress):
    """Check metadata before and after each read, including the opened handle."""
    control.check()
    path = local_path(item.path, directory=False)
    if not same_file(path.lstat(), item):
        raise ValueError("File changed")
    h = hashlib.sha256()
    with path.open("rb") as stream:
        if not same_file(os.fstat(stream.fileno()), item):
            raise ValueError("File changed")
        if sample:
            h.update(stream.read(65536))
            stream.seek(max(0,item.size-65536))
            h.update(stream.read(65536))
        else:
            remaining = item.size
            while remaining:
                control.check()
                block = stream.read(min(remaining,MIB))
                if not block:
                    raise ValueError("File changed")
                h.update(block)
                remaining -= len(block)
                progress()
        if not same_file(os.fstat(stream.fileno()),item):
            raise ValueError("File changed")
    if not same_file(path.lstat(),item):
        raise ValueError("File changed")
    return h.digest()


def find_matches(buckets, result, control, report):
    # Compare size first, then the ends, then every byte of remaining candidates.
    for sample in (True, False):
        count = sum(len(items) for items in buckets.values() if len(items)>1)
        done = 0
        matches = defaultdict(list)
        def progress():
            report("Sampling" if sample else "Verifying", done, count)
        for items in buckets.values():
            if len(items)<2:
                continue
            for item in items:
                control.check()
                progress()
                try:
                    code = digest(item,sample,control,progress)
                    matches[(item.size,code)].append(item)
                except OSError:
                    result.unreadable += 1
                except ValueError:
                    result.changed += 1
                done += 1
        buckets = matches
    for (size,_), items in buckets.items():
        if len(items)<2:
            continue
        paths = []
        for item in items:
            control.check()
            try:
                if same_file(os.lstat(item.path),item):
                    paths.append(item.path)
                else:
                    result.changed += 1
            except OSError:
                result.unreadable += 1
        if len(paths)>1:
            result.groups.append((size,sorted(paths,key=str.casefold)))
    result.groups.sort(key=lambda g:g[0]*(len(g[1])-1),reverse=True)


def analyze(root, minimum=0, control=None, notify=None):
    """Measure logical sizes. A positive minimum also opts into content comparison."""
    if minimum < 0:
        raise ValueError("Invalid minimum size")
    control = control or Control()
    root = str(local_path(root))
    result = Results(root,minimum)
    started = time.monotonic()
    last = -1
    candidates = defaultdict(list)
    indexed = 0

    def report(phase="Indexing", done=0, total=0):
        nonlocal last
        now = time.monotonic()
        if notify and now-last>=.16:
            last = now
            notify(phase,result.count,result.total,done,total)

    stack = [(root,None)]
    while stack:
        control.check()
        folder,top = stack.pop()
        try:
            if excluded(os.lstat(folder)):
                result.skipped += 1
                continue
            with os.scandir(folder) as entries:
                result.directories += 1
                for entry in entries:
                    control.check()
                    report()
                    try:
                        st = entry.stat(follow_symlinks=False)
                        if excluded(st):
                            result.skipped += 1
                            continue
                        if stat.S_ISDIR(st.st_mode):
                            branch = top or entry.path
                            if top is None:
                                result.folders[branch] = Totals()
                            stack.append((entry.path,branch))
                            continue
                        if not stat.S_ISREG(st.st_mode):
                            result.skipped += 1
                            continue
                        size = st.st_size
                        key = top or root
                        if key not in result.folders:
                            result.folders[key] = Totals()
                        bucket = result.folders[key]
                        bucket.size += size
                        bucket.count += 1
                        result.total += size
                        result.count += 1
                        ext = os.path.splitext(entry.name)[1][1:].casefold()
                        result.categories[BY_EXT.get(ext,"Other")] += size
                        if len(result.largest)<LARGEST:
                            heapq.heappush(result.largest,(size,entry.path))
                        elif size>result.largest[0][0]:
                            heapq.heapreplace(result.largest,(size,entry.path))
                        if minimum and size>=minimum:
                            if indexed>=CANDIDATE_LIMIT:
                                result.limited = True
                                continue
                            # Windows DirEntry.stat can omit the link count.
                            current = os.lstat(entry.path)
                            if current.st_nlink!=1:
                                result.hardlinks += 1
                                continue
                            item = Candidate(entry.path,size,st.st_mtime_ns)
                            if not same_file(current,item):
                                result.changed += 1
                                continue
                            candidates[size].append(item)
                            indexed += 1
                    except OSError:
                        result.unreadable += 1
        except OSError:
            if folder == root:
                raise
            result.unreadable += 1
    if minimum:
        find_matches(candidates,result,control,report)
    control.check()
    result.largest.sort(reverse=True)
    result.elapsed = time.monotonic()-started
    return result
