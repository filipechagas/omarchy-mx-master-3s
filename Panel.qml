pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls as Controls
import qs.Commons as Commons
import qs.Ui as Ui
import "Model.js" as Model

Ui.Panel {
    id: root

    moduleName: "io.github.filipechagas.mxmaster"
    manageIpc: false

    property string activeTab: "pointer"
    property string editingButtonId: ""
    property var editorDraft: null
    property bool confirmResetAll: false

    readonly property var service: {
        var hostShell = dynamicProperty(bar, "shell");
        return hostShell && typeof hostShell.serviceFor === "function" ? hostShell.serviceFor(moduleName) : null;
    }
    readonly property bool hasService: service !== null && service !== undefined
    readonly property var stateData: hasService ? service.deviceState : Model.emptyState()
    readonly property var view: hasService ? service.view : Model.deriveView(stateData, "idle")
    readonly property var cfg: (stateData && stateData.config) ? stateData.config : Model.emptyState().config
    readonly property var caps: (stateData && stateData.capabilities) ? stateData.capabilities : ({})
    readonly property bool connected: view.connected === true
    readonly property bool verticalBar: dynamicProperty(bar, "vertical") === true
    readonly property var barFontFamily: dynamicProperty(bar, "fontFamily")
    readonly property string fontFamily: typeof barFontFamily === "string" ? barFontFamily : Commons.Style.font.family
    // Popup content sits on the popup surface, not the bar: barForeground adapts
    // to the wallpaper when the bar is transparent and can turn dark there.
    readonly property color fg: root.bar ? root.dynamicProperty(root.bar, "foreground") : Commons.Color.foreground
    readonly property color accent: Commons.Color.accent
    readonly property color mutedColor: Qt.darker(root.fg, 1.4)
    readonly property int captionSize: Commons.Style.fontToken("caption", Commons.Style.fontPx(0.833))
    readonly property int bodySmallSize: Commons.Style.fontToken("body-small", Commons.Style.fontPx(0.917))
    readonly property int bodySize: Commons.Style.fontToken("body", Commons.Style.fontPx(1))
    readonly property int displaySize: Commons.Style.fontToken("display", Commons.Style.fontPx(2))
    readonly property real barSlotWidth: Commons.Style.barToken("icon-slot", 27) + (verticalBar || view.barPercentText === "" ? 0 : Commons.Style.space(34))

    readonly property int dpiMin: (stateData.dpi && stateData.dpi.min) ? stateData.dpi.min : 200
    readonly property int dpiMax: (stateData.dpi && stateData.dpi.max) ? stateData.dpi.max : 8000
    readonly property int dpiStep: (stateData.dpi && stateData.dpi.step) ? stateData.dpi.step : 50
    readonly property int currentDpi: view.dpi
    readonly property var dpiPresets: (cfg && cfg.dpiPresets && cfg.dpiPresets.length > 0) ? cfg.dpiPresets : [800, 1000, 1600, 2400, 3200]
    readonly property var smartshiftCfg: (cfg && cfg.smartshift) ? cfg.smartshift : ({ wheelMode: "ratchet", enabled: true, sensitivity: 50, torque: 50 })
    readonly property var scrollCfg: (cfg && cfg.scroll) ? cfg.scroll : ({ hires: true, invertVertical: false, scrollSpeed: 100 })
    readonly property var thumbCfg: (cfg && cfg.thumbwheel) ? cfg.thumbwheel : ({ mode: "default", invertHorizontal: false, stepThreshold: 20, autoEnableScrolling: true })
    readonly property var buttonsCfg: (cfg && cfg.buttons) ? cfg.buttons : ({})
    readonly property bool expandedHyprland: !!(cfg && cfg.expandedHyprland === true)

    visible: true
    implicitWidth: barButton.implicitWidth
    implicitHeight: barButton.implicitHeight

    function dynamicProperty(object, name) {
        return object ? object[name] : null;
    }

    function buttonMetaFor(btnId) {
        for (var i = 0; i < Model.BUTTON_META.length; i++) {
            if (Model.BUTTON_META[i].id === btnId)
                return Model.BUTTON_META[i];
        }
        return { id: btnId, label: btnId, hint: "" };
    }

    function openButtonEditor(btnId) {
        var existing = buttonsCfg[btnId];
        var draft = Model.cloneJson(existing || {
            click: { type: "default", value: "" },
            gesturesEnabled: false,
            threshold: 55,
            gestures: {
                up: { type: "none", value: "" },
                down: { type: "none", value: "" },
                left: { type: "none", value: "" },
                right: { type: "none", value: "" }
            }
        });
        if (!draft.click)
            draft.click = { type: "default", value: "" };
        if (!draft.gestures)
            draft.gestures = {};
        for (var i = 0; i < Model.GESTURE_DIRECTIONS.length; i++) {
            var d = Model.GESTURE_DIRECTIONS[i].key;
            if (!draft.gestures[d])
                draft.gestures[d] = { type: "none", value: "" };
        }
        if (btnId === "gesture") {
            if (draft.chordsEnabled === undefined)
                draft.chordsEnabled = false;
            if (!draft.chords)
                draft.chords = {};
            for (var j = 0; j < Model.CHORD_ACTIONS.length; j++) {
                var ck = Model.CHORD_ACTIONS[j].key;
                if (!draft.chords[ck])
                    draft.chords[ck] = { type: "none", value: "" };
            }
        }
        editorDraft = draft;
        editingButtonId = btnId;
        bodyFlickable.contentY = 0;
    }

    function closeButtonEditor() {
        editingButtonId = "";
        editorDraft = null;
    }

    function updateDraftClick(actionObj) {
        if (!editorDraft)
            return;
        var next = Model.cloneJson(editorDraft);
        next.click = actionObj;
        editorDraft = next;
    }

    function updateDraftGesture(direction, actionObj) {
        if (!editorDraft)
            return;
        var next = Model.cloneJson(editorDraft);
        next.gestures[direction] = actionObj;
        editorDraft = next;
    }

    function updateDraftChord(chordKey, actionObj) {
        if (!editorDraft)
            return;
        var next = Model.cloneJson(editorDraft);
        if (!next.chords)
            next.chords = {};
        next.chords[chordKey] = actionObj;
        editorDraft = next;
    }

    function updateDraftField(field, value) {
        if (!editorDraft)
            return;
        var next = Model.cloneJson(editorDraft);
        next[field] = value;
        editorDraft = next;
    }

    function saveButtonEditor() {
        if (!hasService || !editingButtonId || !editorDraft)
            return;
        var toSave = Model.cloneJson(editorDraft);
        if (editingButtonId === "gesture") {
            toSave.click = { type: "none", value: "" };
            toSave.gesturesEnabled = false;
            var anyChord = false;
            var chords = toSave.chords || {};
            for (var i = 0; i < Model.CHORD_ACTIONS.length; i++) {
                var act = chords[Model.CHORD_ACTIONS[i].key];
                if (act && act.type && act.type !== "none" && act.type !== "default") {
                    anyChord = true;
                    break;
                }
            }
            toSave.chordsEnabled = anyChord;
        } else {
            toSave.gesturesEnabled = false;
        }
        service.setButton(editingButtonId, toSave);
        closeButtonEditor();
    }

    function resetCurrentButton() {
        if (!hasService || !editingButtonId)
            return;
        var payload = {
            click: { type: editingButtonId === "gesture" ? "none" : "default", value: "" },
            gesturesEnabled: false,
            threshold: 55,
            gestures: {
                up: { type: "none", value: "" },
                down: { type: "none", value: "" },
                left: { type: "none", value: "" },
                right: { type: "none", value: "" }
            }
        };
        if (editingButtonId === "gesture") {
            payload.chordsEnabled = false;
            payload.chords = {
                left_click: { type: "none", value: "" },
                right_click: { type: "none", value: "" },
                scroll_up: { type: "none", value: "" },
                scroll_down: { type: "none", value: "" },
                middle_click: { type: "none", value: "" },
                top_button: { type: "none", value: "" }
            };
        }
        service.setButton(editingButtonId, payload);
        closeButtonEditor();
    }

    onOpenedChanged: {
        if (opened) {
            confirmResetAll = false;
            bodyFlickable.contentY = 0;
            if (hasService)
                service.refresh();
        } else {
            closeButtonEditor();
            confirmResetAll = false;
        }
    }

    // Compound bar label: mouse icon + battery percentage outside BarIconButton's
    // optical icon scaling so the percentage remains crisp and legible.
    Ui.WidgetButton {
        id: barButton
        anchors.fill: parent
        bar: root.bar
        dimmed: !root.connected
        fixedWidth: root.verticalBar ? -1 : root.barSlotWidth
        fixedHeight: root.verticalBar ? root.barSlotWidth : -1
        labelVisible: false
        hasVisualContent: true
        tooltipText: root.view.barTooltip
        onPressed: function (button) {
            if (button === Qt.RightButton && root.hasService && root.connected)
                root.service.toggleSmartShift();
            else if (button === Qt.LeftButton)
                root.toggle();
        }

        Accessible.role: Accessible.Button
        Accessible.name: root.view.barTooltip
        Accessible.onPressAction: root.toggle()

        Row {
            anchors.centerIn: parent
            spacing: Commons.Style.space(4)
            scale: root.dynamicProperty(barButton, "pressScale") || 1

            Text {
                text: root.view.barIcon
                textFormat: Text.PlainText
                color: root.barForeground
                font.family: root.fontFamily
                font.pixelSize: Commons.Style.barToken("icon-font", 13)
                Accessible.ignored: true
            }

            Text {
                visible: !root.verticalBar && root.view.barPercentText !== ""
                text: root.view.barPercentText
                textFormat: Text.PlainText
                color: root.barForeground
                font.family: root.fontFamily
                font.pixelSize: root.bodySmallSize
                font.bold: true
                Accessible.ignored: true
            }
        }
    }

    Ui.KeyboardPanel {
        id: popup
        anchorItem: barButton
        owner: root
        bar: root.bar
        open: root.opened
        focusTarget: keyCatcher
        contentWidth: fittedContentWidth(Commons.Style.space(640))
        contentHeight: fittedContentHeight(contentColumn.implicitHeight, Commons.Style.space(1100))

        Ui.PanelKeyCatcher {
            id: keyCatcher
            anchors.fill: parent
            onCloseRequested: {
                if (root.editingButtonId !== "")
                    root.closeButtonEditor();
                else
                    root.close();
            }
            onTabRequested: function (direction) {
                root.switchPanel(direction);
            }

            Flickable {
                id: bodyFlickable
                anchors.fill: parent
                contentWidth: width
                contentHeight: contentColumn.implicitHeight
                boundsBehavior: Flickable.StopAtBounds
                interactive: contentHeight > height
                clip: true

                Controls.ScrollBar.vertical: Controls.ScrollBar {
                    policy: Controls.ScrollBar.AsNeeded
                }

                Column {
                    id: contentColumn
                    width: bodyFlickable.width
                    spacing: Commons.Style.space(12)

                    // ---------- Hero ----------
                    Ui.PanelHero {
                        title: root.view.deviceName
                        meta: root.view.heroMeta
                        detail: root.view.heroDetail
                        foreground: root.fg
                        fontFamily: root.fontFamily
                        iconOpacity: root.connected ? 1.0 : 0.45
                        iconComponent: Component {
                            Text {
                                text: "󰍽"
                                textFormat: Text.PlainText
                                color: root.fg
                                font.family: root.fontFamily
                                font.pixelSize: root.displaySize
                                Accessible.ignored: true
                            }
                        }
                    }

                    // ---------- Battery bar (when connected) ----------
                    Column {
                        visible: root.connected && root.view.batteryPercent !== null
                        width: parent.width
                        spacing: Commons.Style.space(4)

                        Item {
                            width: parent.width
                            implicitHeight: Commons.Style.space(6)

                            Rectangle {
                                id: batteryTrack
                                anchors.fill: parent
                                radius: height / 2
                                color: Qt.rgba(root.fg.r, root.fg.g, root.fg.b, 0.12)
                            }

                            Rectangle {
                                anchors.left: batteryTrack.left
                                anchors.verticalCenter: batteryTrack.verticalCenter
                                height: batteryTrack.height
                                radius: batteryTrack.radius
                                color: root.view.batteryPercent !== null && root.view.batteryPercent <= 15 ? Commons.Color.urgent : root.fg
                                width: Math.max(batteryTrack.height, batteryTrack.width * root.view.batteryFraction)

                                Behavior on width {
                                    NumberAnimation {
                                        duration: Commons.Style.duration(220)
                                        easing.type: Easing.OutCubic
                                    }
                                }
                            }
                        }
                    }

                    // ---------- Permission / Setup Banner ----------
                    Ui.BorderSurface {
                        visible: root.view.permissionDenied
                        width: parent.width
                        implicitHeight: setupCol.implicitHeight + Commons.Style.space(20)
                        radius: Commons.Style.cornerRadius
                        color: Commons.Style.normalFillFor(root.fg, root.accent)
                        borderSpec: Commons.Border.controlSpec("normal", root.fg, root.accent)

                        Column {
                            id: setupCol
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.verticalCenter: parent.verticalCenter
                            anchors.margins: Commons.Style.space(10)
                            spacing: Commons.Style.space(8)

                            Text {
                                width: parent.width
                                text: "Logitech HID++ access needed"
                                textFormat: Text.PlainText
                                color: root.fg
                                font.family: root.fontFamily
                                font.pixelSize: root.bodySize
                                font.bold: true
                                wrapMode: Text.WordWrap
                            }

                            Text {
                                width: parent.width
                                text: "Linux restricts /dev/hidraw* to root by default. Install the udev rule once to grant your user session access to Logi Bolt and Bluetooth MX mice."
                                textFormat: Text.PlainText
                                color: root.mutedColor
                                font.family: root.fontFamily
                                font.pixelSize: root.bodySmallSize
                                wrapMode: Text.WordWrap
                            }

                            Row {
                                width: parent.width
                                spacing: Commons.Style.space(8)

                                Ui.Button {
                                    text: root.hasService && root.service.udevInstalling ? "Installing…" : "Install udev Rule"
                                    bordered: true
                                    enabled: root.hasService && !root.service.udevInstalling
                                    foreground: root.fg
                                    fontFamily: root.fontFamily
                                    onClicked: root.service.installUdevRule()
                                }

                                Ui.Button {
                                    text: "Retry"
                                    bordered: true
                                    enabled: root.hasService
                                    foreground: root.fg
                                    fontFamily: root.fontFamily
                                    onClicked: root.service.refresh()
                                }
                            }

                            Text {
                                visible: root.hasService && root.service.udevMessage !== ""
                                width: parent.width
                                text: root.hasService ? root.service.udevMessage : ""
                                textFormat: Text.PlainText
                                color: root.fg
                                font.family: root.fontFamily
                                font.pixelSize: root.captionSize
                                wrapMode: Text.WordWrap
                            }
                        }
                    }

                    // ---------- Disconnected notice ----------
                    Ui.BorderSurface {
                        visible: !root.connected && !root.view.permissionDenied
                        width: parent.width
                        implicitHeight: discRow.implicitHeight + Commons.Style.space(16)
                        radius: Commons.Style.cornerRadius
                        color: Commons.Style.normalFillFor(root.fg, root.accent)
                        borderSpec: Commons.Border.controlSpec("normal", root.fg, root.accent)

                        Row {
                            id: discRow
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.verticalCenter: parent.verticalCenter
                            anchors.margins: Commons.Style.space(8)
                            spacing: Commons.Style.space(10)

                            Text {
                                width: parent.width - retryBtn.width - parent.spacing
                                anchors.verticalCenter: parent.verticalCenter
                                text: root.view.errorMessage || "Move or wake your MX Master 3S to connect."
                                textFormat: Text.PlainText
                                color: root.mutedColor
                                font.family: root.fontFamily
                                font.pixelSize: root.bodySmallSize
                                wrapMode: Text.WordWrap
                            }

                            Ui.Button {
                                id: retryBtn
                                anchors.verticalCenter: parent.verticalCenter
                                text: "Retry"
                                bordered: true
                                foreground: root.fg
                                fontFamily: root.fontFamily
                                onClicked: if (root.hasService) root.service.refresh()
                            }
                        }
                    }

                    // ---------- Live Action Feedback ----------
                    Text {
                        visible: root.hasService && root.service.lastFeedback !== ""
                        width: parent.width
                        text: root.hasService ? ("Last action: " + root.service.lastFeedback) : ""
                        textFormat: Text.PlainText
                        color: root.accent
                        font.family: root.fontFamily
                        font.pixelSize: root.captionSize
                        elide: Text.ElideRight
                    }

                    Ui.PanelSeparator {
                        foreground: root.fg
                    }

                    // ---------- Navigation Tabs ----------
                    Row {
                        id: tabRow
                        width: parent.width
                        spacing: Commons.Style.space(6)
                        readonly property real tabWidth: (width - spacing * 2) / 3

                        Repeater {
                            model: [
                                { key: "pointer", label: "Pointer & Scroll" },
                                { key: "buttons", label: "Buttons" },
                                { key: "device", label: "Device" }
                            ]

                            delegate: Ui.Button {
                                required property var modelData
                                width: tabRow.tabWidth
                                text: modelData.label
                                fontSize: root.bodySmallSize
                                bordered: true
                                selected: root.activeTab === modelData.key
                                foreground: root.fg
                                fontFamily: root.fontFamily
                                onClicked: {
                                    root.activeTab = modelData.key;
                                    root.closeButtonEditor();
                                }
                            }
                        }
                    }

                    // ==========================================================
                    // TAB 1: POINTER & SCROLL
                    // ==========================================================
                    Column {
                        visible: root.activeTab === "pointer"
                        width: parent.width
                        spacing: Commons.Style.space(12)

                        // ---------- DPI ----------
                        Column {
                            width: parent.width
                            spacing: Commons.Style.space(8)

                            Row {
                                width: parent.width

                                Ui.PanelSectionHeader {
                                    text: "POINTER SPEED (DPI)"
                                    foreground: root.fg
                                    fontFamily: root.fontFamily
                                }

                                Item {
                                    width: Math.max(0, parent.width - parent.children[0].implicitWidth - dpiValLabel.implicitWidth)
                                    height: 1
                                }

                                Text {
                                    id: dpiValLabel
                                    text: Math.round(dpiSlider.liveValue) + " DPI"
                                    textFormat: Text.PlainText
                                    color: root.fg
                                    font.family: root.fontFamily
                                    font.pixelSize: root.bodySmallSize
                                    font.bold: true
                                }
                            }

                            Ui.PanelSlider {
                                id: dpiSlider
                                width: parent.width
                                bar: root.bar
                                minimum: root.dpiMin
                                maximum: root.dpiMax
                                step: root.dpiStep
                                integer: true
                                value: root.currentDpi
                                onReleased: function (val) {
                                    var snapped = Math.round(val / root.dpiStep) * root.dpiStep;
                                    if (root.hasService)
                                        root.service.setDpi(snapped);
                                }
                            }

                            Row {
                                id: presetRow
                                width: parent.width
                                spacing: Commons.Style.space(6)
                                readonly property real chipW: root.dpiPresets.length > 0 ? (width - spacing * (root.dpiPresets.length - 1)) / root.dpiPresets.length : width

                                Repeater {
                                    model: root.dpiPresets
                                    delegate: Ui.Button {
                                        required property var modelData
                                        width: presetRow.chipW
                                        text: String(modelData)
                                        fontSize: root.captionSize
                                        bordered: true
                                        selected: root.currentDpi === Number(modelData)
                                        foreground: root.fg
                                        fontFamily: root.fontFamily
                                        onClicked: if (root.hasService) root.service.setDpi(Number(modelData))
                                    }
                                }
                            }
                        }

                        Ui.PanelSeparator {
                            foreground: root.fg
                        }

                        // ---------- MagSpeed & SmartShift ----------
                        Column {
                            width: parent.width
                            spacing: Commons.Style.space(8)

                            Ui.PanelSectionHeader {
                                text: "MAGSPEED SCROLL WHEEL"
                                foreground: root.fg
                                fontFamily: root.fontFamily
                            }

                            Row {
                                id: wheelModeRow
                                width: parent.width
                                spacing: Commons.Style.space(6)
                                readonly property real halfW: (width - spacing) / 2

                                Ui.Button {
                                    width: wheelModeRow.halfW
                                    text: "Ratchet"
                                    bordered: true
                                    selected: root.smartshiftCfg.wheelMode !== "freespin"
                                    foreground: root.fg
                                    fontFamily: root.fontFamily
                                    onClicked: if (root.hasService) root.service.setSmartShift({ wheelMode: "ratchet" })
                                }

                                Ui.Button {
                                    width: wheelModeRow.halfW
                                    text: "Free-spin"
                                    bordered: true
                                    selected: root.smartshiftCfg.wheelMode === "freespin"
                                    foreground: root.fg
                                    fontFamily: root.fontFamily
                                    onClicked: if (root.hasService) root.service.setSmartShift({ wheelMode: "freespin" })
                                }
                            }

                            Ui.Toggle {
                                width: parent.width
                                label: "SmartShift Auto-Switch"
                                description: "Automatically shift to free-spin on fast flicks"
                                checked: root.smartshiftCfg.enabled === true
                                foreground: root.fg
                                accent: root.accent
                                fontFamily: root.fontFamily
                                onClicked: if (root.hasService) root.service.setSmartShift({ enabled: !root.smartshiftCfg.enabled })
                            }

                            Column {
                                visible: root.smartshiftCfg.enabled === true
                                width: parent.width
                                spacing: Commons.Style.space(4)

                                Row {
                                    width: parent.width

                                    Text {
                                        text: "SmartShift Sensitivity"
                                        textFormat: Text.PlainText
                                        color: root.mutedColor
                                        font.family: root.fontFamily
                                        font.pixelSize: root.bodySmallSize
                                    }

                                    Item {
                                        width: Math.max(0, parent.width - parent.children[0].implicitWidth - ssSensVal.implicitWidth)
                                        height: 1
                                    }

                                    Text {
                                        id: ssSensVal
                                        text: Math.round(ssSlider.liveValue) + "%"
                                        textFormat: Text.PlainText
                                        color: root.fg
                                        font.family: root.fontFamily
                                        font.pixelSize: root.bodySmallSize
                                        font.bold: true
                                    }
                                }

                                Ui.PanelSlider {
                                    id: ssSlider
                                    width: parent.width
                                    bar: root.bar
                                    minimum: 1
                                    maximum: 100
                                    step: 5
                                    integer: true
                                    value: root.smartshiftCfg.sensitivity || 50
                                    onReleased: function (val) {
                                        if (root.hasService)
                                            root.service.setSmartShift({ enabled: true, sensitivity: Math.round(val) });
                                    }
                                }
                            }

                            Ui.Toggle {
                                width: parent.width
                                label: "High-Resolution Scroll"
                                description: "Smooth pixel-level vertical scrolling"
                                checked: root.scrollCfg.hires === true
                                foreground: root.fg
                                accent: root.accent
                                fontFamily: root.fontFamily
                                onClicked: if (root.hasService) root.service.setScroll({ hires: !root.scrollCfg.hires })
                            }

                            Ui.Toggle {
                                width: parent.width
                                label: "Invert Vertical Scroll"
                                description: "Natural scrolling direction on main wheel"
                                checked: root.scrollCfg.invertVertical === true
                                foreground: root.fg
                                accent: root.accent
                                fontFamily: root.fontFamily
                                onClicked: if (root.hasService) root.service.setScroll({ invertVertical: !root.scrollCfg.invertVertical })
                            }

                            Column {
                                width: parent.width
                                spacing: Commons.Style.space(4)

                                Row {
                                    width: parent.width

                                    Text {
                                        text: "Scroll Speed"
                                        textFormat: Text.PlainText
                                        color: root.mutedColor
                                        font.family: root.fontFamily
                                        font.pixelSize: root.bodySmallSize
                                    }

                                    Item {
                                        width: Math.max(0, parent.width - parent.children[0].implicitWidth - scrollSpeedVal.implicitWidth)
                                        height: 1
                                    }

                                    Text {
                                        id: scrollSpeedVal
                                        text: Math.round(scrollSpeedSlider.liveValue) + "% (" + (Math.round(scrollSpeedSlider.liveValue) / 100).toFixed(1) + "×)"
                                        textFormat: Text.PlainText
                                        color: root.fg
                                        font.family: root.fontFamily
                                        font.pixelSize: root.bodySmallSize
                                        font.bold: true
                                    }
                                }

                                Ui.PanelSlider {
                                    id: scrollSpeedSlider
                                    width: parent.width
                                    bar: root.bar
                                    minimum: 10
                                    maximum: 200
                                    step: 10
                                    integer: true
                                    value: root.scrollCfg.scrollSpeed || 100
                                    onReleased: function (val) {
                                        if (root.hasService)
                                            root.service.setScroll({ scrollSpeed: Math.round(val) });
                                    }
                                }
                            }
                        }

                        Ui.PanelSeparator {
                            foreground: root.fg
                        }

                        // ---------- Thumb Wheel ----------
                        Column {
                            width: parent.width
                            spacing: Commons.Style.space(8)

                            Ui.PanelSectionHeader {
                                text: "THUMB WHEEL"
                                foreground: root.fg
                                fontFamily: root.fontFamily
                            }

                            Ui.Dropdown {
                                width: parent.width
                                label: "Action"
                                options: Model.THUMBWHEEL_MODE_OPTIONS
                                value: root.thumbCfg.mode || "default"
                                foreground: root.fg
                                fontFamily: root.fontFamily
                                onChanged: function (val) {
                                    if (root.hasService)
                                        root.service.setThumbwheel({ mode: val });
                                }
                            }

                            Ui.Toggle {
                                visible: (root.thumbCfg.mode || "default") === "scrolling"
                                width: parent.width
                                label: "Auto-Enable Scrolling Workspace"
                                description: "Switch active workspace to scrolling layout on the first thumb wheel tick"
                                checked: root.thumbCfg.autoEnableScrolling !== false
                                foreground: root.fg
                                accent: root.accent
                                fontFamily: root.fontFamily
                                onClicked: if (root.hasService) root.service.setThumbwheel({ autoEnableScrolling: !(root.thumbCfg.autoEnableScrolling !== false) })
                            }

                            Column {
                                visible: (root.thumbCfg.mode || "default") !== "default"
                                width: parent.width
                                spacing: Commons.Style.space(4)

                                Row {
                                    width: parent.width

                                    Text {
                                        text: "Step Threshold (lower = more responsive)"
                                        textFormat: Text.PlainText
                                        color: root.mutedColor
                                        font.family: root.fontFamily
                                        font.pixelSize: root.bodySmallSize
                                    }

                                    Item {
                                        width: Math.max(0, parent.width - parent.children[0].implicitWidth - thumbStepVal.implicitWidth)
                                        height: 1
                                    }

                                    Text {
                                        id: thumbStepVal
                                        text: String(Math.round(thumbStepSlider.liveValue))
                                        textFormat: Text.PlainText
                                        color: root.fg
                                        font.family: root.fontFamily
                                        font.pixelSize: root.bodySmallSize
                                        font.bold: true
                                    }
                                }

                                Ui.PanelSlider {
                                    id: thumbStepSlider
                                    width: parent.width
                                    bar: root.bar
                                    minimum: 5
                                    maximum: 120
                                    step: 5
                                    integer: true
                                    value: root.thumbCfg.stepThreshold || 20
                                    onReleased: function (val) {
                                        if (root.hasService)
                                            root.service.setThumbwheel({ stepThreshold: Math.round(val) });
                                    }
                                }
                            }

                            Ui.Toggle {
                                width: parent.width
                                label: "Invert Horizontal Scroll"
                                description: "Reverse thumb wheel direction"
                                checked: root.thumbCfg.invertHorizontal === true
                                foreground: root.fg
                                accent: root.accent
                                fontFamily: root.fontFamily
                                onClicked: if (root.hasService) root.service.setThumbwheel({ invertHorizontal: !root.thumbCfg.invertHorizontal })
                            }
                        }
                    }

                    // ==========================================================
                    // TAB 2: BUTTONS & GESTURES
                    // ==========================================================
                    Column {
                        visible: root.activeTab === "buttons" && root.editingButtonId === ""
                        width: parent.width
                        spacing: Commons.Style.space(8)

                        Ui.PanelSectionHeader {
                            text: "CUSTOMIZABLE BUTTONS"
                            foreground: root.fg
                            fontFamily: root.fontFamily
                        }

                        Text {
                            width: parent.width
                            text: "Click any button to bind Hyprland dispatchers, Omarchy commands, or shortcuts. Use Thumb Button (Shift) to modify top-of-mouse buttons and the scroll wheel."
                            textFormat: Text.PlainText
                            color: root.mutedColor
                            font.family: root.fontFamily
                            font.pixelSize: root.captionSize
                            wrapMode: Text.WordWrap
                        }

                        Repeater {
                            model: Model.BUTTON_META

                            delegate: Ui.BorderSurface {
                                id: btnRow
                                required property var modelData
                                readonly property var btnCfg: root.buttonsCfg[modelData.id] || null
                                readonly property string summary: Model.summarizeButton(btnCfg, modelData.id)
                                readonly property bool customized: summary !== "Default" && summary !== "Hardware Default" && summary !== "No Shift bindings"

                                width: parent.width
                                implicitHeight: btnRowCol.implicitHeight + Commons.Style.space(16)
                                radius: Commons.Style.cornerRadius
                                color: btnArea.containsMouse
                                    ? Commons.Style.hoverFillFor(root.fg, root.accent)
                                    : Commons.Style.normalFillFor(root.fg, root.accent)
                                borderSpec: Commons.Border.controlSpec(btnArea.containsMouse ? "hover-cursor" : "normal", root.fg, root.accent)

                                Column {
                                    id: btnRowCol
                                    anchors.left: parent.left
                                    anchors.right: chevronIcon.left
                                    anchors.verticalCenter: parent.verticalCenter
                                    anchors.leftMargin: Commons.Style.space(10)
                                    anchors.rightMargin: Commons.Style.space(8)
                                    spacing: Commons.Style.space(2)

                                    Text {
                                        width: parent.width
                                        text: btnRow.modelData.label
                                        textFormat: Text.PlainText
                                        color: root.fg
                                        font.family: root.fontFamily
                                        font.pixelSize: root.bodySize
                                        font.bold: true
                                        elide: Text.ElideRight
                                    }

                                    Text {
                                        width: parent.width
                                        text: btnRow.summary
                                        textFormat: Text.PlainText
                                        color: btnRow.customized ? root.accent : root.mutedColor
                                        font.family: root.fontFamily
                                        font.pixelSize: root.captionSize
                                        elide: Text.ElideRight
                                    }
                                }

                                Text {
                                    id: chevronIcon
                                    anchors.right: parent.right
                                    anchors.rightMargin: Commons.Style.space(10)
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: "󰅂"
                                    textFormat: Text.PlainText
                                    color: root.mutedColor
                                    font.family: root.fontFamily
                                    font.pixelSize: root.bodySize
                                }

                                MouseArea {
                                    id: btnArea
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: root.openButtonEditor(btnRow.modelData.id)
                                }
                            }
                        }
                    }

                    // ---------- Button & Gesture Editor ----------
                    Column {
                        visible: root.activeTab === "buttons" && root.editingButtonId !== "" && root.editorDraft !== null
                        width: parent.width
                        spacing: Commons.Style.space(10)

                        Row {
                            width: parent.width
                            spacing: Commons.Style.space(8)

                            Ui.Button {
                                text: "← Back"
                                fontSize: root.bodySmallSize
                                bordered: true
                                foreground: root.fg
                                fontFamily: root.fontFamily
                                onClicked: root.closeButtonEditor()
                            }

                            Column {
                                anchors.verticalCenter: parent.verticalCenter
                                width: Math.max(0, parent.width - parent.children[0].width - parent.spacing)

                                Text {
                                    width: parent.width
                                    text: root.buttonMetaFor(root.editingButtonId).label
                                    textFormat: Text.PlainText
                                    color: root.fg
                                    font.family: root.fontFamily
                                    font.pixelSize: root.bodySize
                                    font.bold: true
                                    elide: Text.ElideRight
                                }

                                Text {
                                    width: parent.width
                                    text: root.buttonMetaFor(root.editingButtonId).hint
                                    textFormat: Text.PlainText
                                    color: root.mutedColor
                                    font.family: root.fontFamily
                                    font.pixelSize: root.captionSize
                                    elide: Text.ElideRight
                                }
                            }
                        }

                        Ui.PanelSeparator {
                            foreground: root.fg
                        }

                        Column {
                            visible: root.editingButtonId !== "gesture"
                            width: parent.width
                            spacing: Commons.Style.space(8)

                            Ui.PanelSectionHeader {
                                text: "CLICK ACTION"
                                foreground: root.fg
                                fontFamily: root.fontFamily
                            }

                            ActionEditor {
                                width: parent.width
                                action: root.editorDraft ? root.editorDraft.click : ({ type: "default", value: "" })
                                allowDefault: true
                                onEdited: function (nextAction) {
                                    root.updateDraftClick(nextAction);
                                }
                            }
                        }

                        Column {
                            visible: root.editingButtonId === "gesture"
                            width: parent.width
                            spacing: Commons.Style.space(10)

                            Ui.PanelSectionHeader {
                                text: "SHIFT MODIFIER BINDINGS"
                                foreground: root.fg
                                fontFamily: root.fontFamily
                            }

                            Text {
                                width: parent.width
                                text: "Hold the Thumb button to trigger these actions with the top-of-mouse buttons and scroll wheel. Leave unused entries Disabled."
                                textFormat: Text.PlainText
                                color: root.mutedColor
                                font.family: root.fontFamily
                                font.pixelSize: root.captionSize
                                wrapMode: Text.WordWrap
                            }

                            Grid {
                                id: chordGrid
                                width: parent.width
                                columns: 2
                                columnSpacing: Commons.Style.space(12)
                                rowSpacing: Commons.Style.space(10)
                                readonly property real cellW: (width - columnSpacing) / 2

                                Repeater {
                                    model: Model.CHORD_ACTIONS

                                    delegate: Column {
                                        id: chordCol
                                        required property var modelData
                                        width: chordGrid.cellW
                                        spacing: Commons.Style.space(4)

                                        Text {
                                            text: chordCol.modelData.icon + "  " + chordCol.modelData.label.toUpperCase()
                                            textFormat: Text.PlainText
                                            color: root.fg
                                            font.family: root.fontFamily
                                            font.pixelSize: root.captionSize
                                            font.bold: true
                                            elide: Text.ElideRight
                                            width: parent.width
                                        }

                                        ActionEditor {
                                            width: parent.width
                                            action: (root.editorDraft && root.editorDraft.chords && root.editorDraft.chords[chordCol.modelData.key])
                                                ? root.editorDraft.chords[chordCol.modelData.key]
                                                : ({ type: "none", value: "" })
                                            allowDefault: false
                                            onEdited: function (nextAction) {
                                                root.updateDraftChord(chordCol.modelData.key, nextAction);
                                            }
                                        }
                                    }
                                }
                            }
                        }

                        Ui.PanelSeparator {
                            foreground: root.fg
                        }

                        Row {
                            id: editorFooter
                            width: parent.width
                            spacing: Commons.Style.space(6)
                            readonly property real btnW: (width - spacing * 2) / 3

                            Ui.Button {
                                width: editorFooter.btnW
                                text: "Save"
                                bordered: true
                                selected: true
                                foreground: root.fg
                                fontFamily: root.fontFamily
                                onClicked: root.saveButtonEditor()
                            }

                            Ui.Button {
                                width: editorFooter.btnW
                                text: "Default"
                                bordered: true
                                foreground: root.fg
                                fontFamily: root.fontFamily
                                onClicked: root.resetCurrentButton()
                            }

                            Ui.Button {
                                width: editorFooter.btnW
                                text: "Cancel"
                                bordered: true
                                foreground: root.fg
                                fontFamily: root.fontFamily
                                onClicked: root.closeButtonEditor()
                            }
                        }
                    }

                    // ==========================================================
                    // TAB 3: DEVICE & EASY-SWITCH
                    // ==========================================================
                    Column {
                        visible: root.activeTab === "device"
                        width: parent.width
                        spacing: Commons.Style.space(12)

                        Column {
                            visible: root.stateData.hosts && root.stateData.hosts.count > 0
                            width: parent.width
                            spacing: Commons.Style.space(8)

                            Ui.PanelSectionHeader {
                                text: "EASY-SWITCH HOSTS"
                                foreground: root.fg
                                fontFamily: root.fontFamily
                            }

                            Row {
                                id: hostRow
                                width: parent.width
                                spacing: Commons.Style.space(6)
                                readonly property int hostCount: (root.stateData.hosts && root.stateData.hosts.count) ? root.stateData.hosts.count : 3
                                readonly property real chipW: (width - spacing * (hostCount - 1)) / hostCount

                                Repeater {
                                    model: (root.stateData.hosts && root.stateData.hosts.hosts) ? root.stateData.hosts.hosts : []

                                    delegate: Ui.Button {
                                        required property var modelData
                                        readonly property bool isCurrent: root.stateData.hosts && root.stateData.hosts.current === modelData.index
                                        readonly property bool isPaired: modelData.paired === true
                                        width: hostRow.chipW
                                        text: modelData.name
                                            ? ((modelData.index + 1) + " · " + Model.sanitizeText(modelData.name, 10))
                                            : ((modelData.index + 1) + (isPaired ? " · Paired" : " · Empty"))
                                        fontSize: root.captionSize
                                        bordered: true
                                        selected: isCurrent
                                        enabled: root.connected && isPaired && !isCurrent
                                        opacity: isPaired || isCurrent ? 1.0 : 0.45
                                        foreground: root.fg
                                        fontFamily: root.fontFamily
                                        onClicked: if (root.hasService) root.service.setHost(modelData.index)
                                    }
                                }
                            }
                        }

                        Ui.PanelSeparator {
                            visible: root.stateData.hosts && root.stateData.hosts.count > 0
                            foreground: root.fg
                        }

                        Column {
                            width: parent.width
                            spacing: Commons.Style.space(8)

                            Ui.PanelSectionHeader {
                                text: "HYPRLAND FEATURES"
                                foreground: root.fg
                                fontFamily: root.fontFamily
                            }

                            Ui.Toggle {
                                width: parent.width
                                label: "Expanded Hyprland Features"
                                description: "Enable tiling resize/swap presets and the Shift + Right Click window menu"
                                checked: root.expandedHyprland
                                foreground: root.fg
                                accent: root.accent
                                fontFamily: root.fontFamily
                                onClicked: if (root.hasService) root.service.setExpandedHyprland(!root.expandedHyprland)
                            }
                        }

                        Ui.PanelSeparator {
                            foreground: root.fg
                        }

                        Column {
                            width: parent.width
                            spacing: Commons.Style.space(6)

                            Ui.PanelSectionHeader {
                                text: "DEVICE INFO"
                                foreground: root.fg
                                fontFamily: root.fontFamily
                            }

                            InfoRow { label: "Model"; value: root.view.deviceName }
                            InfoRow { label: "Connection"; value: root.view.connection || "—" }
                            InfoRow { label: "HID++ Protocol"; value: Model.sanitizeText((root.stateData.device && root.stateData.device.protocol) || "—", 16) }
                            InfoRow { label: "Battery"; value: root.view.batteryPercent !== null ? (root.view.batteryPercent + "% (" + root.view.batteryStatusText + ")") : "—" }
                            InfoRow { label: "Device Node"; value: Model.sanitizeText((root.stateData.device && root.stateData.device.hidrawPath) || "—", 32) }
                        }

                        Ui.PanelSeparator {
                            foreground: root.fg
                        }

                        Row {
                            id: deviceActions
                            width: parent.width
                            spacing: Commons.Style.space(8)
                            readonly property real halfW: (width - spacing) / 2

                            Ui.Button {
                                width: deviceActions.halfW
                                text: "Refresh Device"
                                bordered: true
                                foreground: root.fg
                                fontFamily: root.fontFamily
                                onClicked: if (root.hasService) root.service.refresh()
                            }

                            Ui.Button {
                                width: deviceActions.halfW
                                text: root.confirmResetAll ? "Confirm Reset?" : "Reset All"
                                bordered: true
                                selected: root.confirmResetAll
                                foreground: root.fg
                                fontFamily: root.fontFamily
                                onClicked: {
                                    if (!root.confirmResetAll) {
                                        root.confirmResetAll = true;
                                    } else {
                                        root.confirmResetAll = false;
                                        if (root.hasService)
                                            root.service.resetDefaults();
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    // ---------- Reusable Info Row ----------
    component InfoRow: Row {
        property string label: ""
        property string value: ""

        width: parent.width
        spacing: Commons.Style.space(8)

        Text {
            id: infoLbl
            text: parent.label
            textFormat: Text.PlainText
            color: root.mutedColor
            font.family: root.fontFamily
            font.pixelSize: root.bodySmallSize
        }

        Item {
            width: Math.max(0, parent.width - infoLbl.implicitWidth - infoVal.implicitWidth - parent.spacing * 2)
            height: 1
        }

        Text {
            id: infoVal
            text: parent.value
            textFormat: Text.PlainText
            color: root.fg
            font.family: root.fontFamily
            font.pixelSize: root.bodySmallSize
            font.bold: true
            elide: Text.ElideRight
        }
    }

    // ---------- Reusable Action Editor ----------
    component ActionEditor: Column {
        id: editor

        property var action: ({ type: "default", value: "" })
        property bool allowDefault: true

        signal edited(var nextAction)

        readonly property string currentType: (action && action.type) ? String(action.type) : (allowDefault ? "default" : "none")
        readonly property string currentValue: (action && action.value) ? String(action.value) : ""
        readonly property var typeOptions: allowDefault ? Model.ACTION_TYPE_OPTIONS : Model.ACTION_TYPE_OPTIONS.filter(function (o) { return o.value !== "default"; })
        readonly property var presets: Model.presetsForType(currentType, root.expandedHyprland)
        readonly property bool needsValue: currentType !== "default" && currentType !== "none"

        spacing: Commons.Style.space(6)

        Ui.Dropdown {
            width: parent.width
            showLabel: false
            options: editor.typeOptions
            value: editor.currentType
            foreground: root.fg
            fontFamily: root.fontFamily
            onChanged: function (newType) {
                var defaultVal = "";
                var nextPresets = Model.presetsForType(newType, root.expandedHyprland);
                if (nextPresets.length > 0)
                    defaultVal = nextPresets[0].value;
                editor.edited({ type: newType, value: defaultVal });
            }
        }

        Ui.Dropdown {
            visible: editor.presets.length > 0
            width: parent.width
            showLabel: false
            options: editor.presets
            value: editor.currentValue
            foreground: root.fg
            fontFamily: root.fontFamily
            onChanged: function (val) {
                editor.edited({ type: editor.currentType, value: val });
            }
        }

        Ui.TextField {
            id: customInput
            visible: editor.needsValue && editor.currentType !== "mouse"
            width: parent.width
            foreground: root.fg
            accent: root.accent
            font.family: root.fontFamily
            placeholderText: editor.currentType === "hypr"
                ? "Hyprland dispatch (e.g. workspace r+1)"
                : "Shell command (e.g. omarchy menu)"
            Component.onCompleted: text = editor.currentValue
            Connections {
                target: editor
                function onCurrentValueChanged() {
                    if (!customInput.activeFocus && customInput.text !== editor.currentValue)
                        customInput.text = editor.currentValue;
                }
            }
            onTextEdited: editor.edited({ type: editor.currentType, value: text })
        }
    }
}
