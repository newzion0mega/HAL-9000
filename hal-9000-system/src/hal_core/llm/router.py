"""HAL 9000 LLM Router: Hosted (LM Studio) | Local (.gguf) | Auto | Degraded Local Systems Only."""
from __future__ import annotations

import asyncio
import json
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import httpx

from ..config import HALConfig
from ..events import EventBus
from .models_watcher import (
    LocalGGUFInfo,
    normalize_openai_base_url,
    pick_chat_and_vision_models,
    probe_lm_studio,
    scan_local_gguf_models,
)


@dataclass
class LLMToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class LLMResponse:
    text: str
    tool_calls: list[LLMToolCall] = field(default_factory=list)
    backend: str = "degraded"  # "hosted" | "local" | "degraded"
    model: str = ""
    latency_ms: float = 0.0
    degraded: bool = False


class LocalGGUFServerManager:
    """Manages a local OpenAI-compatible server for .gguf files dropped into models/gguf/.

    Supports either a bundled `bin/llama-server.exe` binary (preferred for portable folders)
    or in-process `llama_cpp` if installed in the portable venv.
    """

    def __init__(self, config: HALConfig) -> None:
        self.config = config
        self._proc: subprocess.Popen[bytes] | None = None
        self._loaded_gguf: str = ""
        self._inproc_llm: Any = None
        self._inproc_path: str = ""

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.config.llm.local.server_port}/v1"

    def binary_path(self) -> Path:
        return self.config.resolve_path(self.config.llm.local.server_binary)

    def has_llama_server_binary(self) -> bool:
        return self.binary_path().exists()

    def has_llama_cpp_python(self) -> bool:
        try:
            import llama_cpp  # noqa: F401
            return True
        except Exception:
            return False

    def is_running(self) -> bool:
        if self._proc is not None and self._proc.poll() is None:
            return True
        return self._inproc_llm is not None

    @property
    def loaded_gguf(self) -> str:
        return self._loaded_gguf

    async def ensure_loaded(self, gguf_path: Path) -> tuple[bool, str]:
        target = str(gguf_path.resolve())
        if not gguf_path.exists():
            return False, f"GGUF file not found: {gguf_path.name}"

        # Prefer llama-server.exe subprocess for clean OpenAI API & tool calling
        if self.has_llama_server_binary():
            if self._proc is not None and self._proc.poll() is None and self._loaded_gguf == target:
                return True, "llama-server"
            self.stop()
            cmd = [
                str(self.binary_path()),
                "-m",
                target,
                "--host",
                "127.0.0.1",
                "--port",
                str(self.config.llm.local.server_port),
                "-c",
                str(self.config.llm.local.context_length),
                "-ngl",
                str(self.config.llm.local.gpu_layers),
                "--jinja",
            ]
            self._proc = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            self._loaded_gguf = target
            # Wait briefly for health endpoint
            for _ in range(30):
                await asyncio.sleep(0.5)
                if self._proc.poll() is not None:
                    self._loaded_gguf = ""
                    return False, "llama-server exited unexpectedly"
                probe = await probe_lm_studio(self.base_url, api_key="", timeout=1.0)
                if probe["online"]:
                    return True, "llama-server"
            return False, "Timed out waiting for local llama-server"

        # Fallback: in-process llama-cpp-python
        if self.has_llama_cpp_python():
            if self._inproc_llm is not None and self._inproc_path == target:
                return True, "llama-cpp-python"
            from llama_cpp import Llama

            def _load() -> Any:
                return Llama(
                    model_path=target,
                    n_ctx=self.config.llm.local.context_length,
                    n_gpu_layers=self.config.llm.local.gpu_layers,
                    verbose=False,
                )

            self._inproc_llm = await asyncio.to_thread(_load)
            self._inproc_path = target
            self._loaded_gguf = target
            return True, "llama-cpp-python"

        return (
            False,
            "GGUF file found, but neither bin/llama-server.exe nor llama-cpp-python is installed.",
        )

    async def inproc_chat(self, messages: list[dict[str, Any]]) -> str:
        if self._inproc_llm is None:
            raise RuntimeError("In-process GGUF model is not loaded")

        def _call() -> str:
            res = self._inproc_llm.create_chat_completion(messages=messages, max_tokens=512, temperature=0.6)
            return res["choices"][0]["message"]["content"] or ""

        return await asyncio.to_thread(_call)

    def stop(self) -> None:
        if self._proc is not None:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=3)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
            self._proc = None
        self._inproc_llm = None
        self._inproc_path = ""
        self._loaded_gguf = ""


class LLMRouter:
    def __init__(self, config: HALConfig, event_bus: EventBus) -> None:
        self.config = config
        self.config.llm.hosted.base_url = normalize_openai_base_url(self.config.llm.hosted.base_url)
        self.event_bus = event_bus
        self.local_manager = LocalGGUFServerManager(config)

        self.hosted_online: bool = False
        self.hosted_latency_ms: float | None = None
        self.hosted_models: list[str] = []
        self.hosted_loaded_models: list[str] = []
        self.hosted_vlm_models: list[str] = []
        self.hosted_error: str | None = None
        self.discovered_chat_model: str | None = None
        self.discovered_vision_model: str | None = None
        self.local_gguf_files: list[LocalGGUFInfo] = []
        self.effective_backend: str = "degraded"
        self.last_local_error: str | None = None
        self._probe_task: asyncio.Task[None] | None = None

    def gguf_dir(self) -> Path:
        return self.config.resolve_path(self.config.llm.local.gguf_dir)

    def selected_gguf_path(self) -> Path | None:
        self.local_gguf_files = scan_local_gguf_models(self.gguf_dir())
        if not self.local_gguf_files:
            return None
        pref = self.config.llm.local.selected_gguf
        if pref:
            for f in self.local_gguf_files:
                if f.filename == pref:
                    return Path(f.path)
        return Path(self.local_gguf_files[0].path)

    async def refresh_status(self, emit: bool = True) -> dict[str, Any]:
        prev_online = self.hosted_online
        self.local_gguf_files = scan_local_gguf_models(self.gguf_dir())

        probe = await probe_lm_studio(
            self.config.llm.hosted.base_url,
            api_key=self.config.llm.hosted.api_key,
            timeout=2.5,
        )
        self.hosted_online = bool(probe["online"])
        self.hosted_latency_ms = probe["latency_ms"]
        self.hosted_models = probe["models"]
        self.hosted_loaded_models = probe.get("loaded_models", [])
        self.hosted_vlm_models = probe.get("vlm_models", [])
        self.hosted_error = probe["error"]

        self.discovered_chat_model, self.discovered_vision_model = pick_chat_and_vision_models(
            self.hosted_models,
            preferred_chat=self.config.llm.hosted.chat_model,
            preferred_vision=self.config.llm.hosted.vision_model,
            loaded_models=self.hosted_loaded_models,
            vlm_models=self.hosted_vlm_models,
        )

        # Determine effective backend right now
        route = self.config.llm.route
        has_local_runner = self.local_manager.has_llama_server_binary() or self.local_manager.has_llama_cpp_python()
        has_local_gguf = len(self.local_gguf_files) > 0 and has_local_runner

        if route == "hosted":
            self.effective_backend = "hosted" if (self.hosted_online and self.discovered_chat_model) else "degraded"
        elif route == "local":
            self.effective_backend = "local" if has_local_gguf else "degraded"
        else:  # auto
            if self.hosted_online and self.discovered_chat_model:
                self.effective_backend = "hosted"
            elif has_local_gguf:
                self.effective_backend = "local"
            else:
                self.effective_backend = "degraded"

        status = self.status_snapshot()
        if emit:
            await self.event_bus.emit("llm.status", status)
            if prev_online != self.hosted_online and self.config.llm.degraded.announce_link_changes:
                await self.event_bus.emit(
                    "llm.link_changed",
                    {"hosted_online": self.hosted_online, "effective_backend": self.effective_backend},
                )
        return status

    def status_snapshot(self) -> dict[str, Any]:
        return {
            "route": self.config.llm.route,
            "effective_backend": self.effective_backend,
            "degraded": self.effective_backend == "degraded",
            "hosted_base_url": self.config.llm.hosted.base_url,
            "hosted_online": self.hosted_online,
            "hosted_latency_ms": self.hosted_latency_ms,
            "hosted_models": self.hosted_models,
            "hosted_loaded_models": self.hosted_loaded_models,
            "configured_chat_model": self.config.llm.hosted.chat_model,
            "configured_vision_model": self.config.llm.hosted.vision_model,
            "chat_model": self.discovered_chat_model,
            "vision_model": self.discovered_vision_model,
            "hosted_error": self.hosted_error,
            "gguf_dir": str(self.gguf_dir()),
            "local_gguf_files": [f.to_dict() for f in self.local_gguf_files],
            "selected_local_gguf": self.config.llm.local.selected_gguf
            or (self.local_gguf_files[0].filename if self.local_gguf_files else ""),
            "local_runner_available": self.local_manager.has_llama_server_binary()
            or self.local_manager.has_llama_cpp_python(),
            "local_server_running": self.local_manager.is_running(),
            "last_local_error": self.last_local_error,
        }

    async def set_route(
        self,
        route: Literal["hosted", "local", "auto"] | None = None,
        hosted_base_url: str | None = None,
        hosted_model: str | None = None,
        vision_model: str | None = None,
        local_gguf: str | None = None,
    ) -> dict[str, Any]:
        if route is not None:
            self.config.llm.route = route
        if hosted_base_url is not None and hosted_base_url.strip():
            self.config.llm.hosted.base_url = normalize_openai_base_url(hosted_base_url)
        if hosted_model is not None:
            self.config.llm.hosted.chat_model = hosted_model
        if vision_model is not None:
            self.config.llm.hosted.vision_model = vision_model
        if local_gguf is not None:
            self.config.llm.local.selected_gguf = local_gguf
        return await self.refresh_status(emit=True)

    async def start_background_probe(self) -> None:
        if self._probe_task is not None and not self._probe_task.done():
            return

        async def _loop() -> None:
            while True:
                try:
                    await self.refresh_status(emit=True)
                except Exception:
                    pass
                await asyncio.sleep(max(5, self.config.llm.degraded.health_check_interval_seconds))

        self._probe_task = asyncio.create_task(_loop())

    async def stop(self) -> None:
        if self._probe_task is not None:
            self._probe_task.cancel()
            try:
                await self._probe_task
            except asyncio.CancelledError:
                pass
            self._probe_task = None
        self.local_manager.stop()

    async def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        use_vision: bool = False,
    ) -> LLMResponse:
        route = self.config.llm.route

        # 1. Try Hosted LM Studio when route is "hosted" or "auto"
        if route in ("hosted", "auto"):
            if not self.hosted_online:
                await self.refresh_status(emit=False)
            model = self.discovered_vision_model if use_vision else self.discovered_chat_model
            if self.hosted_online and model:
                try:
                    return await self._call_openai_endpoint(
                        base_url=self.config.llm.hosted.base_url,
                        api_key=self.config.llm.hosted.api_key,
                        model=model,
                        messages=messages,
                        tools=tools,
                        backend_label="hosted",
                    )
                except Exception as exc:
                    self.hosted_online = False
                    self.hosted_error = str(exc)
                    await self.event_bus.emit("llm.status", self.status_snapshot())
                    if route == "hosted":
                        return LLMResponse(text="", backend="degraded", degraded=True)

        # 2. Try Local .gguf folder when route is "local" or "auto" fallback
        if route in ("local", "auto"):
            gguf = self.selected_gguf_path()
            if gguf is not None:
                ok, mode_or_err = await self.local_manager.ensure_loaded(gguf)
                if ok:
                    self.last_local_error = None
                    t0 = time.perf_counter()
                    try:
                        if mode_or_err == "llama-server":
                            return await self._call_openai_endpoint(
                                base_url=self.local_manager.base_url,
                                api_key="",
                                model=gguf.name,
                                messages=messages,
                                tools=tools,
                                backend_label="local",
                            )
                        text = await self.local_manager.inproc_chat(messages)
                        return LLMResponse(
                            text=text.strip(),
                            backend="local",
                            model=gguf.name,
                            latency_ms=round((time.perf_counter() - t0) * 1000.0, 1),
                            degraded=False,
                        )
                    except Exception as exc:
                        self.last_local_error = str(exc)
                else:
                    self.last_local_error = mode_or_err

        # 3. Graceful Degraded Local Systems Only Mode
        self.effective_backend = "degraded"
        await self.event_bus.emit("llm.status", self.status_snapshot())
        return LLMResponse(text="", backend="degraded", degraded=True)

    async def _call_openai_endpoint(
        self,
        base_url: str,
        api_key: str,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        backend_label: str,
    ) -> LLMResponse:
        url = normalize_openai_base_url(base_url).rstrip("/") + "/chat/completions"
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": 0.65,
            "max_tokens": 2048,
        }
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"

        t0 = time.perf_counter()
        async with httpx.AsyncClient(timeout=self.config.llm.hosted.timeout_seconds) as client:
            resp = await client.post(url, headers=headers, json=body)
            # Some LM Studio models do not support tool-calling templates and return HTTP 400
            if resp.status_code == 400 and tools:
                body.pop("tools", None)
                body.pop("tool_choice", None)
                resp = await client.post(url, headers=headers, json=body)
            resp.raise_for_status()
            data = resp.json()

        if isinstance(data, dict) and "error" in data:
            raise RuntimeError(f"LM Studio API error: {data['error']}")

        latency_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        choice = data["choices"][0]["message"]
        text = (choice.get("content") or "").strip()
        parsed_calls: list[LLMToolCall] = []
        for tc in choice.get("tool_calls") or []:
            fn = tc.get("function") or {}
            raw_args = fn.get("arguments", "{}")
            try:
                args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            except Exception:
                args = {}
            parsed_calls.append(
                LLMToolCall(
                    id=tc.get("id", "call_0"),
                    name=fn.get("name", ""),
                    arguments=args,
                )
            )

        self.effective_backend = backend_label
        return LLMResponse(
            text=text,
            tool_calls=parsed_calls,
            backend=backend_label,
            model=model,
            latency_ms=latency_ms,
            degraded=False,
        )
