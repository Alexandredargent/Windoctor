"""Explicit, narrowly scoped Windows repair actions."""
import platform
import subprocess

def flush_dns():
    if platform.system() != "Windows":
        raise RuntimeError("Windows required")
    return subprocess.run(["ipconfig", "/flushdns"], capture_output=True, text=True, errors="replace",
                          timeout=30, check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
