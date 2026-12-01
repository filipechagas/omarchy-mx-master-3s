"""Pure-stdlib Linux /dev/uinput virtual keyboard emitter.

Emits real Linux input key chords (e.g. Ctrl+C, Super+Space, XF86AudioPlay)
without requiring ydotool, wtype, or python-evdev.
"""

from __future__ import annotations

import fcntl
import os
import struct
import time

# Linux input event constants (linux/input-event-codes.h)
EV_SYN = 0x00
EV_KEY = 0x01
SYN_REPORT = 0

# uinput ioctl numbers (linux/uinput.h, x86_64 / arm64 standard _IO / _IOW)
UI_DEV_CREATE = 0x5501
UI_DEV_DESTROY = 0x5502
UI_SET_EVBIT = 0x40045564
UI_SET_KEYBIT = 0x40045565
# struct uinput_setup { struct input_id id (8B); char name[80]; __u32 ff_effects_max (4B); } = 92 bytes
UI_DEV_SETUP = 0x405C5503
BUS_VIRTUAL = 0x06

KEY_CODES: dict[str, int] = {
    "esc": 1,
    "escape": 1,
    "1": 2,
    "2": 3,
    "3": 4,
    "4": 5,
    "5": 6,
    "6": 7,
    "7": 8,
    "8": 9,
    "9": 10,
    "0": 11,
    "minus": 12,
    "-": 12,
    "equal": 13,
    "equals": 13,
    "=": 13,
    "+": 13,
    "plus": 13,
    "backspace": 14,
    "tab": 15,
    "q": 16,
    "w": 17,
    "e": 18,
    "r": 19,
    "t": 20,
    "y": 21,
    "u": 22,
    "i": 23,
    "o": 24,
    "p": 25,
    "leftbrace": 26,
    "[": 26,
    "rightbrace": 27,
    "]": 27,
    "enter": 28,
    "return": 28,
    "ctrl": 29,
    "control": 29,
    "leftctrl": 29,
    "a": 30,
    "s": 31,
    "d": 32,
    "f": 33,
    "g": 34,
    "h": 35,
    "j": 36,
    "k": 37,
    "l": 38,
    "semicolon": 39,
    ";": 39,
    "apostrophe": 40,
    "'": 40,
    "grave": 41,
    "`": 41,
    "shift": 42,
    "leftshift": 42,
    "backslash": 43,
    "\\": 43,
    "z": 44,
    "x": 45,
    "c": 46,
    "v": 47,
    "b": 48,
    "n": 49,
    "m": 50,
    "comma": 51,
    ",": 51,
    "dot": 52,
    ".": 52,
    "slash": 53,
    "/": 53,
    "rightshift": 54,
    "alt": 56,
    "leftalt": 56,
    "space": 57,
    "capslock": 58,
    "f1": 59,
    "f2": 60,
    "f3": 61,
    "f4": 62,
    "f5": 63,
    "f6": 64,
    "f7": 65,
    "f8": 66,
    "f9": 67,
    "f10": 68,
    "f11": 87,
    "f12": 88,
    "rightctrl": 97,
    "rightalt": 100,
    "home": 102,
    "up": 103,
    "pageup": 104,
    "left": 105,
    "right": 106,
    "end": 107,
    "down": 108,
    "pagedown": 109,
    "insert": 110,
    "delete": 111,
    "del": 111,
    "mute": 113,
    "xf86audiomute": 113,
    "volumedown": 114,
    "xf86audiolowervolume": 114,
    "volumeup": 115,
    "xf86audioraisevolume": 115,
    "super": 125,
    "meta": 125,
    "leftmeta": 125,
    "rightmeta": 126,
    "nextsong": 163,
    "xf86audionext": 163,
    "playpause": 164,
    "xf86audioplay": 164,
    "previoussong": 165,
    "xf86audioprev": 165,
    "stopcd": 166,
    "xf86audiostop": 166,
    "back": 158,
    "xf86back": 158,
    "forward": 159,
    "xf86forward": 159,
    "micmute": 248,
    "xf86audiomicmute": 248,
    "print": 210,
    "printscreen": 210,
    "btn_left": 0x110,
    "btn_right": 0x111,
    "btn_middle": 0x112,
    "btn_side": 0x113,
    "btn_extra": 0x114,
}


def parse_key_combo(combo: str) -> list[int]:
    """Parse a human-readable key combo like 'Ctrl+Shift+T' into Linux keycodes."""
    text = str(combo or "").strip()
    if not text:
        return []
    parts = [part.strip().lower() for part in text.split("+") if part.strip()]
    # Support literal '+' key as trailing token e.g. 'Ctrl++'
    if text.endswith("++"):
        parts.append("+")
    codes: list[int] = []
    for token in parts:
        code = KEY_CODES.get(token)
        if code is None:
            raise ValueError(f"Unknown key token: {token!r}")
        if code not in codes:
            codes.append(code)
    return codes


class UinputEmitter:
    """Virtual keyboard device backed by /dev/uinput."""

    def __init__(self, device_path: str = "/dev/uinput") -> None:
        self.device_path = device_path
        self._fd: int = -1
        self.available: bool = False
        self.error: str = ""

    def ensure_open(self) -> bool:
        if self._fd >= 0:
            return True
        try:
            fd = os.open(self.device_path, os.O_WRONLY | os.O_NONBLOCK)
        except OSError as exc:
            self.available = False
            self.error = str(exc)
            return False

        try:
            fcntl.ioctl(fd, UI_SET_EVBIT, EV_KEY)
            for code in set(KEY_CODES.values()):
                fcntl.ioctl(fd, UI_SET_KEYBIT, code)

            name_bytes = b"Omarchy MX Master Virtual Input".ljust(80, b"\x00")[:80]
            setup = struct.pack("HHHH80sI", BUS_VIRTUAL, 0x046D, 0xF035, 1, name_bytes, 0)
            fcntl.ioctl(fd, UI_DEV_SETUP, setup)
            fcntl.ioctl(fd, UI_DEV_CREATE)
            # Brief settle so compositor registers the virtual keyboard before first keypress.
            time.sleep(0.05)
        except OSError as exc:
            try:
                os.close(fd)
            except OSError:
                pass
            self.available = False
            self.error = str(exc)
            return False

        self._fd = fd
        self.available = True
        self.error = ""
        return True

    def _emit(self, ev_type: int, code: int, value: int) -> None:
        if self._fd < 0:
            return
        now = time.time()
        sec = int(now)
        usec = int((now - sec) * 1_000_000)
        # struct input_event on 64-bit Linux: timeval (ll) + u16 type + u16 code + s32 value
        packet = struct.pack("llHHi", sec, usec, ev_type, code, value)
        os.write(self._fd, packet)

    def send_combo(self, combo: str) -> bool:
        codes = parse_key_combo(combo)
        if not codes:
            return False
        if not self.ensure_open():
            return False
        try:
            for code in codes:
                self._emit(EV_KEY, code, 1)
                self._emit(EV_SYN, SYN_REPORT, 0)
            time.sleep(0.015)
            for code in reversed(codes):
                self._emit(EV_KEY, code, 0)
                self._emit(EV_SYN, SYN_REPORT, 0)
            return True
        except OSError as exc:
            self.error = str(exc)
            self.close()
            return False

    def close(self) -> None:
        if self._fd >= 0:
            try:
                fcntl.ioctl(self._fd, UI_DEV_DESTROY)
            except OSError:
                pass
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = -1
        self.available = False
