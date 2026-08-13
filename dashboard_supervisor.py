import os
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"
LOG = ROOT / "dash_supervisor.log"
HOST = "127.0.0.1"
PORT = 8000
RESTART_DELAY = 5
POLL_INTERVAL = 10


def log(msg):
    with LOG.open("a", encoding="utf-8") as f:
        f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")


def port_open():
    try:
        with socket.create_connection((HOST, PORT), timeout=2):
            return True
    except OSError:
        return False


def spawn_dashboard():
    log(f"starting dashboard (pid {os.getpid()} supervises)")
    return subprocess.Popen(
        [str(PYTHON), "dashboard.py"],
        cwd=str(ROOT),
        stdout=open(ROOT / "dash_run.log", "a", encoding="utf-8"),
        stderr=subprocess.STDOUT,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def main():
    if not PYTHON.exists():
        log(f"venv python missing: {PYTHON}")
        return

    child = None
    while True:
        if port_open():
            child = None
            time.sleep(POLL_INTERVAL)
            continue
        if child is None or child.poll() is not None:
            child = spawn_dashboard()
            if child is None:
                time.sleep(RESTART_DELAY * 2)
                continue
            time.sleep(RESTART_DELAY)
        else:
            time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    main()
