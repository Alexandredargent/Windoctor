"""Read-only Windows checks and rule-based recommendations."""
import json
import platform
import subprocess

COMMANDS = {
    "System events": "Get-WinEvent -FilterHashtable @{LogName='System'; Level=1,2; StartTime=(Get-Date).AddDays(-7)} -MaxEvents 50 -ErrorAction Stop | Select-Object Id,ProviderName,TimeCreated,LevelDisplayName",
    "Physical disks": "Get-PhysicalDisk -ErrorAction Stop | Select-Object FriendlyName,HealthStatus,OperationalStatus,MediaType",
    "SMART prediction": "Get-CimInstance -Namespace root/wmi -ClassName MSStorageDriver_FailurePredictStatus -ErrorAction Stop | Select-Object InstanceName,PredictFailure",
    "Device problems": "Get-CimInstance Win32_PnPEntity -ErrorAction Stop | Where-Object {$_.ConfigManagerErrorCode -ne 0 -and $_.ConfigManagerErrorCode -ne 22} | Select-Object Name,ConfigManagerErrorCode",
    "Stopped automatic services": "Get-CimInstance Win32_Service -ErrorAction Stop | Where-Object {$_.StartMode -eq 'Auto' -and $_.State -eq 'Stopped'} | Select-Object Name,DisplayName,State"
}
COMMANDS.update({
    "Network configuration": "Get-NetIPConfiguration -ErrorAction Stop | Select-Object InterfaceAlias,IPv4Address,IPv4DefaultGateway,DNSServer",
    "DNS resolution": "Resolve-DnsName example.com -DnsOnly -ErrorAction Stop | Select-Object Name,Type,IPAddress",
    "Connectivity": "Test-NetConnection example.com -Port 443 -WarningAction SilentlyContinue | Select-Object ComputerName,RemotePort,TcpTestSucceeded",
    "DHCP": "Get-CimInstance Win32_NetworkAdapterConfiguration -Filter 'IPEnabled=True' | Select-Object Description,DHCPEnabled,DHCPServer",
    "Proxy": "Get-ItemProperty 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Internet Settings' | Select-Object ProxyEnable,ProxyServer,AutoConfigURL",
    "VPN": "Get-VpnConnection -ErrorAction Stop | Select-Object Name,ConnectionStatus,TunnelType",
    "Updates installed": "Get-HotFix | Sort-Object InstalledOn -Descending | Select-Object -First 20 HotFixID,InstalledOn",
    "Crash events": "Get-WinEvent -FilterHashtable @{LogName='System'; Id=41,1001; StartTime=(Get-Date).AddDays(-30)} -MaxEvents 30 -ErrorAction Stop | Select-Object Id,ProviderName,TimeCreated",
    "Battery": "Get-CimInstance Win32_Battery | Select-Object Name,EstimatedChargeRemaining,BatteryStatus",
    "Defender": "Get-MpComputerStatus -ErrorAction Stop | Select-Object AntivirusEnabled,RealTimeProtectionEnabled,AntivirusSignatureLastUpdated",
    "Firewall": "Get-NetFirewallProfile | Select-Object Name,Enabled"
})


ONLINE = {"DNS resolution", "Connectivity"}


def windows_checks(progress=None, online=True):
    results = {}
    for name, command in COMMANDS.items():
        if progress:
            progress(name, len(results))
        if not online and name in ONLINE:
            results[name] = {"status": "skipped", "items": []}
            continue
        if platform.system() != "Windows":
            results[name] = {"status": "unavailable", "reason": "Windows required", "items": []}
            continue
        try:
            script = "$ErrorActionPreference='Stop'; [Console]::OutputEncoding=[System.Text.Encoding]::UTF8; ConvertTo-Json -InputObject @(" + command + ") -Depth 4 -Compress"
            proc = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                                  capture_output=True, encoding="utf-8", errors="replace", timeout=30,
                                  check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            items = json.loads(proc.stdout)
            results[name] = {"status": "ok", "items": items if isinstance(items, list) else [items]}
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            results[name] = {"status": "unavailable", "reason": type(exc).__name__, "items": []}
    return results


def findings(data):
    output = []
    def add(level, title, action):
        output.append({"level": level, "title": title, "action": action})
    for key in ("CPU", "Memory"):
        value = data.get(key, {}).get("used_percent")
        if isinstance(value, (int, float)) and value >= 90:
            add("warning", key + " utilization above 90%", "Check Task Manager and repeat the measurement; a single sample is not a diagnosis.")
    for disk in data.get("Disks", []):
        if disk.get("used_percent", 0) >= 90:
            add("warning", "Low free space: " + disk["mount"], "Review large files and use Windows Storage settings.")
    checks = data.get("Windows checks", {})
    for name, result in checks.items():
        if result["status"] == "skipped":
            continue
        if result["status"] != "ok":
            add("info", name + " unavailable", "Check permissions and hardware/provider support; no health conclusion is possible.")
            continue
        items = result["items"]
        if name == "SMART prediction":
            for item in items:
                if item.get("PredictFailure") is True:
                    add("critical", "SMART failure predicted: " + str(item.get("InstanceName")), "Back up important data promptly and verify with the vendor diagnostic tool.")
        elif name == "Physical disks":
            for item in items:
                status = str(item.get("HealthStatus", "")).lower()
                if status in ("unhealthy", "warning", "1", "2"):
                    add("warning", "Disk health warning: " + str(item.get("FriendlyName")), "Back up data and investigate using vendor diagnostics.")
        elif name == "Connectivity":
            if any(item.get("TcpTestSucceeded") is False for item in items):
                add("warning", "HTTPS connectivity test failed", "Check DNS, gateway, proxy and firewall; the remote endpoint may also be unavailable.")
        elif name == "Defender":
            if any(item.get("RealTimeProtectionEnabled") is False for item in items):
                add("info", "Defender real-time protection disabled", "Verify whether another managed antivirus is active.")
        elif name == "Firewall":
            if any(item.get("Enabled") is False or item.get("Enabled") == 0 for item in items):
                add("warning", "Firewall profile disabled", "Review organizational security policy before making changes.")
        elif items:
            actions = {"System events": "Review event IDs and providers in Event Viewer; historical errors may be resolved.", "Device problems": "Inspect the device and error code in Device Manager.", "Stopped automatic services": "Check dependencies and triggers before starting services; some stopped services are normal."}
            if name in actions:
                noun = "entry" if len(items) == 1 else "entries"
                add("warning" if name == "Device problems" else "info", f"{name}: {len(items)} {noun}", actions[name])
    return output
