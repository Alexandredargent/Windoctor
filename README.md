[![WinDoctor performance dashboard using simulated Windows readings](docs/share.png)](https://alexandredargent.github.io/Windoctor/)

# WinDoctor 0.3.0

**[Download for Windows](https://github.com/Alexandredargent/Windoctor/releases/latest/download/WinDoctor.exe)** · [Interactive previews and quick guide](https://alexandredargent.github.io/Windoctor/) · [Release notes and checksums](https://github.com/Alexandredargent/Windoctor/releases/latest)

WinDoctor is a portable Windows dashboard for investigating slowdowns, finding large files and comparing diagnostic snapshots. The desktop app works offline. No sign-in or installation is required.

| [Storage analyzer](docs/storage.png) | [Local insights](docs/insights.png) |
| --- | --- |
| ![Folders and file types grouped by size](docs/storage.png) | ![Drive space goal and CPU spike](docs/insights.png) |

All previews use fictional data. Generate them locally with [tools/screenshots.py](tools/screenshots.py).

## Desktop

Open **WinDoctor.exe** on 64-bit Windows 10 or 11. The portable build is unsigned. You can also launch from source with Python 3.10+ and the packages in requirements.txt.

- **Overview** samples CPU, RAM, GPU and network activity once per second. Hover over the graph to inspect a reading. Select 1 or 5 minutes of history. Network rates combine interfaces over the past minute.
- **Storage** measures folders, shows which file types take space, lists the largest 1,000 files and can find matching copies. See the walkthrough below.
- **Insights** estimates how much space to free based on a goal you choose. It also suggests actions using recent readings, a completed duplicate search, or startup and event lists you have opened. Check for spikes runs optional local analysis.
- **Hardware** shows RAM modules, processor, motherboard, graphics drivers, physical disks and available power readings. On supported NVIDIA systems the first accessible adapter supplies utilization, temperature and VRAM use. Otherwise WinDoctor tries the busiest Windows GPU engine. Unavailable readings remain blank or marked unavailable.
- **Startup apps** lists registry Run entries and startup folder items for your user and all users. State is inferred from common Windows StartupApproved values. Registered means the state is unknown. Use Manage in Windows for the authoritative startup switches. Return to refresh the list.
- **Event history** searches up to 200 recent critical and error events from the System and Application logs over 24 hours, 7 days or 30 days. Filter by provider, severity or event ID. Select a row to read up to 1,600 characters of its message.
- **Diagnostics** lets you select an HTML report location and run a scan. View progress and findings in the app. A JSON snapshot goes into a windoctor-history folder beside the report. The HTML file opens in your browser and includes a Print / Save PDF button.
- **Snapshots** compares two WinDoctor JSON files, with an earlier and a later slot. Swap the order, see changes in CPU, memory and available GPU readings, inspect the raw changes or export them as JSON.
- **Tools** lets you clear the Windows DNS resolver cache. This is the only repair. It requires confirmation and may require administrator privileges.

Use Ctrl + 1 through Ctrl + 9 for the nine pages. Ctrl + O selects a folder. F5 refreshes drive readings, Insights or the selected Windows inventory. It never starts content verification.

## Find what fills a drive

1. Choose **Storage**, then select a drive or drop a local folder into the window. Click **Analyze** to start a background scan. You can pause, resume or cancel.
2. Sort the folder list, double-click a folder to analyze that subtree and select Back to restore the previous result. **Largest files** supports path filtering. Use **Show in Explorer** to locate a file without running it.
3. For an optional content check, choose **Duplicates** and select a minimum file size. The default is 10 MiB. Click **Find duplicates** to rescan this location. This can take time on large drives.
4. Files with the same set number have matching sizes and full SHA-256 digests. The extra-copy total counts one fewer copy per set. Matching files may serve different purposes, including backups. Nothing is deleted or moved.
5. **Save list** exports a new JSON file containing local paths, category totals, large files and any duplicate groups. The export contains the full result even when a filter is active.

Size totals are logical bytes. Compression, sparse files, hard links and inaccessible data can make these differ from allocated disk space. The scanner avoids network roots, links, reparse points and files marked for offline recall. The duplicate search also excludes multiply linked files, checks for changes while reading, and caps its candidate index at 200,000 files. If a partial result is flagged, select a smaller folder or raise the minimum size.

## How local analysis works

After 65 readings, **Insights → Check for spikes** compares the median of the newest five readings with up to 295 earlier samples. A six-nearest-neighbor model learns the spread of CPU, memory, GPU and network readings in this session. It checks for unusually large increases against the baseline. Unavailable signals are excluded. Results are short-term observations and can reflect perfectly normal work such as gaming, exporting a video or compiling code. No cloud API, model download, or external account is required.

## Privacy and limitations

Overview never saves a report. The live graphs, local model, startup list, event messages and storage results stay in memory unless you explicitly save data. Desktop reports include GPU details where available. Review saved files for IP addresses, device identifiers, paths, system events and other private details before sharing them. Optional DNS and TCP 443 tests contact example.com. They default to off on desktop. The command-line scanner includes them by default.

Read-only Windows PowerShell checks cover recent errors and crash-related event IDs, physical disks, SMART predictions where supported, devices, stopped automatic services, network configuration, DHCP, proxy, built-in VPN profiles, recent updates, battery charge, Defender and firewall profiles. Each check has a 30-second timeout. Some checks require hardware support or elevated permissions. A query returning no events may appear unavailable. Historical errors and stopped services alone do not prove an active fault. Hotfix inventory does not identify every missing update. Battery charge is not a measure of battery wear.

## Run, test and build

From PowerShell in this folder, use a local virtual environment.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe gui.py
.\.venv\Scripts\python.exe -m unittest discover -s tests
.\build.ps1
```

The build script installs PyInstaller in the virtual environment and generates dist/WinDoctor.exe. Keep art, report.css and theme.qss alongside the source files when running from source. Desktop tests use simulated scans and do not clear DNS.

To run the command-line scanner with the original network checks enabled, use

```powershell
.\.venv\Scripts\python.exe windoctor.py --output report.html
```

## License

WinDoctor source is [MIT licensed](LICENSE). See [third-party notices](THIRD_PARTY.md) for the libraries included in the Windows build.
