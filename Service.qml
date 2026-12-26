pragma ComponentBehavior: Bound

import QtQuick
import Quickshell.Io
import qs.Commons as Commons
import "Model.js" as Model

// Shell-level singleton: owns the long-lived Python HID++ bridge so diverted
// buttons, 4-way gestures, and thumbwheel bindings work continuously across
// all monitors even while the popup panel is closed.
Item {
    id: root

    property var shell: null
    property var manifest: null

    property var deviceState: Model.emptyState()
    property string bridgePhase: "idle"
    property string lastLog: ""
    property string lastFeedback: ""
    property bool udevInstalling: false
    property string udevMessage: ""

    property bool _completed: false
    property bool _destroying: false
    property bool _expectRunning: false
    property int _nextReqId: 1
    property int _restartDelay: 2000

    readonly property var view: Model.deriveView(deviceState, bridgePhase)

    implicitWidth: 0
    implicitHeight: 0
    visible: false

    function sourceDirectory() {
        if (!manifest || typeof manifest.__sourceDir !== "string")
            return "";
        return manifest.__sourceDir;
    }

    function sendCommand(method, payload) {
        if (!bridge.running)
            return false;
        var req = Object.assign({
            v: Model.PROTOCOL_VERSION,
            id: _nextReqId++,
            method: method
        }, payload || {});
        bridge.write(JSON.stringify(req) + "\n");
        return true;
    }

    function refresh() {
        if (bridge.running)
            sendCommand("refresh", {});
        else
            startBridge();
    }

    function setDpi(dpi) {
        sendCommand("set_dpi", { dpi: Math.round(Number(dpi)) });
    }

    function setSmartShift(patch) {
        sendCommand("set_smartshift", patch || {});
    }

    function toggleSmartShift() {
        sendCommand("toggle_smartshift", {});
    }

    function setScroll(patch) {
        sendCommand("set_scroll", patch || {});
    }

    function setThumbwheel(patch) {
        sendCommand("set_thumbwheel", patch || {});
    }

    function setButton(buttonId, buttonConfig) {
        sendCommand("set_button", {
            button: String(buttonId),
            config: buttonConfig
        });
    }

    function setHost(hostIndex) {
        sendCommand("set_host", { host: Math.round(Number(hostIndex)) });
    }

    function resetDefaults() {
        sendCommand("reset_defaults", {});
    }

    function setExpandedHyprland(enabled) {
        sendCommand("set_expanded_hyprland", { enabled: enabled === true });
        if (!enabled)
            windowMenu.close();
    }

    function hyprDispatch(expr) {
        sendCommand("hypr_dispatch", { expr: String(expr || "") });
    }

    function toggleWindowMenu() {
        if (!(deviceState && deviceState.config && deviceState.config.expandedHyprland))
            return;
        windowMenu.toggle();
    }

    function openWindowMenu() {
        if (!(deviceState && deviceState.config && deviceState.config.expandedHyprland))
            return;
        windowMenu.open();
    }

    function closeWindowMenu() {
        windowMenu.close();
    }

    function installUdevRule() {
        if (udevInstalling)
            return;
        udevInstalling = true;
        udevMessage = "Waiting for authorization…";
        // Fixed system binaries + constant inline rule; nothing from the plugin
        // checkout is executed or copied as root.
        udevProc.command = Model.udevInstallCommand();
        udevProc.workingDirectory = "/";
        udevProc.running = true;
    }

    function startBridge() {
        var dir = sourceDirectory();
        if (!_completed || _destroying || dir === "" || bridge.running)
            return;
        bridge.command = ["/usr/bin/env", "python3", "-u", dir + "/bridge/mxmaster_bridge.py"];
        bridge.workingDirectory = dir;
        bridgePhase = "starting";
        _expectRunning = true;
        bridge.running = true;
    }

    function handleLine(line) {
        var parsed = Model.parseLine(line);
        if (!parsed.ok)
            return;
        var msg = parsed.value;
        if (msg.type === "hello") {
            bridgePhase = "running";
            _restartDelay = 2000;
        } else if (msg.type === "state") {
            deviceState = msg;
        } else if (msg.type === "feedback") {
            lastFeedback = Model.sanitizeText(msg.label || "", 80);
            feedbackClearTimer.restart();
        }
    }

    function handleExit() {
        if (_destroying)
            return;
        if (!_expectRunning) {
            bridgePhase = "idle";
            return;
        }
        bridgePhase = "restarting";
        restartTimer.interval = _restartDelay;
        _restartDelay = Math.min(_restartDelay * 2, 30000);
        restartTimer.restart();
    }

    onManifestChanged: if (_completed && !bridge.running)
        startBridge()

    Commons.ShellIpc {
        target: "io.github.filipechagas.mxmaster"

        function toggleSmartShift(): void { root.toggleSmartShift(); }
        function refresh(): void { root.refresh(); }
        function toggleWindowMenu(): void { root.toggleWindowMenu(); }
        function openWindowMenu(): void { root.openWindowMenu(); }
        function closeWindowMenu(): void { root.closeWindowMenu(); }
    }

    WindowMenu {
        id: windowMenu
        onDispatchRequested: function (expr, closeAfter) {
            root.hyprDispatch(expr);
        }
    }

    Timer {
        id: restartTimer
        repeat: false
        onTriggered: root.startBridge()
    }

    Timer {
        id: feedbackClearTimer
        interval: 3500
        repeat: false
        onTriggered: root.lastFeedback = ""
    }

    Process {
        id: bridge
        stdinEnabled: true

        stdout: SplitParser {
            onRead: data => root.handleLine(data)
        }

        stderr: SplitParser {
            onRead: data => root.lastLog = Model.sanitizeText(data, 160)
        }

        onRunningChanged: if (!running)
            root.handleExit()
    }

    Process {
        id: udevProc
        onExited: function (exitCode) {
            root.udevInstalling = false;
            if (exitCode === 0) {
                root.udevMessage = "udev rule installed — reconnecting…";
                root.refresh();
            } else {
                root.udevMessage = "Authorization cancelled or failed (exit " + exitCode + ").";
            }
        }
    }

    Component.onCompleted: {
        _completed = true;
        startBridge();
    }

    Component.onDestruction: {
        _destroying = true;
        restartTimer.stop();
        feedbackClearTimer.stop();
        if (bridge.running) {
            sendCommand("shutdown", {});
            bridge.stdinEnabled = false;
            bridge.running = false;
        }
    }
}
