"""Pure-stdlib Logitech HID++ 2.0 protocol client over Linux /dev/hidraw*.

Supports Logi Bolt receivers (046d:c548), Unifying receivers (046d:c52b),
and direct Bluetooth LE MX Master mice (046d:b034, 046d:b023, 046d:b028, etc.).
"""

from __future__ import annotations

import errno
import glob
import os
import select
import struct
import time
from dataclasses import dataclass, field
from typing import Callable

LOGITECH_VENDOR_ID = 0x046D

RECEIVER_PIDS = {
    0xC548: "Logi Bolt",
    0xC52B: "Unifying",
    0xC52F: "Nano",
    0xC532: "Unifying",
    0xC534: "Nano",
    0xC539: "Lightspeed",
    0xC547: "Lightspeed",
}

DIRECT_MOUSE_PIDS = {
    0xB034: "MX Master 3S",
    0xB023: "MX Master 3",
    0xB028: "MX Master 3 for Mac",
    0xB019: "MX Master 2S",
    0xB037: "MX Anywhere 3S",
    0xB025: "MX Anywhere 3",
    0xB01E: "MX Master",
}

HIDPP_SHORT_ID = 0x10
HIDPP_LONG_ID = 0x11
HIDPP_SHORT_LEN = 7
HIDPP_LONG_LEN = 20
SW_ID = 0x0A

# HID++ 2.0 Feature IDs
FEAT_ROOT = 0x0000
FEAT_FEATURE_SET = 0x0001
FEAT_DEVICE_NAME = 0x0005
FEAT_BATTERY_STATUS = 0x1000
FEAT_UNIFIED_BATTERY = 0x1004
FEAT_CHANGE_HOST = 0x1814
FEAT_HOSTS_INFO = 0x1815
FEAT_REPROG_CONTROLS_V4 = 0x1B04
FEAT_SMARTSHIFT = 0x2110
FEAT_SMARTSHIFT_ENHANCED = 0x2111
FEAT_HIRES_WHEEL = 0x2121
FEAT_THUMBWHEEL = 0x2150
FEAT_ADJUSTABLE_DPI = 0x2201

# Known MX Master 3S button Control IDs (CIDs)
BUTTON_CIDS = {
    "middle": 0x0052,
    "back": 0x0053,
    "forward": 0x0056,
    "gesture": 0x00C3,
    "mode_shift": 0x00C4,
}
CID_TO_BUTTON = {cid: key for key, cid in BUTTON_CIDS.items()}

CHARGING_STATUS_MAP = {
    0: "discharging",
    1: "charging",
    2: "slow_charge",
    3: "full",
    4: "invalid",
    5: "thermal_error",
}

BATTERY_1000_STATUS_MAP = {
    0: "discharging",
    1: "charging",
    2: "almost_full",
    3: "full",
    4: "slow_charge",
    5: "invalid",
    6: "thermal_error",
}

HOST_OS_MAP = {
    0: "Unknown",
    1: "Windows",
    2: "Win7",
    3: "Win8",
    4: "Win10",
    5: "MacOS",
    6: "Android",
    7: "iOS",
    8: "Linux",
    9: "ChromeOS",
}


class HidppError(Exception):
    """Base error for HID++ transport and protocol failures."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class PermissionDeniedError(HidppError):
    """Raised when a matching Logitech hidraw node exists but cannot be opened."""

    def __init__(self, path: str) -> None:
        super().__init__(
            "permission_denied",
            f"Permission denied opening {path}. Install the udev rule to grant user access.",
        )
        self.path = path


@dataclass
class HidrawCandidate:
    path: str
    bus: int
    vendor_id: int
    product_id: int
    name: str
    is_receiver: bool
    connection_label: str


@dataclass
class ControlInfo:
    cid: int
    tid: int
    flags: int
    pos: int
    group: int
    gmask: int
    additional_flags: int

    @property
    def divertable(self) -> bool:
        return bool(self.flags & 0x20)

    @property
    def raw_xy(self) -> bool:
        return bool(self.additional_flags & 0x01)


@dataclass
class BatteryReading:
    percent: int | None
    level: str
    status: str


@dataclass
class DpiInfo:
    current: int
    default: int
    min_dpi: int
    max_dpi: int
    step: int


@dataclass
class SmartShiftInfo:
    wheel_mode: str  # "ratchet" | "freespin"
    auto_disengage_enabled: bool
    sensitivity: int  # 1..100 user-facing sensitivity (higher = easier to shift)
    raw_auto_disengage: int
    torque: int  # 1..100 (for 0x2111)
    enhanced: bool


@dataclass
class HiResWheelInfo:
    hires: bool
    invert: bool
    divert: bool


@dataclass
class ThumbwheelInfo:
    invert: bool
    divert: bool


@dataclass
class HostEntry:
    index: int
    paired: bool
    os_name: str
    name: str


@dataclass
class HostsSummary:
    current: int  # 0-based
    count: int
    hosts: list[HostEntry] = field(default_factory=list)


@dataclass
class HidppEvent:
    kind: str  # "buttons" | "raw_xy" | "thumbwheel" | "battery" | "connect"
    payload: dict


def parse_uevent(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in text.splitlines():
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def parse_hid_id(hid_id: str) -> tuple[int, int, int] | None:
    parts = hid_id.strip().split(":")
    if len(parts) != 3:
        return None
    try:
        return int(parts[0], 16), int(parts[1], 16), int(parts[2], 16)
    except ValueError:
        return None


def descriptor_supports_hidpp(descriptor: bytes) -> bool:
    """Check whether a USB/BLE HID report descriptor declares HID++ reports.

    HID++ devices declare vendor usage page 0xFF00 (`06 00 ff`) and long report
    ID 0x11 (`85 11`) or short report ID 0x10 (`85 10`).
    """
    if not descriptor:
        return False
    has_vendor_page = b"\x06\x00\xff" in descriptor
    has_long = b"\x85\x11" in descriptor
    has_short = b"\x85\x10" in descriptor
    return has_vendor_page and (has_long or has_short)


def discover_hidraw_candidates(sysfs_root: str = "/sys/class/hidraw") -> list[HidrawCandidate]:
    """Discover Logitech HID++ hidraw nodes from sysfs."""
    candidates: list[HidrawCandidate] = []
    pattern = os.path.join(sysfs_root, "hidraw*")
    for entry in sorted(glob.glob(pattern)):
        node_name = os.path.basename(entry)
        dev_dir = os.path.join(entry, "device")
        uevent_path = os.path.join(dev_dir, "uevent")
        desc_path = os.path.join(dev_dir, "report_descriptor")
        try:
            with open(uevent_path, "r", encoding="utf-8", errors="replace") as fh:
                uevent = parse_uevent(fh.read())
        except OSError:
            continue

        parsed = parse_hid_id(uevent.get("HID_ID", ""))
        if not parsed:
            continue
        bus, vendor_id, product_id = parsed
        if vendor_id != LOGITECH_VENDOR_ID:
            continue

        try:
            with open(desc_path, "rb") as fh:
                desc = fh.read(4096)
        except OSError:
            continue

        if not descriptor_supports_hidpp(desc):
            continue

        is_receiver = product_id in RECEIVER_PIDS
        if is_receiver:
            conn_label = RECEIVER_PIDS[product_id]
        elif bus == 0x0005:
            conn_label = "Bluetooth"
        else:
            conn_label = "USB"

        candidates.append(
            HidrawCandidate(
                path=os.path.join("/dev", node_name),
                bus=bus,
                vendor_id=vendor_id,
                product_id=product_id,
                name=uevent.get("HID_NAME", "").strip(),
                is_receiver=is_receiver,
                connection_label=conn_label,
            )
        )
    return candidates


def build_long_report(dev_idx: int, feat_idx: int, func_id: int, params: bytes = b"", sw_id: int = SW_ID) -> bytes:
    header = bytes([HIDPP_LONG_ID, dev_idx & 0xFF, feat_idx & 0xFF, ((func_id & 0x0F) << 4) | (sw_id & 0x0F)])
    padded = (params[:16]).ljust(16, b"\x00")
    return header + padded


def build_short_report(dev_idx: int, feat_idx: int, func_id: int, params: bytes = b"", sw_id: int = SW_ID) -> bytes:
    header = bytes([HIDPP_SHORT_ID, dev_idx & 0xFF, feat_idx & 0xFF, ((func_id & 0x0F) << 4) | (sw_id & 0x0F)])
    padded = (params[:3]).ljust(3, b"\x00")
    return header + padded


def parse_dpi_list(payload: bytes) -> tuple[int, int, int]:
    """Parse HID++ 0x2201 getSensorDpiList payload into (min_dpi, max_dpi, step)."""
    values: list[int] = []
    step = 50
    for i in range(0, len(payload) - 1, 2):
        entry = (payload[i] << 8) | payload[i + 1]
        if entry == 0:
            break
        if entry >= 0xE000:
            step = max(1, entry - 0xE000)
        else:
            values.append(entry)
    if not values:
        return 200, 8000, 50
    return min(values), max(values), step


def sensitivity_to_raw_disengage(sensitivity: int) -> int:
    """Convert user sensitivity (1..100, higher=easier to free-spin) to raw threshold (50..1)."""
    clamped = max(1, min(100, int(sensitivity)))
    # Map 100 -> 1 (easiest to disengage), 1 -> 50 (hardest to disengage)
    raw = round(50 - (clamped - 1) * (49.0 / 99.0))
    return max(1, min(50, raw))


def raw_disengage_to_sensitivity(raw: int) -> int:
    """Convert raw auto_disengage threshold (1..50, 255=off) to user sensitivity (1..100)."""
    if raw <= 0 or raw >= 255:
        return 50
    clamped = max(1, min(50, int(raw)))
    sens = round(100 - (clamped - 1) * (99.0 / 49.0))
    return max(1, min(100, sens))


def parse_unified_battery(params: bytes) -> BatteryReading:
    soc = params[0] if len(params) > 0 else 0
    level_mask = params[1] if len(params) > 1 else 0
    status_code = params[2] if len(params) > 2 else 0

    if level_mask & 0x08:
        level = "full"
    elif level_mask & 0x04:
        level = "good"
    elif level_mask & 0x02:
        level = "low"
    elif level_mask & 0x01:
        level = "critical"
    else:
        level = "unknown"

    percent = soc if 0 < soc <= 100 else None
    if percent is None and level != "unknown":
        percent = {"critical": 5, "low": 20, "good": 60, "full": 100}.get(level)

    status = CHARGING_STATUS_MAP.get(status_code, "discharging")
    return BatteryReading(percent=percent, level=level, status=status)


def parse_battery_1000(params: bytes) -> BatteryReading:
    soc = params[0] if len(params) > 0 else 0
    status_code = params[2] if len(params) > 2 else 0
    percent = soc if 0 <= soc <= 100 else None
    if percent is None:
        level = "unknown"
    elif percent >= 90:
        level = "full"
    elif percent >= 30:
        level = "good"
    elif percent >= 15:
        level = "low"
    else:
        level = "critical"
    status = BATTERY_1000_STATUS_MAP.get(status_code, "discharging")
    return BatteryReading(percent=percent, level=level, status=status)


def parse_diverted_buttons(params: bytes) -> set[int]:
    cids: set[int] = set()
    for i in range(0, min(len(params), 8), 2):
        cid = (params[i] << 8) | params[i + 1]
        if cid == 0:
            break
        cids.add(cid)
    return cids


def parse_raw_xy(params: bytes) -> tuple[int, int]:
    if len(params) < 4:
        return 0, 0
    dx, dy = struct.unpack(">hh", params[:4])
    return dx, dy


def parse_thumbwheel_event(params: bytes) -> dict:
    if len(params) < 6:
        return {"rotation": 0, "timestamp": 0, "status": 0, "single_tap": False, "touch": False}
    rotation, timestamp = struct.unpack(">hH", params[:4])
    status = params[4]
    flags = params[5]
    return {
        "rotation": rotation,
        "timestamp": timestamp,
        "status": status,
        "single_tap": bool(flags & 0x01),
        "touch": bool(flags & 0x04),
    }


def parse_hires_wheel_event(params: bytes) -> dict:
    if len(params) < 3:
        return {"delta": 0, "hires": False}
    flags = params[0]
    (delta,) = struct.unpack(">h", params[1:3])
    return {
        "delta": delta,
        "hires": bool(flags & 0x10),
    }


class HidppTransport:
    """Low-level non-blocking hidraw transport supporting request/reply and async events."""

    def __init__(self, fd: int, path: str) -> None:
        self.fd = fd
        self.path = path
        self.pending_notifications: list[bytes] = []
        self._next_sw_id = SW_ID

    def _allocate_sw_id(self) -> int:
        """Rotate the HID++ software ID (1..15) so each request has a distinct reply tag.

        Many replies share identical headers (e.g. every root getFeature reply is
        feat=0x00 fn=0). With a fixed software ID, a late reply to a timed-out
        request would be accepted as the answer to the next request, silently
        shifting the feature-index table. Software ID 0 is reserved for device
        notifications, so it is never used.
        """
        sw_id = self._next_sw_id
        self._next_sw_id = 1 if sw_id >= 0x0F else sw_id + 1
        return sw_id

    @classmethod
    def open(cls, path: str) -> "HidppTransport":
        try:
            fd = os.open(path, os.O_RDWR | os.O_NONBLOCK)
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EPERM):
                raise PermissionDeniedError(path) from exc
            raise HidppError("open_failed", f"Failed to open {path}: {exc}") from exc
        return cls(fd, path)

    def close(self) -> None:
        if self.fd >= 0:
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.fd = -1

    def write(self, packet: bytes) -> None:
        if self.fd < 0:
            raise HidppError("closed", "HID transport is closed")
        try:
            os.write(self.fd, packet)
        except OSError as exc:
            raise HidppError("io_error", f"HID write failed: {exc}") from exc

    def read_available(self) -> list[bytes]:
        packets: list[bytes] = []
        if self.fd < 0:
            return packets
        while True:
            try:
                data = os.read(self.fd, 64)
            except BlockingIOError:
                break
            except OSError as exc:
                if exc.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
                    break
                raise HidppError("io_error", f"HID read failed: {exc}") from exc
            if not data:
                break
            packets.append(data)
        return packets

    def drain_notifications(self) -> list[bytes]:
        items = list(self.pending_notifications)
        self.pending_notifications.clear()
        items.extend(self.read_available())
        return items

    def request(
        self,
        dev_idx: int,
        feat_idx: int,
        func_id: int,
        params: bytes = b"",
        timeout: float = 0.8,
        sw_id: int | None = None,
        retries: int = 1,
    ) -> bytes:
        if sw_id is None:
            sw_id = self._allocate_sw_id()
        packet = build_long_report(dev_idx, feat_idx, func_id, params, sw_id=sw_id)
        expected_fn_sw = ((func_id & 0x0F) << 4) | (sw_id & 0x0F)
        last_err: HidppError | None = None

        for attempt in range(max(1, retries + 1)):
            # Drain any stale notifications queued in the kernel buffer before sending.
            for stale in self.read_available():
                self.pending_notifications.append(stale)
            self.write(packet)
            deadline = time.monotonic() + timeout

            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    last_err = HidppError(
                        "timeout",
                        f"HID++ request timed out (feat=0x{feat_idx:02x}, fn={func_id})",
                    )
                    break
                ready, _, _ = select.select([self.fd], [], [], min(remaining, 0.05))
                if not ready:
                    continue
                for raw in self.read_available():
                    if len(raw) < 7 or raw[0] not in (HIDPP_SHORT_ID, HIDPP_LONG_ID):
                        continue
                    r_dev = raw[1]
                    r_feat = raw[2]
                    r_fn_sw = raw[3]
                    if r_dev != (dev_idx & 0xFF):
                        self.pending_notifications.append(raw)
                        continue
                    # HID++ 1.0 error (sub_id 0x8F)
                    if r_feat == 0x8F and raw[3] == (feat_idx & 0xFF) and raw[4] == expected_fn_sw:
                        err_code = raw[5]
                        raise HidppError(f"hidpp1_err_{err_code:02x}", f"HID++ 1.0 error 0x{err_code:02x}")
                    # HID++ 2.0 error (feat_idx 0xFF)
                    if r_feat == 0xFF and raw[3] == (feat_idx & 0xFF) and raw[4] == expected_fn_sw:
                        err_code = raw[5]
                        raise HidppError(f"hidpp2_err_{err_code:02x}", f"HID++ 2.0 error 0x{err_code:02x}")
                    if r_feat == (feat_idx & 0xFF) and r_fn_sw == expected_fn_sw:
                        return raw[4:]
                    self.pending_notifications.append(raw)
            if attempt < retries:
                time.sleep(0.03)

        assert last_err is not None
        raise last_err


class MxMasterDevice:
    """High-level HID++ 2.0 interface for an MX Master 3S (or compatible MX mouse)."""

    def __init__(
        self,
        transport: HidppTransport,
        dev_idx: int,
        candidate: HidrawCandidate,
        protocol_version: str,
        name: str,
        features: dict[int, int],
    ) -> None:
        self.transport = transport
        self.dev_idx = dev_idx
        self.candidate = candidate
        self.protocol_version = protocol_version
        self.name = name
        self.features = features  # feature_id -> feature_index
        self.index_to_feature = {idx: fid for fid, idx in features.items()}
        self.controls: dict[int, ControlInfo] = {}

    @property
    def fd(self) -> int:
        return self.transport.fd

    def close(self) -> None:
        self.transport.close()

    def has_feature(self, feature_id: int) -> bool:
        return feature_id in self.features

    def call(self, feature_id: int, func_id: int, params: bytes = b"", timeout: float = 0.6) -> bytes:
        feat_idx = self.features.get(feature_id)
        if feat_idx is None:
            raise HidppError("unsupported", f"Feature 0x{feature_id:04x} not supported")
        return self.transport.request(self.dev_idx, feat_idx, func_id, params, timeout=timeout)

    def read_battery(self) -> BatteryReading | None:
        if self.has_feature(FEAT_UNIFIED_BATTERY):
            resp = self.call(FEAT_UNIFIED_BATTERY, 1)
            return parse_unified_battery(resp)
        if self.has_feature(FEAT_BATTERY_STATUS):
            resp = self.call(FEAT_BATTERY_STATUS, 0)
            return parse_battery_1000(resp)
        return None

    def read_dpi(self) -> DpiInfo | None:
        if not self.has_feature(FEAT_ADJUSTABLE_DPI):
            return None
        list_resp = self.call(FEAT_ADJUSTABLE_DPI, 1, bytes([0]))
        min_dpi, max_dpi, step = parse_dpi_list(list_resp[1:])
        cur_resp = self.call(FEAT_ADJUSTABLE_DPI, 2, bytes([0]))
        current = (cur_resp[1] << 8) | cur_resp[2]
        default = (cur_resp[3] << 8) | cur_resp[4]
        if current == 0:
            current = default or 1000
        return DpiInfo(
            current=current,
            default=default or 1000,
            min_dpi=min_dpi,
            max_dpi=max_dpi,
            step=step,
        )

    def set_dpi(self, dpi: int, dpi_info: DpiInfo | None = None) -> int:
        info = dpi_info or self.read_dpi()
        min_dpi = info.min_dpi if info else 200
        max_dpi = info.max_dpi if info else 8000
        step = info.step if info else 50
        clamped = max(min_dpi, min(max_dpi, int(dpi)))
        snapped = min_dpi + round((clamped - min_dpi) / step) * step
        snapped = max(min_dpi, min(max_dpi, snapped))
        self.call(FEAT_ADJUSTABLE_DPI, 3, bytes([0, (snapped >> 8) & 0xFF, snapped & 0xFF]))
        readback = self.read_dpi()
        return readback.current if readback else snapped

    def read_smartshift(self) -> SmartShiftInfo | None:
        if self.has_feature(FEAT_SMARTSHIFT_ENHANCED):
            resp = self.call(FEAT_SMARTSHIFT_ENHANCED, 1)
            mode = "freespin" if resp[0] == 1 else "ratchet"
            raw_auto = resp[1]
            torque = resp[2] if len(resp) > 2 and resp[2] > 0 else 50
            enabled = raw_auto != 0xFF and raw_auto != 0
            return SmartShiftInfo(
                wheel_mode=mode,
                auto_disengage_enabled=enabled,
                sensitivity=raw_disengage_to_sensitivity(raw_auto),
                raw_auto_disengage=raw_auto,
                torque=torque,
                enhanced=True,
            )
        if self.has_feature(FEAT_SMARTSHIFT):
            resp = self.call(FEAT_SMARTSHIFT, 0)
            mode = "freespin" if resp[0] == 1 else "ratchet"
            raw_auto = resp[1]
            enabled = raw_auto != 0xFF and raw_auto != 0
            return SmartShiftInfo(
                wheel_mode=mode,
                auto_disengage_enabled=enabled,
                sensitivity=raw_disengage_to_sensitivity(raw_auto),
                raw_auto_disengage=raw_auto,
                torque=50,
                enhanced=False,
            )
        return None

    def set_smartshift(
        self,
        wheel_mode: str | None = None,
        auto_disengage_enabled: bool | None = None,
        sensitivity: int | None = None,
        torque: int | None = None,
    ) -> SmartShiftInfo | None:
        mode_byte = 0
        if wheel_mode == "freespin":
            mode_byte = 1
        elif wheel_mode == "ratchet":
            mode_byte = 2

        if auto_disengage_enabled is False:
            auto_byte = 0xFF
        elif auto_disengage_enabled is True:
            auto_byte = sensitivity_to_raw_disengage(sensitivity if sensitivity is not None else 50)
        elif sensitivity is not None:
            auto_byte = sensitivity_to_raw_disengage(sensitivity)
        else:
            auto_byte = 0

        if self.has_feature(FEAT_SMARTSHIFT_ENHANCED):
            torque_byte = max(1, min(100, int(torque))) if torque is not None else 0
            self.call(FEAT_SMARTSHIFT_ENHANCED, 2, bytes([mode_byte, auto_byte, torque_byte]))
            return self.read_smartshift()
        if self.has_feature(FEAT_SMARTSHIFT):
            self.call(FEAT_SMARTSHIFT, 1, bytes([mode_byte, auto_byte, auto_byte]))
            return self.read_smartshift()
        return None

    def read_hires_wheel(self) -> HiResWheelInfo | None:
        if not self.has_feature(FEAT_HIRES_WHEEL):
            return None
        resp = self.call(FEAT_HIRES_WHEEL, 1)
        flags = resp[0]
        return HiResWheelInfo(
            divert=bool(flags & 0x01),
            hires=bool(flags & 0x02),
            invert=bool(flags & 0x04),
        )

    def set_hires_wheel(self, hires: bool, invert: bool, divert: bool = False) -> HiResWheelInfo | None:
        if not self.has_feature(FEAT_HIRES_WHEEL):
            return None
        flags = (0x01 if divert else 0) | (0x02 if hires else 0) | (0x04 if invert else 0)
        self.call(FEAT_HIRES_WHEEL, 2, bytes([flags]))
        return self.read_hires_wheel()

    def read_thumbwheel(self) -> ThumbwheelInfo | None:
        if not self.has_feature(FEAT_THUMBWHEEL):
            return None
        resp = self.call(FEAT_THUMBWHEEL, 1)
        return ThumbwheelInfo(
            divert=resp[0] == 1,
            invert=bool(resp[1] & 0x01),
        )

    def set_thumbwheel(self, invert: bool, divert: bool) -> ThumbwheelInfo | None:
        if not self.has_feature(FEAT_THUMBWHEEL):
            return None
        mode = 1 if divert else 0
        flags = 0x01 if invert else 0x00
        self.call(FEAT_THUMBWHEEL, 2, bytes([mode, flags]))
        return self.read_thumbwheel()

    def read_controls(self) -> dict[int, ControlInfo]:
        if not self.has_feature(FEAT_REPROG_CONTROLS_V4):
            return {}
        count = self.call(FEAT_REPROG_CONTROLS_V4, 0)[0]
        controls: dict[int, ControlInfo] = {}
        for idx in range(count):
            resp = self.call(FEAT_REPROG_CONTROLS_V4, 1, bytes([idx]))
            cid = (resp[0] << 8) | resp[1]
            tid = (resp[2] << 8) | resp[3]
            controls[cid] = ControlInfo(
                cid=cid,
                tid=tid,
                flags=resp[4],
                pos=resp[5],
                group=resp[6],
                gmask=resp[7],
                additional_flags=resp[8] if len(resp) > 8 else 0,
            )
        self.controls = controls
        return controls

    def set_button_reporting(self, cid: int, divert: bool, raw_xy: bool = False) -> None:
        if not self.has_feature(FEAT_REPROG_CONTROLS_V4):
            return
        ctrl = self.controls.get(cid)
        if ctrl and not ctrl.divertable:
            return
        flags = 0x02 | (0x01 if divert else 0x00)
        if ctrl is None or ctrl.raw_xy:
            flags |= 0x20 | (0x10 if (divert and raw_xy) else 0x00)
        params = bytes([(cid >> 8) & 0xFF, cid & 0xFF, flags, 0x00, 0x00])
        self.call(FEAT_REPROG_CONTROLS_V4, 3, params)

    def read_hosts(self) -> HostsSummary | None:
        if not self.has_feature(FEAT_CHANGE_HOST):
            return None
        resp = self.call(FEAT_CHANGE_HOST, 0)
        count = resp[0]
        current = resp[1]
        entries: list[HostEntry] = []

        has_info = self.has_feature(FEAT_HOSTS_INFO)
        for i in range(count):
            paired = False
            os_name = ""
            friendly = ""
            if has_info:
                try:
                    info = self.call(FEAT_HOSTS_INFO, 1, bytes([i]))
                    paired = info[1] == 1
                    os_name = HOST_OS_MAP.get(info[3], "")
                    name_len = info[4]
                    if paired and name_len > 0:
                        chunks = bytearray()
                        offset = 0
                        while offset < name_len:
                            chunk_resp = self.call(FEAT_HOSTS_INFO, 3, bytes([i, offset]))
                            chunk = chunk_resp[2 : 2 + min(14, name_len - offset)]
                            if not chunk:
                                break
                            chunks.extend(chunk)
                            offset += len(chunk)
                        friendly = chunks.decode("utf-8", errors="replace").rstrip("\x00").strip()
                except HidppError:
                    pass
            entries.append(HostEntry(index=i, paired=paired, os_name=os_name, name=friendly))
        return HostsSummary(current=current, count=count, hosts=entries)

    def switch_host(self, host_index: int) -> None:
        if not self.has_feature(FEAT_CHANGE_HOST):
            raise HidppError("unsupported", "Easy-Switch host switching is not supported")
        # Switching hosts disconnects the mouse immediately, so do not wait long for a reply.
        try:
            self.call(FEAT_CHANGE_HOST, 1, bytes([host_index & 0xFF]), timeout=0.2)
        except HidppError as exc:
            if exc.code != "timeout":
                raise

    def parse_notification(self, raw: bytes) -> HidppEvent | None:
        if len(raw) < 7 or raw[0] not in (HIDPP_SHORT_ID, HIDPP_LONG_ID):
            return None
        r_dev = raw[1]
        r_feat = raw[2]
        r_fn = (raw[3] >> 4) & 0x0F
        r_sw = raw[3] & 0x0F

        # Receiver wireless connection status notification (HID++ 1.0 sub_id 0x41)
        if r_feat == 0x41 and r_dev == self.dev_idx:
            link_established = not bool(raw[4] & 0x40)
            return HidppEvent(kind="connect", payload={"connected": link_established})

        if r_dev != self.dev_idx or r_sw != 0:
            return None

        feature_id = self.index_to_feature.get(r_feat)
        params = raw[4:]
        if feature_id == FEAT_REPROG_CONTROLS_V4:
            if r_fn == 0:
                return HidppEvent(kind="buttons", payload={"cids": parse_diverted_buttons(params)})
            if r_fn == 1:
                dx, dy = parse_raw_xy(params)
                return HidppEvent(kind="raw_xy", payload={"dx": dx, "dy": dy})
        elif feature_id == FEAT_THUMBWHEEL and r_fn == 0:
            return HidppEvent(kind="thumbwheel", payload=parse_thumbwheel_event(params))
        elif feature_id == FEAT_HIRES_WHEEL and r_fn == 0:
            return HidppEvent(kind="wheel", payload=parse_hires_wheel_event(params))
        elif feature_id == FEAT_UNIFIED_BATTERY and r_fn == 0:
            return HidppEvent(kind="battery", payload={"battery": parse_unified_battery(params)})
        elif feature_id == FEAT_BATTERY_STATUS and r_fn == 0:
            return HidppEvent(kind="battery", payload={"battery": parse_battery_1000(params)})
        return None


def _probe_device(transport: HidppTransport, dev_idx: int, candidate: HidrawCandidate) -> MxMasterDevice | None:
    """Attempt HID++ 2.0 ping and feature discovery on a single device index."""
    ping_byte = 0x5A
    try:
        resp = transport.request(dev_idx, 0x00, 1, bytes([0x00, 0x00, ping_byte]), timeout=0.35, retries=0)
    except HidppError:
        return None
    if len(resp) < 3 or resp[2] != ping_byte or resp[0] < 2:
        return None

    protocol_version = f"{resp[0]}.{resp[1]}"
    features: dict[int, int] = {FEAT_ROOT: 0}

    wanted_features = [
        FEAT_FEATURE_SET,
        FEAT_DEVICE_NAME,
        FEAT_UNIFIED_BATTERY,
        FEAT_BATTERY_STATUS,
        FEAT_CHANGE_HOST,
        FEAT_HOSTS_INFO,
        FEAT_REPROG_CONTROLS_V4,
        FEAT_SMARTSHIFT_ENHANCED,
        FEAT_SMARTSHIFT,
        FEAT_HIRES_WHEEL,
        FEAT_THUMBWHEEL,
        FEAT_ADJUSTABLE_DPI,
    ]
    for fid in wanted_features:
        try:
            fresp = transport.request(dev_idx, 0x00, 0, bytes([(fid >> 8) & 0xFF, fid & 0xFF, 0x00]), timeout=0.4, retries=1)
            if fresp and fresp[0] != 0:
                features[fid] = fresp[0]
        except HidppError:
            continue

    # Never act on an unverified feature table: a wrong index can turn a harmless
    # read into a write on another feature (e.g. Change Host setCurrentHost).
    if not _verify_feature_table(transport, dev_idx, features):
        return None

    name = DIRECT_MOUSE_PIDS.get(candidate.product_id, candidate.name or "Logitech Mouse")
    if FEAT_DEVICE_NAME in features:
        try:
            name_idx = features[FEAT_DEVICE_NAME]
            length = transport.request(dev_idx, name_idx, 0, timeout=0.4, retries=1)[0]
            buf = bytearray()
            while len(buf) < length:
                chunk = transport.request(dev_idx, name_idx, 1, bytes([len(buf)]), timeout=0.4, retries=1)
                take = min(len(chunk), length - len(buf))
                buf.extend(chunk[:take])
                if take == 0:
                    break
            decoded = buf.decode("utf-8", errors="replace").rstrip("\x00").strip()
            if decoded:
                name = decoded
        except HidppError:
            pass

    # Verify it's a mouse (has adjustable DPI or device type == 3)
    is_mouse = FEAT_ADJUSTABLE_DPI in features
    if not is_mouse and FEAT_DEVICE_NAME in features:
        try:
            dtype = transport.request(dev_idx, features[FEAT_DEVICE_NAME], 2, timeout=0.35, retries=1)[0]
            is_mouse = dtype == 3
        except HidppError:
            pass
    if not is_mouse:
        return None

    return MxMasterDevice(
        transport=transport,
        dev_idx=dev_idx,
        candidate=candidate,
        protocol_version=protocol_version,
        name=name,
        features=features,
    )


def _verify_feature_table(transport: HidppTransport, dev_idx: int, features: dict[int, int]) -> bool:
    """Cross-check every discovered feature index via FeatureSet (0x0001) getFeatureID."""
    fs_idx = features.get(FEAT_FEATURE_SET)
    if fs_idx is None:
        return False
    for fid, idx in features.items():
        if fid == FEAT_ROOT:
            continue
        try:
            resp = transport.request(dev_idx, fs_idx, 1, bytes([idx]), timeout=0.4, retries=1)
        except HidppError:
            return False
        if len(resp) < 2 or ((resp[0] << 8) | resp[1]) != fid:
            return False
    return True


def _enable_receiver_notifications(transport: HidppTransport) -> None:
    """Best-effort enable HID++ 1.0 wireless connect/disconnect notifications on receiver."""
    try:
        # Short HID++ 1.0 SET_REGISTER (0x80) register 0x00, enable wireless notifications (bit 0 of byte 1)
        pkt = bytes([HIDPP_SHORT_ID, 0xFF, 0x80, 0x00, 0x00, 0x01, 0x00])
        transport.write(pkt)
    except HidppError:
        pass


def find_and_open_mouse(
    candidates: list[HidrawCandidate] | None = None,
    transport_opener: Callable[[str], HidppTransport] = HidppTransport.open,
    preferred_dev_idx: int | None = None,
) -> MxMasterDevice | None:
    """Locate and open the best connected MX Master (or Logitech HID++ 2.0) mouse.

    Raises PermissionDeniedError if Logitech hidraw nodes exist but cannot be opened.
    Returns None if no mouse is currently reachable.
    """
    nodes = candidates if candidates is not None else discover_hidraw_candidates()
    permission_error: PermissionDeniedError | None = None
    fallback_device: MxMasterDevice | None = None

    for candidate in nodes:
        try:
            transport = transport_opener(candidate.path)
        except PermissionDeniedError as exc:
            permission_error = exc
            continue
        except HidppError:
            continue

        if candidate.is_receiver:
            _enable_receiver_notifications(transport)
            indices = list(range(1, 7))
            if preferred_dev_idx in indices:
                indices.remove(preferred_dev_idx)
                indices.insert(0, preferred_dev_idx)
        else:
            indices = [0xFF]

        kept = False
        try:
            for idx in indices:
                device = _probe_device(transport, idx, candidate)
                if device is None:
                    continue
                if "mx master" in device.name.lower():
                    if fallback_device is not None:
                        fallback_device.close()
                        fallback_device = None
                    try:
                        device.read_controls()
                    except HidppError:
                        # Non-fatal: controls can still be diverted by known CID.
                        pass
                    kept = True
                    return device
                if fallback_device is None:
                    fallback_device = device
                    kept = True
                    break
        except Exception:
            if not kept:
                transport.close()
            raise
        if not kept:
            transport.close()

    if fallback_device is not None:
        try:
            fallback_device.read_controls()
        except HidppError:
            pass
        return fallback_device

    if permission_error is not None:
        raise permission_error
    return None
