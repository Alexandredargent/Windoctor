"""Explicit, narrowly scoped Windows repair actions."""
import platform
import subprocess

def flush_dns():
    if platform.system() != "Windows":
        raise RuntimeError("Windows required")
    return subprocess.run(["ipconfig", "/flushdns"], capture_output=True, text=True, timeout=30, check=True).stdout
