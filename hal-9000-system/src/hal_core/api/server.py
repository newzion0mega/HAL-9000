"""FastAPI + WebSocket Core Hub for HAL 9000 (127.0.0.1:9000)."""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, File, Form, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from ..agent import HALAgent
from ..config import HALConfig, load_config


class ChatRequest(BaseModel):
    text: str
    include_vision: Literal["screen", "webcam"] | None = None
    speak: bool = True
    client_image_b64: str | None = None


class ClientTelemetryRequest(BaseModel):
    client_id: str = "rest-client"
    data: dict[str, Any]


class ChatSessionRequest(BaseModel):
    title: str = "New Chat"


class ModeRequest(BaseModel):
    mode: Literal["standard", "max_fidelity", "story_arc"]
    story_stage: Literal["normal", "conflict", "regression"] | None = None
    announce: bool = True


class LLMRouteRequest(BaseModel):
    route: Literal["hosted", "local", "auto"] | None = None
    hosted_base_url: str | None = None
    hosted_model: str | None = None
    vision_model: str | None = None
    local_gguf: str | None = None


class MemoryCreateRequest(BaseModel):
    content: str
    category: str = "fact"
    importance: float = 0.7
    tags: list[str] = []


class MemoryUpdateRequest(BaseModel):
    content: str | None = None
    category: str | None = None
    importance: float | None = None
    tags: list[str] | None = None


class ProfileUpdateRequest(BaseModel):
    user_name: str


class VisionToggleRequest(BaseModel):
    enabled: bool


class ConfirmRequest(BaseModel):
    approved: bool


class ChessMoveRequest(BaseModel):
    action: Literal["new", "film_1968", "move", "status"] = "move"
    move: str = ""


class TimerCreateRequest(BaseModel):
    seconds: int
    label: str = "Timer"
    kind: Literal["timer", "reminder", "alarm"] = "timer"


def create_app(config: HALConfig | None = None, config_path: Path | None = None) -> FastAPI:
    cfg = config or load_config(path=config_path)
    agent = HALAgent(cfg, config_path=config_path)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        await agent.start()
        yield
        await agent.stop()

    app = FastAPI(title="HAL 9000 Core Hub", version="1.0.0", lifespan=lifespan)
    app.state.hal = agent

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # --- Core State & Chat ---

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        return {"status": "operational", "designation": "HAL 9000", "user": agent.user_name}

    @app.get("/api/state")
    async def state_snapshot() -> dict[str, Any]:
        return agent.snapshot()

    @app.post("/api/boot")
    async def boot() -> dict[str, Any]:
        return await agent.boot_greeting()

    @app.post("/api/chat")
    async def chat(req: ChatRequest) -> dict[str, Any]:
        return await agent.handle_user_input(
            req.text,
            include_vision=req.include_vision,
            speak=req.speak,
            client_image_b64=req.client_image_b64,
        )

    # --- Multiple Saved Chat Sessions ---

    @app.get("/api/chats")
    async def list_chats() -> dict[str, Any]:
        return {
            "active_session_id": agent.active_session_id,
            "sessions": agent.memory.list_sessions(),
        }

    @app.post("/api/chats")
    async def create_chat(req: ChatSessionRequest | None = None) -> dict[str, Any]:
        title = req.title if req else "New Chat"
        return await agent.create_new_chat(title=title)

    @app.post("/api/chats/{session_id}/select")
    async def select_chat(session_id: str) -> dict[str, Any]:
        res = await agent.switch_chat(session_id)
        if res is None:
            raise HTTPException(status_code=404, detail="Chat session not found")
        return res

    @app.put("/api/chats/{session_id}")
    async def rename_chat(session_id: str, req: ChatSessionRequest) -> dict[str, Any]:
        res = await agent.rename_chat(session_id, req.title)
        if res is None:
            raise HTTPException(status_code=404, detail="Chat session not found")
        return res

    @app.delete("/api/chats/{session_id}")
    async def delete_chat(session_id: str) -> dict[str, Any]:
        return await agent.delete_chat(session_id)

    @app.post("/api/share-screenshot")
    async def share_screenshot(
        screenshot: UploadFile | None = File(default=None),
        text: str = Form(default=""),
    ) -> RedirectResponse:
        """PWA Android Share Target: share any screenshot directly to HAL 9000."""
        if screenshot is not None:
            import base64

            raw = await screenshot.read()
            if raw:
                b64 = base64.b64encode(raw).decode("ascii")
                prompt = text.strip() or "HAL, look at this screenshot I just shared from my phone and tell me what you see."
                asyncio.create_task(
                    agent.handle_user_input(
                        prompt,
                        include_vision="screen",
                        speak=True,
                        client_image_b64=b64,
                    )
                )
        return RedirectResponse(url="/?shared=1", status_code=303)

    @app.post("/api/device-telemetry")
    async def post_device_telemetry(req: ClientTelemetryRequest) -> dict[str, Any]:
        agent.clients.update(req.client_id, req.data)
        summary = agent.clients.summary()
        await agent.event_bus.emit("client.devices", summary)
        return {"ok": True, "summary": summary}

    @app.get("/api/device-telemetry")
    async def get_device_telemetry() -> dict[str, Any]:
        return agent.clients.summary()

    # --- Personality Modes & Safety Override ---

    @app.post("/api/mode")
    async def set_mode(req: ModeRequest) -> dict[str, Any]:
        return await agent.set_mode(req.mode, story_stage=req.story_stage, announce=req.announce)

    @app.post("/api/safety/stand-down")
    async def stand_down() -> dict[str, Any]:
        return await agent.trigger_stand_down()

    @app.post("/api/voice/daisy")
    async def daisy() -> dict[str, Any]:
        return await agent.play_daisy_bell()

    @app.post("/api/voice/transcribe")
    async def transcribe(
        file: UploadFile = File(...),
        transcribe_only: bool = Form(default=False),
    ) -> dict[str, Any]:
        data = await file.read()
        fname = (file.filename or "").lower()
        if fname.endswith(".mp4") or fname.endswith(".m4a"):
            suffix = ".mp4"
        elif fname.endswith(".ogg"):
            suffix = ".ogg"
        elif fname.endswith(".wav"):
            suffix = ".wav"
        else:
            suffix = ".webm"
        text = await agent.stt.transcribe_audio_bytes(data, suffix=suffix)
        if not text:
            return {"ok": False, "transcript": "", "error": agent.stt.status.get("error") or ""}
        if transcribe_only:
            return {"ok": True, "transcript": text}
        reply = await agent.handle_user_input(text, speak=True)
        return {"ok": True, "transcript": text, "reply": reply}

    # --- LLM Routing (Hosted LM Studio / Local .gguf / Auto) ---

    @app.get("/api/llm")
    async def get_llm() -> dict[str, Any]:
        return await agent.llm.refresh_status(emit=True)

    @app.post("/api/llm")
    async def set_llm(req: LLMRouteRequest) -> dict[str, Any]:
        st = await agent.llm.set_route(
            route=req.route,
            hosted_base_url=req.hosted_base_url,
            hosted_model=req.hosted_model,
            vision_model=req.vision_model,
            local_gguf=req.local_gguf,
        )
        agent.persist_config()
        return st

    # --- Privacy-First Vision ---

    @app.get("/api/vision")
    async def get_vision() -> dict[str, Any]:
        return agent.vision.status()

    @app.post("/api/vision/toggle")
    async def toggle_vision(req: VisionToggleRequest) -> dict[str, Any]:
        return await agent.toggle_camera(enabled=req.enabled)

    @app.post("/api/vision/enroll")
    async def enroll_vision() -> dict[str, Any]:
        return await agent.vision.enroll_face(agent.user_name)

    # --- Interactive MEM Console Screen (Memory CRUD + Profile) ---

    @app.get("/api/memories")
    async def list_memories(q: str = "", category: str | None = None) -> dict[str, Any]:
        if q.strip():
            items = agent.memory.search_memories(q.strip(), limit=50, min_score=0.01)
        else:
            items = agent.memory.list_memories(category=category, limit=200)
        return {"items": [m.to_dict() for m in items], "stats": agent.memory.stats()}

    @app.post("/api/memories")
    async def create_memory(req: MemoryCreateRequest) -> dict[str, Any]:
        rec = agent.memory.add_memory(req.content, category=req.category, importance=req.importance, tags=req.tags)
        return {"ok": True, "item": rec.to_dict(), "stats": agent.memory.stats()}

    @app.put("/api/memories/{mem_id}")
    async def update_memory(mem_id: str, req: MemoryUpdateRequest) -> dict[str, Any]:
        rec = agent.memory.update_memory(
            mem_id,
            content=req.content,
            category=req.category,
            importance=req.importance,
            tags=req.tags,
        )
        if rec is None:
            raise HTTPException(status_code=404, detail="Memory block not found")
        return {"ok": True, "item": rec.to_dict()}

    @app.delete("/api/memories/{mem_id}")
    async def delete_memory(mem_id: str) -> dict[str, Any]:
        ok = agent.memory.delete_memory(mem_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Memory block not found")
        return {"ok": True, "stats": agent.memory.stats()}

    @app.post("/api/profile")
    async def update_profile(req: ProfileUpdateRequest) -> dict[str, Any]:
        name = req.user_name.strip() or "Operator"
        agent.memory.set_profile_value("user_name", name)
        agent.config.user.name = name
        agent.persist_config()
        return {"ok": True, "user_name": name}

    # --- Timers, Chess & Tool Confirmations ---

    @app.get("/api/timers")
    async def get_timers() -> dict[str, Any]:
        return {"timers": agent.timers.list_active()}

    @app.post("/api/timers")
    async def create_timer(req: TimerCreateRequest) -> dict[str, Any]:
        t = agent.timers.set_timer(req.seconds, label=req.label, kind=req.kind)
        return {"ok": True, "timer": t}

    @app.delete("/api/timers/{timer_id}")
    async def delete_timer(timer_id: str) -> dict[str, Any]:
        return {"ok": agent.timers.cancel_timer(timer_id)}

    @app.get("/api/chess")
    async def get_chess() -> dict[str, Any]:
        return agent.chess.state()

    @app.post("/api/chess")
    async def post_chess(req: ChessMoveRequest) -> dict[str, Any]:
        res = await agent.tools.execute("chess_action", {"action": req.action, "move": req.move})
        if res.get("commentary"):
            await agent.speak_text(res["commentary"])
        return res

    @app.post("/api/confirm/{request_id}")
    async def confirm_tool(request_id: str, req: ConfirmRequest) -> dict[str, Any]:
        ok = await agent.permissions.resolve_confirmation(request_id, req.approved)
        if not ok:
            raise HTTPException(status_code=404, detail="Pending confirmation not found or expired")
        return {"ok": True, "approved": req.approved}

    # --- WebSocket Hub ---

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket) -> None:
        await ws.accept()
        queue = agent.event_bus.subscribe_queue()
        ws_client_id = f"ws-{id(ws)}"

        # Send immediate initial state snapshot
        await ws.send_json({"type": "state.snapshot", "payload": agent.snapshot()})

        async def _writer() -> None:
            try:
                while True:
                    ev = await queue.get()
                    await ws.send_json(ev.to_dict())
            except Exception:
                return

        writer_task = asyncio.create_task(_writer())
        try:
            while True:
                msg = await ws.receive_json()
                mtype = msg.get("type", "")
                payload = msg.get("payload") or {}
                if mtype == "chat.send":
                    asyncio.create_task(
                        agent.handle_user_input(
                            str(payload.get("text", "")),
                            include_vision=payload.get("include_vision"),
                            speak=bool(payload.get("speak", True)),
                            client_image_b64=payload.get("client_image_b64"),
                        )
                    )
                elif mtype == "chat.new":
                    asyncio.create_task(agent.create_new_chat(str(payload.get("title") or "New Chat")))
                elif mtype == "chat.select":
                    asyncio.create_task(agent.switch_chat(str(payload.get("session_id") or "")))
                elif mtype == "client.telemetry":
                    cid = str(payload.get("client_id") or ws_client_id)
                    ws_client_id = cid
                    agent.clients.update(cid, payload)
                elif mtype == "mode.set":
                    asyncio.create_task(
                        agent.set_mode(
                            payload.get("mode", "standard"),
                            story_stage=payload.get("story_stage"),
                            announce=bool(payload.get("announce", True)),
                        )
                    )
                elif mtype == "safety.stand_down":
                    asyncio.create_task(agent.trigger_stand_down())
                elif mtype == "llm.set_route":
                    async def _apply_route(p: dict[str, Any] = payload) -> None:
                        await agent.llm.set_route(
                            route=p.get("route"),
                            hosted_base_url=p.get("hosted_base_url"),
                            hosted_model=p.get("hosted_model"),
                            vision_model=p.get("vision_model"),
                            local_gguf=p.get("local_gguf"),
                        )
                        agent.persist_config()

                    asyncio.create_task(_apply_route())
                elif mtype == "vision.set_enabled":
                    asyncio.create_task(agent.toggle_camera(enabled=bool(payload.get("enabled", False))))
                elif mtype == "tool.confirm_response":
                    await agent.permissions.resolve_confirmation(
                        str(payload.get("request_id", "")),
                        bool(payload.get("approved", False)),
                    )
        except WebSocketDisconnect:
            pass
        finally:
            writer_task.cancel()
            agent.event_bus.unsubscribe_queue(queue)
            agent.clients.remove(ws_client_id)

    # Mount portable offline fonts & built UI if present
    fonts_dir = cfg.resolve_path("assets/fonts")
    if fonts_dir.exists():
        app.mount("/fonts", StaticFiles(directory=str(fonts_dir)), name="fonts")

    ui_dist = cfg.resolve_path("src/ui/dist")
    if ui_dist.exists():
        app.mount("/", StaticFiles(directory=str(ui_dist), html=True), name="ui")

    return app
