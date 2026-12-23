"""Portable asset fetcher for HAL 9000.

Downloads:
- campwill/HAL-9000-Piper-TTS (hal.onnx + hal.onnx.json) into models/tts/
- Michroma & Share Tech Mono fonts into assets/fonts/ (for fully offline UI)
"""
from __future__ import annotations

import pathlib
import sys
import urllib.request

HAL_ROOT = pathlib.Path(__file__).resolve().parent.parent

ASSETS = [
    (
        "https://huggingface.co/campwill/HAL-9000-Piper-TTS/resolve/main/hal.onnx",
        HAL_ROOT / "models" / "tts" / "hal.onnx",
    ),
    (
        "https://huggingface.co/campwill/HAL-9000-Piper-TTS/resolve/main/hal.onnx.json",
        HAL_ROOT / "models" / "tts" / "hal.onnx.json",
    ),
    (
        "https://github.com/google/fonts/raw/main/ofl/michroma/Michroma-Regular.ttf",
        HAL_ROOT / "assets" / "fonts" / "Michroma-Regular.ttf",
    ),
    (
        "https://github.com/google/fonts/raw/main/ofl/sharetechmono/ShareTechMono-Regular.ttf",
        HAL_ROOT / "assets" / "fonts" / "ShareTechMono-Regular.ttf",
    ),
]


def download_file(url: str, dest: pathlib.Path, force: bool = False) -> bool:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 100 and not force:
        print(f"[SKIP] {dest.relative_to(HAL_ROOT)} already exists ({dest.stat().st_size:,} bytes)")
        return True
    print(f"[GET]  {url} -> {dest.relative_to(HAL_ROOT)}")
    req = urllib.request.Request(url, headers={"User-Agent": "HAL-9000-Asset-Fetcher/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = resp.read()
        dest.write_bytes(data)
        print(f"[OK]   {dest.relative_to(HAL_ROOT)} ({len(data):,} bytes)")
        return True
    except Exception as exc:
        print(f"[ERR]  Failed {url}: {exc}", file=sys.stderr)
        return False


def main() -> int:
    force = "--force" in sys.argv
    ok = True
    for url, dest in ASSETS:
        if not download_file(url, dest, force=force):
            ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
