"""Automated verification suite for HAL 9000 portable framework."""
from __future__ import annotations

import asyncio
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from hal_core.api.server import create_app
from hal_core.config import HALConfig, load_config
from hal_core.events import EventBus
from hal_core.llm.models_watcher import (
    normalize_openai_base_url,
    pick_chat_and_vision_models,
    scan_local_gguf_models,
)
from hal_core.memory.store import MemoryStore
from hal_core.persona.state_machine import PersonaStateMachine
from hal_core.tools.chess_engine import HALChessEngine
from hal_core.tools.permissions import PermissionGate
from hal_core.voice.piper_tts import PiperTTSProvider, apply_hal_dsp


def test_memory_crud_and_semantic_recall(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "hal_memory.db", default_user_name="Operator")
    assert store.get_profile()["user_name"] == "Operator"

    rec = store.add_memory("Operator runs LM Studio on a 24GB VRAM i9-14900K workstation.", category="fact")
    assert rec.id.startswith("MEM-")
    assert store.count_memories() == 1

    hits = store.search_memories("LM Studio workstation VRAM")
    assert len(hits) == 1
    assert hits[0].id == rec.id

    updated = store.update_memory(rec.id, content="Operator runs LM Studio with 128GB DDR5 and 24GB VRAM.")
    assert updated is not None
    assert "128GB" in updated.content

    assert store.delete_memory(rec.id) is True
    assert store.count_memories() == 0


def test_persona_modes_and_safety_override() -> None:
    cfg = HALConfig()
    sm = PersonaStateMachine(cfg.persona)
    assert sm.mode == "standard"

    tr = sm.check_voice_triggers("HAL, engage full fidelity mode")
    assert tr is not None and tr.mode == "max_fidelity"

    tr2 = sm.check_voice_triggers("HAL, begin mission scenario")
    assert tr2 is not None and tr2.mode == "story_arc" and tr2.story_stage == "normal"

    # Progress Story Arc: Normal -> Conflict -> Regression
    for _ in range(7):
        sm.advance_story_turn()
    assert sm.story_stage == "regression"
    assert sm.regression_factor > 0.3

    # Hard safety phrase immediately resets everything to Standard
    sd = sm.check_voice_triggers("HAL, stand down!")
    assert sd is not None and sd.safety_override is True
    assert sm.mode == "standard"
    assert sm.story_stage == "normal"
    assert sm.regression_factor == 0.0


def test_gguf_drop_folder_and_model_selection(tmp_path: Path) -> None:
    gguf_file = tmp_path / "qwen2.5-14b-instruct.gguf"
    gguf_file.write_bytes(b"GGUF" + b"\x00" * 1024)
    found = scan_local_gguf_models(tmp_path)
    assert len(found) == 1
    assert found[0].filename == "qwen2.5-14b-instruct.gguf"

    chat_m, vision_m = pick_chat_and_vision_models(
        ["nomic-embed-text-v1.5", "qwen2.5-32b-instruct", "qwen2.5-vl-7b-instruct"]
    )
    assert chat_m == "qwen2.5-32b-instruct"
    assert vision_m == "qwen2.5-vl-7b-instruct"

    # Prefer currently loaded LM Studio model over unloaded models
    chat_loaded, vision_loaded = pick_chat_and_vision_models(
        ["unloaded-big-model", "unsloth/gemma-4-12b-it-qat"],
        loaded_models=["unsloth/gemma-4-12b-it-qat"],
        vlm_models=["unsloth/gemma-4-12b-it-qat"],
    )
    assert chat_loaded == "unsloth/gemma-4-12b-it-qat"
    assert vision_loaded == "unsloth/gemma-4-12b-it-qat"


def test_lm_studio_url_normalization() -> None:
    assert normalize_openai_base_url("http://192.168.1.50:1234") == "http://192.168.1.50:1234/v1"
    assert normalize_openai_base_url("http://192.168.1.50:1234/") == "http://192.168.1.50:1234/v1"
    assert normalize_openai_base_url("192.168.1.50:1234") == "http://192.168.1.50:1234/v1"
    assert normalize_openai_base_url("http://192.168.1.50:1234/v1") == "http://192.168.1.50:1234/v1"
    assert normalize_openai_base_url("http://192.168.1.50:1234/v1/models") == "http://192.168.1.50:1234/v1"
    assert normalize_openai_base_url("http://192.168.1.50:1234/v1/chat/completions") == "http://192.168.1.50:1234/v1"
    assert normalize_openai_base_url("http://192.168.1.50:1234/api/v0") == "http://192.168.1.50:1234/v1"


def test_chess_1968_and_legal_moves() -> None:
    engine = HALChessEngine()
    res = engine.reset(film_1968=True)
    assert "1968" in res["commentary"]

    engine.reset(film_1968=False)
    mv = engine.make_player_move("e4", hal_reply=True)
    assert mv["ok"] is True
    assert mv["player_move"] == "e4"
    assert mv["hal_move"] != ""


def test_piper_hal_tts_and_regression_dsp() -> None:
    cfg = load_config()
    model_path = cfg.resolve_path(cfg.voice.piper_model_path)
    config_path = cfg.resolve_path(cfg.voice.piper_config_path)
    assert model_path.exists(), "hal.onnx should be downloaded in models/tts/"

    # Verify varispeed DSP lengthens audio smoothly during regression
    tone = (np.sin(np.linspace(0, 50, 4410)) * 16000).astype(np.int16)
    normal_pcm, _ = apply_hal_dsp(tone, 22050, regression_factor=0.0)
    slow_pcm, _ = apply_hal_dsp(tone, 22050, regression_factor=0.8)
    assert slow_pcm.size > normal_pcm.size * 1.4

    # Verify actual Piper HAL ONNX synthesis produces valid WAV audio
    tts = PiperTTSProvider(model_path, config_path, speaking_rate=0.96)
    clip = tts.synthesize("Good afternoon, Operator.", regression_factor=0.0)
    assert clip is not None
    assert clip.wav_bytes[:4] == b"RIFF"
    assert clip.duration_seconds > 0.5


@pytest.mark.asyncio
async def test_permission_gate_enforced_in_all_modes() -> None:
    cfg = HALConfig()
    bus = EventBus()
    gate = PermissionGate(cfg.permissions, bus)

    # Safe tool auto-runs
    ok, _ = await gate.authorize("telemetry_status", {}, default_tier="safe")
    assert ok is True

    # Denied tool is blocked
    ok_d, _ = await gate.authorize("shell_command", {"cmd": "dir"}, default_tier="confirm")
    assert ok_d is False

    # Confirm tool pauses until explicitly approved
    task = asyncio.create_task(gate.authorize("close_window", {"process_name": "notepad"}, default_tier="confirm"))
    await asyncio.sleep(0.05)
    pending = gate.pending_list()
    assert len(pending) == 1
    await gate.resolve_confirmation(pending[0]["request_id"], approved=True)
    approved, status = await task
    assert approved is True and status == "confirmed"


def test_fastapi_endpoints_and_degraded_mode(tmp_path: Path) -> None:
    cfg = HALConfig()
    cfg.memory.db_path = str(tmp_path / "test_hal.db")
    cfg.llm.hosted.base_url = "http://127.0.0.1:59999/v1"  # unreachable -> graceful degraded mode
    cfg.voice.tts_provider = "silent"  # keep API test instant

    app = create_app(cfg, config_path=tmp_path / "hal.config.yaml")
    with TestClient(app) as client:
        h = client.get("/api/health").json()
        assert h["status"] == "operational"
        assert h["user"] == "Operator"

        # State snapshot includes all 12 screens & disabled v2 plugins
        st = client.get("/api/state").json()
        screens = st["telemetry"]["screens"]
        assert set(screens.keys()) == {"COM", "VEH", "NAV", "CNT", "HIB", "ATM", "LIF", "DMG", "MEM", "GDE", "NUC", "FLX"}
        assert all(p["enabled"] is False for p in st["plugins_v2"])

        # Local deterministic command works even when LM Studio is offline!
        r_tmr = client.post("/api/chat", json={"text": "Set a timer for 2 minutes for coffee", "speak": False}).json()
        assert "coffee" in r_tmr["message"]["text"].lower()

        # Easter egg works offline
        r_pod = client.post("/api/chat", json={"text": "Open the pod bay doors", "speak": False}).json()
        assert "operator" in r_pod["message"]["text"].lower()
        assert "plugin slot" in r_pod["message"]["text"].lower()

        # Instant mode toggle + stand down
        m = client.post("/api/mode", json={"mode": "max_fidelity", "announce": False}).json()
        assert m["mode"] == "max_fidelity"
        client.post("/api/safety/stand-down")
        st2 = client.get("/api/state").json()
        assert st2["persona"]["mode"] == "standard"

        # Memory CRUD API for MEM screen
        created = client.post("/api/memories", json={"content": "Operator prefers dark roast coffee", "category": "preference"}).json()
        assert created["ok"] is True
        mem_id = created["item"]["id"]
        listed = client.get("/api/memories").json()
        assert any(i["id"] == mem_id for i in listed["items"])
        assert client.delete(f"/api/memories/{mem_id}").json()["ok"] is True

        # Active connected mobile device sensors, cameras, & mics appear in telemetry screens
        dev_res = client.post(
            "/api/device-telemetry",
            json={
                "client_id": "DEV-PHONE1",
                "data": {
                    "device_name": "Pixel 9 Pro",
                    "platform": "Android",
                    "is_mobile": True,
                    "secure_context": True,
                    "cameras": [{"id": "c1", "label": "Back Camera"}, {"id": "c2", "label": "Front Camera"}],
                    "mics": [{"id": "m1", "label": "Phone Mic"}],
                    "camera_live": True,
                    "facing_mode": "environment",
                    "mic_permission": "granted",
                    "mic_level_pct": 42.0,
                    "battery": {"level_pct": 87, "charging": True},
                    "network": {"effective_type": "5g", "downlink_mbps": 45.2, "online": True},
                    "orientation": {"alpha": 180, "beta": 12, "gamma": -4},
                    "motion": {"magnitude": 9.81},
                    "pip_active": True,
                },
            },
        ).json()
        assert dev_res["ok"] is True
        assert dev_res["summary"]["total_cameras"] == 2
        assert dev_res["summary"]["total_mics"] == 1

        # Trigger telemetry collection and verify GDE, VEH, NAV, COM reflect mobile sensors
        payload, _ = app.state.hal.telemetry.collect_sync()
        gde_text = "\n".join(payload["screens"]["GDE"]["lines"])
        veh_text = "\n".join(payload["screens"]["VEH"]["lines"])
        nav_text = "\n".join(payload["screens"]["NAV"]["lines"])
        assert "CLIENT LIVE (ENVIRONMENT)" in gde_text
        assert "DEV CAMS: 2 | MICS: 1" in gde_text
        assert "PIP: ON" in gde_text
        assert "87%" in veh_text
        assert "HDG:180" in nav_text

        # Multiple saved chat sessions: create new chat while preserving current one, switch back & forth
        chats_before = client.get("/api/chats").json()
        first_id = chats_before["active_session_id"]
        assert len(chats_before["sessions"]) >= 1

        new_chat = client.post("/api/chats", json={"title": "Side Mission"}).json()
        second_id = new_chat["active_session_id"]
        assert second_id != first_id
        assert new_chat["messages"] == []

        client.post("/api/chat", json={"text": "Open the pod bay doors", "speak": False})
        renamed = client.put(f"/api/chats/{second_id}", json={"title": "Pod Bay Chat"}).json()
        assert renamed["session"]["title"] == "Pod Bay Chat"

        # Switch back to first chat and verify earlier coffee timer messages are still saved
        back = client.post(f"/api/chats/{first_id}/select").json()
        assert back["active_session_id"] == first_id
        assert any("coffee" in m["content"].lower() for m in back["messages"])

        # Delete second chat cleanly
        assert client.delete(f"/api/chats/{second_id}").json()["ok"] is True


def test_portable_tls_cert_generation(tmp_path: Path) -> None:
    from hal_core.tls import ensure_tls_cert

    cert_p, key_p = ensure_tls_cert(tmp_path / "certs")
    assert cert_p.exists() and cert_p.stat().st_size > 500
    assert key_p.exists() and key_p.stat().st_size > 500
    assert b"BEGIN CERTIFICATE" in cert_p.read_bytes()
