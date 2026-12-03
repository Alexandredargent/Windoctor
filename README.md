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
