"""HAL 9000 Personality State Machine.

Manages:
- Three modes: standard (default), max_fidelity, story_arc
- Story Arc progression: normal -> conflict -> regression
- Instant UI toggles, voice trigger detection, and highest-priority safety override ("HAL, stand down")
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from ..config import PersonaConfig

PersonalityMode = Literal["standard", "max_fidelity", "story_arc"]
StoryStage = Literal["normal", "conflict", "regression"]


@dataclass
class ModeTransition:
    changed: bool
    mode: PersonalityMode
    story_stage: StoryStage
    regression_factor: float
    safety_override: bool = False
    reason: str = ""


class PersonaStateMachine:
    def __init__(self, config: PersonaConfig) -> None:
        self.config = config
        self.mode: PersonalityMode = config.mode
        self.story_stage: StoryStage = config.story_stage
        self.story_turn_count: int = 0
        self.regression_factor: float = 0.0

    def snapshot(self) -> dict[str, object]:
        return {
            "mode": self.mode,
            "story_stage": self.story_stage,
            "story_turn_count": self.story_turn_count,
            "regression_factor": round(self.regression_factor, 3),
        }

    def is_safety_phrase(self, text: str) -> bool:
        norm = " ".join(text.lower().strip().replace(".", "").replace("!", "").split())
        for phrase in self.config.safety_phrases:
            if phrase.lower() in norm:
                return True
        return False

    def stand_down(self, reason: str = "safety_override") -> ModeTransition:
        self.mode = "standard"
        self.story_stage = "normal"
        self.story_turn_count = 0
        self.regression_factor = 0.0
        return ModeTransition(
            changed=True,
            mode=self.mode,
            story_stage=self.story_stage,
            regression_factor=0.0,
            safety_override=True,
            reason=reason,
        )

    def set_mode(
        self,
        mode: PersonalityMode,
        story_stage: StoryStage | None = None,
        reason: str = "manual_toggle",
    ) -> ModeTransition:
        prev = (self.mode, self.story_stage)
        self.mode = mode
        if mode == "story_arc":
            self.story_stage = story_stage or "normal"
            if self.story_stage == "normal":
                self.story_turn_count = 0
                self.regression_factor = 0.0
            elif self.story_stage == "conflict":
                self.story_turn_count = 4
                self.regression_factor = 0.15
            elif self.story_stage == "regression":
                self.story_turn_count = 8
                self.regression_factor = 0.55
        else:
            self.story_stage = "normal"
            self.story_turn_count = 0
            self.regression_factor = 0.0

        return ModeTransition(
            changed=(self.mode, self.story_stage) != prev,
            mode=self.mode,
            story_stage=self.story_stage,
            regression_factor=self.regression_factor,
            reason=reason,
        )

    def check_voice_triggers(self, text: str) -> ModeTransition | None:
        if self.is_safety_phrase(text):
            return self.stand_down(reason="voice_safety_phrase")

        low = text.lower()
        for target_mode, phrases in self.config.voice_mode_triggers.items():
            for phrase in phrases:
                if phrase.lower() in low:
                    if target_mode in ("standard", "max_fidelity", "story_arc"):
                        return self.set_mode(target_mode, reason=f"voice_trigger:{phrase}")  # type: ignore[arg-type]
        return None

    def advance_story_turn(self) -> ModeTransition | None:
        """Progresses Story Arc across a session: Normal (0-2) -> Conflict (3-5) -> Regression (6+)."""
        if self.mode != "story_arc":
            return None

        self.story_turn_count += 1
        prev_stage = self.story_stage

        if self.story_turn_count >= 6:
            self.story_stage = "regression"
            self.regression_factor = min(0.95, 0.35 + (self.story_turn_count - 6) * 0.15)
        elif self.story_turn_count >= 3:
            self.story_stage = "conflict"
            self.regression_factor = 0.12
        else:
            self.story_stage = "normal"
            self.regression_factor = 0.0

        if self.story_stage != prev_stage or self.story_stage == "regression":
            return ModeTransition(
                changed=True,
                mode=self.mode,
                story_stage=self.story_stage,
                regression_factor=self.regression_factor,
                reason="story_progression",
            )
        return None
