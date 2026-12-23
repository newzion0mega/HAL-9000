"""Privacy-first Vision Subsystem for HAL 9000.

Privacy invariants:
1. Local presence & face recognition run purely in RAM on low-res frames; raw frames are NEVER saved to disk.
2. Only a compact 64-float numeric face template is stored in SQLite (hal_memory.db).
3. Frames are captured and sent to LM Studio VLM ONLY on explicit user demand ("HAL, look at this").
4. Hard kill switch immediately releases the OpenCV VideoCapture hardware handle and clears the WATCHING indicator.
"""
from __future__ import annotations

import asyncio
import base64
import io
import threading
import time
from typing import Any

import numpy as np

from ..config import HALConfig
from ..events import EventBus
from ..memory.store import MemoryStore


def _compute_face_descriptor(gray_face: np.ndarray) -> list[float]:
    """Compact normalized 64-dim spatial gradient descriptor (no raw image stored)."""
    # Downsample to 8x8 via simple block averaging using pure NumPy
    h, w = gray_face.shape[:2]
    if h < 8 or w < 8:
        return [0.0] * 64
    ys = np.linspace(0, h, 9, dtype=int)
    xs = np.linspace(0, w, 9, dtype=int)
    vec = np.zeros((8, 8), dtype=np.float32)
    for r in range(8):
        for c in range(8):
            patch = gray_face[ys[r] : ys[r + 1], xs[c] : xs[c + 1]]
            vec[r, c] = float(np.mean(patch)) if patch.size else 0.0
    flat = vec.flatten()
    flat = flat - float(np.mean(flat))
    norm = float(np.linalg.norm(flat))
    if norm > 1e-6:
        flat /= norm
    return [round(float(x), 5) for x in flat]


def _cosine_sim(a: list[float], b: list[float]) -> float:
    if len(a) != len(b) or not a:
        return 0.0
    va = np.asarray(a, dtype=np.float32)
    vb = np.asarray(b, dtype=np.float32)
    denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
    return float(np.dot(va, vb) / denom) if denom > 1e-6 else 0.0


class VisionSystem:
    def __init__(self, config: HALConfig, memory: MemoryStore, event_bus: EventBus) -> None:
        self.config = config
        self.memory = memory
        self.event_bus = event_bus

        self._lock = threading.RLock()
        self._cap: Any = None
        self._enabled: bool = bool(config.vision.enabled)
        self._camera_open: bool = False
        self._presence_detected: bool = False
        self._recognized_user: str | None = None
        self._last_presence_ts: float = 0.0
        self._last_vlm_ts: str | None = None
        self._last_error: str | None = None
        self._poll_task: asyncio.Task[None] | None = None
        self._cascade: Any = None
        self._cv2_available = self._check_cv2()

    @staticmethod
    def _check_cv2() -> bool:
        try:
            import cv2  # noqa: F401
            return True
        except Exception:
            return False

    def status(self) -> dict[str, Any]:
        templates = list(self.memory.get_face_templates().keys())
        return {
            "enabled": self._enabled,
            "watching": self._enabled and self._camera_open,
            "camera_open": self._camera_open,
            "cv2_available": self._cv2_available,
            "presence_detected": self._presence_detected,
            "recognized_user": self._recognized_user,
            "enrolled_users": templates,
            "last_vlm_ts": self._last_vlm_ts,
            "error": self._last_error,
        }

    def _open_camera_locked(self) -> bool:
        if not self._cv2_available:
            self._last_error = "opencv-python-headless not installed (install optional 'vision' extra)"
            self._camera_open = False
            return False
        if self._cap is not None and self._cap.isOpened():
            self._camera_open = True
            return True
        try:
            import cv2

            cap = cv2.VideoCapture(self.config.vision.camera_index)
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 320)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 240)
            if not cap.isOpened():
                cap.release()
                self._camera_open = False
                self._last_error = "No webcam detected or camera is busy"
                return False
            self._cap = cap
            self._camera_open = True
            self._last_error = None
            if self._cascade is None:
                cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
                self._cascade = cv2.CascadeClassifier(cascade_path)
            return True
        except Exception as exc:
            self._camera_open = False
            self._last_error = str(exc)
            return False

    def _release_camera_locked(self) -> None:
        if self._cap is not None:
            try:
                self._cap.release()
            except Exception:
                pass
            self._cap = None
        self._camera_open = False
        self._presence_detected = False
        self._recognized_user = None

    async def set_enabled(self, enabled: bool) -> dict[str, Any]:
        """Hard kill switch / enable toggle for optical sensors."""
        with self._lock:
            self._enabled = bool(enabled)
            self.config.vision.enabled = self._enabled
            if not self._enabled:
                self._release_camera_locked()
            else:
                self._open_camera_locked()
        st = self.status()
        await self.event_bus.emit("vision.status", st)
        return st

    def _poll_once_sync(self) -> tuple[bool, str | None]:
        with self._lock:
            if not self._enabled:
                return False, None
            if not self._open_camera_locked():
                return False, None
            ok, frame = self._cap.read()
            if not ok or frame is None:
                return False, None
            import cv2

            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            faces = self._cascade.detectMultiScale(gray, scaleFactor=1.2, minNeighbors=4, minSize=(48, 48))
            if len(faces) == 0:
                self._presence_detected = False
                self._recognized_user = None
                return False, None

            # Largest detected face
            x, y, w, h = max(faces, key=lambda b: b[2] * b[3])
            desc = _compute_face_descriptor(gray[y : y + h, x : x + w])
            templates = self.memory.get_face_templates()
            best_user: str | None = None
            best_sim = -1.0
            for uname, tmpl in templates.items():
                sim = _cosine_sim(desc, tmpl)
                if sim > best_sim:
                    best_sim = sim
                    best_user = uname

            matched = best_user if best_sim >= self.config.vision.face_match_threshold else None
            self._presence_detected = True
            self._recognized_user = matched
            self._last_presence_ts = time.time()
            return True, matched

    async def enroll_face(self, user_name: str) -> dict[str, Any]:
        """Capture one local frame in RAM, extract numeric face template, discard frame immediately."""

        def _enroll() -> tuple[bool, str]:
            with self._lock:
                was_open = self._camera_open
                if not self._open_camera_locked():
                    return False, self._last_error or "Camera unavailable"
                ok, frame = self._cap.read()
                if not was_open and not self._enabled:
                    self._release_camera_locked()
                if not ok or frame is None:
                    return False, "Failed to read frame from camera"
                import cv2

                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                faces = self._cascade.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=4, minSize=(48, 48))
                if len(faces) == 0:
                    return False, "No face detected in optical field of view"
                x, y, w, h = max(faces, key=lambda b: b[2] * b[3])
                desc = _compute_face_descriptor(gray[y : y + h, x : x + w])
                self.memory.save_face_template(user_name, desc)
                return True, f"Face template enrolled for {user_name} (numeric vector only; raw frame discarded)."

        ok, msg = await asyncio.to_thread(_enroll)
        st = self.status()
        await self.event_bus.emit("vision.status", st)
        return {"ok": ok, "message": msg, "status": st}

    async def capture_on_demand_b64(self, source: str = "screen") -> tuple[str | None, str]:
        """On-demand capture for LM Studio VLM ('HAL, look at this' / 'what is on my screen')."""
        from datetime import datetime, timezone

        if source == "webcam":
            def _grab_cam() -> tuple[str | None, str]:
                with self._lock:
                    if not self._enabled:
                        return None, "Optical camera sensor is disabled (kill switch active)."
                    if not self._open_camera_locked():
                        return None, self._last_error or "Camera unavailable."
                    ok, frame = self._cap.read()
                    if not ok or frame is None:
                        return None, "Failed to capture webcam frame."
                    import cv2

                    ok_enc, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
                    if not ok_enc:
                        return None, "Failed to encode webcam JPEG."
                    return base64.b64encode(buf.tobytes()).decode("ascii"), "ok"

            b64, note = await asyncio.to_thread(_grab_cam)
            if b64:
                self._last_vlm_ts = datetime.now(timezone.utc).isoformat()
            return b64, note

        # Screen capture via mss or PIL.ImageGrab
        def _grab_screen() -> tuple[str | None, str]:
            try:
                import mss
                from PIL import Image

                with mss.mss() as sct:
                    monitor = sct.monitors[1]
                    raw = sct.grab(monitor)
                    img = Image.frombytes("RGB", raw.size, raw.rgb)
                    img.thumbnail((1280, 720))
                    out = io.BytesIO()
                    img.save(out, format="JPEG", quality=80)
                    return base64.b64encode(out.getvalue()).decode("ascii"), "ok"
            except Exception:
                try:
                    from PIL import ImageGrab

                    img = ImageGrab.grab()
                    img.thumbnail((1280, 720))
                    out = io.BytesIO()
                    img.save(out, format="JPEG", quality=80)
                    return base64.b64encode(out.getvalue()).decode("ascii"), "ok"
                except Exception as exc:
                    return None, f"Screen capture unavailable ({exc})"

        b64, note = await asyncio.to_thread(_grab_screen)
        if b64:
            self._last_vlm_ts = datetime.now(timezone.utc).isoformat()
        return b64, note

    async def start_background_poll(self) -> None:
        if self._poll_task is not None and not self._poll_task.done():
            return

        async def _loop() -> None:
            prev_state = (False, None)
            while True:
                if self._enabled:
                    try:
                        cur = await asyncio.to_thread(self._poll_once_sync)
                        if cur != prev_state:
                            prev_state = cur
                            await self.event_bus.emit("vision.status", self.status())
                    except Exception:
                        pass
                await asyncio.sleep(max(0.4, 1.0 / max(0.5, self.config.vision.poll_fps)))

        self._poll_task = asyncio.create_task(_loop())

    async def stop(self) -> None:
        if self._poll_task is not None:
            self._poll_task.cancel()
            try:
                await self._poll_task
            except asyncio.CancelledError:
                pass
            self._poll_task = None
        with self._lock:
            self._release_camera_locked()
