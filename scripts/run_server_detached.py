"""Start the backend as a detached, windowless process.

The keep-alive task used to start uvicorn inside a hidden console. When that console
was closed or a Ctrl+C event reached it, uvicorn printed ^C and stopped. This launcher
opens the log file itself and starts uvicorn with no console (CREATE_NO_WINDOW) in its
own process group, so console events cannot stop it.
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "logs" / "server_live.log"


def main() -> int:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    flags = 0
    if os.name == "nt":
        flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    with open(LOG, "ab", buffering=0) as logf:
        p = subprocess.Popen(
            [sys.executable, "-u", "-m", "uvicorn", "backend_py.server:socket_app",
             "--host", "127.0.0.1", "--port", "4000"],
            cwd=str(ROOT),
            stdin=subprocess.DEVNULL,
            stdout=logf,
            stderr=subprocess.STDOUT,
            creationflags=flags,
            close_fds=True,
        )
    print(p.pid)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
