"""Read-only system diagnostics."""
import argparse
import html
import json
import platform
import socket
from pathlib import Path
from datetime import datetime, timezone

import psutil
from diagnostics import windows_checks, findings


def collect():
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
        "Windows checks": windows_checks(),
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
    disks = "".join(f'<tr><td>{esc(d.get("mount", ""))}</td><td>{esc(d.get("used_percent", "Unavailable"))}</td><td>{esc(d.get("free_gib", "Unavailable"))}</td></tr>' for d in data.get("Disks", []))
    network = "".join(f'<tr><td>{esc(name)}</td><td>{"<br>".join(esc(ip) for ip in ips) or "No IP address"}</td></tr>' for name, ips in data.get("Network", {}).items())
    issues = findings(data)
    issue_html = "".join(f'<article class="card"><span class="eyebrow">{esc(i["level"])}</span><h3>{esc(i["title"])}</h3><p>{esc(i["action"])}</p></article>' for i in issues)
    checks_html = "".join(f'<details class="panel"><summary>{esc(name)} — {esc(result["status"])} ({len(result["items"])} entries)</summary><pre>{esc(json.dumps(result, indent=2, ensure_ascii=False))}</pre></details>' for name, result in data.get("Windows checks", {}).items())
    raw = esc(json.dumps(data, indent=2, ensure_ascii=False))
    return """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>WinDoctor | System report</title><style>
*{box-sizing:border-box}body{margin:0;background:#0b1120;color:#e5edf8;font:15px system-ui,sans-serif;line-height:1.6}header{border-bottom:1px solid #253149;padding:20px 5%;display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}.brand{font-size:21px;font-weight:750;letter-spacing:-.6px}.brand b{color:#60a5fa}main{max-width:1120px;margin:auto;padding:36px 24px}h1{font-size:36px;letter-spacing:-1.5px;margin:0}h2{font-size:19px;margin:30px 0 12px}p,.muted{color:#a5b4ca}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:16px}.card,.panel{background:#131d30;border:1px solid #28364d;border-radius:16px;padding:22px}.eyebrow{color:#a5b4ca;font-size:12px;text-transform:uppercase;letter-spacing:1px}.metric{font-size:42px;font-weight:750;letter-spacing:-2px}.track{height:8px;background:#29364b;border-radius:8px;overflow:hidden}.track span{display:block;height:100%;border-radius:8px}.normal{background:#38bdf8}.warning{background:#fbbf24}.critical{background:#fb7185}table{width:100%;border-collapse:collapse;text-align:left}th,td{padding:12px;border-bottom:1px solid #28364d;overflow-wrap:anywhere}th{font-size:12px;color:#a5b4ca}tr:last-child td{border-bottom:0}.panel{overflow:auto}button{background:#203554;color:#e5edf8;border:1px solid #405675;border-radius:8px;padding:9px 14px;cursor:pointer;font:inherit}pre{white-space:pre-wrap;overflow-wrap:anywhere}summary{cursor:pointer}footer{margin-top:32px;color:#a5b4ca;font-size:12px}@media print{body,.card,.panel{background:white;color:black}header button{display:none}p,.muted,.eyebrow,th,footer{color:#444}}@media(max-width:500px){main{padding:24px 12px}h1{font-size:28px}.panel{padding:10px}}
</style></head><body><header><div class="brand"><b>+</b> WinDoctor</div><button onclick="window.print()">Print / Save PDF</button></header><main>""" + f"""
<span class="eyebrow">System diagnostics / Snapshot</span><h1>System overview</h1><p>{esc(data.get("Operating system", "Unknown"))} &middot; {esc(data.get("Generated (UTC)", ""))}</p>
<h2>Diagnostic findings ({len(issues)})</h2><div class="grid">{issue_html or '<p>No findings from available checks; this does not guarantee system health.</p>'}</div><h2>Resource utilization</h2><div class="grid">{cards}</div><h2>Storage</h2><div class="panel"><table><thead><tr><th>Mount</th><th>Used (%)</th><th>Free (GiB)</th></tr></thead><tbody>{disks or '<tr><td colspan="3">No disks reported</td></tr>'}</tbody></table></div>
<h2>Network interfaces</h2><div class="panel"><table><thead><tr><th>Interface</th><th>IP addresses</th></tr></thead><tbody>{network or '<tr><td colspan="2">No interfaces reported</td></tr>'}</tbody></table></div>
<h2>Windows diagnostic checks</h2>{checks_html}<h2>Technical details</h2><details class="panel"><summary>View raw diagnostic data</summary><pre>{raw}</pre></details><footer>Read-only snapshot. Utilization colors are illustrative thresholds, not hardware health diagnoses. Review private IP addresses before sharing.</footer></main></body></html>"""

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("report.html"))
    args = parser.parse_args()
    args.output.write_text(render_report(collect()), encoding="utf-8")
    print(f"Report saved to {args.output.resolve()}")


if __name__ == "__main__":
    main()
