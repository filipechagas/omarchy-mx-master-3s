pragma ComponentBehavior: Bound

import QtQuick
import Quickshell
import Quickshell.Wayland
import qs.Commons as Commons
import qs.Ui as Ui

// Shift + Right Click popup overlay for expanded Hyprland tiling window actions.
Item {
    id: root

    property bool opened: false
    signal dispatchRequested(string expr, bool closeAfter)

    readonly property color fg: Commons.Color.popups.text
    readonly property color bg: Commons.Color.popups.background
    readonly property color accent: Commons.Color.accent
    readonly property color mutedColor: Qt.darker(root.fg, 1.4)
    readonly property string fontFamily: Commons.Style.font.family
    readonly property int captionSize: Commons.Style.fontToken("caption", Commons.Style.fontPx(0.833))
    readonly property int bodySmallSize: Commons.Style.fontToken("body-small", Commons.Style.fontPx(0.917))
    readonly property int bodySize: Commons.Style.fontToken("body", Commons.Style.fontPx(1))

    function open() {
        opened = true;
        Qt.callLater(function () {
            menuKeys.forceActiveFocus();
        });
    }

    function close() {
        opened = false;
    }

    function toggle() {
        if (opened)
            close();
        else
            open();
    }

    function run(expr, closeAfter) {
        dispatchRequested(expr, closeAfter);
        if (closeAfter)
            close();
    }

    PanelWindow {
        id: overlay
        visible: root.opened
        anchors {
            top: true
            bottom: true
            left: true
            right: true
        }
        color: "transparent"
        WlrLayershell.namespace: "mxmaster-window-menu"
        WlrLayershell.layer: WlrLayer.Overlay
        WlrLayershell.keyboardFocus: WlrKeyboardFocus.OnDemand
        exclusionMode: ExclusionMode.Ignore

        Item {
            id: menuKeys
            anchors.fill: parent
            focus: true
            Keys.onEscapePressed: root.close()

            MouseArea {
                anchors.fill: parent
                acceptedButtons: Qt.LeftButton | Qt.RightButton | Qt.MiddleButton
                onPressed: root.close()
            }

            Ui.BorderSurface {
                id: card
                anchors.centerIn: parent
                width: Commons.Style.space(360)
                height: cardCol.implicitHeight + Commons.Style.space(28)
                color: Commons.Util.alpha(root.bg, 0.97)
                borderSpec: Commons.Border.surfaceSpec("popups", "border", Commons.Color.popups.border, Math.max(1, Commons.Style.space(2)))
                radius: Commons.Style.cornerRadius

                // Absorb clicks inside the card so they don't hit the backdrop.
                MouseArea {
                    anchors.fill: parent
                    acceptedButtons: Qt.LeftButton | Qt.RightButton | Qt.MiddleButton
                }

                Column {
                    id: cardCol
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.margins: Commons.Style.space(14)
                    spacing: Commons.Style.space(10)

                    Row {
                        width: parent.width

                        Text {
                            text: "HYPRLAND WINDOW MENU"
                            textFormat: Text.PlainText
                            color: root.fg
                            font.family: root.fontFamily
                            font.pixelSize: root.bodySize
                            font.bold: true
                            anchors.verticalCenter: parent.verticalCenter
                        }

                        Item {
                            width: Math.max(0, parent.width - parent.children[0].implicitWidth - closeBtn.implicitWidth)
                            height: 1
                        }

                        Ui.Button {
                            id: closeBtn
                            text: "Esc"
                            fontSize: root.captionSize
                            bordered: true
                            foreground: root.mutedColor
                            fontFamily: root.fontFamily
                            onClicked: root.close()
                        }
                    }

                    Ui.PanelSeparator {
                        foreground: root.fg
                    }

                    Ui.PanelSectionHeader {
                        text: "EXPAND TILING PANE"
                        foreground: root.fg
                        fontFamily: root.fontFamily
                    }

                    Text {
                        width: parent.width
                        text: "Click repeatedly to step-resize the active pane."
                        textFormat: Text.PlainText
                        color: root.mutedColor
                        font.family: root.fontFamily
                        font.pixelSize: root.captionSize
                    }

                    Grid {
                        width: parent.width
                        columns: 2
                        spacing: Commons.Style.space(6)
                        readonly property real cellW: (width - spacing) / 2

                        Ui.Button {
                            width: parent.cellW
                            text: "← Expand Left"
                            fontSize: root.bodySmallSize
                            bordered: true
                            foreground: root.fg
                            fontFamily: root.fontFamily
                            onClicked: root.run("resizeactive -120 0", false)
                        }

                        Ui.Button {
                            width: parent.cellW
                            text: "Expand Right →"
                            fontSize: root.bodySmallSize
                            bordered: true
                            foreground: root.fg
                            fontFamily: root.fontFamily
                            onClicked: root.run("resizeactive 120 0", false)
                        }

                        Ui.Button {
                            width: parent.cellW
                            text: "↑ Expand Up"
                            fontSize: root.bodySmallSize
                            bordered: true
                            foreground: root.fg
                            fontFamily: root.fontFamily
                            onClicked: root.run("resizeactive 0 -120", false)
                        }

                        Ui.Button {
                            width: parent.cellW
                            text: "↓ Expand Down"
                            fontSize: root.bodySmallSize
                            bordered: true
                            foreground: root.fg
                            fontFamily: root.fontFamily
                            onClicked: root.run("resizeactive 0 120", false)
                        }
                    }

                    Ui.PanelSeparator {
                        foreground: root.fg
                    }

                    Ui.PanelSectionHeader {
                        text: "PANE & WINDOW ACTIONS"
                        foreground: root.fg
                        fontFamily: root.fontFamily
                    }

                    Grid {
                        width: parent.width
                        columns: 2
                        spacing: Commons.Style.space(6)
                        readonly property real cellW: (width - spacing) / 2

                        Ui.Button {
                            width: parent.cellW
                            text: "Swap Left"
                            fontSize: root.bodySmallSize
                            bordered: true
                            foreground: root.fg
                            fontFamily: root.fontFamily
                            onClicked: root.run("swapwindow l", false)
                        }

                        Ui.Button {
                            width: parent.cellW
                            text: "Swap Right"
                            fontSize: root.bodySmallSize
                            bordered: true
                            foreground: root.fg
                            fontFamily: root.fontFamily
                            onClicked: root.run("swapwindow r", false)
                        }

                        Ui.Button {
                            width: parent.cellW
                            text: "Toggle Split"
                            fontSize: root.bodySmallSize
                            bordered: true
                            foreground: root.fg
                            fontFamily: root.fontFamily
                            onClicked: root.run("togglesplit", false)
                        }

                        Ui.Button {
                            width: parent.cellW
                            text: "Toggle Group"
                            fontSize: root.bodySmallSize
                            bordered: true
                            foreground: root.fg
                            fontFamily: root.fontFamily
                            onClicked: root.run("togglegroup", true)
                        }

                        Ui.Button {
                            width: parent.cellW
                            text: "Maximize"
                            fontSize: root.bodySmallSize
                            bordered: true
                            foreground: root.fg
                            fontFamily: root.fontFamily
                            onClicked: root.run("fullscreen 1", true)
                        }

                        Ui.Button {
                            width: parent.cellW
                            text: "Fullscreen"
                            fontSize: root.bodySmallSize
                            bordered: true
                            foreground: root.fg
                            fontFamily: root.fontFamily
                            onClicked: root.run("fullscreen 0", true)
                        }

                        Ui.Button {
                            width: parent.cellW
                            text: "Toggle Float"
                            fontSize: root.bodySmallSize
                            bordered: true
                            foreground: root.fg
                            fontFamily: root.fontFamily
                            onClicked: root.run("togglefloating", true)
                        }

                        Ui.Button {
                            width: parent.cellW
                            text: "Scratchpad"
                            fontSize: root.bodySmallSize
                            bordered: true
                            foreground: root.fg
                            fontFamily: root.fontFamily
                            onClicked: root.run("movetoscratchpad", true)
                        }
                    }

                    Ui.Button {
                        width: parent.width
                        text: "Close Active Window"
                        fontSize: root.bodySmallSize
                        bordered: true
                        foreground: Commons.Color.urgent
                        fontFamily: root.fontFamily
                        onClicked: root.run("killactive", true)
                    }
                }
            }
        }
    }
}
