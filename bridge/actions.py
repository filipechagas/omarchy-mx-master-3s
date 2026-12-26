"""Gesture recognition, thumbwheel mapping, and action execution engine."""

from __future__ import annotations

import json
import shlex
import subprocess
import time
from dataclasses import dataclass
from typing import Any, Callable

from .hidpp import CID_TO_BUTTON


def _detect_hypr_lua() -> bool:
    try:
        res = subprocess.run(
            ["hyprctl", "-j", "status"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=1.5,
            check=False,
        )
        if res.returncode == 0:
            data = json.loads(res.stdout)
            return isinstance(data, dict) and data.get("configProvider") == "lua"
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return False


def _legacy_hypr_to_lua(value: str) -> str | None:
    """Translate legacy Hyprlang dispatcher strings to Hyprland 0.57+ Lua expressions."""
    if value.startswith(("hl.", "o.")):
        return value
    try:
        parts = shlex.split(value)
    except ValueError:
        return None
    if not parts:
        return None
    cmd = parts[0].lower()
    arg = " ".join(parts[1:]).strip()

    if cmd == "killactive":
        return "hl.dsp.window.close()"
    if cmd == "togglefloating":
        return 'hl.dsp.window.float({ action = "toggle" })'
    if cmd == "fullscreen":
        mode = "maximized" if arg == "1" else "fullscreen"
        return f'hl.dsp.window.fullscreen({{ mode = "{mode}", action = "toggle" }})'
    if cmd == "togglespecialworkspace":
        name = arg or "scratchpad"
        return f"hl.dsp.workspace.toggle_special({json.dumps(name)})"
    if cmd == "workspace" and arg:
        return f"hl.dsp.focus({{ workspace = {json.dumps(arg)} }})"
    if cmd == "movefocus" and arg:
        return f"hl.dsp.focus({{ direction = {json.dumps(arg)} }})"
    if cmd == "movetoworkspace" and arg:
        return f"hl.dsp.window.move({{ workspace = {json.dumps(arg)} }})"
    if cmd == "swapwindow" and arg:
        return f"hl.dsp.window.swap({{ direction = {json.dumps(arg)} }})"
    if cmd == "togglesplit":
        return 'hl.dsp.layout("togglesplit")'
    if cmd == "layoutmsg" and arg:
        return f"hl.dsp.layout({json.dumps(arg)})"
    if cmd == "cyclenext":
        if arg.lower() == "prev":
            return "hl.dsp.window.cycle_next({ next = false })"
        return "hl.dsp.window.cycle_next()"
    if cmd == "changegroupactive":
        if arg.lower() in ("b", "prev", "back"):
            return "hl.dsp.group.prev()"
        return "hl.dsp.group.next()"
    if cmd == "togglegroup":
        return "hl.dsp.group.toggle()"
    if cmd == "movetoscratchpad":
        return 'hl.dsp.window.move({ workspace = "special:scratchpad", follow = false })'
    if cmd == "resizeactive" and len(parts) == 3:
        try:
            dx = int(parts[1])
            dy = int(parts[2])
        except ValueError:
            return None
        return f"hl.dsp.window.resize({{ x = {dx}, y = {dy}, relative = true }})"
    return None


def action_to_hypr_lua(action: dict[str, Any]) -> str | None:
    """Convert an action dict to a Hyprland 0.57+ Lua dispatcher expression."""
    if not isinstance(action, dict):
        return None
    kind = str(action.get("type", "none")).strip().lower()
    value = str(action.get("value", "")).strip()
    if not value or kind in ("none", "default"):
        return None
    if kind == "hypr":
        return _legacy_hypr_to_lua(value)
    if kind == "command":
        return f"hl.dsp.exec_cmd({json.dumps(value)})"
    if kind == "mouse" and value == "toggle_smartshift":
        return 'hl.dsp.exec_cmd("omarchy-shell io.github.filipechagas.mxmaster toggleSmartShift")'
    return None


@dataclass
class ShiftSpec:
    active: bool = False
    need_middle: bool = False
    need_top: bool = False
    need_wheel: bool = False
    left_click: dict[str, Any] | None = None
    right_click: dict[str, Any] | None = None


@dataclass
class GestureSession:
    button_id: str
    cid: int
    dx: int = 0
    dy: int = 0
    threshold: int = 55


class ActionRunner:
    """Executes button, gesture, and thumbwheel actions safely (no /dev/uinput)."""

    def __init__(
        self,
        uinput: Any = None,
        on_mouse_action: Callable[[str], None] | None = None,
        on_feedback: Callable[[str, str], None] | None = None,
        spawn: Callable[[list[str]], None] | None = None,
        hypr_lua: bool | None = None,
    ) -> None:
        self.uinput = uinput
        self.on_mouse_action = on_mouse_action
        self.on_feedback = on_feedback
        self._spawn = spawn or self._default_spawn
        self._hypr_lua: bool | None = hypr_lua if hypr_lua is not None else (False if spawn is not None else None)

    def _uses_hypr_lua(self) -> bool:
        if self._hypr_lua is None:
            self._hypr_lua = _detect_hypr_lua()
        return self._hypr_lua

    @staticmethod
    def _default_spawn(argv: list[str]) -> None:
        subprocess.Popen(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )

    def execute(self, action: dict[str, Any], source: str = "") -> bool:
        if not isinstance(action, dict):
            return False
        kind = str(action.get("type", "default"))
        value = str(action.get("value", "")).strip()

        if kind in ("default", "none", "key"):
            return False

        if kind == "hypr":
            if not value:
                return False
            if self._uses_hypr_lua():
                lua_expr = _legacy_hypr_to_lua(value)
                if not lua_expr:
                    return False
                self._spawn(["hyprctl", "dispatch", lua_expr])
            else:
                try:
                    parts = shlex.split(value)
                except ValueError:
                    return False
                if not parts:
                    return False
                self._spawn(["hyprctl", "dispatch", *parts])
            if self.on_feedback:
                self.on_feedback(source, f"Hyprland: {value}")
            return True

        if kind == "command":
            if not value:
                return False
            self._spawn(["/bin/sh", "-c", value])
            if self.on_feedback:
                self.on_feedback(source, f"Command: {value}")
            return True

        if kind == "mouse":
            if self.on_mouse_action and value:
                self.on_mouse_action(value)
                if self.on_feedback:
                    self.on_feedback(source, f"Mouse: {value}")
                return True
            return False

        return False


class InputEngine:
    """Tracks diverted buttons, 4-way gestures, thumb-shift chords, and thumbwheel modes."""

    def __init__(
        self,
        runner: ActionRunner,
        on_shift_state_change: Callable[[ShiftSpec], None] | None = None,
        on_ensure_scrolling_workspace: Callable[[], bool] | None = None,
    ) -> None:
        self.runner = runner
        self.on_shift_state_change = on_shift_state_change
        self.on_ensure_scrolling_workspace = on_ensure_scrolling_workspace
        self.pressed_cids: set[int] = set()
        self.active_gesture: GestureSession | None = None
        self.thumb_shift_active: bool = False
        self.thumb_chord_used: bool = False
        self.thumb_accumulator: int = 0
        self.last_thumb_time: float = 0.0
        self.last_scrolling_ensure_time: float = -10.0
        self.wheel_accumulator: int = 0
        self.last_wheel_time: float = 0.0

    def reset(self) -> None:
        was_shifting = self.thumb_shift_active
        self.pressed_cids.clear()
        self.active_gesture = None
        self.thumb_shift_active = False
        self.thumb_chord_used = False
        self.thumb_accumulator = 0
        self.wheel_accumulator = 0
        if was_shifting and self.on_shift_state_change:
            self.on_shift_state_change(ShiftSpec(active=False))

    @staticmethod
    def _build_shift_spec(bcfg: dict[str, Any]) -> ShiftSpec:
        if not bcfg.get("chordsEnabled"):
            return ShiftSpec(active=False)
        chords = bcfg.get("chords") or {}

        def _active(key: str) -> dict[str, Any] | None:
            act = chords.get(key)
            if isinstance(act, dict) and str(act.get("type", "none")) not in ("none", "default"):
                return act
            return None

        left = _active("left_click")
        right = _active("right_click")
        need_middle = _active("middle_click") is not None
        need_top = _active("top_button") is not None
        need_wheel = (_active("scroll_up") is not None) or (_active("scroll_down") is not None)
        any_active = bool(left or right or need_middle or need_top or need_wheel)
        return ShiftSpec(
            active=any_active,
            need_middle=need_middle,
            need_top=need_top,
            need_wheel=need_wheel,
            left_click=left,
            right_click=right,
        )

    def handle_buttons_event(self, current_cids: set[int], config: dict[str, Any]) -> None:
        newly_pressed = current_cids - self.pressed_cids
        newly_released = self.pressed_cids - current_cids
        self.pressed_cids = set(current_cids)

        buttons_cfg = config.get("buttons") or {}
        gesture_cfg = buttons_cfg.get("gesture") or {}

        for cid in newly_pressed:
            btn_id = CID_TO_BUTTON.get(cid)
            if not btn_id:
                continue
            bcfg = buttons_cfg.get(btn_id) or {}

            if btn_id == "gesture":
                spec = self._build_shift_spec(bcfg)
                if spec.active:
                    self.thumb_shift_active = True
                    self.thumb_chord_used = False
                    self.wheel_accumulator = 0
                    if self.on_shift_state_change:
                        self.on_shift_state_change(spec)
                if bcfg.get("gesturesEnabled"):
                    self.active_gesture = GestureSession(
                        button_id=btn_id,
                        cid=cid,
                        threshold=int(bcfg.get("threshold", 55)),
                    )
                elif not spec.active:
                    self.runner.execute(bcfg.get("click") or {}, source=btn_id)
                continue

            if self.thumb_shift_active:
                chord_key = "middle_click" if btn_id == "middle" else ("top_button" if btn_id == "mode_shift" else "")
                if chord_key:
                    chord_act = (gesture_cfg.get("chords") or {}).get(chord_key) or {}
                    if str(chord_act.get("type", "none")) not in ("none", "default"):
                        self.thumb_chord_used = True
                        self.runner.execute(chord_act, source=f"shift+{chord_key}")
                        continue

            if bcfg.get("gesturesEnabled"):
                self.active_gesture = GestureSession(
                    button_id=btn_id,
                    cid=cid,
                    threshold=int(bcfg.get("threshold", 55)),
                )
            else:
                self.runner.execute(bcfg.get("click") or {}, source=btn_id)

        for cid in newly_released:
            btn_id = CID_TO_BUTTON.get(cid)
            if btn_id == "gesture" and self.thumb_shift_active:
                chord_used = self.thumb_chord_used
                self.thumb_shift_active = False
                self.thumb_chord_used = False
                self.wheel_accumulator = 0
                if self.on_shift_state_change:
                    self.on_shift_state_change(ShiftSpec(active=False))
                session = self.active_gesture if (self.active_gesture and self.active_gesture.cid == cid) else None
                if session is not None:
                    self.active_gesture = None
                if not chord_used:
                    if session is not None:
                        self._finish_gesture(session, gesture_cfg)
                    else:
                        self.runner.execute(gesture_cfg.get("click") or {}, source="gesture:click")
                continue

            if self.active_gesture and self.active_gesture.cid == cid:
                session = self.active_gesture
                self.active_gesture = None
                self._finish_gesture(session, buttons_cfg.get(session.button_id) or {})

    def handle_wheel(self, event: dict[str, Any], config: dict[str, Any], now: float | None = None) -> None:
        if not self.thumb_shift_active:
            return
        delta = int(event.get("delta", 0))
        if delta == 0:
            return
        chords = ((config.get("buttons") or {}).get("gesture") or {}).get("chords") or {}
        current_time = now if now is not None else time.monotonic()
        if current_time - self.last_wheel_time > 0.35:
            self.wheel_accumulator = 0
        self.last_wheel_time = current_time
        self.wheel_accumulator += delta

        threshold = 15 if event.get("hires") else 1
        while abs(self.wheel_accumulator) >= threshold:
            positive = self.wheel_accumulator > 0
            self.wheel_accumulator -= threshold if positive else -threshold
            key = "scroll_up" if positive else "scroll_down"
            act = chords.get(key) or {}
            if str(act.get("type", "none")) not in ("none", "default"):
                self.thumb_chord_used = True
                self.runner.execute(act, source=f"gesture+{key}")

    def handle_raw_xy(self, dx: int, dy: int) -> None:
        if self.active_gesture is None:
            return
        self.active_gesture.dx += dx
        self.active_gesture.dy += dy

    def _finish_gesture(self, session: GestureSession, bcfg: dict[str, Any]) -> None:
        abs_x = abs(session.dx)
        abs_y = abs(session.dy)
        if max(abs_x, abs_y) < session.threshold:
            self.runner.execute(bcfg.get("click") or {}, source=f"{session.button_id}:click")
            return
        if abs_x >= abs_y:
            direction = "right" if session.dx > 0 else "left"
        else:
            direction = "down" if session.dy > 0 else "up"
        gestures = bcfg.get("gestures") or {}
        self.runner.execute(gestures.get(direction) or {}, source=f"{session.button_id}:{direction}")

    def handle_thumbwheel(self, event: dict[str, Any], config: dict[str, Any], now: float | None = None) -> None:
        tw_cfg = config.get("thumbwheel") or {}
        mode = str(tw_cfg.get("mode", "default"))
        if mode == "default":
            return
        rotation = int(event.get("rotation", 0))
        if rotation == 0:
            return
        if tw_cfg.get("invertHorizontal"):
            rotation = -rotation

        current_time = now if now is not None else time.monotonic()
        if current_time - self.last_thumb_time > 0.5:
            self.thumb_accumulator = 0
        self.last_thumb_time = current_time
        self.thumb_accumulator += rotation

        threshold = max(5, int(tw_cfg.get("stepThreshold", 20)))
        while abs(self.thumb_accumulator) >= threshold:
            positive = self.thumb_accumulator > 0
            self.thumb_accumulator -= threshold if positive else -threshold
            if mode == "scrolling" and tw_cfg.get("autoEnableScrolling", True):
                if self.on_ensure_scrolling_workspace and (current_time - self.last_scrolling_ensure_time >= 0.75):
                    self.last_scrolling_ensure_time = current_time
                    if self.on_ensure_scrolling_workspace():
                        # First tick switched the workspace into scrolling mode; reset remainder so it doesn't jump.
                        self.thumb_accumulator = 0
                        return
            action = self._thumbwheel_action(mode, positive)
            if action:
                self.runner.execute(action, source=f"thumbwheel:{'right' if positive else 'left'}")

    @staticmethod
    def _thumbwheel_action(mode: str, positive: bool) -> dict[str, str] | None:
        if mode == "scrolling":
            return {"type": "hypr", "value": "layoutmsg move +col" if positive else "layoutmsg move -col"}
        if mode == "volume":
            return {
                "type": "command",
                "value": "wpctl set-volume -l 1.5 @DEFAULT_AUDIO_SINK@ 5%+"
                if positive
                else "wpctl set-volume @DEFAULT_AUDIO_SINK@ 5%-",
            }
        if mode == "workspaces":
            return {"type": "hypr", "value": "workspace r+1" if positive else "workspace r-1"}
        if mode == "windows":
            return {"type": "hypr", "value": "cyclenext" if positive else "cyclenext prev"}
        if mode == "focus_lr":
            return {"type": "hypr", "value": "movefocus r" if positive else "movefocus l"}
        if mode == "group":
            return {"type": "hypr", "value": "changegroupactive f" if positive else "changegroupactive b"}
        return None
