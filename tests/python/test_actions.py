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

    def test_thumbwheel_volume_accumulation_and_invert(self):
        spawned = []
        runner = ActionRunner(spawn=lambda argv: spawned.append(argv))
        engine = InputEngine(runner)
        cfg = default_config()
        cfg["thumbwheel"]["mode"] = "volume"
        cfg["thumbwheel"]["stepThreshold"] = 100

        engine.handle_thumbwheel({"rotation": 60}, cfg, now=1.0)
        self.assertEqual(spawned, [])
        engine.handle_thumbwheel({"rotation": 50}, cfg, now=1.05)
        self.assertEqual(spawned[-1], ["/bin/sh", "-c", "wpctl set-volume -l 1.5 @DEFAULT_AUDIO_SINK@ 5%+"])

        # Invert reverses direction
        cfg["thumbwheel"]["invertHorizontal"] = True
        engine.handle_thumbwheel({"rotation": 120}, cfg, now=2.0)
        self.assertEqual(spawned[-1], ["/bin/sh", "-c", "wpctl set-volume @DEFAULT_AUDIO_SINK@ 5%-"])

    def test_diversion_flags(self):
        cfg = default_config()
        self.assertEqual(button_needs_diversion(cfg["buttons"]["gesture"]), (True, True))
        self.assertEqual(button_needs_diversion(cfg["buttons"]["middle"]), (False, False))

        cfg["buttons"]["back"]["click"] = {"type": "command", "value": "omarchy menu"}
        self.assertEqual(button_needs_diversion(cfg["buttons"]["back"]), (True, False))

    def test_key_actions_are_disabled_and_expanded_hypr_translators_work(self):
        spawned = []
        runner = ActionRunner(spawn=lambda argv: spawned.append(argv), hypr_lua=True)
        self.assertFalse(runner.execute({"type": "key", "value": "Super+Space"}))
        self.assertEqual(spawned, [])

        norm = normalize_config({"expandedHyprland": True, "buttons": {"back": {"click": {"type": "key", "value": "Ctrl+C"}}}})
        self.assertTrue(norm["expandedHyprland"])
        self.assertEqual(norm["buttons"]["back"]["click"], {"type": "none", "value": ""})

        self.assertTrue(runner.execute({"type": "hypr", "value": "resizeactive -120 0"}))
        self.assertEqual(spawned[-1], ["hyprctl", "dispatch", "hl.dsp.window.resize({ x = -120, y = 0, relative = true })"])
        self.assertTrue(runner.execute({"type": "hypr", "value": "togglegroup"}))
        self.assertEqual(spawned[-1], ["hyprctl", "dispatch", "hl.dsp.group.toggle()"])
        self.assertTrue(runner.execute({"type": "hypr", "value": "movetoscratchpad"}))
        self.assertEqual(
            spawned[-1],
            ["hyprctl", "dispatch", 'hl.dsp.window.move({ workspace = "special:scratchpad", follow = false })'],
        )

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

    def test_thumbwheel_windows_mode_in_lua(self):
        spawned = []
        runner = ActionRunner(spawn=lambda argv: spawned.append(argv), hypr_lua=True)
        engine = InputEngine(runner)
        cfg = default_config()
        cfg["thumbwheel"]["mode"] = "windows"
        cfg["thumbwheel"]["stepThreshold"] = 100

        engine.handle_thumbwheel({"rotation": 100}, cfg, now=1.0)
        self.assertEqual(spawned[-1], ["hyprctl", "dispatch", "hl.dsp.window.cycle_next()"])
        engine.handle_thumbwheel({"rotation": -100}, cfg, now=1.1)
        self.assertEqual(spawned[-1], ["hyprctl", "dispatch", "hl.dsp.window.cycle_next({ next = false })"])

        cfg["thumbwheel"]["mode"] = "focus_lr"
        engine.handle_thumbwheel({"rotation": 100}, cfg, now=2.0)
        self.assertEqual(spawned[-1], ["hyprctl", "dispatch", 'hl.dsp.focus({ direction = "r" })'])
        engine.handle_thumbwheel({"rotation": -100}, cfg, now=2.1)
        self.assertEqual(spawned[-1], ["hyprctl", "dispatch", 'hl.dsp.focus({ direction = "l" })'])

        cfg["thumbwheel"]["mode"] = "group"
        engine.handle_thumbwheel({"rotation": 100}, cfg, now=3.0)
        self.assertEqual(spawned[-1], ["hyprctl", "dispatch", "hl.dsp.group.next()"])
        engine.handle_thumbwheel({"rotation": -100}, cfg, now=3.1)
        self.assertEqual(spawned[-1], ["hyprctl", "dispatch", "hl.dsp.group.prev()"])

        self.assertEqual(normalize_config({"scroll": {"scrollSpeed": 500}})["scroll"]["scrollSpeed"], 200)
        self.assertEqual(normalize_config({"scroll": {"scrollSpeed": 3}})["scroll"]["scrollSpeed"], 10)

    def test_thumbwheel_scrolling_workspace_auto_enable_and_move(self):
        spawned = []
        ensured = []
        in_scrolling = [False]

        def ensure():
            ensured.append(True)
            if not in_scrolling[0]:
                in_scrolling[0] = True
                return True
            return False

        runner = ActionRunner(spawn=lambda argv: spawned.append(argv), hypr_lua=True)
        engine = InputEngine(runner, on_ensure_scrolling_workspace=ensure)
        cfg = default_config()
        cfg["thumbwheel"]["mode"] = "scrolling"
        cfg["thumbwheel"]["stepThreshold"] = 20

        # Touch alone or sub-threshold nudge does NOT switch layout
        engine.handle_thumbwheel({"rotation": 0, "touch": True}, cfg, now=1.0)
        engine.handle_thumbwheel({"rotation": 10, "touch": True}, cfg, now=1.05)
        self.assertEqual(ensured, [])
        self.assertEqual(spawned, [])

        # Completing one full tick switches workspace into scrolling mode
        engine.handle_thumbwheel({"rotation": 10, "touch": True}, cfg, now=1.1)
        self.assertEqual(len(ensured), 1)
        self.assertEqual(spawned, [])

        # Next tick (now in scrolling mode) scrolls columns right
        engine.handle_thumbwheel({"rotation": 20, "touch": True}, cfg, now=1.2)
        self.assertEqual(spawned[-1], ["hyprctl", "dispatch", 'hl.dsp.layout("move +col")'])

        # Opposite rotation after throttle window re-verifies scrolling layout and moves left
        engine.handle_thumbwheel({"rotation": -20, "touch": False}, cfg, now=2.1)
        self.assertEqual(len(ensured), 2)
        self.assertEqual(spawned[-1], ["hyprctl", "dispatch", 'hl.dsp.layout("move -col")'])

        # Auto-enable disabled or non-scrolling mode does not switch layout
        cfg["thumbwheel"]["autoEnableScrolling"] = False
        engine.handle_thumbwheel({"rotation": 20, "touch": True}, cfg, now=4.0)
        self.assertEqual(len(ensured), 2)
        cfg["thumbwheel"]["autoEnableScrolling"] = True
        cfg["thumbwheel"]["mode"] = "windows"
        engine.handle_thumbwheel({"rotation": 20, "touch": True}, cfg, now=6.0)
        self.assertEqual(len(ensured), 2)

    def test_thumb_shift_chords_middle_click_and_scroll_wheel(self):
        spawned = []
        shift_specs = []
        runner = ActionRunner(spawn=lambda argv: spawned.append(argv), hypr_lua=True)
        engine = InputEngine(runner, on_shift_state_change=lambda spec: shift_specs.append(spec))
        cfg = default_config()
        cfg["buttons"]["gesture"]["gesturesEnabled"] = False
        cfg["buttons"]["gesture"]["click"] = {"type": "none", "value": ""}
        cfg["buttons"]["gesture"]["chordsEnabled"] = True
        cfg["buttons"]["gesture"]["chords"] = {
            "left_click": {"type": "hypr", "value": "movefocus l"},
            "right_click": {"type": "hypr", "value": "movefocus r"},
            "scroll_up": {"type": "hypr", "value": "workspace r-1"},
            "scroll_down": {"type": "hypr", "value": "workspace r+1"},
            "middle_click": {"type": "hypr", "value": "killactive"},
            "top_button": {"type": "hypr", "value": "fullscreen 0"},
        }
        cfg["buttons"]["middle"]["click"] = {"type": "hypr", "value": "togglefloating"}
        cfg["buttons"]["mode_shift"]["click"] = {"type": "hypr", "value": "fullscreen 1"}

        g_cid = BUTTON_CIDS["gesture"]
        m_cid = BUTTON_CIDS["middle"]
        t_cid = BUTTON_CIDS["mode_shift"]

        # Hold Thumb + Middle Click & Top Button trigger chords, not plain actions
        engine.handle_buttons_event({g_cid}, cfg)
        self.assertTrue(shift_specs[-1].active)
        self.assertTrue(shift_specs[-1].need_middle)
        self.assertTrue(shift_specs[-1].need_top)
        self.assertTrue(shift_specs[-1].need_wheel)
        self.assertEqual(shift_specs[-1].left_click, {"type": "hypr", "value": "movefocus l"})
        self.assertEqual(shift_specs[-1].right_click, {"type": "hypr", "value": "movefocus r"})

        engine.handle_buttons_event({g_cid, m_cid}, cfg)
        self.assertEqual(spawned[-1], ["hyprctl", "dispatch", "hl.dsp.window.close()"])
        engine.handle_buttons_event({g_cid}, cfg)

        engine.handle_buttons_event({g_cid, t_cid}, cfg)
        self.assertEqual(
            spawned[-1],
            ["hyprctl", "dispatch", 'hl.dsp.window.fullscreen({ mode = "fullscreen", action = "toggle" })'],
        )
        engine.handle_buttons_event({g_cid}, cfg)

        # Scroll Up/Down while holding Thumb triggers wheel chords
        engine.handle_wheel({"delta": 15, "hires": True}, cfg, now=1.0)
        self.assertEqual(spawned[-1], ["hyprctl", "dispatch", 'hl.dsp.focus({ workspace = "r-1" })'])
        engine.handle_wheel({"delta": -15, "hires": True}, cfg, now=1.1)
        self.assertEqual(spawned[-1], ["hyprctl", "dispatch", 'hl.dsp.focus({ workspace = "r+1" })'])

        # Release Thumb clears shift mode cleanly and fires nothing extra
        engine.handle_buttons_event(set(), cfg)
        self.assertFalse(shift_specs[-1].active)
        self.assertEqual(len(spawned), 4)


if __name__ == "__main__":
    unittest.main()
