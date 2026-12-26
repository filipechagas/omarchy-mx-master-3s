"""Persistent configuration for the MX Master 3S Omarchy plugin."""

from __future__ import annotations

import copy
import json
import os
import stat
import tempfile
from typing import Any

CONFIG_VERSION = 1
PLUGIN_ID = "io.github.filipechagas.mxmaster"

BUTTON_ORDER = ["gesture", "mode_shift", "middle", "back", "forward"]
GESTURE_DIRECTIONS = ["up", "down", "left", "right"]
CHORD_KEYS = ["left_click", "right_click", "scroll_up", "scroll_down", "middle_click", "top_button"]
VALID_ACTION_TYPES = {"default", "hypr", "mouse", "command", "none"}
VALID_THUMBWHEEL_MODES = {"default", "scrolling", "windows", "focus_lr", "group", "workspaces", "volume"}
VALID_MOUSE_ACTIONS = {"toggle_smartshift", "cycle_dpi", "dpi_up", "dpi_down", "next_host"}


def default_action(action_type: str = "default", value: str = "") -> dict[str, str]:
    return {"type": action_type, "value": value}


def default_config() -> dict[str, Any]:
    return {
        "version": CONFIG_VERSION,
        "expandedHyprland": False,
        "dpi": 1000,
        "dpiPresets": [800, 1000, 1600, 2400, 3200],
        "smartshift": {
            "wheelMode": "ratchet",
            "enabled": True,
            "sensitivity": 50,
            "torque": 50,
        },
        "scroll": {
            "hires": True,
            "invertVertical": False,
            "scrollSpeed": 100,
        },
        "thumbwheel": {
            "mode": "default",
            "invertHorizontal": False,
            "stepThreshold": 20,
            "autoEnableScrolling": True,
        },
        "buttons": {
            "gesture": {
                "click": default_action("hypr", "togglespecialworkspace"),
                "gesturesEnabled": True,
                "threshold": 55,
                "gestures": {
                    "up": default_action("hypr", "fullscreen 1"),
                    "down": default_action("hypr", "togglefloating"),
                    "left": default_action("hypr", "workspace r+1"),
                    "right": default_action("hypr", "workspace r-1"),
                },
                "chordsEnabled": False,
                "chords": {
                    "left_click": default_action("none", ""),
                    "right_click": default_action("none", ""),
                    "scroll_up": default_action("none", ""),
                    "scroll_down": default_action("none", ""),
                    "middle_click": default_action("none", ""),
                    "top_button": default_action("none", ""),
                },
            },
            "mode_shift": {
                "click": default_action("default", ""),
                "gesturesEnabled": False,
                "threshold": 55,
                "gestures": {
                    "up": default_action("none", ""),
                    "down": default_action("none", ""),
                    "left": default_action("none", ""),
                    "right": default_action("none", ""),
                },
            },
            "middle": {
                "click": default_action("default", ""),
                "gesturesEnabled": False,
                "threshold": 55,
                "gestures": {
                    "up": default_action("none", ""),
                    "down": default_action("none", ""),
                    "left": default_action("none", ""),
                    "right": default_action("none", ""),
                },
            },
            "back": {
                "click": default_action("default", ""),
                "gesturesEnabled": False,
                "threshold": 55,
                "gestures": {
                    "up": default_action("none", ""),
                    "down": default_action("none", ""),
                    "left": default_action("none", ""),
                    "right": default_action("none", ""),
                },
            },
            "forward": {
                "click": default_action("default", ""),
                "gesturesEnabled": False,
                "threshold": 55,
                "gestures": {
                    "up": default_action("none", ""),
                    "down": default_action("none", ""),
                    "left": default_action("none", ""),
                    "right": default_action("none", ""),
                },
            },
        },
    }


def config_path() -> str:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "omarchy", f"{PLUGIN_ID}.json")


def normalize_action(raw: Any, fallback: dict[str, str] | None = None) -> dict[str, str]:
    base = copy.deepcopy(fallback) if fallback else default_action()
    if not isinstance(raw, dict):
        return base
    action_type = str(raw.get("type", base["type"])).strip().lower()
    if action_type == "key":
        return default_action("none", "")
    if action_type not in VALID_ACTION_TYPES:
        action_type = base["type"]
    value = str(raw.get("value", "")).strip()[:256]
    if action_type in ("default", "none"):
        value = ""
    elif action_type == "mouse" and value not in VALID_MOUSE_ACTIONS:
        value = "toggle_smartshift"
    return {"type": action_type, "value": value}


def normalize_button(raw: Any, fallback: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(fallback)
    if not isinstance(raw, dict):
        return out
    out["click"] = normalize_action(raw.get("click"), fallback["click"])
    out["gesturesEnabled"] = bool(raw.get("gesturesEnabled", fallback["gesturesEnabled"]))
    try:
        threshold = int(raw.get("threshold", fallback["threshold"]))
    except (TypeError, ValueError):
        threshold = fallback["threshold"]
    out["threshold"] = max(20, min(200, threshold))
    raw_gestures = raw.get("gestures")
    if isinstance(raw_gestures, dict):
        for direction in GESTURE_DIRECTIONS:
            out["gestures"][direction] = normalize_action(
                raw_gestures.get(direction), fallback["gestures"][direction]
            )
    if "chords" in fallback or "chordsEnabled" in raw or "chords" in raw:
        fb_chords = fallback.get("chords") or {k: default_action("none", "") for k in CHORD_KEYS}
        out["chordsEnabled"] = bool(raw.get("chordsEnabled", fallback.get("chordsEnabled", False)))
        out["chords"] = copy.deepcopy(fb_chords)
        raw_chords = raw.get("chords")
        if isinstance(raw_chords, dict):
            for key in CHORD_KEYS:
                out["chords"][key] = normalize_action(raw_chords.get(key), fb_chords[key])
    return out


def normalize_config(raw: Any) -> dict[str, Any]:
    cfg = default_config()
    if not isinstance(raw, dict):
        return cfg

    cfg["expandedHyprland"] = bool(raw.get("expandedHyprland", False))

    try:
        dpi = int(raw.get("dpi", cfg["dpi"]))
    except (TypeError, ValueError):
        dpi = cfg["dpi"]
    cfg["dpi"] = max(200, min(8000, round(dpi / 50) * 50))

    raw_presets = raw.get("dpiPresets")
    if isinstance(raw_presets, list) and raw_presets:
        cleaned: list[int] = []
        for item in raw_presets[:6]:
            try:
                val = max(200, min(8000, round(int(item) / 50) * 50))
                if val not in cleaned:
                    cleaned.append(val)
            except (TypeError, ValueError):
                continue
        if cleaned:
            cfg["dpiPresets"] = sorted(cleaned)

    raw_ss = raw.get("smartshift")
    if isinstance(raw_ss, dict):
        mode = str(raw_ss.get("wheelMode", "ratchet")).strip().lower()
        cfg["smartshift"]["wheelMode"] = "freespin" if mode == "freespin" else "ratchet"
        cfg["smartshift"]["enabled"] = bool(raw_ss.get("enabled", True))
        try:
            sens = int(raw_ss.get("sensitivity", 50))
        except (TypeError, ValueError):
            sens = 50
        cfg["smartshift"]["sensitivity"] = max(1, min(100, sens))
        try:
            torque = int(raw_ss.get("torque", 50))
        except (TypeError, ValueError):
            torque = 50
        cfg["smartshift"]["torque"] = max(1, min(100, torque))

    raw_scroll = raw.get("scroll")
    if isinstance(raw_scroll, dict):
        cfg["scroll"]["hires"] = bool(raw_scroll.get("hires", True))
        cfg["scroll"]["invertVertical"] = bool(raw_scroll.get("invertVertical", False))
        try:
            speed = int(raw_scroll.get("scrollSpeed", 100))
        except (TypeError, ValueError):
            speed = 100
        cfg["scroll"]["scrollSpeed"] = max(10, min(200, round(speed / 10) * 10))

    raw_tw = raw.get("thumbwheel")
    if isinstance(raw_tw, dict):
        tw_mode = str(raw_tw.get("mode", "default")).strip().lower()
        cfg["thumbwheel"]["mode"] = tw_mode if tw_mode in VALID_THUMBWHEEL_MODES else "default"
        cfg["thumbwheel"]["invertHorizontal"] = bool(raw_tw.get("invertHorizontal", False))
        cfg["thumbwheel"]["autoEnableScrolling"] = bool(raw_tw.get("autoEnableScrolling", True))
        try:
            step = int(raw_tw.get("stepThreshold", 20))
        except (TypeError, ValueError):
            step = 20
        cfg["thumbwheel"]["stepThreshold"] = max(5, min(200, step))

    raw_buttons = raw.get("buttons")
    if isinstance(raw_buttons, dict):
        for btn_id in BUTTON_ORDER:
            cfg["buttons"][btn_id] = normalize_button(raw_buttons.get(btn_id), cfg["buttons"][btn_id])

    return cfg


def button_needs_diversion(button_cfg: dict[str, Any]) -> tuple[bool, bool]:
    """Return (divert, raw_xy) required on hardware for a button config."""
    gestures_on = bool(button_cfg.get("gesturesEnabled", False))
    chords_on = bool(button_cfg.get("chordsEnabled", False))
    chords = button_cfg.get("chords") or {}
    any_chord = any(
        isinstance(chords.get(k), dict) and str(chords[k].get("type", "none")) not in ("none", "default")
        for k in CHORD_KEYS
    )
    click = button_cfg.get("click") or {}
    click_type = str(click.get("type", "default"))
    if gestures_on:
        return True, True
    if (chords_on and any_chord) or click_type != "default":
        return True, False
    return False, False


def load_config(path: str | None = None) -> tuple[dict[str, Any], bool]:
    """Load config from disk. Returns (config, existed_on_disk)."""
    target = path or config_path()
    if not os.path.exists(target):
        return default_config(), False
    try:
        st = os.lstat(target)
        if not stat.S_ISREG(st.st_mode):
            return default_config(), False
        with open(target, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return normalize_config(data), True
    except (OSError, ValueError, TypeError):
        return default_config(), False


def save_config(cfg: dict[str, Any], path: str | None = None) -> dict[str, Any]:
    """Atomically write normalized config with 0600 permissions."""
    normalized = normalize_config(cfg)
    target = path or config_path()
    parent = os.path.dirname(target)
    os.makedirs(parent, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".mxmaster.", suffix=".tmp", dir=parent)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(normalized, fh, indent=2, sort_keys=False)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, target)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise
    return normalized
