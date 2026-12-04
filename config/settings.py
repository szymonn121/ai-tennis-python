"""Lokalny zapis ustawień bez przechowywania obrazu z kamery."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Any


DEFAULTS: dict[str, Any] = {
    "mode": "ai",
    "difficulty": "normalny",
    "camera_1": 0,
    "camera_2": 1,
    "shared_camera": False,
    "dominant_hand": ["prawa", "prawa"],
    "calibration": [{}, {}],
    "mirror_preview": True,
    "rotate_camera_180": False,
    "movement_control": "lean",
    "serve_power": "balanced",
    "settings_version": 2,
}

# Wersja 1 domyślnie obracała obraz o 180°, żeby skompensować odwrócony
# podgląd tekstury. Podgląd jest już poprawny, więc stary obrót oznaczałby
# analizę sylwetki do góry nogami.
SETTINGS_VERSION = 2


def settings_path() -> Path:
    root = os.environ.get("APPDATA")
    if root:
        return Path(root) / "AI Tennis" / "settings.json"
    return Path.home() / "AppData" / "Roaming" / "AI Tennis" / "settings.json"


def _clean(value: Any) -> dict[str, Any]:
    result = dict(DEFAULTS)
    if isinstance(value, dict):
        result.update(value)
    if not isinstance(result.get("mode"), str) or result.get("mode") not in {"ai", "local", "training", "tutorial"}:
        result["mode"] = "ai"
    if not isinstance(result.get("difficulty"), str) or result.get("difficulty") not in {"łatwy", "normalny", "trudny", "ekspert"}:
        result["difficulty"] = "normalny"
    for key in ("camera_1", "camera_2"):
        try:
            result[key] = max(0, min(9, int(result[key])))
        except (TypeError, ValueError, OverflowError):
            result[key] = DEFAULTS[key]
    hands = result.get("dominant_hand")
    if not isinstance(hands, list):
        hands = list(DEFAULTS["dominant_hand"])
    result["dominant_hand"] = ["lewa" if i < len(hands) and hands[i] == "lewa" else "prawa" for i in range(2)]
    calibrations = result.get("calibration")
    if not isinstance(calibrations, list):
        calibrations = [{}, {}]
    result["calibration"] = [_clean_calibration(calibrations[i]) if i < len(calibrations) else {} for i in range(2)]
    result["shared_camera"] = result.get("shared_camera") if isinstance(result.get("shared_camera"), bool) else False
    result["mirror_preview"] = result.get("mirror_preview") if isinstance(result.get("mirror_preview"), bool) else True
    result["rotate_camera_180"] = result.get("rotate_camera_180") if isinstance(result.get("rotate_camera_180"), bool) else False
    try:
        version = int(value.get("settings_version", 1)) if isinstance(value, dict) and value else SETTINGS_VERSION
    except (TypeError, ValueError, OverflowError):
        version = 1
    if version < 2:
        result["rotate_camera_180"] = False
    result["settings_version"] = SETTINGS_VERSION
    if result.get("movement_control") not in {"lean", "position"}:
        result["movement_control"] = "lean"
    if result.get("serve_power") not in {"control", "balanced", "power"}:
        result["serve_power"] = "balanced"
    return result


def _number(value: Any, low: float, high: float) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(number):
        return None
    return max(low, min(high, number))


def _clean_calibration(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    result: dict[str, Any] = {}
    for key, low, high in (("center_x", 0.0, 1.0), ("center_y", 0.0, 1.0), ("torso_height", 0.12, 1.0)):
        number = _number(value.get(key), low, high)
        if number is not None:
            result[key] = number
    for key in ("swing_speed", "swing_reach"):
        source = value.get(key)
        if isinstance(source, dict):
            clean = {}
            for stroke in ("forehand", "backhand", "serwis"):
                number = _number(source.get(stroke), 0.1 if key == "swing_speed" else 0.2, 5.0 if key == "swing_speed" else 4.0)
                if number is not None:
                    clean[stroke] = number
            result[key] = clean
    try:
        if "timestamp" in value:
            result["timestamp"] = max(0, int(value["timestamp"]))
    except (TypeError, ValueError, OverflowError):
        pass
    return result


def load_settings() -> dict[str, Any]:
    path = settings_path()
    try:
        return _clean(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return _clean({})


def save_settings(settings: dict[str, Any]) -> None:
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(_clean(settings), ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)
