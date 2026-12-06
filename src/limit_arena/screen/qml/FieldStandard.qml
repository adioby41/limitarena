import QtQuick

// Сектор, 16:9 (1920×1080). ТЗ п. 6.1а–6.4:
// длина/тройной/метания — одно место «таймер / результат»;
// высота/шест — высота планки всегда, рядом таймер, после прыжка — отметка.
Item {
    id: w
    property var view
    property var theme
    readonly property bool vertical: view.subtype === "jump_v"
    readonly property bool throwing: view.subtype === "throw"
    function sym(m) { return (m || "").replace(/O/g, "✓").replace(/X/g, "✗").replace(/-/g, "–") }
    readonly property var strip: vertical ? (view.heights || []) : (view.series || [])

    // Шапка
    Text {
        x: 96; y: 72
        text: (view.eventName || "").toUpperCase()
        color: theme.text2; font.family: theme.display; font.pixelSize: 34; font.letterSpacing: 1
    }
    Text {
        anchors.right: parent.right; anchors.rightMargin: 96; y: 72
        text: vertical ? ("Попытка " + view.attempt + " на высоте") : ("Попытка " + view.attempt)
        color: theme.text2; font.family: theme.body; font.pixelSize: 34
    }

    // Спортсмен
    Row {
        x: 96; y: 170; spacing: 28
        Rectangle {
            visible: !!view.place
            width: 110; height: 110; radius: 14; color: theme.card
            Text { anchors.centerIn: parent; text: view.place || ""; color: theme.text
                   font.family: theme.mono; font.pixelSize: 56; font.weight: Font.DemiBold }
        }
        Column {
            spacing: 6
            Text { text: view.name || ""; color: theme.text; font.family: theme.display
                   font.pixelSize: 64; font.weight: Font.DemiBold }
            Text { text: "№" + (view.bib || "") + "   " + (view.team || ""); color: theme.text2
                   font.family: theme.body; font.pixelSize: 36 }
        }
    }

    // Главное место
    Item {
        id: main
        x: 96; y: 360; width: parent.width - 192; height: 420

        // Высота планки — всегда (высота/шест)
        Column {
            visible: vertical
            anchors.verticalCenter: parent.verticalCenter
            spacing: 4
            Text { text: "ПЛАНКА"; color: theme.text2; font.family: theme.display; font.pixelSize: 30 }
            Text { text: view.height || ""; color: theme.text; font.family: theme.mono
                   font.pixelSize: 220; font.weight: Font.DemiBold }
        }

        // Таймер
        TimerRing {
            visible: view.slot === "timer"
            theme: w.theme
            width: 380; height: 380
            anchors.verticalCenter: parent.verticalCenter
            anchors.right: parent.right
            anchors.rightMargin: vertical ? 40 : (parent.width - width) / 2
            frac: view.timerFrac || 0
            text: view.timerText || ""
            low: !!view.timerLow
        }

        // Результат на месте таймера (длина, метания)
        Column {
            visible: !vertical && view.slot === "result"
            anchors.centerIn: parent
            spacing: 8
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                text: view.result === "X" ? "ЗАСТУП" : (view.result === "-" ? "ПРОПУСК" : (view.result || ""))
                color: (view.result === "X" || view.result === "-") ? theme.live : theme.accent
                font.family: (view.result === "X" || view.result === "-") ? theme.display : theme.mono
                font.pixelSize: (view.result === "X" || view.result === "-") ? 150 : 260
                font.weight: Font.DemiBold
            }
            Text {
                visible: !throwing && !!view.wind
                anchors.horizontalCenter: parent.horizontalCenter
                text: "ветер " + (view.wind || "")
                color: view.windOver ? theme.warn : theme.text2
                font.family: theme.mono; font.pixelSize: 56
            }
        }

        // Отметка на месте таймера (высота, шест)
        Text {
            visible: vertical && view.slot === "result"
            anchors.verticalCenter: parent.verticalCenter
            anchors.right: parent.right; anchors.rightMargin: 40
            text: (view.lastMark === "O" ? "✓ " : view.lastMark === "X" ? "✗ " : "– ") + (view.markLabel || "")
            color: view.lastMark === "O" ? theme.accent : (view.lastMark === "X" ? theme.live : theme.text2)
            font.family: theme.display; font.pixelSize: 110; font.weight: Font.DemiBold
        }

        // Спортсмен вызван, таймер не запущен
        Text {
            visible: !vertical && view.slot === "idle"
            anchors.centerIn: parent
            text: "ГОТОВ"; color: theme.text2; font.family: theme.display; font.pixelSize: 90
        }
    }

    // Серия попыток / лента высот
    Rectangle {
        visible: w.strip.length > 0
        x: 96; y: 860; width: parent.width - 192; height: 150; radius: 16; color: theme.card
        Row {
            anchors.verticalCenter: parent.verticalCenter
            x: 32; spacing: 54
            Repeater {
                model: w.strip
                delegate: Column {
                    spacing: 2
                    Text {
                        text: vertical ? modelData.height : modelData.mark
                        color: (!vertical && modelData.best) ? theme.accent : theme.text
                        font.family: theme.mono; font.pixelSize: 52; font.weight: Font.DemiBold
                    }
                    Text {
                        text: vertical ? w.sym(modelData.marks) : (throwing ? ("поп. " + modelData.n) : (modelData.wind || " "))
                        color: (!vertical && modelData.windOver) ? theme.warn : theme.text2
                        font.family: vertical ? theme.body : theme.mono; font.pixelSize: 30
                    }
                }
            }
        }
        Text {
            visible: !vertical && !!view.best
            anchors.right: parent.right; anchors.rightMargin: 32; anchors.verticalCenter: parent.verticalCenter
            text: "ЛУЧШИЙ  " + (view.best || "")
            color: theme.accent; font.family: theme.display; font.pixelSize: 36
        }
    }
}
