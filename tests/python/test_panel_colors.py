"""Popup content must stay readable when the bar is transparent."""

from pathlib import Path
import re
import unittest


PANEL = Path(__file__).resolve().parents[2] / "Panel.qml"


class PanelColorTests(unittest.TestCase):
    def setUp(self):
        self.source = PANEL.read_text(encoding="utf-8")

    def test_popup_does_not_use_wallpaper_adaptive_bar_foreground(self):
        # barForeground follows the wallpaper behind a transparent bar and can
        # turn dark, while the popup keeps its own dark surface.
        popup = self.source[self.source.index("Ui.KeyboardPanel {"):]
        self.assertNotIn("barForeground", popup)

    def test_panel_text_color_is_theme_foreground(self):
        fg = re.search(r"readonly property color fg: (.*)", self.source)
        self.assertIsNotNone(fg)
        self.assertNotIn("barForeground", fg.group(1))
        self.assertIn('"foreground"', fg.group(1))


if __name__ == "__main__":
    unittest.main()
