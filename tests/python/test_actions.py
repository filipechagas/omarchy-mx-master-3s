import os
import tempfile
import unittest

from bridge.actions import ActionRunner, InputEngine
from bridge.config import button_needs_diversion, default_config, load_config, normalize_config, save_config
from bridge.hidpp import BUTTON_CIDS
from bridge.uinput_emitter import parse_key_combo


class FakeUinput:
    def __init__(self):
        self.sent = []

    def send_combo(self, combo):
        self.sent.append(combo)
        return True


class ActionsAndConfigTests(unittest.TestCase):
    def test_parse_key_combo(self):
        self.assertEqual(parse_key_combo("Ctrl+C"), [29, 46])
        self.assertEqual(parse_key_combo("Ctrl+Shift+Tab"), [29, 42, 15])
        self.assertEqual(parse_key_combo("Super+Space"), [125, 57])
        self.assertEqual(parse_key_combo("XF86AudioPlay"), [164])
        with self.assertRaises(ValueError):
            parse_key_combo("Ctrl+NotARealKey")

    def test_gesture_click_vs_four_directions(self):
        spawned = []
        uinput = FakeUinput()
        runner = ActionRunner(uinput=uinput, spawn=lambda argv: spawned.append(argv))
        engine = InputEngine(runner)
        cfg = default_config()
        gesture_cid = BUTTON_CIDS["gesture"]

        # Short press with minimal motion -> click action (togglespecialworkspace)
        engine.handle_buttons_event({gesture_cid}, cfg)
        engine.handle_raw_xy(10, -12)
        engine.handle_buttons_event(set(), cfg)
        self.assertEqual(spawned[-1], ["hyprctl", "dispatch", "togglespecialworkspace"])

        # Swipe up (negative dy beyond threshold 55) -> fullscreen 1
        engine.handle_buttons_event({gesture_cid}, cfg)
        engine.handle_raw_xy(5, -70)
        engine.handle_buttons_event(set(), cfg)
        self.assertEqual(spawned[-1], ["hyprctl", "dispatch", "fullscreen", "1"])

        # Swipe left (negative dx) -> workspace r+1
        engine.handle_buttons_event({gesture_cid}, cfg)
        engine.handle_raw_xy(-80, 10)
        engine.handle_buttons_event(set(), cfg)
        self.assertEqual(spawned[-1], ["hyprctl", "dispatch", "workspace", "r+1"])

        # Swipe right (positive dx) -> workspace r-1
        engine.handle_buttons_event({gesture_cid}, cfg)
        engine.handle_raw_xy(90, -5)
        engine.handle_buttons_event(set(), cfg)
        self.assertEqual(spawned[-1], ["hyprctl", "dispatch", "workspace", "r-1"])

        # Swipe down (positive dy) -> togglefloating
        engine.handle_buttons_event({gesture_cid}, cfg)
        engine.handle_raw_xy(0, 75)
        engine.handle_buttons_event(set(), cfg)
        self.assertEqual(spawned[-1], ["hyprctl", "dispatch", "togglefloating"])

    def test_hyprland_lua_mode_translates_legacy_and_direct_expressions(self):
        spawned = []
        runner = ActionRunner(spawn=lambda argv: spawned.append(argv), hypr_lua=True)

        self.assertTrue(runner.execute({"type": "hypr", "value": "killactive"}))
        self.assertEqual(spawned[-1], ["hyprctl", "dispatch", "hl.dsp.window.close()"])

        self.assertTrue(runner.execute({"type": "hypr", "value": "togglefloating"}))
        self.assertEqual(spawned[-1], ["hyprctl", "dispatch", 'hl.dsp.window.float({ action = "toggle" })'])

        self.assertTrue(runner.execute({"type": "hypr", "value": "fullscreen 1"}))
        self.assertEqual(
            spawned[-1],
            ["hyprctl", "dispatch", 'hl.dsp.window.fullscreen({ mode = "maximized", action = "toggle" })'],
        )

        self.assertTrue(runner.execute({"type": "hypr", "value": "fullscreen 0"}))
        self.assertEqual(
            spawned[-1],
            ["hyprctl", "dispatch", 'hl.dsp.window.fullscreen({ mode = "fullscreen", action = "toggle" })'],
        )

        self.assertTrue(runner.execute({"type": "hypr", "value": "togglespecialworkspace"}))
        self.assertEqual(
            spawned[-1],
            ["hyprctl", "dispatch", 'hl.dsp.workspace.toggle_special("scratchpad")'],
        )

        self.assertTrue(runner.execute({"type": "hypr", "value": "workspace r+1"}))
        self.assertEqual(spawned[-1], ["hyprctl", "dispatch", 'hl.dsp.focus({ workspace = "r+1" })'])

        self.assertTrue(runner.execute({"type": "hypr", "value": "movefocus l"}))
        self.assertEqual(spawned[-1], ["hyprctl", "dispatch", 'hl.dsp.focus({ direction = "l" })'])

        direct = 'hl.dsp.focus({ monitor = "+1" })'
        self.assertTrue(runner.execute({"type": "hypr", "value": direct}))
        self.assertEqual(spawned[-1], ["hyprctl", "dispatch", direct])

        self.assertFalse(runner.execute({"type": "hypr", "value": "unknown_legacy_dispatcher"}))
        self.assertFalse(runner.execute({"type": "hypr", "value": 'unclosed "quote'}))

    def test_malformed_quotes_in_legacy_hypr_do_not_raise(self):
        spawned = []
        runner = ActionRunner(spawn=lambda argv: spawned.append(argv), hypr_lua=False)
        self.assertFalse(runner.execute({"type": "hypr", "value": 'workspace "unclosed'}))
        self.assertEqual(spawned, [])

    def test_thumbwheel_volume_accumulation_and_invert(self):
        uinput = FakeUinput()
        runner = ActionRunner(uinput=uinput, spawn=lambda argv: None)
        engine = InputEngine(runner)
        cfg = default_config()
        cfg["thumbwheel"]["mode"] = "volume"
        cfg["thumbwheel"]["stepThreshold"] = 100

        engine.handle_thumbwheel({"rotation": 60}, cfg, now=1.0)
        self.assertEqual(uinput.sent, [])
        engine.handle_thumbwheel({"rotation": 50}, cfg, now=1.05)
        self.assertEqual(uinput.sent, ["XF86AudioRaiseVolume"])

        # Invert reverses direction
        cfg["thumbwheel"]["invertHorizontal"] = True
        engine.handle_thumbwheel({"rotation": 120}, cfg, now=2.0)
        self.assertEqual(uinput.sent[-1], "XF86AudioLowerVolume")

    def test_diversion_flags(self):
        cfg = default_config()
        self.assertEqual(button_needs_diversion(cfg["buttons"]["gesture"]), (True, True))
        self.assertEqual(button_needs_diversion(cfg["buttons"]["middle"]), (False, False))

        cfg["buttons"]["back"]["click"] = {"type": "key", "value": "Ctrl+C"}
        self.assertEqual(button_needs_diversion(cfg["buttons"]["back"]), (True, False))

    def test_config_roundtrip_and_clamping(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "mxmaster.json")
            raw = default_config()
            raw["dpi"] = 99999
            raw["smartshift"]["sensitivity"] = -10
            save_config(raw, path)
            mode = os.stat(path).st_mode & 0o777
            self.assertEqual(mode, 0o600)

            loaded, existed = load_config(path)
            self.assertTrue(existed)
            self.assertEqual(loaded["dpi"], 8000)
            self.assertEqual(loaded["smartshift"]["sensitivity"], 1)

        bad = normalize_config({"dpi": "oops", "thumbwheel": {"mode": "invalid"}})
        self.assertEqual(bad["dpi"], 1000)
        self.assertEqual(bad["thumbwheel"]["mode"], "default")


if __name__ == "__main__":
    unittest.main()
