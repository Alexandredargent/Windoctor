"""Local JSON snapshots and comparisons."""
import json
from pathlib import Path
from datetime import datetime, timezone

def save_snapshot(data, folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + ".json")
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return path

def compare(old, new):
    return {key: {"before": old.get(key), "after": new.get(key)}
            for key in sorted(set(old) | set(new))
            if key != "Generated (UTC)" and old.get(key) != new.get(key)}
