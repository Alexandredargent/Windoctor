# WinDoctor

A read-only Windows diagnostic CLI that generates a standalone HTML report covering CPU, memory, disks and network interfaces.

## Usage

Requires Python 3.10+.

```sh
python -m pip install -r requirements.txt
python windoctor.py --output report.html
python -m unittest discover -s tests
```

Open `report.html` in a browser. No administrator privileges are normally required. Reports remain local and may contain private IP addresses and disk paths; review before sharing. The tool does not repair or change system settings.

## License

MIT.

## v0.2 Windows checks

Uses built-in Windows PowerShell to inspect up to 50 critical/error System events from the past seven days, physical disk health, supported SMART failure predictions, device error codes and stopped automatic services. Rule-based findings are displayed in the HTML dashboard. Checks may require elevated privileges or hardware support; unavailable checks are explicitly reported. A query returning no events may also be reported unavailable. Stopped services and historical events are not proof of an active fault. No repairs are performed. Reports may contain device identifiers and system details. Each PowerShell check has a 30-second timeout.

## Extended desktop edition (preview)

Run `python gui.py` on Windows with Python and Tkinter installed. The desktop interface saves HTML reports and JSON snapshots in a windoctor-history folder beside the selected report. Compare two snapshots to export changed sections as JSON. Snapshots can contain sensitive system details. The DNS cache flush is optional and requires explicit confirmation; it may require elevation. No other repair is implemented.

Additional checks include DHCP, proxy, built-in VPN profiles, DNS resolution and TCP 443 connectivity to example.com (these probes make external network requests), installed hotfixes, crash-related event IDs, battery charge, Defender and firewall profiles. Hotfix inventory does not identify all missing updates; crash events are not dump analysis; battery charge is not battery wear. Third-party VPN and antivirus coverage is limited.

Build a portable Windows executable using `powershell -File build.ps1` on a Windows build machine. Expected output: dist/WinDoctor.exe. The executable is not yet built or validated. Run tests with `python -m unittest discover -s tests`.
