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
