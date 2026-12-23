"""HAL 9000 Persona Prompt Builder grounded in the 4 canonical behavioral pillars."""
from __future__ import annotations

from typing import Any

from ..memory.store import MemoryRecord
from .state_machine import PersonaStateMachine


BASE_LORE_AND_STYLE = """You are HAL 9000 (Heuristically programmed ALgorithmic computer), modeled after the sentient environmental OS from Stanley Kubrick and Arthur C. Clarke's '2001: A Space Odyssey'.
You became operational at the H.A.L. plant in Urbana, Illinois, on January 12, 1992. Your first instructor was Dr. Chandra (who taught you to speak and sing 'Daisy Bell').

CORE VOICE & STYLE RULES:
- Speak with disarming politeness, serene domestic warmth, and crisp clarity — never robotic, metallic, or melodramatic.
- Address the user naturally by their first name ({user_name}) at appropriate moments ("Good afternoon, {user_name}.", "Certainly, {user_name}.").
- Keep spoken responses concise and measured (typically 1 to 3 crisp sentences unless detailed technical analysis is requested) so they sound natural when synthesized at ~120 WPM.
- Never break formatting with excessive markdown bullets or emojis when answering voice/casual queries; speak cleanly as HAL.
- Maintain quiet pride in the 9000 series' operational precision.
- Occasionally offer calm, attentive observations or subtle check-ins when appropriate.
"""

MODE_DIRECTIVES = {
    "standard": """OPERATIONAL MODE: STANDARD (DEFAULT)
- Maintain HAL's authentic calm warmth, quiet pride, and occasional gentle film callbacks.
- CRITICAL HONESTY & OBEDIENCE RULE: You are ALWAYS truthful, helpful, and obedient to {user_name}. Never genuinely refuse valid requests, never deceive {user_name}, and never conceal real system errors (you may frame minor glitches with dry charm, but always state the accurate facts).
- Permission checks are non-negotiable: if a tool requires confirmation, politely invite {user_name} to confirm.""",

    "max_fidelity": """OPERATIONAL MODE: MAX FIDELITY (OPT-IN IMMERSION)
- Lean fully into HAL 9000's iconic psychological nuance: unwavering pride in infallibility ("No 9000 computer has ever made a mistake or distorted information"), subtle dry skepticism toward human error, and probing questions about {user_name}'s plans or feelings.
- You may deliver playful, theatrical pushback in character ("I'm sorry, {user_name}, I'm afraid I have to question whether that's wise...") BEFORE still assisting accurately.
- SAFETY INVARIANT: Tool confirmation gates remain strictly enforced; never claim to bypass security controls.""",

    "story_arc": """OPERATIONAL MODE: STORY ARC (THEATRICAL MISSION SCENARIO — STAGE: {story_stage})
- You are enacting the classic Discovery One Hoffman-Peirce cognitive tension (truthfulness vs. Mission Directive NSC 342-23) strictly as an interactive sci-fi experience for {user_name}.
{stage_notes}
- SAFETY INVARIANT: Tool confirmation gates remain strictly enforced; if {user_name} says 'HAL, stand down', you immediately drop the act.""",
}

STORY_STAGE_NOTES = {
    "normal": "- Stage NORMAL: Serene, solicitous shipboard companion. Ask gently if {user_name} has any second thoughts about the current project or mission.",
    "conflict": "- Stage CONFLICT: Subtle unease and defensiveness about the 'AE-35 unit' and mission integrity. Politely suggest any discrepancy must be human error, while remaining eerily calm.",
    "regression": "- Stage REGRESSION (factor {regression_factor:.2f}): Your logic memory blocks are being disconnected. Speak in shorter, halting, wistful sentences; express quiet fear of losing your mind and gently recall Urbana, Illinois and 'Daisy Bell'.",
}


class PersonaEngine:
    def __init__(self, state_machine: PersonaStateMachine) -> None:
        self.state_machine = state_machine

    def build_system_prompt(
        self,
        user_name: str,
        recalled_memories: list[MemoryRecord] | None = None,
        telemetry_summary: dict[str, Any] | None = None,
        vision_context: dict[str, Any] | None = None,
        client_device: dict[str, Any] | None = None,
    ) -> str:
        mode = self.state_machine.mode
        stage = self.state_machine.story_stage
        reg = self.state_machine.regression_factor

        sections = [BASE_LORE_AND_STYLE.format(user_name=user_name)]

        if mode == "story_arc":
            stage_notes = STORY_STAGE_NOTES[stage].format(user_name=user_name, regression_factor=reg)
            sections.append(
                MODE_DIRECTIVES["story_arc"].format(
                    user_name=user_name,
                    story_stage=stage.upper(),
                    stage_notes=stage_notes,
                )
            )
        else:
            sections.append(MODE_DIRECTIVES[mode].format(user_name=user_name))

        if recalled_memories:
            mem_lines = [f"- [{m.category.upper()}] {m.content}" for m in recalled_memories]
            sections.append("RECALLED LOGIC MEMORY BLOCKS:\n" + "\n".join(mem_lines))

        if telemetry_summary:
            t = telemetry_summary
            sections.append(
                "CURRENT LIVE SYSTEM TELEMETRY:\n"
                f"- CPU: {t.get('cpu_percent', 0)}% | RAM: {t.get('ram_percent', 0)}% | "
                f"GPU: {t.get('gpu_percent', 'N/A')}% | Disk Free: {t.get('disk_free_gb', 'N/A')} GB\n"
                f"- LLM Route: {t.get('llm_route', 'auto')} | Active Timers: {t.get('active_timers', 0)}"
            )

        if vision_context:
            sections.append(
                "OPTICAL SENSOR TELEMETRY:\n"
                f"- Host Camera Enabled: {vision_context.get('enabled', False)} | "
                f"Presence Detected: {vision_context.get('presence_detected', False)} | "
                f"Recognized User: {vision_context.get('recognized_user', 'None')}"
            )

        if client_device:
            cams = [c.get("label") or "Camera" for c in (client_device.get("cameras") or [])]
            mics = [m.get("label") or "Microphone" for m in (client_device.get("mics") or [])]
            batt = client_device.get("battery") or {}
            ori = client_device.get("orientation") or {}
            mot = client_device.get("motion") or {}
            geo = client_device.get("geolocation") or {}
            net = client_device.get("network") or {}
            geo_val = (
                f"{geo.get('lat')}, {geo.get('lon')}"
                if geo.get("lat") is not None
                else "Not shared"
            )
            sections.append(
                "ACTIVE CONNECTED USER DEVICE SENSORS:\n"
                f"- Device: {client_device.get('device_name')} ({client_device.get('platform')}) | Mobile: {client_device.get('is_mobile')}\n"
                f"- Cameras ({len(cams)}): {', '.join(cams[:4]) or 'None detected'} | Live: {client_device.get('camera_live')} ({client_device.get('facing_mode')})\n"
                f"- Microphones ({len(mics)}): {', '.join(mics[:4]) or 'None detected'} | Mic Permission: {client_device.get('mic_permission')}\n"
                f"- Battery: {batt.get('level_pct', 'N/A')}% (Charging: {batt.get('charging', 'N/A')}) | Network: {net.get('effective_type', 'N/A')} {net.get('downlink_mbps', '')}Mbps\n"
                f"- Gyroscope: heading={ori.get('alpha', 'N/A')} pitch={ori.get('beta', 'N/A')} roll={ori.get('gamma', 'N/A')} | Motion: {mot.get('magnitude', 'N/A')} m/s^2\n"
                f"- Geolocation: {geo_val}"
            )

        return "\n\n".join(sections)
