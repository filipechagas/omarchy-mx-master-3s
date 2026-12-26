#!/usr/bin/env python3
"""JSON Lines stdio bridge connecting Omarchy Service.qml to an MX Master 3S."""

from __future__ import annotations

import json
import os
import select
import signal
import subprocess
import sys
import time
from typing import Any

# Support running as `python3 bridge/mxmaster_bridge.py` directly.
_BRIDGE_DIR = os.path.dirname(os.path.abspath(__file__))
_PLUGIN_DIR = os.path.dirname(_BRIDGE_DIR)
if _PLUGIN_DIR not in sys.path:
    sys.path.insert(0, _PLUGIN_DIR)

from bridge.actions import ActionRunner, InputEngine, ShiftSpec, action_to_hypr_lua
from bridge.config import (
    BUTTON_ORDER,
    button_needs_diversion,
    config_path,
    default_config,
    load_config,
    normalize_button,
    normalize_config,
    save_config,
)
from bridge.hidpp import (
    BUTTON_CIDS,
    BatteryReading,
    DpiInfo,
    FEAT_ADJUSTABLE_DPI,
    FEAT_CHANGE_HOST,
    FEAT_HIRES_WHEEL,
    FEAT_REPROG_CONTROLS_V4,
    FEAT_SMARTSHIFT,
    FEAT_SMARTSHIFT_ENHANCED,
    FEAT_THUMBWHEEL,
    HidppError,
    HiResWheelInfo,
    HostsSummary,
    MxMasterDevice,
    PermissionDeniedError,
    SmartShiftInfo,
    ThumbwheelInfo,
    discover_hidraw_candidates,
    find_and_open_mouse,
)

PROTOCOL_VERSION = 1
BATTERY_POLL_SECONDS = 60.0
RECONNECT_POLL_SECONDS = 1.5

# HID++ errors that indicate the wireless mouse is simply asleep/resting
# rather than the USB receiver being physically unplugged.
SLEEP_ERROR_CODES = {"timeout", "hidpp1_err_09", "hidpp1_err_08", "hidpp2_err_09"}


class MxMasterBridge:
    """Long-lived event loop managing HID++ I/O, gestures, and JSONL commands."""

    def __init__(self, cfg_path: str | None = None) -> None:
        self.cfg_path = cfg_path or config_path()
        self.config, self._config_existed = load_config(self.cfg_path)
        self.device: MxMasterDevice | None = None
        self.runner = ActionRunner(
            on_mouse_action=self._handle_mouse_action,
            on_feedback=self._handle_action_feedback,
        )
        self.input_engine = InputEngine(
            self.runner,
            on_shift_state_change=self._handle_shift_state_change,
            on_ensure_scrolling_workspace=self._ensure_scrolling_workspace,
        )

        self.status: str = "disconnected"  # connected | permission_denied | disconnected
        self.error_code: str = ""
        self.error_message: str = ""
        self.battery: BatteryReading | None = None
        self.dpi_info: DpiInfo | None = None
        self.smartshift: SmartShiftInfo | None = None
        self.hires: HiResWheelInfo | None = None
        self.thumbwheel: ThumbwheelInfo | None = None
        self.hosts: HostsSummary | None = None
        self.last_feedback: str = ""
        self.last_feedback_time: float = 0.0

        self._running: bool = True
        self._last_battery_poll: float = 0.0
        self._last_reconnect_probe: float = 0.0
        self._stdin_buffer: str = ""
        self._last_dev_idx: int | None = None
        self._needs_resync: bool = False

    @staticmethod
    def emit(message: dict[str, Any]) -> None:
        payload = {"v": PROTOCOL_VERSION, **message}
        sys.stdout.write(json.dumps(payload, separators=(",", ":")) + "\n")
        sys.stdout.flush()

    def build_state_payload(self) -> dict[str, Any]:
        dev = self.device
        battery_obj = None
        if self.battery is not None:
            battery_obj = {
                "percent": self.battery.percent,
                "level": self.battery.level,
                "status": self.battery.status,
            }

        dpi_obj = None
        if self.dpi_info is not None:
            dpi_obj = {
                "current": self.dpi_info.current,
                "default": self.dpi_info.default,
                "min": self.dpi_info.min_dpi,
                "max": self.dpi_info.max_dpi,
                "step": self.dpi_info.step,
            }

        ss_obj = None
        if self.smartshift is not None:
            ss_obj = {
                "wheelMode": self.smartshift.wheel_mode,
                "enabled": self.smartshift.auto_disengage_enabled,
                "sensitivity": self.smartshift.sensitivity,
                "torque": self.smartshift.torque,
                "enhanced": self.smartshift.enhanced,
            }

        hires_obj = None
        if self.hires is not None:
            hires_obj = {
                "hires": self.hires.hires,
                "invert": self.hires.invert,
            }

        tw_obj = None
        if self.thumbwheel is not None:
            tw_obj = {
                "invert": self.thumbwheel.invert,
                "divert": self.thumbwheel.divert,
            }

        hosts_obj = None
        if self.hosts is not None:
            hosts_obj = {
                "current": self.hosts.current,
                "count": self.hosts.count,
                "hosts": [
                    {
                        "index": h.index,
                        "paired": h.paired,
                        "os": h.os_name,
                        "name": h.name,
                    }
                    for h in self.hosts.hosts
                ],
            }

        capabilities = {
            "dpi": bool(dev and dev.has_feature(FEAT_ADJUSTABLE_DPI)),
            "smartshift": bool(dev and (dev.has_feature(FEAT_SMARTSHIFT_ENHANCED) or dev.has_feature(FEAT_SMARTSHIFT))),
            "hires": bool(dev and dev.has_feature(FEAT_HIRES_WHEEL)),
            "thumbwheel": bool(dev and dev.has_feature(FEAT_THUMBWHEEL)),
            "buttons": bool(dev and dev.has_feature(FEAT_REPROG_CONTROLS_V4)),
            "hosts": bool(dev and dev.has_feature(FEAT_CHANGE_HOST)),
        }

        return {
            "type": "state",
            "status": self.status,
            "connected": self.status == "connected" and dev is not None,
            "errorCode": self.error_code,
            "errorMessage": self.error_message,
            "device": {
                "name": dev.name if dev else "MX Master 3S",
                "connection": dev.candidate.connection_label if dev else "",
                "hidrawPath": dev.candidate.path if dev else "",
                "protocol": dev.protocol_version if dev else "",
                "deviceIndex": dev.dev_idx if dev else 0,
            },
            "capabilities": capabilities,
            "battery": battery_obj,
            "dpi": dpi_obj,
            "smartshift": ss_obj,
            "hires": hires_obj,
            "thumbwheel": tw_obj,
            "hosts": hosts_obj,
            "uinputAvailable": False,
            "configPath": self.cfg_path,
            "config": self.config,
            "lastFeedback": self.last_feedback,
        }

    def publish_state(self) -> None:
        self.emit(self.build_state_payload())

    def _disconnect_device(self, restore_defaults: bool = False) -> None:
        dev = self.device
        self.device = None
        self.input_engine.reset()
        if dev is not None:
            if restore_defaults:
                self._restore_hardware_diversions(dev)
            dev.close()

    @staticmethod
    def _restore_hardware_diversions(dev: MxMasterDevice) -> None:
        try:
            for cid in BUTTON_CIDS.values():
                dev.set_button_reporting(cid, divert=False, raw_xy=False)
            if dev.has_feature(FEAT_HIRES_WHEEL):
                hw = dev.read_hires_wheel()
                dev.set_hires_wheel(
                    hires=hw.hires if hw else True,
                    invert=hw.invert if hw else False,
                    divert=False,
                )
            if dev.has_feature(FEAT_THUMBWHEEL):
                tw = dev.read_thumbwheel()
                dev.set_thumbwheel(invert=tw.invert if tw else False, divert=False)
        except HidppError:
            pass

    def _clear_hypr_shift_binds(self) -> None:
        lua = (
            "if _G.mxmaster_shift_timer then "
            "pcall(function() _G.mxmaster_shift_timer:stop() end) "
            "_G.mxmaster_shift_timer = nil end\n"
            "if _G.mxmaster_shift_binds then "
            "for _, kb in pairs(_G.mxmaster_shift_binds) do "
            "if kb ~= nil and tostring(kb) ~= 'HL.Keybind(expired)' then "
            "kb:set_enabled(false); kb:remove() end end "
            "_G.mxmaster_shift_binds = nil end"
        )
        try:
            subprocess.run(
                ["hyprctl", "eval", lua],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=1.0,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            pass

    def _install_hypr_shift_binds(self, left_act: dict[str, Any] | None, right_act: dict[str, Any] | None) -> None:
        entries: list[tuple[str, str]] = []
        if left_act:
            expr = action_to_hypr_lua(left_act)
            if expr:
                entries.append(("mouse:272", expr))
        if right_act:
            expr = action_to_hypr_lua(right_act)
            if expr:
                entries.append(("mouse:273", expr))
        if not entries:
            return
        lines = [
            "if _G.mxmaster_shift_timer then pcall(function() _G.mxmaster_shift_timer:stop() end) _G.mxmaster_shift_timer = nil end",
            "if _G.mxmaster_shift_binds then for _, kb in pairs(_G.mxmaster_shift_binds) do if kb ~= nil and tostring(kb) ~= 'HL.Keybind(expired)' then kb:set_enabled(false); kb:remove() end end end",
            "_G.mxmaster_shift_binds = {}",
        ]
        for key, expr in entries:
            lines.append(f'_G.mxmaster_shift_binds["{key}"] = hl.bind("{key}", {expr})')
        # 10-second safety fallback so Left/Right Click can never get stuck if the bridge exits unexpectedly.
        lines.append(
            "_G.mxmaster_shift_timer = hl.timer(function() "
            "if _G.mxmaster_shift_binds then "
            "for _, kb in pairs(_G.mxmaster_shift_binds) do "
            "if kb ~= nil and tostring(kb) ~= 'HL.Keybind(expired)' then kb:set_enabled(false); kb:remove() end end "
            "_G.mxmaster_shift_binds = nil end "
            "_G.mxmaster_shift_timer = nil end, { timeout = 10000, type = 'oneshot' })"
        )
        try:
            subprocess.run(
                ["hyprctl", "eval", "\n".join(lines)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=1.0,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            pass

    def _handle_shift_state_change(self, spec: ShiftSpec) -> None:
        """Dynamically intercept top-of-mouse buttons & scroll wheel while Thumb button is held."""
        dev = self.device
        if not spec.active:
            self._clear_hypr_shift_binds()
            if dev is None:
                return
            try:
                buttons = self.config.get("buttons") or {}
                for btn_id in ("middle", "mode_shift"):
                    d, r = button_needs_diversion(buttons.get(btn_id) or {})
                    dev.set_button_reporting(BUTTON_CIDS[btn_id], divert=d, raw_xy=r)
                if dev.has_feature(FEAT_HIRES_WHEEL):
                    sc_cfg = self.config.get("scroll") or {}
                    dev.set_hires_wheel(
                        hires=bool(sc_cfg.get("hires", True)),
                        invert=bool(sc_cfg.get("invertVertical", False)),
                        divert=False,
                    )
            except HidppError:
                pass
            return

        if spec.left_click or spec.right_click:
            self._install_hypr_shift_binds(spec.left_click, spec.right_click)
        if dev is None:
            return
        try:
            buttons = self.config.get("buttons") or {}
            if spec.need_middle:
                d, _ = button_needs_diversion(buttons.get("middle") or {})
                if not d:
                    dev.set_button_reporting(BUTTON_CIDS["middle"], divert=True, raw_xy=False)
            if spec.need_top:
                d, _ = button_needs_diversion(buttons.get("mode_shift") or {})
                if not d:
                    dev.set_button_reporting(BUTTON_CIDS["mode_shift"], divert=True, raw_xy=False)
            if spec.need_wheel and dev.has_feature(FEAT_HIRES_WHEEL):
                sc_cfg = self.config.get("scroll") or {}
                dev.set_hires_wheel(
                    hires=bool(sc_cfg.get("hires", True)),
                    invert=bool(sc_cfg.get("invertVertical", False)),
                    divert=True,
                )
        except HidppError:
            pass

    def _safe_read(self, fn: Any, current: Any) -> tuple[Any, bool]:
        """Run a HID++ read, returning (value, ok). Propagates fatal io_error."""
        try:
            return fn(), True
        except HidppError as exc:
            if exc.code == "io_error":
                raise
            return current, False

    def _ensure_scrolling_workspace(self) -> bool:
        """Switch active workspace to scrolling layout if needed. Returns True if a switch was triggered."""
        try:
            res = subprocess.run(
                ["hyprctl", "activeworkspace", "-j"],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=1.0,
                check=False,
            )
            if res.returncode == 0:
                ws = json.loads(res.stdout)
                if isinstance(ws, dict) and ws.get("tiledLayout") == "scrolling":
                    return False
            subprocess.Popen(
                ["omarchy-hyprland-workspace-layout-toggle", "scrolling"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return True
        except (OSError, ValueError, subprocess.SubprocessError):
            return False

    def _apply_hypr_scroll_speed(self, speed_percent: int) -> None:
        """Apply per-device scroll_factor to Logitech/MX mice in Hyprland Lua."""
        factor = max(0.1, min(2.0, round(int(speed_percent) / 100.0, 2)))
        try:
            res = subprocess.run(
                ["hyprctl", "devices", "-j"],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=1.5,
                check=False,
            )
            if res.returncode != 0:
                return
            data = json.loads(res.stdout)
            mice = data.get("mice") if isinstance(data, dict) else None
            if not isinstance(mice, list):
                return
            targets = [
                str(m["name"])
                for m in mice
                if isinstance(m, dict)
                and isinstance(m.get("name"), str)
                and ("logitech" in m["name"].lower() or "mx-master" in m["name"].lower() or "mx master" in m["name"].lower())
                and "consumer-control" not in m["name"].lower()
            ]
            if not targets:
                return
            lua = "\n".join(
                f"hl.device({{ name = {json.dumps(name)}, scroll_factor = {factor:.2f} }})"
                for name in targets
            )
            subprocess.run(
                ["hyprctl", "eval", lua],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=1.5,
                check=False,
            )
        except (OSError, ValueError, subprocess.SubprocessError):
            pass

    def _apply_config_to_device(self, sync_initial_from_hw: bool = False) -> None:
        dev = self.device
        if dev is None:
            return

        # Read hardware state resiliently; a single slow feature never drops the link.
        self.battery, _ = self._safe_read(dev.read_battery, self.battery)
        self.dpi_info, _ = self._safe_read(dev.read_dpi, self.dpi_info)
        self.smartshift, _ = self._safe_read(dev.read_smartshift, self.smartshift)
        self.hires, _ = self._safe_read(dev.read_hires_wheel, self.hires)
        self.thumbwheel, _ = self._safe_read(dev.read_thumbwheel, self.thumbwheel)
        self.hosts, _ = self._safe_read(dev.read_hosts, self.hosts)

        if sync_initial_from_hw and not self._config_existed:
            # First run: adopt current mouse DPI & scroll settings instead of jolting user's pointer!
            if self.dpi_info:
                self.config["dpi"] = self.dpi_info.current
            if self.smartshift:
                self.config["smartshift"]["wheelMode"] = self.smartshift.wheel_mode
                self.config["smartshift"]["enabled"] = self.smartshift.auto_disengage_enabled
                self.config["smartshift"]["sensitivity"] = self.smartshift.sensitivity
                self.config["smartshift"]["torque"] = self.smartshift.torque
            if self.hires:
                self.config["scroll"]["hires"] = self.hires.hires
                self.config["scroll"]["invertVertical"] = self.hires.invert
            if self.thumbwheel:
                self.config["thumbwheel"]["invertHorizontal"] = self.thumbwheel.invert
            save_config(self.config, self.cfg_path)
            self._config_existed = True
        else:
            # Apply saved user configuration to mouse hardware
            if self.dpi_info and self.config["dpi"] != self.dpi_info.current:
                val, ok = self._safe_read(lambda: dev.set_dpi(self.config["dpi"], self.dpi_info), self.dpi_info.current)
                if ok:
                    self.dpi_info.current = val
            if self.smartshift:
                ss_cfg = self.config["smartshift"]
                self.smartshift, _ = self._safe_read(
                    lambda: dev.set_smartshift(
                        wheel_mode=ss_cfg["wheelMode"],
                        auto_disengage_enabled=ss_cfg["enabled"],
                        sensitivity=ss_cfg["sensitivity"],
                        torque=ss_cfg["torque"] if self.smartshift and self.smartshift.enhanced else None,
                    ),
                    self.smartshift,
                )
            if self.hires:
                sc_cfg = self.config["scroll"]
                self.hires, _ = self._safe_read(
                    lambda: dev.set_hires_wheel(
                        hires=sc_cfg["hires"],
                        invert=sc_cfg["invertVertical"],
                        divert=False,
                    ),
                    self.hires,
                )

        # Always apply thumbwheel diversion + button diversions
        if dev.has_feature(FEAT_THUMBWHEEL):
            tw_cfg = self.config["thumbwheel"]
            self.thumbwheel, _ = self._safe_read(
                lambda: dev.set_thumbwheel(
                    invert=bool(tw_cfg["invertHorizontal"]),
                    divert=tw_cfg["mode"] != "default",
                ),
                self.thumbwheel,
            )

        if dev.has_feature(FEAT_REPROG_CONTROLS_V4):
            self._apply_button_diversions(dev)
        self._apply_hypr_scroll_speed(int((self.config.get("scroll") or {}).get("scrollSpeed", 100)))
        self._needs_resync = False

    def _refresh_light(self) -> None:
        """Fast, non-destructive refresh when the panel opens or mouse wakes."""
        dev = self.device
        if dev is None:
            return
        any_ok = False
        bat, ok = self._safe_read(dev.read_battery, self.battery)
        if ok:
            self.battery = bat
            any_ok = True
        dpi, ok = self._safe_read(dev.read_dpi, self.dpi_info)
        if ok:
            self.dpi_info = dpi
            any_ok = True
        ss, ok = self._safe_read(dev.read_smartshift, self.smartshift)
        if ok:
            self.smartshift = ss
            any_ok = True
        if any_ok:
            self._last_battery_poll = time.monotonic()
            if self._needs_resync:
                self._apply_config_to_device(sync_initial_from_hw=False)
        else:
            # Mouse is likely in shallow wireless sleep on the receiver; keep
            # the hidraw fd open and resync seamlessly on wake instead of
            # flashing DISCONNECTED.
            self._needs_resync = True

    def _apply_button_diversions(self, dev: MxMasterDevice) -> None:
        buttons_cfg = self.config.get("buttons") or {}
        for btn_id in BUTTON_ORDER:
            cid = BUTTON_CIDS.get(btn_id)
            if cid is None:
                continue
            divert, raw_xy = button_needs_diversion(buttons_cfg.get(btn_id) or {})
            try:
                dev.set_button_reporting(cid, divert=divert, raw_xy=raw_xy)
            except HidppError:
                pass

    def connect(self) -> None:
        self._last_reconnect_probe = time.monotonic()
        self._disconnect_device(restore_defaults=False)
        try:
            dev = find_and_open_mouse(preferred_dev_idx=self._last_dev_idx)
        except PermissionDeniedError as exc:
            self.status = "permission_denied"
            self.error_code = "permission_denied"
            self.error_message = exc.message
            self.publish_state()
            return
        except HidppError as exc:
            self.status = "disconnected"
            self.error_code = exc.code
            self.error_message = exc.message
            self.publish_state()
            return

        if dev is None:
            candidates = discover_hidraw_candidates()
            self.status = "disconnected"
            self.error_code = "not_found"
            if candidates:
                self.error_message = "Logitech receiver detected, waiting for MX Master mouse to wake up."
            else:
                self.error_message = "No Logitech MX Master mouse or Logi Bolt receiver detected."
            self.publish_state()
            return

        self.device = dev
        self._last_dev_idx = dev.dev_idx
        try:
            self._apply_config_to_device(sync_initial_from_hw=True)
            self.status = "connected"
            self.error_code = ""
            self.error_message = ""
            self._last_battery_poll = time.monotonic()
        except HidppError as exc:
            self._disconnect_device(restore_defaults=False)
            self.status = "disconnected"
            self.error_code = exc.code
            self.error_message = exc.message
        self.publish_state()

    def _handle_mouse_action(self, action_name: str) -> None:
        if self.device is None:
            return
        try:
            if action_name == "toggle_smartshift" and self.smartshift:
                next_mode = "freespin" if self.smartshift.wheel_mode == "ratchet" else "ratchet"
                self.config["smartshift"]["wheelMode"] = next_mode
                save_config(self.config, self.cfg_path)
                self.smartshift = self.device.set_smartshift(wheel_mode=next_mode)
                self.publish_state()
            elif action_name in ("cycle_dpi", "dpi_up", "dpi_down") and self.dpi_info:
                presets = self.config.get("dpiPresets") or [800, 1200, 1600, 2400, 3200]
                cur = self.dpi_info.current
                if action_name == "cycle_dpi":
                    higher = [p for p in presets if p > cur]
                    target = higher[0] if higher else presets[0]
                elif action_name == "dpi_up":
                    target = min(self.dpi_info.max_dpi, cur + 200)
                else:
                    target = max(self.dpi_info.min_dpi, cur - 200)
                new_dpi = self.device.set_dpi(target, self.dpi_info)
                self.dpi_info.current = new_dpi
                self.config["dpi"] = new_dpi
                save_config(self.config, self.cfg_path)
                self.publish_state()
            elif action_name == "next_host" and self.hosts and self.hosts.count > 1:
                next_idx = (self.hosts.current + 1) % self.hosts.count
                self.device.switch_host(next_idx)
        except HidppError:
            pass

    def _handle_action_feedback(self, source: str, label: str) -> None:
        self.last_feedback = f"{source}: {label}" if source else label
        self.last_feedback_time = time.monotonic()
        self.emit({"type": "feedback", "source": source, "label": label})

    def _process_hid_packets(self) -> None:
        dev = self.device
        if dev is None:
            return
        try:
            packets = dev.transport.drain_notifications()
        except HidppError as exc:
            self._disconnect_device(restore_defaults=False)
            self.status = "disconnected"
            self.error_code = exc.code
            self.error_message = "Mouse disconnected."
            self.publish_state()
            return

        state_dirty = False
        saw_activity = False
        for raw in packets:
            event = dev.parse_notification(raw)
            if event is None:
                continue
            if event.kind == "buttons":
                saw_activity = True
                self.input_engine.handle_buttons_event(event.payload["cids"], self.config)
            elif event.kind == "raw_xy":
                saw_activity = True
                self.input_engine.handle_raw_xy(event.payload["dx"], event.payload["dy"])
            elif event.kind == "thumbwheel":
                saw_activity = True
                self.input_engine.handle_thumbwheel(event.payload, self.config)
            elif event.kind == "wheel":
                saw_activity = True
                self.input_engine.handle_wheel(event.payload, self.config)
            elif event.kind == "battery":
                saw_activity = True
                self.battery = event.payload["battery"]
                state_dirty = True
            elif event.kind == "connect":
                if event.payload.get("connected"):
                    try:
                        self._apply_config_to_device(sync_initial_from_hw=False)
                        self.status = "connected"
                        self.error_code = ""
                        self.error_message = ""
                    except HidppError:
                        self._needs_resync = True
                    state_dirty = True
                else:
                    # Mouse entered radio sleep or switched host; keep fd open so
                    # wake-up is instant instead of closing and re-scanning.
                    self.input_engine.reset()
                    self._needs_resync = True
        if saw_activity and self._needs_resync:
            try:
                self._apply_config_to_device(sync_initial_from_hw=False)
                self.status = "connected"
                self.error_code = ""
                self.error_message = ""
                state_dirty = True
            except HidppError:
                pass
        if state_dirty:
            self.publish_state()

    def handle_command(self, message: dict[str, Any]) -> None:
        method = str(message.get("method") or message.get("type") or "").strip()
        req_id = message.get("id")

        def reply_ok(extra: dict[str, Any] | None = None) -> None:
            if req_id is not None:
                self.emit({"type": "response", "id": req_id, "ok": True, **(extra or {})})

        def reply_err(code: str, detail: str) -> None:
            if req_id is not None:
                self.emit({"type": "response", "id": req_id, "ok": False, "code": code, "message": detail})

        if method == "shutdown":
            self._running = False
            reply_ok()
            return

        if method in ("get_state", "status"):
            self.publish_state()
            reply_ok()
            return

        if method == "refresh":
            if self.device is None:
                self.connect()
            else:
                try:
                    self._refresh_light()
                    self.publish_state()
                except HidppError:
                    self.connect()
            reply_ok()
            return

        if method == "set_dpi":
            try:
                dpi = int(message.get("dpi", self.config["dpi"]))
            except (TypeError, ValueError):
                reply_err("invalid_dpi", "DPI must be an integer")
                return
            self.config["dpi"] = max(200, min(8000, round(dpi / 50) * 50))
            save_config(self.config, self.cfg_path)
            if self.device:
                try:
                    actual = self.device.set_dpi(self.config["dpi"], self.dpi_info)
                    if self.dpi_info:
                        self.dpi_info.current = actual
                    self.config["dpi"] = actual
                    save_config(self.config, self.cfg_path)
                except HidppError as exc:
                    if exc.code in SLEEP_ERROR_CODES:
                        self._needs_resync = True
                        if self.dpi_info:
                            self.dpi_info.current = self.config["dpi"]
                    else:
                        reply_err(exc.code, exc.message)
                        self.connect()
                        return
            self.publish_state()
            reply_ok()
            return

        if method == "set_smartshift":
            ss = self.config["smartshift"]
            if "wheelMode" in message:
                ss["wheelMode"] = "freespin" if message["wheelMode"] == "freespin" else "ratchet"
            if "enabled" in message:
                ss["enabled"] = bool(message["enabled"])
            if "sensitivity" in message:
                ss["sensitivity"] = max(1, min(100, int(message["sensitivity"])))
            if "torque" in message:
                ss["torque"] = max(1, min(100, int(message["torque"])))
            save_config(self.config, self.cfg_path)
            if self.device:
                try:
                    self.smartshift = self.device.set_smartshift(
                        wheel_mode=ss["wheelMode"],
                        auto_disengage_enabled=ss["enabled"],
                        sensitivity=ss["sensitivity"],
                        torque=ss["torque"] if (self.smartshift and self.smartshift.enhanced) else None,
                    )
                except HidppError as exc:
                    if exc.code in SLEEP_ERROR_CODES:
                        self._needs_resync = True
                    else:
                        reply_err(exc.code, exc.message)
                        return
            self.publish_state()
            reply_ok()
            return

        if method == "toggle_smartshift":
            next_mode = "freespin" if self.config["smartshift"]["wheelMode"] == "ratchet" else "ratchet"
            self.handle_command({"id": req_id, "method": "set_smartshift", "wheelMode": next_mode})
            return

        if method == "set_scroll":
            sc = self.config["scroll"]
            if "hires" in message:
                sc["hires"] = bool(message["hires"])
            if "invertVertical" in message:
                sc["invertVertical"] = bool(message["invertVertical"])
            if "scrollSpeed" in message:
                try:
                    sc["scrollSpeed"] = max(10, min(200, round(int(message["scrollSpeed"]) / 10) * 10))
                except (TypeError, ValueError):
                    pass
            self.config = save_config(self.config, self.cfg_path)
            if "scrollSpeed" in message:
                self._apply_hypr_scroll_speed(self.config["scroll"]["scrollSpeed"])
            if self.device and ("hires" in message or "invertVertical" in message):
                try:
                    self.hires = self.device.set_hires_wheel(hires=sc["hires"], invert=sc["invertVertical"], divert=False)
                except HidppError as exc:
                    if exc.code in SLEEP_ERROR_CODES:
                        self._needs_resync = True
                    else:
                        reply_err(exc.code, exc.message)
                        return
            self.publish_state()
            reply_ok()
            return

        if method == "set_thumbwheel":
            tw = self.config["thumbwheel"]
            if "mode" in message:
                tw["mode"] = str(message["mode"])
            if "invertHorizontal" in message:
                tw["invertHorizontal"] = bool(message["invertHorizontal"])
            if "autoEnableScrolling" in message:
                tw["autoEnableScrolling"] = bool(message["autoEnableScrolling"])
            if "stepThreshold" in message:
                tw["stepThreshold"] = int(message["stepThreshold"])
            self.config = save_config(self.config, self.cfg_path)
            if self.device:
                try:
                    self.thumbwheel = self.device.set_thumbwheel(
                        invert=self.config["thumbwheel"]["invertHorizontal"],
                        divert=self.config["thumbwheel"]["mode"] != "default",
                    )
                except HidppError as exc:
                    if exc.code in SLEEP_ERROR_CODES:
                        self._needs_resync = True
                    else:
                        reply_err(exc.code, exc.message)
                        return
            self.publish_state()
            reply_ok()
            return

        if method == "set_button":
            btn_id = str(message.get("button", "")).strip()
            if btn_id not in BUTTON_ORDER:
                reply_err("invalid_button", f"Unknown button: {btn_id}")
                return
            btn_cfg = normalize_button(message.get("config"), default_config()["buttons"][btn_id])
            self.config["buttons"][btn_id] = btn_cfg
            self.config = save_config(self.config, self.cfg_path)
            if self.device:
                self._apply_button_diversions(self.device)
            self.publish_state()
            reply_ok()
            return

        if method == "set_host":
            if not self.device:
                reply_err("disconnected", "Mouse is not connected")
                return
            try:
                host_idx = int(message.get("host", 0))
                self.device.switch_host(host_idx)
            except (TypeError, ValueError, HidppError) as exc:
                reply_err("host_error", str(exc))
                return
            self.status = "disconnected"
            self.error_code = "switched_host"
            self.error_message = f"Switched mouse to Host {host_idx + 1}."
            self.publish_state()
            reply_ok()
            return

        if method == "set_expanded_hyprland":
            self.config["expandedHyprland"] = bool(message.get("enabled", False))
            self.config = save_config(self.config, self.cfg_path)
            self.publish_state()
            reply_ok()
            return

        if method == "hypr_dispatch":
            expr = str(message.get("expr", "")).strip()
            if expr:
                self.runner.execute({"type": "hypr", "value": expr}, source="window_menu")
            reply_ok()
            return

        if method == "reset_defaults":
            self.config = save_config(default_config(), self.cfg_path)
            if self.device:
                try:
                    self._apply_config_to_device(sync_initial_from_hw=False)
                except HidppError:
                    pass
            self.publish_state()
            reply_ok()
            return

        reply_err("unknown_method", f"Unknown method: {method}")

    def _read_stdin(self) -> None:
        try:
            chunk = os.read(sys.stdin.fileno(), 8192)
        except OSError:
            self._running = False
            return
        if not chunk:
            self._running = False
            return
        self._stdin_buffer += chunk.decode("utf-8", errors="replace")
        while "\n" in self._stdin_buffer:
            line, self._stdin_buffer = self._stdin_buffer.split("\n", 1)
            text = line.strip()
            if not text:
                continue
            try:
                msg = json.loads(text)
            except ValueError:
                continue
            if isinstance(msg, dict):
                self.handle_command(msg)

    def run(self) -> int:
        stdin_fd = sys.stdin.fileno()
        self.emit({"type": "hello", "pid": os.getpid()})
        self.connect()

        while self._running:
            fds = [stdin_fd]
            if self.device is not None and self.device.fd >= 0:
                fds.append(self.device.fd)

            try:
                ready, _, _ = select.select(fds, [], [], 0.5)
            except InterruptedError:
                continue
            except (OSError, ValueError):
                self._disconnect_device(restore_defaults=False)
                self.status = "disconnected"
                self.publish_state()
                continue

            if stdin_fd in ready:
                self._read_stdin()
                if not self._running:
                    break

            if self.device is not None and self.device.fd in ready:
                self._process_hid_packets()

            now = time.monotonic()
            if self.device is None:
                if now - self._last_reconnect_probe >= RECONNECT_POLL_SECONDS:
                    self.connect()
            elif now - self._last_battery_poll >= BATTERY_POLL_SECONDS:
                self._last_battery_poll = now
                try:
                    bat = self.device.read_battery()
                    if bat is not None:
                        self.battery = bat
                    if self._needs_resync:
                        self._apply_config_to_device(sync_initial_from_hw=False)
                    self.publish_state()
                except HidppError as exc:
                    if exc.code in SLEEP_ERROR_CODES:
                        # Mouse is resting/asleep; keep the receiver fd open and
                        # preserve last known state until the mouse wakes up.
                        self._needs_resync = True
                    else:
                        self.connect()

        self._clear_hypr_shift_binds()
        self._disconnect_device(restore_defaults=True)
        return 0


def main() -> int:
    bridge = MxMasterBridge()

    def _stop(_signum: int, _frame: Any) -> None:
        bridge._running = False

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    return bridge.run()


if __name__ == "__main__":
    raise SystemExit(main())
