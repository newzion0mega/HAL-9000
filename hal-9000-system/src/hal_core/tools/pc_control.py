"""Windows PC Control tools for HAL 9000 (apps, URLs, media/volume, window management)."""
from __future__ import annotations

import os
import subprocess
import webbrowser
from typing import Any


SAFE_APP_COMMANDS: dict[str, list[str]] = {
    "notepad": ["notepad.exe"],
    "calc": ["calc.exe"],
    "calculator": ["calc.exe"],
    "explorer": ["explorer.exe"],
    "chrome": ["cmd", "/c", "start", "", "chrome"],
    "msedge": ["cmd", "/c", "start", "", "msedge"],
    "edge": ["cmd", "/c", "start", "", "msedge"],
    "code": ["cmd", "/c", "start", "", "code"],
    "vscode": ["cmd", "/c", "start", "", "code"],
    "spotify": ["cmd", "/c", "start", "", "spotify"],
    "vlc": ["cmd", "/c", "start", "", "vlc"],
}


def launch_app(app: str) -> dict[str, Any]:
    key = app.strip().lower()
    cmd = SAFE_APP_COMMANDS.get(key)
    try:
        if cmd:
            subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        elif os.path.exists(app):
            os.startfile(app)  # type: ignore[attr-defined]
        else:
            subprocess.Popen(
                ["cmd", "/c", "start", "", app],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        return {"ok": True, "message": f"Launched {app}."}
    except Exception as exc:
        return {"ok": False, "message": f"Failed to launch {app}: {exc}"}


def open_url(url: str) -> dict[str, Any]:
    target = url.strip()
    if not target.startswith(("http://", "https://")):
        target = "https://" + target
    try:
        webbrowser.open(target)
        return {"ok": True, "message": f"Opened {target}."}
    except Exception as exc:
        return {"ok": False, "message": f"Failed to open URL: {exc}"}


def media_volume(action: str, steps: int = 3) -> dict[str, Any]:
    """Adjust Windows master volume or media playback using Win32 virtual media keys."""
    vk_map = {
        "mute": 0xAD,
        "down": 0xAE,
        "up": 0xAF,
        "next": 0xB0,
        "prev": 0xB1,
        "stop": 0xB2,
        "play_pause": 0xB3,
    }
    act = action.strip().lower()
    vk = vk_map.get(act)
    if vk is None:
        return {"ok": False, "message": f"Unsupported media action '{action}'. Use: {', '.join(vk_map)}."}
    count = max(1, min(15, int(steps))) if act in ("up", "down") else 1
    try:
        import ctypes

        user32 = ctypes.windll.user32
        for _ in range(count):
            user32.keybd_event(vk, 0, 0, 0)
            user32.keybd_event(vk, 0, 2, 0)
        return {"ok": True, "message": f"Executed media action '{act}' (x{count})."}
    except Exception as exc:
        return {"ok": False, "message": f"Media control failed: {exc}"}


def close_window(process_name: str) -> dict[str, Any]:
    """Gracefully closes a running Windows application (always gated by CONFIRM tier)."""
    name = process_name.strip()
    if not name.lower().endswith(".exe"):
        name += ".exe"
    try:
        res = subprocess.run(
            ["taskkill", "/IM", name],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        ok = res.returncode == 0
        return {"ok": ok, "message": (res.stdout or res.stderr).strip()}
    except Exception as exc:
        return {"ok": False, "message": f"Failed to close {name}: {exc}"}
