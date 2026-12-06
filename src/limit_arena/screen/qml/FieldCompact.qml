import QtQuick

// Сектор, LED 336×168 (пиксель в пиксель). Таймер — убывающая полоса.
Item {
    id: w
    property var view
    property var theme
    readonly property bool vertical: view.subtype === "jump_v"
    readonly property bool throwing: view.subtype === "throw"
    property real shown: view.timerFrac || 0
    Behavior on shown { NumberAnimation { duration: 950 } }

    Text {
        x: 8; y: 6; width: 250
        text: (view.place ? view.place + "  " : "") + (view.name || "")
        elide: Text.ElideRight
        color: theme.text; font.family: theme.body; font.pixelSize: 20; font.weight: Font.DemiBold
    }
    Text {
        anchors.right: parent.right; anchors.rightMargin: 8; y: 8
        text: "поп. " + view.attempt
        color: theme.text2; font.family: theme.body; font.pixelSize: 16
    }
    Text {
        x: 8; y: 32; width: 320
        text: "№" + (view.bib || "") + "  " + (view.team || "")
        elide: Text.ElideRight
        color: theme.text2; font.family: theme.body; font.pixelSize: 15
    }

    // Высота планки — всегда
    Text {
        visible: vertical
        x: 8; y: 62
        text: view.height || ""
        color: theme.text; font.family: theme.mono; font.pixelSize: 66; font.weight: Font.DemiBold
    }

    // Таймер: цифры
    Text {
        visible: view.slot === "timer"
        anchors.right: parent.right; anchors.rightMargin: 8; y: 60
        text: view.timerText || ""
        color: view.timerLow ? (w.shown < 0.15 ? theme.live : theme.warn) : theme.text
        font.family: theme.mono; font.pixelSize: 64; font.weight: Font.DemiBold
    }

    // Результат на месте таймера
    Row {
        visible: !vertical && view.slot === "result"
        anchors.right: parent.right; anchors.rightMargin: 8; y: 56
        spacing: 10
        Text {
            text: view.result === "X" ? "X" : (view.result || "")
            color: (view.result === "X" || view.result === "-") ? theme.live : theme.accent
            font.family: theme.mono; font.pixelSize: 72; font.weight: Font.DemiBold
        }
        Text {
            visible: !throwing && !!view.wind
            anchors.bottom: parent.bottom; anchors.bottomMargin: 10
            text: view.wind || ""
            color: view.windOver ? theme.warn : theme.text2
            font.family: theme.mono; font.pixelSize: 22
        }
    }

    // Отметка (высота)
    Text {
        visible: vertical && view.slot === "result"
        anchors.right: parent.right; anchors.rightMargin: 8; y: 70
        text: view.lastMark === "O" ? "✓" : (view.lastMark === "X" ? "✗" : "–")
        color: view.lastMark === "O" ? theme.accent : (view.lastMark === "X" ? theme.live : theme.text2)
        font.family: theme.display; font.pixelSize: 60; font.weight: Font.DemiBold
    }

    // Полоса таймера
    Rectangle {
        visible: view.slot === "timer"
        x: 8; y: 152; width: parent.width - 16; height: 8; radius: 4; color: theme.sep
        Rectangle {
            width: parent.width * w.shown; height: parent.height; radius: 4
            color: view.timerLow ? (w.shown < 0.15 ? theme.live : theme.warn) : theme.accent
        }
    }
}
