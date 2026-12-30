"""Read-only system diagnostics."""
import argparse
import base64
import html
import json
import platform
import socket
from pathlib import Path
from datetime import datetime, timezone

import psutil
from diagnostics import windows_checks, findings


def collect(progress=None, online=True):
    memory = psutil.virtual_memory()
    disks = []
    for partition in psutil.disk_partitions():
        try:
            usage = psutil.disk_usage(partition.mountpoint)
            disks.append({"mount": partition.mountpoint, "used_percent": usage.percent,
                          "free_gib": round(usage.free / 2**30, 2)})
        except OSError:
            disks.append({"mount": partition.mountpoint, "status": "unavailable"})
    network = {
        name: [addr.address for addr in addresses
               if addr.family in (socket.AF_INET, socket.AF_INET6)]
        for name, addresses in psutil.net_if_addrs().items()
    }
    return {
        "Generated (UTC)": datetime.now(timezone.utc).isoformat(),
        "Operating system": platform.platform(),
        "CPU": {"logical_cores": psutil.cpu_count(), "used_percent": psutil.cpu_percent(interval=0.5)},
        "Memory": {"total_gib": round(memory.total / 2**30, 2), "used_percent": memory.percent},
        "Disks": disks,
        "Network": network,
        "Windows checks": windows_checks(progress=progress, online=online),
    }


def render_report(data):
    def esc(value):
        return html.escape(str(value))

    def meter(label, value, detail):
        percent = max(0, min(100, float(value)))
        state = "critical" if percent >= 90 else "warning" if percent >= 75 else "normal"
        return f'<article class="card"><span class="eyebrow">{esc(label)}</span><div class="metric">{percent:.0f}%</div><div class="track"><span class="{state}" style="width:{percent}%"></span></div><p>{esc(detail)}</p></article>'

    cpu, memory = data.get("CPU", {}), data.get("Memory", {})
    cards = meter("CPU utilization", cpu.get("used_percent", 0), f'{cpu.get("logical_cores", "Unknown")} logical cores') + meter("Memory utilization", memory.get("used_percent", 0), f'{memory.get("total_gib", "Unknown")} GiB total')
    gpu = data.get("GPU",{})
    if gpu.get("used_percent") is not None:
        info = [gpu.get("name") or "GPU"]
        if gpu.get("temperature_c") is not None:
            info.append(f'{gpu["temperature_c"]} °C')
        if gpu.get("vram_used_bytes") is not None:
            info.append(f'{gpu["vram_used_bytes"]/2**30:.1f} GiB VRAM in use')
        cards += meter("GPU utilization",gpu["used_percent"],"  ·  ".join(info))
    disks = "".join(f'<tr><td>{esc(d.get("mount", ""))}</td><td>{esc(d.get("used_percent", "Unavailable"))}</td><td>{esc(d.get("free_gib", "Unavailable"))}</td></tr>' for d in data.get("Disks", []))
    network = "".join(f'<tr><td>{esc(name)}</td><td>{"<br>".join(esc(ip) for ip in ips) or "No IP address"}</td></tr>' for name, ips in data.get("Network", {}).items())
    issues = findings(data)
    issues.sort(key=lambda i: ["critical", "warning", "info"].index(i["level"]))
    issue_html = "".join(
        f'<article class="card"><span class="eyebrow {esc(i["level"])}">{esc(i["level"])}</span>'
        f'<h3>{esc(i["title"])}</h3><p>{esc(i["action"])}</p></article>' for i in issues
    )
    checks = data.get("Windows checks", {})
    states = {"ok": "Completed", "unavailable": "Unavailable", "skipped": "Skipped"}
    checks_html = "".join(
        f'<details class="panel"><summary>{esc(name)}'
        f'<small>{esc(states.get(result["status"], result["status"]))} &middot; {len(result["items"])} '
        f'{"entry" if len(result["items"]) == 1 else "entries"}</small>'
        f'</summary><pre>{esc(json.dumps(result, indent=2, ensure_ascii=False))}</pre></details>'
        for name, result in checks.items()
    )
    counts = " &nbsp; · &nbsp; ".join(
        f"{sum(x['status']==s for x in checks.values())} {label.lower()}" for s,label in states.items()
    )
    raw = esc(json.dumps(data, indent=2, ensure_ascii=False))
    root = Path(__file__).resolve().parent
    style = (root / "report.css").read_text(encoding="utf-8")
    mark = base64.b64encode((root / "art" / "WinDoctor.png").read_bytes()).decode("ascii")
    stamp = str(data.get("Generated (UTC)", "")).split(".")[0].replace("T", " ")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>WinDoctor | System report</title><style>{style}</style></head>
<body><header><nav><div class="brand"><img width="34" height="34" src="data:image/png;base64,{mark}" alt="">WinDoctor</div>
<button onclick="window.print()">Print / Save PDF</button></nav></header>
<main><h1>System report</h1>
<p>{esc(data.get("Operating system","Unknown"))} &nbsp; · &nbsp; {esc(stamp)} UTC</p>
<h2>Resource usage</h2><div class="grid">{cards}</div>
<h2>Findings ({len(issues)})</h2>
<div class="grid">{issue_html or '<p>No findings from available checks. Some conditions may go undetected.</p>'}</div>
<h2>Storage</h2><div class="panel table"><table>
<thead><tr><th>Volume</th><th>Used (%)</th><th>Free (GiB)</th></tr></thead>
<tbody>{disks or '<tr><td colspan="3">No disks reported</td></tr>'}</tbody></table></div>
<h2>Network interfaces</h2><div class="panel table"><table>
<thead><tr><th>Interface</th><th>IP addresses</th></tr></thead>
<tbody>{network or '<tr><td colspan="2">No interfaces reported</td></tr>'}</tbody></table></div>
<h2>Windows checks</h2><p>{counts}</p>{checks_html}
<h2>Technical details</h2><details class="panel"><summary>View raw diagnostic data</summary><pre>{raw}</pre></details>
<footer>These readings represent one moment in time. Review IP addresses, device names and system details before sharing.</footer>
</main></body></html>"""

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("report.html"))
    args = parser.parse_args()
    args.output.write_text(render_report(collect()), encoding="utf-8")
    print(f"Report saved to {args.output.resolve()}")


if __name__ == "__main__":
    main()
