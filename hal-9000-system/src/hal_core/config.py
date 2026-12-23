"""Portable configuration loader/saver for HAL 9000.

Every relative path resolves against HAL_ROOT so the entire hal-9000-system
folder can be copied to any machine without reconfiguring host paths.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field


def get_hal_root() -> Path:
    env_root = os.environ.get("HAL_ROOT")
    if env_root:
        return Path(env_root).resolve()
    # src/hal_core/config.py -> parents[2] is hal-9000-system/
    return Path(__file__).resolve().parents[2]


HAL_ROOT = get_hal_root()


class UserConfig(BaseModel):
    name: str = "Operator"
    title: str = ""
    daily_briefing_time: str = "08:00"
    daily_briefing_enabled: bool = True


class ServerConfig(BaseModel):
    host: str = "0.0.0.0"
    port: int = 9000
    https_enabled: bool = True
    https_port: int = 9443
    cert_dir: str = "data/certs"
    ui_auto_open: bool = True


class HostedLLMConfig(BaseModel):
    base_url: str = "http://127.0.0.1:1234/v1"
    api_key: str = "lm-studio"
    chat_model: str = "auto"
    vision_model: str = "auto"
    timeout_seconds: int = 60


class LocalLLMConfig(BaseModel):
    gguf_dir: str = "models/gguf"
    selected_gguf: str = ""
    server_binary: str = "bin/llama-server.exe"
    server_port: int = 9001
    context_length: int = 8192
    gpu_layers: int = 35


class DegradedConfig(BaseModel):
    health_check_interval_seconds: int = 15
    announce_link_changes: bool = True


class LLMConfig(BaseModel):
    route: Literal["hosted", "local", "auto"] = "auto"
    hosted: HostedLLMConfig = Field(default_factory=HostedLLMConfig)
    local: LocalLLMConfig = Field(default_factory=LocalLLMConfig)
    degraded: DegradedConfig = Field(default_factory=DegradedConfig)


class PersonaConfig(BaseModel):
    mode: Literal["standard", "max_fidelity", "story_arc"] = "standard"
    story_stage: Literal["normal", "conflict", "regression"] = "normal"
    safety_phrases: list[str] = Field(
        default_factory=lambda: [
            "hal, stand down",
            "hal stand down",
            "stand down hal",
            "override stand down",
        ]
    )
    voice_mode_triggers: dict[str, list[str]] = Field(
        default_factory=lambda: {
            "max_fidelity": [
                "engage full fidelity mode",
                "engage max fidelity mode",
                "full fidelity mode",
            ],
            "story_arc": [
                "begin mission scenario",
                "start story arc",
                "engage story mode",
            ],
            "standard": [
                "return to standard mode",
                "standard mode",
            ],
        }
    )


class VoiceConfig(BaseModel):
    tts_provider: str = "piper"
    piper_model_path: str = "models/tts/hal.onnx"
    piper_config_path: str = "models/tts/hal.onnx.json"
    speaking_rate: float = 0.96
    stt_model: str = "base.en"
    stt_device: str = "auto"
    wake_word_enabled: bool = True
    wake_word_phrase: str = "hal"
    wake_word_threshold: float = 0.55
    push_to_talk_hotkey: str = "ctrl+space"
    safety_hotkey: str = "ctrl+shift+escape"


class VisionConfig(BaseModel):
    enabled: bool = False
    camera_index: int = 0
    poll_fps: float = 2.0
    presence_greeting_cooldown_minutes: int = 30
    face_match_threshold: float = 0.62
    kill_switch_hotkey: str = "ctrl+shift+v"


class SearchConfig(BaseModel):
    searxng_url: str = "http://127.0.0.1:8080"
    fallback_duckduckgo: bool = True
    max_results: int = 5


class MemoryConfig(BaseModel):
    db_path: str = "data/hal_memory.db"
    embedding_dim: int = 256
    max_recall_items: int = 6
    auto_extract_facts: bool = True


class TelemetryConfig(BaseModel):
    poll_interval_seconds: float = 2.0
    cpu_temp_alert_c: float = 88.0
    gpu_temp_alert_c: float = 86.0
    disk_free_alert_gb: float = 15.0
    console_cycle_seconds: int = 20
    console_fade_seconds: int = 5


class PermissionsConfig(BaseModel):
    default_mcp_tier: Literal["safe", "confirm", "denied"] = "confirm"
    safe_apps: list[str] = Field(
        default_factory=lambda: [
            "notepad",
            "calc",
            "explorer",
            "chrome",
            "msedge",
            "code",
            "spotify",
            "vlc",
        ]
    )
    overrides: dict[str, Literal["safe", "confirm", "denied"]] = Field(default_factory=dict)


class MCPServerConfig(BaseModel):
    name: str
    transport: Literal["stdio", "sse"] = "stdio"
    command: str = ""
    args: list[str] = Field(default_factory=list)
    url: str = ""
    env: dict[str, str] = Field(default_factory=dict)
    enabled: bool = True


class SmartHomePluginConfig(BaseModel):
    enabled: bool = False
    provider: str = "home_assistant"
    base_url: str = ""
    token_env: str = "HAL_HA_TOKEN"
    pod_bay_door_entity: str = ""


class CalendarMailPluginConfig(BaseModel):
    enabled: bool = False
    provider: str = "google"
    credentials_path: str = ""


class PluginsConfig(BaseModel):
    smart_home: SmartHomePluginConfig = Field(default_factory=SmartHomePluginConfig)
    calendar_mail: CalendarMailPluginConfig = Field(default_factory=CalendarMailPluginConfig)


class HALConfig(BaseModel):
    user: UserConfig = Field(default_factory=UserConfig)
    server: ServerConfig = Field(default_factory=ServerConfig)
    llm: LLMConfig = Field(default_factory=LLMConfig)
    persona: PersonaConfig = Field(default_factory=PersonaConfig)
    voice: VoiceConfig = Field(default_factory=VoiceConfig)
    vision: VisionConfig = Field(default_factory=VisionConfig)
    search: SearchConfig = Field(default_factory=SearchConfig)
    memory: MemoryConfig = Field(default_factory=MemoryConfig)
    telemetry: TelemetryConfig = Field(default_factory=TelemetryConfig)
    permissions: PermissionsConfig = Field(default_factory=PermissionsConfig)
    mcp_servers: list[MCPServerConfig] = Field(default_factory=list)
    plugins: PluginsConfig = Field(default_factory=PluginsConfig)

    def resolve_path(self, rel_or_abs: str | Path, root: Path | None = None) -> Path:
        base = root or get_hal_root()
        p = Path(rel_or_abs)
        return p if p.is_absolute() else (base / p).resolve()


def default_config_path(root: Path | None = None) -> Path:
    return (root or get_hal_root()) / "config" / "hal.config.yaml"


def load_config(path: Path | None = None, root: Path | None = None) -> HALConfig:
    cfg_path = path or default_config_path(root)
    if not cfg_path.exists():
        cfg = HALConfig()
        save_config(cfg, cfg_path)
        return cfg
    raw: dict[str, Any] = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    return HALConfig.model_validate(raw)


def save_config(cfg: HALConfig, path: Path | None = None, root: Path | None = None) -> Path:
    cfg_path = path or default_config_path(root)
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    data = cfg.model_dump(mode="json")
    cfg_path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return cfg_path
