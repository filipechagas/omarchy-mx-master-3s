.pragma library

var PROTOCOL_VERSION = 1;
var DEFAULT_ID = "io.github.filipechagas.mxmaster";

// udev rule granting the logged-in session (uaccess) access to Logitech HID++
// hidraw nodes. Must stay byte-identical to scripts/60-omarchy-mxmaster.rules
// (enforced by tests/qml/test_model.mjs).
var UDEV_RULE_PATH = "/etc/udev/rules.d/60-omarchy-mxmaster.rules";
var UDEV_RULE = [
    "# Grant logged-in user session access (uaccess) to Logitech HID++ receivers",
    "# and Bluetooth MX Master mice so the Omarchy MX Master plugin runs unprivileged.",
    "",
    "# Logi Bolt USB receiver (046d:c548) and Unifying receivers",
    "SUBSYSTEM==\"hidraw\", ATTRS{idVendor}==\"046d\", ATTRS{idProduct}==\"c548\", TAG+=\"uaccess\"",
    "SUBSYSTEM==\"hidraw\", ATTRS{idVendor}==\"046d\", ATTRS{idProduct}==\"c52b\", TAG+=\"uaccess\"",
    "SUBSYSTEM==\"hidraw\", ATTRS{idVendor}==\"046d\", ATTRS{idProduct}==\"c52f\", TAG+=\"uaccess\"",
    "SUBSYSTEM==\"hidraw\", ATTRS{idVendor}==\"046d\", ATTRS{idProduct}==\"c532\", TAG+=\"uaccess\"",
    "SUBSYSTEM==\"hidraw\", ATTRS{idVendor}==\"046d\", ATTRS{idProduct}==\"c534\", TAG+=\"uaccess\"",
    "",
    "# Direct Bluetooth LE MX Master / MX Anywhere mice (HID bus 0005, vendor 046D)",
    "SUBSYSTEM==\"hidraw\", KERNELS==\"0005:046D:B034.*\", TAG+=\"uaccess\"",
    "SUBSYSTEM==\"hidraw\", KERNELS==\"0005:046D:B023.*\", TAG+=\"uaccess\"",
    "SUBSYSTEM==\"hidraw\", KERNELS==\"0005:046D:B028.*\", TAG+=\"uaccess\"",
    "SUBSYSTEM==\"hidraw\", KERNELS==\"0005:046D:B019.*\", TAG+=\"uaccess\"",
    "SUBSYSTEM==\"hidraw\", KERNELS==\"0005:046D:B037.*\", TAG+=\"uaccess\"",
    "SUBSYSTEM==\"hidraw\", KERNELS==\"0005:046D:B025.*\", TAG+=\"uaccess\""
].join("\n") + "\n";

// argv for the optional in-panel installer. Root runs only fixed system
// binaries with this constant script; nothing is read, executed, or copied
// from the (user-writable) plugin checkout.
function udevInstallCommand() {
    var script = [
        "set -eu",
        "umask 022",
        "tmp=$(/usr/bin/mktemp /etc/udev/rules.d/.60-omarchy-mxmaster.XXXXXX)",
        "trap '/usr/bin/rm -f \"$tmp\"' EXIT",
        "/usr/bin/cat > \"$tmp\" <<'RULES'",
        UDEV_RULE + "RULES",
        "/usr/bin/chmod 0644 \"$tmp\"",
        "/usr/bin/mv -f \"$tmp\" " + UDEV_RULE_PATH,
        "trap - EXIT",
        "/usr/bin/udevadm control --reload-rules",
        "/usr/bin/udevadm trigger --subsystem-match=hidraw"
    ].join("\n");
    return ["/usr/bin/pkexec", "/usr/bin/sh", "-c", script];
}

var BUTTON_META = [
    { id: "gesture", label: "Thumb Button (Shift)", hint: "Hold as a Shift modifier for top-of-mouse buttons & scroll wheel" },
    { id: "mode_shift", label: "Top Button", hint: "Behind scroll wheel (default: Ratchet / Free-spin)" },
    { id: "middle", label: "Middle Click", hint: "Scroll wheel click" },
    { id: "back", label: "Back Button", hint: "Rear side button" },
    { id: "forward", label: "Forward Button", hint: "Front side button" }
];

var GESTURE_DIRECTIONS = [
    { key: "up", label: "Swipe Up", icon: "󰁝" },
    { key: "down", label: "Swipe Down", icon: "󰁅" },
    { key: "left", label: "Swipe Left", icon: "󰁍" },
    { key: "right", label: "Swipe Right", icon: "󰁔" }
];

var CHORD_ACTIONS = [
    { key: "left_click", label: "Shift + Left Click", icon: "󰍽" },
    { key: "right_click", label: "Shift + Right Click", icon: "󰍽" },
    { key: "scroll_up", label: "Shift + Scroll Up", icon: "󰁝" },
    { key: "scroll_down", label: "Shift + Scroll Down", icon: "󰁅" },
    { key: "middle_click", label: "Shift + Scroll Wheel Click", icon: "󰍽" },
    { key: "top_button", label: "Shift + Top Button", icon: "󰍽" }
];

var ACTION_TYPE_OPTIONS = [
    { value: "default", label: "Hardware Default" },
    { value: "hypr", label: "Hyprland Dispatcher" },
    { value: "mouse", label: "Mouse Function" },
    { value: "command", label: "Shell / Omarchy Command" },
    { value: "none", label: "Disabled" }
];

var THUMBWHEEL_MODE_OPTIONS = [
    { value: "default", label: "Horizontal Scroll (Default)" },
    { value: "scrolling", label: "Scrolling Workspace" },
    { value: "windows", label: "Switch Active Application (Next / Prev)" },
    { value: "focus_lr", label: "Focus Left / Right Window" },
    { value: "group", label: "Switch Grouped Windows" },
    { value: "workspaces", label: "Switch Workspaces" },
    { value: "volume", label: "Volume Up / Down (PipeWire)" }
];

var HYPR_PRESETS = [
    { value: "cyclenext", label: "Next Window" },
    { value: "cyclenext prev", label: "Previous Window" },
    { value: "workspace r+1", label: "Next Workspace" },
    { value: "workspace r-1", label: "Previous Workspace" },
    { value: "togglespecialworkspace", label: "Toggle Scratchpad" },
    { value: "fullscreen 1", label: "Toggle Maximize" },
    { value: "fullscreen 0", label: "Toggle Fullscreen" },
    { value: "togglefloating", label: "Toggle Floating" },
    { value: "killactive", label: "Close Active Window" },
    { value: "movefocus l", label: "Focus Left Window" },
    { value: "movefocus r", label: "Focus Right Window" }
];

var EXPANDED_HYPR_PRESETS = [
    { value: "layoutmsg move +col", label: "Scroll Workspace Right" },
    { value: "layoutmsg move -col", label: "Scroll Workspace Left" },
    { value: "resizeactive -120 0", label: "Expand Pane Left" },
    { value: "resizeactive 120 0", label: "Expand Pane Right" },
    { value: "resizeactive 0 -120", label: "Expand Pane Up" },
    { value: "resizeactive 0 120", label: "Expand Pane Down" },
    { value: "swapwindow l", label: "Swap Pane Left" },
    { value: "swapwindow r", label: "Swap Pane Right" },
    { value: "togglesplit", label: "Toggle Split Direction" },
    { value: "togglegroup", label: "Toggle Window Group" },
    { value: "movetoscratchpad", label: "Move to Scratchpad" }
];

var MOUSE_PRESETS = [
    { value: "toggle_smartshift", label: "Toggle Ratchet / Free-spin" },
    { value: "cycle_dpi", label: "Cycle DPI Preset" },
    { value: "dpi_up", label: "Increase DPI (+200)" },
    { value: "dpi_down", label: "Decrease DPI (-200)" },
    { value: "next_host", label: "Switch to Next Host" }
];

var COMMAND_PRESETS = [
    { value: "omarchy menu", label: "Open Omarchy Menu" },
    { value: "omarchy capture screenshot", label: "Take Screenshot" },
    { value: "omarchy toggle nightlight", label: "Toggle Night Light" },
    { value: "omarchy launch terminal", label: "Open Terminal" },
    { value: "omarchy launch browser", label: "Open Browser" },
    { value: "omarchy system lock", label: "Lock Screen" }
];

var EXPANDED_COMMAND_PRESETS = [
    { value: "omarchy-shell io.github.filipechagas.mxmaster toggleWindowMenu", label: "Hyprland Window Menu" }
];

function sanitizeText(raw, maxLen) {
    var limit = maxLen || 120;
    var text = String(raw === undefined || raw === null ? "" : raw);
    text = text.replace(/<[^>]*>/g, "").replace(/[<>]/g, "").replace(/[\r\n\t]+/g, " ").trim();
    if (text.length > limit)
        return text.slice(0, limit - 1) + "…";
    return text;
}

function cloneJson(obj) {
    try {
        return JSON.parse(JSON.stringify(obj));
    } catch (e) {
        return null;
    }
}

function emptyState() {
    return {
        status: "disconnected",
        connected: false,
        errorCode: "",
        errorMessage: "Starting MX Master bridge…",
        device: {
            name: "MX Master 3S",
            connection: "",
            hidrawPath: "",
            protocol: "",
            deviceIndex: 0
        },
        capabilities: {
            dpi: false,
            smartshift: false,
            hires: false,
            thumbwheel: false,
            buttons: false,
            hosts: false
        },
        battery: null,
        dpi: null,
        smartshift: null,
        hires: null,
        thumbwheel: null,
        hosts: null,
        uinputAvailable: false,
        configPath: "",
        config: {
            expandedHyprland: false,
            dpi: 1000,
            dpiPresets: [800, 1000, 1600, 2400, 3200],
            smartshift: { wheelMode: "ratchet", enabled: true, sensitivity: 50, torque: 50 },
            scroll: { hires: true, invertVertical: false, scrollSpeed: 100 },
            thumbwheel: { mode: "default", invertHorizontal: false, stepThreshold: 20, autoEnableScrolling: true },
            buttons: {}
        },
        lastFeedback: ""
    };
}

function parseLine(line) {
    var text = String(line || "").trim();
    if (!text)
        return { ok: false, error: "empty" };
    if (text.length > 65536)
        return { ok: false, error: "too_large" };
    try {
        var value = JSON.parse(text);
        if (!value || typeof value !== "object")
            return { ok: false, error: "not_object" };
        return { ok: true, value: value };
    } catch (e) {
        return { ok: false, error: "invalid_json" };
    }
}

function presetsForType(actionType, expandedHyprland) {
    if (actionType === "hypr")
        return expandedHyprland ? HYPR_PRESETS.concat(EXPANDED_HYPR_PRESETS) : HYPR_PRESETS;
    if (actionType === "mouse")
        return MOUSE_PRESETS;
    if (actionType === "command")
        return expandedHyprland ? EXPANDED_COMMAND_PRESETS.concat(COMMAND_PRESETS) : COMMAND_PRESETS;
    return [];
}

function formatAction(action) {
    if (!action || typeof action !== "object")
        return "Default";
    var kind = String(action.type || "default");
    var val = sanitizeText(action.value || "", 60);
    if (kind === "default")
        return "Default";
    if (kind === "none" || kind === "key")
        return "Disabled";
    var presets = presetsForType(kind, true);
    for (var i = 0; i < presets.length; i++) {
        if (presets[i].value === val)
            return presets[i].label;
    }
    if (kind === "hypr")
        return val ? ("Hypr: " + val) : "Hyprland";
    if (kind === "mouse")
        return val || "Mouse";
    if (kind === "command")
        return val || "Command";
    return "Default";
}

function summarizeButton(buttonCfg, buttonId) {
    if (!buttonCfg || typeof buttonCfg !== "object")
        return buttonId === "gesture" ? "No Shift bindings" : "Hardware Default";
    if (buttonId === "gesture") {
        var activeChords = 0;
        var c = buttonCfg.chords || {};
        if (buttonCfg.chordsEnabled) {
            for (var k = 0; k < CHORD_ACTIONS.length; k++) {
                var ckey = CHORD_ACTIONS[k].key;
                var cact = c[ckey];
                if (cact && cact.type && cact.type !== "none" && cact.type !== "default")
                    activeChords += 1;
            }
        }
        return activeChords > 0
            ? (activeChords + (activeChords === 1 ? " Shift binding" : " Shift bindings"))
            : "No Shift bindings";
    }
    var clickLabel = formatAction(buttonCfg.click);
    var extras = [];
    if (buttonCfg.gesturesEnabled) {
        var activeGestures = 0;
        var g = buttonCfg.gestures || {};
        for (var i = 0; i < GESTURE_DIRECTIONS.length; i++) {
            var dir = GESTURE_DIRECTIONS[i].key;
            var act = g[dir];
            if (act && act.type && act.type !== "none" && act.type !== "default")
                activeGestures += 1;
        }
        extras.push(activeGestures > 0
            ? (activeGestures + (activeGestures === 1 ? " gesture" : " gestures"))
            : "Gestures on");
    }
    if (extras.length === 0)
        return clickLabel;
    if (extras.length === 1 && extras[0].indexOf(" on") !== -1)
        return clickLabel + " · " + extras[0];
    return clickLabel + " + " + extras.join(" + ");
}

function batteryStatusLabel(status) {
    if (status === "charging")
        return "Charging";
    if (status === "slow_charge")
        return "Slow Charging";
    if (status === "full" || status === "almost_full")
        return "Full";
    if (status === "discharging")
        return "On Battery";
    if (status === "thermal_error")
        return "Thermal Warning";
    return "Unknown";
}

function deriveView(state, bridgePhase) {
    var s = state || emptyState();
    var connected = s.connected === true;
    var permDenied = s.status === "permission_denied";
    var deviceName = sanitizeText((s.device && s.device.name) || "MX Master 3S", 48);
    var connection = sanitizeText((s.device && s.device.connection) || "", 32);

    var battery = s.battery || null;
    var percent = battery && typeof battery.percent === "number" ? Math.max(0, Math.min(100, Math.round(battery.percent))) : null;
    var charging = battery && (battery.status === "charging" || battery.status === "slow_charge");
    var batteryFraction = percent !== null ? percent / 100.0 : 0;
    var batteryText = percent !== null ? (percent + "%") : "";

    var dpi = (s.dpi && typeof s.dpi.current === "number")
        ? s.dpi.current
        : ((s.config && typeof s.config.dpi === "number") ? s.config.dpi : 1600);
    var wheelMode = (s.smartshift && s.smartshift.wheelMode)
        || (s.config && s.config.smartshift && s.config.smartshift.wheelMode)
        || "ratchet";

    var metaParts = [];
    if (permDenied) {
        metaParts.push("Setup required");
    } else if (!connected) {
        metaParts.push(bridgePhase === "starting" ? "Connecting" : "Disconnected");
    } else {
        if (batteryText)
            metaParts.push(charging ? (batteryText + " charging") : batteryText);
        if (connection)
            metaParts.push(connection);
        if (s.hosts && typeof s.hosts.current === "number")
            metaParts.push("Host " + (s.hosts.current + 1));
    }

    var barIcon = charging ? "󱐋" : "󰍽";
    var tooltip = deviceName;
    if (permDenied) {
        tooltip += " — udev permission required";
    } else if (!connected) {
        tooltip += " — Disconnected";
    } else {
        var bits = [];
        if (batteryText)
            bits.push(batteryText + (charging ? " (charging)" : ""));
        bits.push(dpi + " DPI");
        bits.push(wheelMode === "freespin" ? "Free-spin" : "Ratchet");
        tooltip += " · " + bits.join(" · ");
    }

    return {
        connected: connected,
        permissionDenied: permDenied,
        deviceName: deviceName,
        connection: connection,
        heroMeta: sanitizeText(metaParts.join(" · "), 80),
        heroDetail: connected ? (dpi + " DPI") : "",
        barIcon: barIcon,
        barPercentText: connected ? batteryText : "",
        barTooltip: sanitizeText(tooltip, 120),
        batteryPercent: percent,
        batteryFraction: batteryFraction,
        batteryCharging: !!charging,
        batteryStatusText: battery ? batteryStatusLabel(battery.status) : "Unavailable",
        dpi: dpi,
        wheelMode: wheelMode,
        errorMessage: sanitizeText(s.errorMessage || "", 160)
    };
}
