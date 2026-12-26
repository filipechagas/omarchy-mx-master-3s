# MX Master 3S for Omarchy

An Omarchy shell plugin to manage **Logitech MX Master 3S** mice natively on Linux — no Logi Options+, no Solaar, no `logid` daemon, and zero third-party Python dependencies.

![MX Master 3S Omarchy panel preview](preview.png)

> The preview above is rendered from `Panel.qml` using deterministic fixture values against the active Omarchy shell theme.

## Features

- **Live Battery Status**: Bar widget displays mouse icon and battery percentage (with charging indicator), plus a battery bar and status in the popup panel.
- **DPI / Pointer Speed**: Continuous slider (`200–8000` DPI in steps of `50`) plus one-click preset chips (`800`, `1000`, `1600`, `2400`, `3200`).
- **MagSpeed Scroll Wheel & SmartShift**:
  - Toggle **Ratchet** / **Free-spin** (also right-click the bar widget!).
  - Toggle **SmartShift auto-switch** and tune sensitivity (`1–100%`).
  - Toggle **High-Resolution scrolling**, **Invert vertical scroll**, and adjust per-device **Scroll Speed** (`10–200%`, `0.1×–2.0×`) live in Hyprland without affecting your touchpad.
- **Thumb Wheel Customization**:
  - Horizontal scroll (default), **Scrolling Workspace** (moves columns with `hl.dsp.layout("move ±col")` and optionally auto-enables Hyprland's scrolling layout on the first tick), **Switch Active Application**, **Focus Left / Right Window**, **Switch Grouped Windows**, **Switch Workspaces**, or **Volume Up/Down (PipeWire `wpctl`)**.
  - Tune **Step Threshold** (`5–120`) and toggle **Invert horizontal scroll**.
- **Button Remapping & Thumb Shift Modifier**:
  - Customize **Top (Mode Shift) Button**, **Middle Click**, **Back Button**, and **Forward Button**, and use the **Thumb Button (Shift)** as a dedicated modifier for all six top-of-mouse controls (**Left Click**, **Right Click**, **Scroll Up**, **Scroll Down**, **Scroll Wheel Click**, and **Top Button**).
  - Bind any button or Shift chord to:
    - **Hyprland dispatchers** via `hyprctl dispatch` (supports both Hyprlang and Hyprland 0.57+ Lua configs, e.g. `workspace r+1`, `fullscreen 1`, `togglefloating`, `cyclenext`, `togglespecialworkspace`).
    - **Mouse functions** (`toggle_smartshift`, `cycle_dpi`, `dpi_up`, `dpi_down`, `next_host`).
    - **Shell / Omarchy commands** (e.g. `omarchy menu`, `omarchy capture screenshot`, `omarchy toggle nightlight`).
  - **Expanded Hyprland Features** (opt-in toggle in the **Device** tab): unlocks tiling pane resize/swap/split/group presets and a native **Hyprland Window Menu** overlay (`omarchy-shell io.github.filipechagas.mxmaster toggleWindowMenu`) for step-resizing and managing the active tiling pane (e.g. via **Shift + Right Click**).
  - **No `/dev/uinput` required**: synthetic keyboard shortcuts have been removed so `/dev/uinput` stays locked to `root`.
- **Easy-Switch Hosts**: View paired Easy-Switch slots (`1`–`3`) and switch hosts directly from the Device tab.
- **Transport Support**: Works over **Logi Bolt USB receiver** (`046d:c548`), **Unifying receiver** (`046d:c52b`), and **Bluetooth LE** (`046d:b034`).

## Dependencies & Permissions

- **Omarchy `4.5+`** with Quickshell
- **Host `python3`** (standard library only — no `pip` packages)
- **udev access to Logitech `/dev/hidraw*`**: Linux restricts `/dev/hidraw*` to `root` by default. Grant your logged-in user session access once with a udev rule (reference copy: [`scripts/60-omarchy-mxmaster.rules`](scripts/60-omarchy-mxmaster.rules)). Neither option runs or copies anything from the plugin folder as root:
  - Click **Install udev Rule** inside the plugin panel. It prompts via `pkexec` and runs only system binaries (`/usr/bin/sh`, `mktemp`, `cat`, `chmod`, `mv`, `udevadm`) with the rule text embedded in the plugin code, or
  - Run manually in a terminal (review the rule, then paste):
    ```bash
    sudo tee /etc/udev/rules.d/60-omarchy-mxmaster.rules >/dev/null <<'EOF'
    # Grant logged-in user session access (uaccess) to Logitech HID++ receivers
    # and Bluetooth MX Master mice so the Omarchy MX Master plugin runs unprivileged.

    # Logi Bolt USB receiver (046d:c548) and Unifying receivers
    SUBSYSTEM=="hidraw", ATTRS{idVendor}=="046d", ATTRS{idProduct}=="c548", TAG+="uaccess"
    SUBSYSTEM=="hidraw", ATTRS{idVendor}=="046d", ATTRS{idProduct}=="c52b", TAG+="uaccess"
    SUBSYSTEM=="hidraw", ATTRS{idVendor}=="046d", ATTRS{idProduct}=="c52f", TAG+="uaccess"
    SUBSYSTEM=="hidraw", ATTRS{idVendor}=="046d", ATTRS{idProduct}=="c532", TAG+="uaccess"
    SUBSYSTEM=="hidraw", ATTRS{idVendor}=="046d", ATTRS{idProduct}=="c534", TAG+="uaccess"

    # Direct Bluetooth LE MX Master / MX Anywhere mice (HID bus 0005, vendor 046D)
    SUBSYSTEM=="hidraw", KERNELS=="0005:046D:B034.*", TAG+="uaccess"
    SUBSYSTEM=="hidraw", KERNELS=="0005:046D:B023.*", TAG+="uaccess"
    SUBSYSTEM=="hidraw", KERNELS=="0005:046D:B028.*", TAG+="uaccess"
    SUBSYSTEM=="hidraw", KERNELS=="0005:046D:B019.*", TAG+="uaccess"
    SUBSYSTEM=="hidraw", KERNELS=="0005:046D:B037.*", TAG+="uaccess"
    SUBSYSTEM=="hidraw", KERNELS=="0005:046D:B025.*", TAG+="uaccess"
    EOF
    sudo udevadm control --reload-rules && sudo udevadm trigger --subsystem-match=hidraw
    ```
  - **Shared Logi Bolt receiver (mouse + keyboard):** The broad rule above grants `uaccess` to all USB interfaces on the receiver, including interface `00` (raw keyboard reports). If you share a Logi Bolt receiver (`046d:c548`) with a Logitech keyboard, you can instead install a scoped rule at `70-omarchy-mxmaster.rules` (numbered `70` so it runs after `60-persistent-hidraw.rules` sets `ID_USB_INTERFACE_NUM` and before `73-seat-late.rules` applies `uaccess`) that opens only interface `02` (the HID++ 2.0 control channel) and direct Bluetooth MX Master 3S mice:
    ```bash
    sudo tee /etc/udev/rules.d/70-omarchy-mxmaster.rules >/dev/null <<'EOF'
    SUBSYSTEM=="hidraw", ENV{ID_USB_VENDOR_ID}=="046d", ENV{ID_USB_MODEL_ID}=="c548", ENV{ID_USB_INTERFACE_NUM}=="02", TAG+="uaccess"
    SUBSYSTEM=="hidraw", KERNELS=="0005:046D:B034.*", TAG+="uaccess"
    EOF
    sudo udevadm control --reload-rules && sudo udevadm trigger --subsystem-match=hidraw
    ```
  - After installing a udev rule manually, open the panel and click **Retry** (or **Device → Refresh Device**) so the bridge reconnects and applies your button diversions.
- **No `/dev/uinput` permissions needed**: all button actions, Shift chords, thumbwheel modes (including PipeWire volume via `wpctl`), and Hyprland dispatchers work without opening `/dev/uinput`.

## Install

Omarchy plugins run unsandboxed inside the long-lived `omarchy-shell` process. Review the code before enabling it.

```bash
omarchy plugin add https://github.com/filipechagas/omarchy-mx-master-3s.git --enable
```

## Update

```bash
omarchy plugin update io.github.filipechagas.mxmaster
omarchy restart shell
```

## Remove

Disable the plugin without removing the checkout:

```bash
omarchy plugin disable io.github.filipechagas.mxmaster
```

Remove the plugin completely (also disables it):

```bash
omarchy plugin remove io.github.filipechagas.mxmaster
```

Optional cleanup of saved configuration and udev rule:

```bash
rm -f "${XDG_CONFIG_HOME:-$HOME/.config}/omarchy/io.github.filipechagas.mxmaster.json"
sudo rm -f /etc/udev/rules.d/60-omarchy-mxmaster.rules && sudo udevadm control --reload-rules
```

## Configuration

Settings are saved atomically (mode `0600`) to:

```text
${XDG_CONFIG_HOME:-$HOME/.config}/omarchy/io.github.filipechagas.mxmaster.json
```

On first connection, your mouse's current DPI and scroll settings are adopted automatically so your pointer speed is not unexpectedly changed. All button diversions are cleanly restored to hardware defaults when the plugin stops.

## Testing

```bash
tests/check.sh
tests/ci.sh
```

## License

Copyright (c) 2026 Filipe Chagas. Licensed under the [MIT License](LICENSE).
