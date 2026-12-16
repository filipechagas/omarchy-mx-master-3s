# Changelog

All notable changes to this plugin are documented in this file.

## 0.1.3

- Fix unreadable panel text when the Omarchy bar is transparent. The panel took its text color from the bar's wallpaper-adaptive foreground, which turns dark over a light wallpaper while the panel keeps its dark surface. Panel content now uses the theme foreground, as Omarchy's built-in panels do; the bar icon still follows the wallpaper.

## 0.1.2

- Security: the optional **Install udev Rule** button no longer runs or copies anything from the user-writable plugin folder as root. `pkexec` now runs only fixed system binaries (`/usr/bin/sh`, `mktemp`, `cat`, `chmod`, `mv`, `udevadm`) with the rule text embedded in the plugin code, and writes it atomically to `/etc/udev/rules.d/60-omarchy-mxmaster.rules`.
- Removed `scripts/install-udev.sh`. Manual setup in the README is now a reviewable `sudo tee` command with the rule inline.
- Tests keep the embedded rule, the README command, and the reference `scripts/60-omarchy-mxmaster.rules` byte-identical, and run the install script against a temporary directory.

## 0.1.1

- Fix the mouse repeatedly disconnecting a moment after power-on or wake. A late HID++ reply could be matched to the wrong request during feature discovery, shifting the feature-index table so a routine read was sent to Easy-Switch `setCurrentHost`, forcing the mouse to drop its link every few seconds.
- HID++ requests now use a rotating software ID so stale replies are never accepted as answers to newer requests.
- The discovered feature-index table is verified against the device's FeatureSet (`0x0001`) before any feature is used; on mismatch the bridge sends nothing and retries later.

## 0.1.0

- Initial release of **MX Master 3S** (`io.github.filipechagas.mxmaster`) for Omarchy.
- Pure-stdlib Python HID++ 2.0 bridge supporting Logi Bolt (`046d:c548`), Unifying (`046d:c52b`), and Bluetooth LE (`046d:b034`) connections.
- Live battery indicator in the Omarchy bar widget and popup panel.
- Pointer speed (DPI 200–8000, step 50) slider and preset chips, MagSpeed Ratchet/Free-spin and SmartShift sensitivity controls, HiRes scrolling, and vertical/horizontal scroll inversion.
- Thumb wheel action remapping (Horizontal Scroll, Volume, Hyprland Workspaces, Tabs, Zoom).
- Button customization and 4-way directional gestures for Thumb, Top (Mode Shift), Middle, Back, and Forward buttons supporting `/dev/uinput` keyboard shortcuts, Hyprland dispatchers, mouse functions, and shell/Omarchy commands.
- Easy-Switch host viewer and switcher (`1`–`3`) plus bundled Logitech HID++ udev rule helper.
