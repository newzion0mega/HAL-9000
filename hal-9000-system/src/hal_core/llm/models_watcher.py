"""LLM model discovery for LM Studio (Hosted) and the portable models/gguf/ drop folder."""
from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx


VISION_KEYWORDS = (
    "vl",
    "vision",
    "llava",
    "pixtral",
    "qwen2-vl",
    "qwen2.5-vl",
    "minicpm-v",
    "internvl",
    "gemma-3",
    "gemma-4",
    "molmo",
)
EMBED_KEYWORDS = ("embed", "bge", "e5-", "nomic-embed", "mxbai-embed")


def normalize_openai_base_url(base_url: str) -> str:
    """Normalize an LM Studio / OpenAI-compatible base URL so it always targets `/v1`.

    Users commonly enter `http://host:1234` (as displayed in LM Studio's server header)
    or paste a full endpoint like `http://host:1234/v1/models` or `/v1/chat/completions`.
    """
    raw = (base_url or "").strip()
    if not raw:
        return "http://127.0.0.1:1234/v1"
    if "://" not in raw:
        raw = f"http://{raw}"

    parts = urlsplit(raw)
    path = (parts.path or "").rstrip("/")

    for suffix in ("/chat/completions", "/completions", "/models"):
        if path.lower().endswith(suffix):
            path = path[: -len(suffix)].rstrip("/")

    lower_path = path.lower()
    if lower_path in ("", "/api", "/api/v0", "/api/v1"):
        path = "/v1"

    return urlunsplit((parts.scheme, parts.netloc, path, "", ""))


def _origin_url(base_url: str) -> str:
    parts = urlsplit(normalize_openai_base_url(base_url))
    return urlunsplit((parts.scheme, parts.netloc, "", "", ""))


@dataclass
class LocalGGUFInfo:
    filename: str
    path: str
    size_mb: float
    modified_ts: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "filename": self.filename,
            "path": self.path,
            "size_mb": round(self.size_mb, 1),
            "modified_ts": self.modified_ts,
        }


def scan_local_gguf_models(gguf_dir: Path) -> list[LocalGGUFInfo]:
    """Scan models/gguf/ for any dropped .gguf files."""
    if not gguf_dir.exists():
        gguf_dir.mkdir(parents=True, exist_ok=True)
        return []
    found: list[LocalGGUFInfo] = []
    for p in sorted(gguf_dir.glob("*.gguf")):
        if not p.is_file():
            continue
        st = p.stat()
        found.append(
            LocalGGUFInfo(
                filename=p.name,
                path=str(p.resolve()),
                size_mb=st.st_size / (1024 * 1024),
                modified_ts=st.st_mtime,
            )
        )
    return found


def pick_chat_and_vision_models(
    models: list[str],
    preferred_chat: str = "auto",
    preferred_vision: str = "auto",
    loaded_models: list[str] | None = None,
    vlm_models: list[str] | None = None,
) -> tuple[str | None, str | None]:
    non_embed = [m for m in models if not any(k in m.lower() for k in EMBED_KEYWORDS)]
    if not non_embed:
        return None, None

    loaded_non_embed = [
        m for m in (loaded_models or []) if m in non_embed and not any(k in m.lower() for k in EMBED_KEYWORDS)
    ]
    vlm_set = set(vlm_models or [])

    def _is_vision(model_id: str) -> bool:
        return model_id in vlm_set or any(k in model_id.lower() for k in VISION_KEYWORDS)

    if preferred_chat and preferred_chat != "auto" and preferred_chat in non_embed:
        chat_model = preferred_chat
    elif loaded_non_embed:
        # Strongly prefer models already loaded in LM Studio VRAM to avoid cold JIT loads
        loaded_non_vision = [m for m in loaded_non_embed if not _is_vision(m)]
        chat_model = loaded_non_vision[0] if loaded_non_vision else loaded_non_embed[0]
    else:
        non_vision = [m for m in non_embed if not _is_vision(m)]
        chat_model = non_vision[0] if non_vision else non_embed[0]

    if preferred_vision and preferred_vision != "auto" and preferred_vision in non_embed:
        vision_model = preferred_vision
    else:
        loaded_vision = [m for m in loaded_non_embed if _is_vision(m)]
        if loaded_vision:
            vision_model = loaded_vision[0]
        else:
            vision_candidates = [m for m in non_embed if _is_vision(m)]
            vision_model = vision_candidates[0] if vision_candidates else chat_model

    return chat_model, vision_model


async def probe_lm_studio(base_url: str, api_key: str = "lm-studio", timeout: float = 3.0) -> dict[str, Any]:
    """Query LM Studio's OpenAI-compatible /v1/models (and native /api/v0/models) endpoint."""
    normalized = normalize_openai_base_url(base_url)
    url = normalized.rstrip("/") + "/models"
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    t0 = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(url, headers=headers)
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 1)
            if resp.status_code != 200:
                return {
                    "online": False,
                    "latency_ms": latency_ms,
                    "models": [],
                    "loaded_models": [],
                    "vlm_models": [],
                    "normalized_base_url": normalized,
                    "error": f"HTTP {resp.status_code}",
                }

            payload = resp.json()
            # LM Studio can return HTTP 200 with {"error": "..."} on bad paths
            if not isinstance(payload, dict) or "error" in payload or not isinstance(payload.get("data"), list):
                err_detail = payload.get("error") if isinstance(payload, dict) else "Invalid JSON payload"
                return {
                    "online": False,
                    "latency_ms": latency_ms,
                    "models": [],
                    "loaded_models": [],
                    "vlm_models": [],
                    "normalized_base_url": normalized,
                    "error": str(err_detail or "Missing 'data' list in /v1/models response"),
                }

            ids = [item["id"] for item in payload.get("data", []) if isinstance(item, dict) and "id" in item]
            loaded_models: list[str] = []
            vlm_models: list[str] = []

            # Best-effort query of LM Studio's native /api/v0/models to detect loaded state & VLM type
            try:
                v0_url = _origin_url(normalized) + "/api/v0/models"
                v0_resp = await client.get(v0_url, headers=headers)
                if v0_resp.status_code == 200:
                    v0_data = v0_resp.json()
                    if isinstance(v0_data, dict) and isinstance(v0_data.get("data"), list):
                        for item in v0_data["data"]:
                            if not isinstance(item, dict) or "id" not in item:
                                continue
                            mid = str(item["id"])
                            mtype = str(item.get("type", "")).lower()
                            if mtype == "vlm":
                                vlm_models.append(mid)
                            if str(item.get("state", "")).lower() == "loaded" and mtype != "embeddings":
                                loaded_models.append(mid)
            except Exception:
                pass

            return {
                "online": True,
                "latency_ms": latency_ms,
                "models": ids,
                "loaded_models": loaded_models,
                "vlm_models": vlm_models,
                "normalized_base_url": normalized,
                "error": None,
            }
    except Exception as exc:
        return {
            "online": False,
            "latency_ms": None,
            "models": [],
            "loaded_models": [],
            "vlm_models": [],
            "normalized_base_url": normalized,
            "error": str(exc),
        }
