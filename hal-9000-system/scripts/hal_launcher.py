"""Portable launcher for HAL 9000 (dual HTTP + HTTPS for desktop and mobile devices).

Starts the FastAPI/WebSocket HAL core on both HTTP (port 9000) and HTTPS (port 9443,
for mobile mic/camera/sensor permissions) and opens the desktop UI unless --headless is passed.
"""
from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

HAL_ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("HAL_ROOT", str(HAL_ROOT))


def wait_for_server(url: str, timeout_s: float = 20.0) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.0) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.25)
    return False


def open_desktop_ui(url: str) -> None:
    tauri_exe = HAL_ROOT / "bin" / "HAL.exe"
    if tauri_exe.exists():
        subprocess.Popen([str(tauri_exe)])
        return

    edge_candidates = [
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    ]
    for edge in edge_candidates:
        if edge.exists():
            subprocess.Popen([str(edge), f"--app={url}", "--window-size=1220,780"])
            return

    chrome = shutil.which("chrome")
    if chrome:
        subprocess.Popen([chrome, f"--app={url}", "--window-size=1220,780"])
        return

    webbrowser.open(url)


def main() -> int:
    from hal_core.config import load_config
    from hal_core.main import serve_dual

    cfg = load_config(root=HAL_ROOT)
    local_url = f"http://127.0.0.1:{cfg.server.port}"

    def _opener() -> None:
        if wait_for_server(f"{local_url}/api/health"):
            if cfg.server.ui_auto_open and "--headless" not in sys.argv:
                open_desktop_ui(local_url)

    threading.Thread(target=_opener, daemon=True).start()
    asyncio.run(serve_dual(cfg))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
