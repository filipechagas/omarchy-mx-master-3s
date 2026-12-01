import struct
import unittest

from bridge.hidpp import (
    BUTTON_CIDS,
    FEAT_ADJUSTABLE_DPI,
    FEAT_CHANGE_HOST,
    FEAT_HIRES_WHEEL,
    FEAT_REPROG_CONTROLS_V4,
    FEAT_SMARTSHIFT_ENHANCED,
    FEAT_THUMBWHEEL,
    FEAT_UNIFIED_BATTERY,
    HidrawCandidate,
    MxMasterDevice,
    SW_ID,
    build_long_report,
    descriptor_supports_hidpp,
    parse_diverted_buttons,
    parse_dpi_list,
    parse_raw_xy,
    parse_thumbwheel_event,
    parse_unified_battery,
    raw_disengage_to_sensitivity,
    sensitivity_to_raw_disengage,
)


class FakeTransport:
    def __init__(self, responses):
        self.responses = dict(responses)
        self.calls = []
        self.fd = -1

    def request(self, dev_idx, feat_idx, func_id, params=b"", timeout=0.6, sw_id=SW_ID, retries=1):
        self.calls.append((dev_idx, feat_idx, func_id, params))
        key = (feat_idx, func_id, params)
        if key in self.responses:
            return self.responses[key]
        key2 = (feat_idx, func_id)
        if key2 in self.responses:
            return self.responses[key2]
        return bytes(16)

    def write(self, packet):
        pass

    def close(self):
        self.closed = True


class HidppProtocolTests(unittest.TestCase):
    def test_descriptor_detection(self):
        # Exact Bolt HID++ interface descriptor from MX Master 3S Bolt receiver
        bolt_desc = bytes.fromhex(
            "0600ff0901a101851095067508150026ff000901810009019100c0"
            "0600ff0902a101851195137508150026ff000902810009029100c0"
        )
        mouse_desc = bytes.fromhex("05010902a10185020901a100c0c0")
        self.assertTrue(descriptor_supports_hidpp(bolt_desc))
        self.assertFalse(descriptor_supports_hidpp(mouse_desc))

    def test_long_report_framing(self):
        pkt = build_long_report(1, 0x05, 0x03, bytes([0x00, 0x06, 0x40]))
        self.assertEqual(len(pkt), 20)
        self.assertEqual(pkt[0], 0x11)
        self.assertEqual(pkt[1], 1)
        self.assertEqual(pkt[2], 0x05)
        self.assertEqual(pkt[3], (0x03 << 4) | SW_ID)
        self.assertEqual(pkt[4:7], bytes([0x00, 0x06, 0x40]))

    def test_parse_dpi_list_range_with_step(self):
        # MX Master 3S reports [200, 0xE032 (step 50), 8000, 0]
        payload = struct.pack(">HHHH", 200, 0xE000 | 50, 8000, 0)
        self.assertEqual(parse_dpi_list(payload), (200, 8000, 50))

    def test_parse_unified_battery(self):
        reading = parse_unified_battery(bytes([85, 0x04, 0x00]))
        self.assertEqual(reading.percent, 85)
        self.assertEqual(reading.level, "good")
        self.assertEqual(reading.status, "discharging")

        charging = parse_unified_battery(bytes([42, 0x04, 0x01]))
        self.assertEqual(charging.percent, 42)
        self.assertEqual(charging.status, "charging")

    def test_sensitivity_roundtrip(self):
        self.assertEqual(sensitivity_to_raw_disengage(100), 1)
        self.assertEqual(sensitivity_to_raw_disengage(1), 50)
        self.assertEqual(raw_disengage_to_sensitivity(1), 100)
        self.assertEqual(raw_disengage_to_sensitivity(50), 1)

    def test_diverted_buttons_and_raw_xy(self):
        payload = struct.pack(">HHHH", 0x00C3, 0x0053, 0x0000, 0x0000)
        self.assertEqual(parse_diverted_buttons(payload), {0x00C3, 0x0053})

        xy = struct.pack(">hh", -42, 120)
        self.assertEqual(parse_raw_xy(xy), (-42, 120))

    def test_thumbwheel_event_parse(self):
        payload = struct.pack(">hHBB", -15, 1024, 2, 0x05)
        parsed = parse_thumbwheel_event(payload)
        self.assertEqual(parsed["rotation"], -15)
        self.assertEqual(parsed["timestamp"], 1024)
        self.assertTrue(parsed["single_tap"])
        self.assertTrue(parsed["touch"])

    def test_device_read_and_write_features(self):
        features = {
            FEAT_UNIFIED_BATTERY: 1,
            FEAT_ADJUSTABLE_DPI: 2,
            FEAT_SMARTSHIFT_ENHANCED: 3,
            FEAT_HIRES_WHEEL: 4,
            FEAT_THUMBWHEEL: 5,
            FEAT_REPROG_CONTROLS_V4: 6,
            FEAT_CHANGE_HOST: 7,
        }
        transport = FakeTransport(
            {
                (1, 1): bytes([78, 0x04, 0x00] + [0] * 13),
                (2, 1, bytes([0])): bytes([0]) + struct.pack(">HHHH", 200, 0xE032, 8000, 0) + bytes(7),
                (2, 2, bytes([0])): bytes([0]) + struct.pack(">HH", 1600, 1000) + bytes(11),
                (3, 1): bytes([2, 20, 50] + [0] * 13),
                (4, 1): bytes([0x06] + [0] * 15),
                (5, 1): bytes([1, 0x01] + [0] * 14),
                (7, 0): bytes([3, 0, 0] + [0] * 13),
            }
        )
        candidate = HidrawCandidate("/dev/hidraw3", 3, 0x046D, 0xC548, "Logitech USB Receiver", True, "Logi Bolt")
        dev = MxMasterDevice(transport, 1, candidate, "4.5", "MX Master 3S", features)

        bat = dev.read_battery()
        self.assertEqual(bat.percent, 78)

        dpi = dev.read_dpi()
        self.assertEqual((dpi.current, dpi.min_dpi, dpi.max_dpi, dpi.step), (1600, 200, 8000, 50))

        ss = dev.read_smartshift()
        self.assertEqual(ss.wheel_mode, "ratchet")
        self.assertTrue(ss.auto_disengage_enabled)

        hr = dev.read_hires_wheel()
        self.assertTrue(hr.hires)
        self.assertTrue(hr.invert)

        tw = dev.read_thumbwheel()
        self.assertTrue(tw.divert)
        self.assertTrue(tw.invert)

        # Verify button reporting flags for gesture button (divert=1, raw_xy=1)
        dev.set_button_reporting(BUTTON_CIDS["gesture"], divert=True, raw_xy=True)
        last_call = transport.calls[-1]
        self.assertEqual(last_call[1], 6)
        self.assertEqual(last_call[2], 3)
        self.assertEqual(last_call[3], bytes([0x00, 0xC3, 0x33, 0x00, 0x00]))

        # Notification parsing
        raw_btn = bytes([0x11, 1, 6, 0x00, 0x00, 0xC3] + [0] * 14)
        evt = dev.parse_notification(raw_btn)
        self.assertIsNotNone(evt)
        self.assertEqual(evt.kind, "buttons")
        self.assertEqual(evt.payload["cids"], {0x00C3})

    def test_sleep_refresh_preserves_connected_state(self):
        import tempfile, os
        from bridge.hidpp import BatteryReading, HidppError
        from bridge.mxmaster_bridge import MxMasterBridge

        class SleepingDevice:
            def read_battery(self):
                raise HidppError("hidpp1_err_09", "device unreachable")

            def read_dpi(self):
                raise HidppError("timeout", "timed out")

            def read_smartshift(self):
                raise HidppError("timeout", "timed out")

        with tempfile.TemporaryDirectory() as tmp:
            bridge = MxMasterBridge(cfg_path=os.path.join(tmp, "cfg.json"))
            bridge.device = SleepingDevice()
            bridge.status = "connected"
            bridge.battery = BatteryReading(percent=80, level="full", status="discharging")

            bridge._refresh_light()
            self.assertEqual(bridge.status, "connected")
            self.assertEqual(bridge.battery.percent, 80)
            self.assertTrue(bridge._needs_resync)


if __name__ == "__main__":
    unittest.main()
