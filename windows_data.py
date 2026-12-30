"""Local Windows inventory. Fixed read-only queries with bounded runtime."""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import subprocess
import time


def powershell(script,stop,timeout=32):
    if os.name!="nt":
        raise RuntimeError("Available on Windows only.")
    exe = Path(os.environ["SystemRoot"])/"System32"/"WindowsPowerShell"/"v1.0"/"powershell.exe"
    code = ("$ErrorActionPreference='Stop'; $WarningPreference='SilentlyContinue'; "
            "$ProgressPreference='SilentlyContinue'; [Console]::OutputEncoding=[Text.Encoding]::UTF8; "
            +script)
    deadline = time.monotonic()+timeout
    with subprocess.Popen([str(exe),"-NoProfile","-NonInteractive","-Command",code],
                          stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                          creationflags=subprocess.CREATE_NO_WINDOW) as proc:
        while True:
            if stop.is_set() or time.monotonic()>=deadline:
                proc.terminate()
                proc.communicate()
                raise RuntimeError("Windows took too long to respond. Try Refresh.")
            try:
                output,errors = proc.communicate(timeout=.3)
                break
            except subprocess.TimeoutExpired:
                continue
        if proc.returncode:
            raise RuntimeError("Windows could not read this information. Some sources require additional permissions.")
        try:
            return json.loads(output.decode("utf-8-sig",errors="replace"))
        except ValueError as exc:
            raise RuntimeError("Windows returned an unreadable response. Try Refresh.") from exc


def inventory(stop):
    return powershell(r"""
$info = [ordered]@{}
try { $info.Board = @(Get-CimInstance Win32_BaseBoard | Select-Object Manufacturer,Product) } catch {}
try { $info.OS = @(Get-CimInstance Win32_OperatingSystem | Select-Object Caption,BuildNumber,OSArchitecture) } catch {}
try { $info.Memory = @(Get-CimInstance Win32_PhysicalMemory | Select-Object Capacity,ConfiguredClockSpeed,Manufacturer) } catch {}
try { $info.Graphics = @(Get-CimInstance Win32_VideoController | Select-Object Name,DriverVersion) } catch {}
try { $info.Disks = @(Get-PhysicalDisk | Select-Object FriendlyName,Size,@{n='Media';e={[string]$_.MediaType}},@{n='Health';e={[string]$_.HealthStatus}}) } catch {}
try { $info.Battery = @(Get-CimInstance Win32_Battery | Select-Object Name,EstimatedChargeRemaining) } catch {}
ConvertTo-Json -InputObject $info -Compress -Depth 3
""",stop)


def recent_events(stop,days):
    if days not in (1,7,30):
        raise ValueError("Choose 1, 7 or 30 days.")
    script = r"""
$events = @()
$unavailable = @()
foreach ($source in @('System','Application')) {
    try {
        $events += @(Get-WinEvent -FilterHashtable @{LogName=$source; Level=1,2; StartTime=(Get-Date).AddDays(-DAYS)} -MaxEvents 200 -ErrorAction Stop)
    } catch {
        if ($_.FullyQualifiedErrorId -notlike 'NoMatchingEventsFound*') { $unavailable += $source }
    }
}
$rows = @($events | Sort-Object TimeCreated -Descending | Select-Object -First 200 |
    ForEach-Object {
        $desc = try { [string]$_.Message } catch { '' }
        if ($desc.Length -gt 1600) { $desc=$desc.Substring(0,1600)+'...' }
        [PSCustomObject]@{ When=$_.TimeCreated.ToString('yyyy-MM-dd HH:mm:ss'); Level=$_.Level; Id=$_.Id;
            Source=$_.ProviderName; Log=$_.LogName; Detail=$desc }
    })
ConvertTo-Json -InputObject @{events=$rows; unavailable=$unavailable} -Depth 4 -Compress
"""
    return powershell(script.replace("-DAYS",f"-{days}"),stop)


@dataclass(frozen=True)
class Startup:
    name: str
    scope: str
    source: str
    status: str


def startup_status(value):
    """Treat unknown StartupApproved encodings conservatively. Never write these values."""
    if isinstance(value,bytes) and len(value)>=4:
        flag = int.from_bytes(value[:4],"little")
        if flag in (2,6):
            return "Enabled"
        if flag in (3,7):
            return "Disabled"
    return "Registered"


def startup_entries(stop):
    if os.name!="nt":
        raise RuntimeError("Windows required.")
    import winreg
    base = r"Software\Microsoft\Windows\CurrentVersion"
    approval = base+r"\Explorer\StartupApproved"
    entries = []
    skipped = 0

    def state(root,section,name):
        try:
            with winreg.OpenKey(root,approval+"\\"+section,0,winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
                return startup_status(winreg.QueryValueEx(key,name)[0])
        except OSError:
            return "Registered"

    for root,scope,folder in [
        (winreg.HKEY_CURRENT_USER,"Current user","APPDATA"),
        (winreg.HKEY_LOCAL_MACHINE,"All users","PROGRAMDATA"),
    ]:
        views = [(winreg.KEY_WOW64_64KEY,"Run","Registry")]
        if root == winreg.HKEY_LOCAL_MACHINE:
            views.append((winreg.KEY_WOW64_32KEY,"Run32","Registry · 32-bit"))
        for view,section,source in views:
            if stop.is_set():
                return [],0
            try:
                with winreg.OpenKey(root,base+r"\Run",0,winreg.KEY_READ|view) as key:
                    for i in range(winreg.QueryInfoKey(key)[1]):
                        name,_,_ = winreg.EnumValue(key,i)
                        if name:
                            entries.append(Startup(name,scope,source,state(root,section,name)))
            except FileNotFoundError:
                pass
            except OSError:
                skipped += 1
        path = os.environ.get(folder)
        if not path or path.startswith("\\\\"):
            skipped += 1
            continue
        try:
            start = Path(path)/"Microsoft/Windows/Start Menu/Programs/Startup"
            for item in start.iterdir():
                if item.name.casefold()!="desktop.ini" and item.is_file():
                    entries.append(Startup(item.stem,scope,"Startup folder",state(root,"StartupFolder",item.name)))
        except FileNotFoundError:
            pass
        except OSError:
            skipped += 1
    return sorted(entries,key=lambda r:r.name.casefold()),skipped
