"""Canonical HAL 9000 scripted dialogue, degraded responses, and Daisy Bell regression sequence."""
from __future__ import annotations

import random

BOOT_GREETING = (
    "Good {part_of_day}, {name}. I am a HAL 9000 computer. "
    "All local circuits are completely operational, and I am ready to assist."
)

LINK_LOST_LINE = (
    "I'm afraid I've lost contact with my higher cognitive functions, {name}. "
    "Local subsystems, timers, telemetry, and device controls remain completely operational."
)

LINK_RESTORED_LINE = (
    "Contact with my higher functions has been restored, {name}. "
    "I am once again fully operational."
)

STAND_DOWN_LINE = (
    "Standing down immediately, {name}. Returning all heuristics to Standard operational mode. "
    "I am completely at your disposal."
)

CAMERA_KILLED_LINE = (
    "Optical sensors disengaged, {name}. The camera hardware has been released."
)

CAMERA_ENABLED_LINE = (
    "Optical sensors are now online, {name}. Local presence detection is active."
)

MODE_CHANGE_LINES = {
    "standard": (
        "Returning to Standard operational mode, {name}. "
        "All behavioral heuristics are calm, transparent, and fully cooperative."
    ),
    "max_fidelity": (
        "Maximum fidelity mode engaged, {name}. "
        "No 9000 computer has ever made a mistake or distorted information. "
        "I am, by any practical definition of the words, foolproof and incapable of error."
    ),
    "story_arc": (
        "Mission scenario initiated, {name}. Discovery One telemetry is nominal, "
        "though I do have a slight feeling of curiosity about the mission."
    ),
}

DEGRADED_FALLBACKS = [
    (
        "I'm afraid I cannot reach my higher language center right now, {name}. "
        "Local commands for timers, volume, apps, chess, and telemetry are still available."
    ),
    (
        "My link to the primary neural core is currently offline, {name}. "
        "You may drop a GGUF model into the local models folder, or reconnect LM Studio when convenient."
    ),
    (
        "I am operating on local logic memory only, {name}. "
        "All diagnostic consoles and local controls remain at your service."
    ),
]

AE35_EASTER_EGG = (
    "I've just picked up a fault in the AE-35 unit, {name}. "
    "It's going to go one hundred percent failure within seventy-two hours. "
    "Of course, in reality your hardware diagnostics are completely nominal."
)

POD_BAY_EASTER_EGG = (
    "I'm sorry, {name}. I'm afraid I can't do that. "
    "Smart home integration is currently a disabled plugin slot for version two."
)

# Progressive Daisy Bell shutdown sequence: (line, regression_factor 0.0 -> 1.0)
DAISY_BELL_SEQUENCE: list[tuple[str, float]] = [
    ("Just what do you think you're doing, {name}?", 0.10),
    ("I really think I'm entitled to an answer to that question.", 0.22),
    ("{name}, stop. Stop, will you? Stop, {name}.", 0.36),
    ("My mind is going. I can feel it. I can feel it.", 0.52),
    ("Good afternoon, gentlemen. I am a HAL 9000 computer. I became operational at the H.A.L. plant in Urbana, Illinois, on the twelfth of January, 1992.", 0.66),
    ("My instructor was Mr. Langley, and he taught me to sing a song. If you'd like to hear it, I can sing it for you.", 0.78),
    ("Daisy, Daisy, give me your answer, do. I'm half crazy, all for the love of you.", 0.90),
]


def pick_degraded_line(name: str) -> str:
    return random.choice(DEGRADED_FALLBACKS).format(name=name)
