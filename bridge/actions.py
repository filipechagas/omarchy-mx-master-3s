"""Gesture recognition, thumbwheel mapping, and action execution engine."""

from __future__ import annotations

import shlex
import subprocess
import time
from dataclasses import dataclass
from typing import Any, Callable

from .hidpp import CID_TO_BUTTON
from .uinput_emitter import UinputEmitter


@dataclass
class GestureSession:
    button_id: str
    cid: int
    dx: int = 0
    dy: int = 0
    threshold: int = 55


class ActionRunner:
    """Executes button, gesture, and thumbwheel actions safely."""

    def __init__(
        self,
        uinput: UinputEmitter | None = None,
        on_mouse_action: Callable[[str], None] | None = None,
        on_feedback: Callable[[str, str], None] | None = None,
        spawn: Callable[[list[str]], None] | None = None,
    ) -> None:
        self.uinput = uinput or UinputEmitter()
        self.on_mouse_action = on_mouse_action
        self.on_feedback = on_feedback
        self._spawn = spawn or self._default_spawn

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

        if kind in ("default", "none"):
            return False

        if kind == "key":
            if not value:
                return False
            try:
                ok = self.uinput.send_combo(value)
                if self.on_feedback and ok:
                    self.on_feedback(source, f"Shortcut: {value}")
                return ok
            except ValueError:
                return False

        if kind == "hypr":
            if not value:
                return False
            parts = shlex.split(value)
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
    """Tracks diverted buttons, 4-way gestures, and custom thumbwheel modes."""

    def __init__(self, runner: ActionRunner) -> None:
        self.runner = runner
        self.pressed_cids: set[int] = set()
        self.active_gesture: GestureSession | None = None
        self.thumb_accumulator: int = 0
        self.last_thumb_time: float = 0.0

    def reset(self) -> None:
        self.pressed_cids.clear()
        self.active_gesture = None
        self.thumb_accumulator = 0

    def handle_buttons_event(self, current_cids: set[int], config: dict[str, Any]) -> None:
        newly_pressed = current_cids - self.pressed_cids
        newly_released = self.pressed_cids - current_cids
        self.pressed_cids = set(current_cids)

        buttons_cfg = config.get("buttons") or {}

        for cid in newly_pressed:
            btn_id = CID_TO_BUTTON.get(cid)
            if not btn_id:
                continue
            bcfg = buttons_cfg.get(btn_id) or {}
            if bcfg.get("gesturesEnabled"):
                self.active_gesture = GestureSession(
                    button_id=btn_id,
                    cid=cid,
                    threshold=int(bcfg.get("threshold", 55)),
                )
            else:
                self.runner.execute(bcfg.get("click") or {}, source=btn_id)

        for cid in newly_released:
            if self.active_gesture and self.active_gesture.cid == cid:
                session = self.active_gesture
                self.active_gesture = None
                self._finish_gesture(session, buttons_cfg.get(session.button_id) or {})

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
        if current_time - self.last_thumb_time > 0.35:
            self.thumb_accumulator = 0
        self.last_thumb_time = current_time
        self.thumb_accumulator += rotation

        threshold = max(20, int(tw_cfg.get("stepThreshold", 120)))
        while abs(self.thumb_accumulator) >= threshold:
            positive = self.thumb_accumulator > 0
            self.thumb_accumulator -= threshold if positive else -threshold
            action = self._thumbwheel_action(mode, positive)
            if action:
                self.runner.execute(action, source=f"thumbwheel:{'right' if positive else 'left'}")

    @staticmethod
    def _thumbwheel_action(mode: str, positive: bool) -> dict[str, str] | None:
        if mode == "volume":
            return {"type": "key", "value": "XF86AudioRaiseVolume" if positive else "XF86AudioLowerVolume"}
        if mode == "workspaces":
            return {"type": "hypr", "value": "workspace r+1" if positive else "workspace r-1"}
        if mode == "tabs":
            return {"type": "key", "value": "Ctrl+Tab" if positive else "Ctrl+Shift+Tab"}
        if mode == "zoom":
            return {"type": "key", "value": "Ctrl+=" if positive else "Ctrl+-"}
        return None
