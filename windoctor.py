"""Read-only system diagnostics."""
import argparse
import html
import json
import platform
import socket
from pathlib import Path
from datetime import datetime, timezone

import psutil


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
    }


def render_report(data):
    sections = "".join(
        f"<section><h2>{html.escape(str(key))}</h2><pre>{html.escape(json.dumps(value, indent=2, ensure_ascii=False))}</pre></section>"
        for key, value in data.items()
    )
    return """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>WinDoctor report</title><style>
body{font:16px system-ui;background:#f1f5f9;color:#172033;max-width:900px;margin:40px auto;padding:16px}
section{background:white;border:1px solid #dbe3ec;border-radius:12px;padding:20px;margin:16px 0}
h2{font-size:18px}pre{white-space:pre-wrap;overflow-wrap:anywhere}
</style><h1>WinDoctor</h1><p>Read-only system diagnostics</p>""" + sections + "</html>"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("report.html"))
    args = parser.parse_args()
    args.output.write_text(render_report(collect()), encoding="utf-8")
    print(f"Report saved to {args.output.resolve()}")


if __name__ == "__main__":
    main()
