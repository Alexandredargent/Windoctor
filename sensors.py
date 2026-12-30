"""Read metrics directly from the installed NVIDIA driver or Windows counters."""
import ctypes as c
from dataclasses import dataclass
import os
from pathlib import Path
import re
from collections import defaultdict


@dataclass(frozen=True)
class GPU:
    name: str
    percent: float | None = None
    used: int | None = None
    total: int | None = None
    temperature: int | None = None


class Utilization(c.Structure):
    _fields_ = [("gpu",c.c_uint),("memory",c.c_uint)]


class Memory(c.Structure):
    _fields_ = [("total",c.c_ulonglong),("free",c.c_ulonglong),("used",c.c_ulonglong)]


def system_library(name):
    return c.WinDLL(str(Path(os.environ["SystemRoot"])/"System32"/name))


class Nvidia:
    def __init__(self):
        dll = self.dll = system_library("nvml.dll")
        if dll.nvmlInit_v2()!=0:
            raise OSError("NVML is unavailable")
        self.device = c.c_void_p()
        try:
            if dll.nvmlDeviceGetHandleByIndex_v2(0,c.byref(self.device))!=0:
                raise OSError("No accessible NVIDIA device")
            name = c.create_string_buffer(128)
            dll.nvmlDeviceGetName(self.device,name,128)
            self.name = name.value.decode("utf-8","replace") or "NVIDIA GPU"
        except Exception:
            self.close()
            raise

    def read(self):
        util,temp,mem = Utilization(),c.c_uint(),Memory()
        p = self.device
        ok = self.dll.nvmlDeviceGetUtilizationRates(p,c.byref(util))==0
        thermal = self.dll.nvmlDeviceGetTemperature(p,0,c.byref(temp))==0
        size = self.dll.nvmlDeviceGetMemoryInfo(p,c.byref(mem))==0 and 0<mem.total<2**60
        return GPU(self.name,util.gpu if ok and util.gpu<=100 else None,
                   mem.used if size and mem.used<=mem.total else None,mem.total if size else None,
                   temp.value if thermal and temp.value<200 else None)

    def close(self):
        if self.dll:
            self.dll.nvmlShutdown()
            self.dll = None


class CounterValue(c.Structure):
    _fields_ = [("status",c.c_uint32),("value",c.c_double)]


class CounterItem(c.Structure):
    _fields_ = [("name",c.c_wchar_p),("reading",CounterValue)]


def busiest_engine(entries):
    """Combine processes on the same physical engine before taking the maximum."""
    totals = defaultdict(float)
    for name,value in entries:
        match = re.search(r"luid_.+?_phys_\d+_eng_\d+",name)
        if match and value>=0:
            totals[match.group()] += value
    return min(100.,max(totals.values())) if totals else None


class WindowsGPU:
    name = "GPU · busiest Windows engine"

    def __init__(self):
        dll = self.dll = system_library("pdh.dll")
        self.query,self.counter = c.c_void_p(),c.c_void_p()
        if dll.PdhOpenQueryW(None,0,c.byref(self.query)):
            raise OSError("No performance query")
        try:
            if dll.PdhAddEnglishCounterW(self.query,r"\GPU Engine(*)\Utilization Percentage",0,c.byref(self.counter)):
                raise OSError("GPU counters unavailable")
            dll.PdhCollectQueryData(self.query)
        except Exception:
            self.close()
            raise

    def read(self):
        if self.dll.PdhCollectQueryData(self.query):
            return GPU(self.name)
        size,n = c.c_uint32(),c.c_uint32()
        query = self.dll.PdhGetFormattedCounterArrayW
        args = (self.counter,0x200,c.byref(size),c.byref(n))
        query(*args,None)
        if not 0<size.value<=16*1024*1024:
            return GPU(self.name)
        buf = c.create_string_buffer(size.value)
        if query(*args,buf) or n.value*c.sizeof(CounterItem)>len(buf):
            return GPU(self.name)
        items = (CounterItem*n.value).from_buffer(buf)
        value = busiest_engine((i.name,i.reading.value) for i in items
                               if i.name and i.reading.status in (0,1))
        return GPU(self.name,value)

    def close(self):
        if self.query:
            self.dll.PdhCloseQuery(self.query)
            self.query = None


def open_gpu():
    if os.name=="nt":
        for reader in (Nvidia,WindowsGPU):
            try:
                return reader()
            except (OSError,AttributeError,KeyError):
                continue
    return None
