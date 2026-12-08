import QtQuick

// Сектор (FieldLynx). Макет «Табло — вывод», Т1–Т5, Т9–Т12 (06.12.2026):
// длина/тройной/метания — таймер попытки, на его месте результат (или красный ✕);
// высота/шест — высота планки всегда, рядом кружки попыток, справа таймер или отметка.
// Таймер ≤15 с — жёлтый (жёлтый флаг), полоса внизу убывает.
Item {
    id: w
    property var view
    property var theme
    readonly property real u: theme.u
    readonly property bool vertical: view.subtype === "jump_v"
    readonly property bool isTimer: view.slot === "timer" && !!view.timerText
    readonly property bool isResult: view.slot === "result"
    readonly property string res: view.result || ""
    readonly property bool foul: res === "X"
    readonly property bool pass: res === "-"
    readonly property real markGap: 17 * u           // отметка высоты (O / ✕ / –) — дальше от правого края
    readonly property color timerColor: view.timerLow ? theme.yellow : theme.text

    // ---------- шапка ----------
    FitText {
        id: head
        x: 7 * u; y: 2 * u
        text: (view.eventName || "").toUpperCase()
        family: theme.font; size: 24 * u; maxWidth: 325 * u
    }

    // ---------- спортсмен ----------
    AthleteRow {
        id: ath
        x: 2 * u; y: 34 * u; width: 332 * u              // место и попытка — к краям табло, фамилии больше места
        theme: w.theme
        place: view.place ? String(view.place) : ""
        surname: view.surname || (view.name || "").toUpperCase()
        flag: view.flag || ""
        flagLabel: view.flagLabel || ""
        attempt: (!w.vertical && view.attempt) ? String(view.attempt) : ""
        keepBadge: true                                  // фамилия всегда с одного места, даже без места
    }

    // ---------- главная строка ----------
    Item {
        id: big
        x: 4 * u; y: 74 * u; width: 328 * u; height: 84 * u      // мёртвые зоны по краям — минимальные

        // длина / тройной / метания
        Item {
            id: hz
            visible: !w.vertical
            anchors.fill: parent
            Text {                                   // таймер попытки
                visible: w.isTimer
                anchors.centerIn: parent
                text: view.timerText || ""
                color: w.timerColor
                font.family: theme.font; font.pixelSize: 78 * u
            }
            // результат — всегда по центру (ветер не сдвигает), ветер — справа от него
            Text {
                id: resText
                visible: w.isResult && !w.foul && !w.pass
                anchors.centerIn: parent
                text: w.res; color: theme.accent; font.family: theme.font; font.pixelSize: 78 * u
            }
            Text {
                visible: resText.visible && view.subtype !== "throw" && !!view.wind
                anchors.left: resText.right; anchors.leftMargin: 10 * u
                anchors.bottom: resText.bottom; anchors.bottomMargin: 14 * u
                text: (view.wind || "") + (view.windOver ? "*" : "")
                color: theme.text; font.family: theme.font; font.pixelSize: 30 * u
            }
            XMark { id: bigX; visible: w.isResult && w.foul; anchors.centerIn: parent
                    size: 64 * u; stroke: 10 * u; color: theme.red }
            Rectangle { visible: w.isResult && w.pass; anchors.centerIn: parent
                        width: 60 * u; height: 10 * u; radius: 5 * u; color: theme.text2 }
        }

        // высота / шест: высота · кружки · таймер или отметка
        Item {
            id: vt
            visible: w.vertical
            anchors.fill: parent
            readonly property string tt: w.isTimer ? (view.timerText || "") : ""
            // высота + кружки + таймер в одну строку; «1:30», «4:58» шире — тогда обе цифры чуть меньше
            TextMetrics { id: mH; font.family: theme.font; font.pixelSize: 78 * u; text: view.height || "0.00" }
            TextMetrics { id: mT; font.family: theme.font; font.pixelSize: 78 * u; text: "0:00" }   // всегда по самому широкому
            readonly property real room: width - (96 + 2 * 12) * u
            readonly property real fs: 82 * u * Math.min(1, room / Math.max(1, (mH.advanceWidth + mT.advanceWidth) * 82 / 78 * 1.02))
            Text { id: hgt; anchors.left: parent.left; anchors.verticalCenter: parent.verticalCenter
                   text: view.height || ""; color: theme.text; font.family: theme.font; font.pixelSize: vt.fs }
            // попытки — по центру полосы между высотой и таймером, равномерно на всю полосу
            Item {
                id: band
                anchors.left: hgt.right; anchors.right: tbox.left
                anchors.leftMargin: 8 * u; anchors.rightMargin: 8 * u
                height: parent.height
                Dots {
                    anchors.centerIn: parent
                    theme: w.theme; s: 20 * u
                    spacing: Math.max(6 * u, Math.min(24 * u, (band.width - 3 * s) / 2.6))
                    marks: view.marks || ""
                    current: w.isResult ? -1 : (view.marks || "").length
                }
            }
            // таймер — коробка постоянной ширины, чуть отступив от правого края: кружки не двигаются
            Item {
                id: tbox
                anchors.right: parent.right; anchors.rightMargin: 6 * u; anchors.verticalCenter: parent.verticalCenter
                width: tmW.advanceWidth + 4 * u; height: parent.height
                TextMetrics { id: tmW; font.family: theme.font; font.pixelSize: vt.fs; text: "0:00" }
                Text { visible: w.isTimer; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                       text: vt.tt; color: w.timerColor; font.family: theme.font; font.pixelSize: vt.fs }
                Rectangle { id: bigO; visible: w.isResult && view.lastMark === "O"
                            anchors.right: parent.right; anchors.rightMargin: w.markGap; anchors.verticalCenter: parent.verticalCenter
                            width: 54 * u; height: width; radius: width / 2; color: "transparent"
                            border.width: 9 * u; border.color: theme.accent }      // взята — лаймовое кольцо
                XMark { id: bigX2; visible: w.isResult && view.lastMark === "X"
                        anchors.right: parent.right; anchors.rightMargin: w.markGap; anchors.verticalCenter: parent.verticalCenter
                        size: 56 * u; stroke: 9 * u; color: theme.red }
                Rectangle { visible: w.isResult && view.lastMark === "-"
                            anchors.right: parent.right; anchors.rightMargin: w.markGap; anchors.verticalCenter: parent.verticalCenter
                            width: 50 * u; height: 9 * u; radius: 4 * u; color: theme.text2 }
            }
        }
    }

    // ---------- полоса таймера ----------
    Rectangle {
        visible: w.isTimer
        x: 0; y: 158 * u; width: 336 * u; height: 10 * u
        color: theme.card
        Rectangle {
            height: parent.height
            width: parent.width * Math.max(0, Math.min(1, view.timerFrac || 0))
            color: view.timerLow ? theme.yellow : theme.accent
            Behavior on width { NumberAnimation { duration: 900; easing.type: Easing.Linear } }
        }
    }

    // ---------- анимации появления (один раз на событие) ----------
    readonly property string headKey: view.eventName || ""
    readonly property string athKey: (view.bib || "") + "|" + (view.attempt || "") + "|" + (view.height || "")
    readonly property string resKey: w.isResult ? (athKey + "|" + w.res + "|" + (view.lastMark || "")) : ""
    onHeadKeyChanged: headAnim.restart()
    onAthKeyChanged: athAnim.restart()
    onResKeyChanged: if (resKey) resAnim.restart()

    ParallelAnimation {
        id: headAnim
        NumberAnimation { target: head; property: "opacity"; from: 0; to: 1; duration: 450 }
        NumberAnimation { target: head; property: "x"; from: -14 * u; to: 4 * u; duration: 450; easing.type: Easing.OutCubic }
    }
    ParallelAnimation {
        id: athAnim
        NumberAnimation { target: ath; property: "opacity"; from: 0; to: 1; duration: 400 }
        NumberAnimation { target: ath; property: "y"; from: 48 * u; to: 34 * u; duration: 450; easing.type: Easing.OutCubic }
    }
    SequentialAnimation {
        id: resAnim
        PropertyAction { target: big; property: "transformOrigin"; value: Item.Center }
        // без увеличения больше 1: цифры и кружок/крест стоят у краёв — при 1.1 обрезались
        ParallelAnimation {
            NumberAnimation { target: big; property: "opacity"; from: 0; to: 1; duration: 200 }
            NumberAnimation { target: big; property: "scale"; from: 0.7; to: 1.0; duration: 380; easing.type: Easing.OutCubic }
        }
        // крест — встряхнуть
        SequentialAnimation {
            loops: 1
            NumberAnimation { targets: [bigX, bigX2]; property: "rotation"; to: -10; duration: 70 }
            NumberAnimation { targets: [bigX, bigX2]; property: "rotation"; to: 9; duration: 90 }
            NumberAnimation { targets: [bigX, bigX2]; property: "rotation"; to: 0; duration: 90 }
        }
    }
}
