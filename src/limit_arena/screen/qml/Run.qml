import QtQuick

// Бег (FinishLynx). Макет «Табло — вывод», Т6–Т8, Т15, Т16 (06.12.2026):
// стартовый — дорожки в белой рамке, плавная прокрутка по 3;
// часы — «барабан», красная точка «в эфире»; время встало — вспышка, число лаймовое;
// финиш — победитель забега крупно; результаты — победитель стоит, остальные прокручиваются.
// Статусы — DQ / DNF / DNS красным.
Item {
    id: w
    property var view
    property var theme
    readonly property real u: theme.u
    readonly property string mode: view.mode || ""
    readonly property var rows: view.rows || []
    readonly property var winner: rows.length && rows[0].place === "1" ? rows[0] : null

    // ---------- шапка ----------
    Item {
        id: head
        x: 10 * u; y: 2 * u; width: 316 * u; height: 30 * u
        FitText {
            anchors.verticalCenter: parent.verticalCenter
            text: ((view.eventName || "") + (view.heatLabel ? " · " + view.heatLabel : "")).toUpperCase()
            family: theme.font; size: 24 * u
            maxWidth: parent.width - (live.visible ? 24 * u : 0)
        }
        Rectangle {
            id: live
            visible: (w.mode === "clock" || w.mode === "chase") && !view.clockStopped
            anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
            width: 14 * u; height: width; radius: width / 2; color: theme.red
            SequentialAnimation on opacity {
                running: live.visible; loops: Animation.Infinite
                NumberAnimation { to: 0.25; duration: 600; easing.type: Easing.InOutSine }
                NumberAnimation { to: 1.0; duration: 600; easing.type: Easing.InOutSine }
            }
        }
    }

    // ---------- часы ----------
    RollClock {
        id: clock
        visible: w.mode === "clock"
        anchors.horizontalCenter: parent.horizontalCenter
        y: 32 * u + (126 * u - height) / 2
        theme: w.theme
        text: view.clockText || ""
        stopped: !!view.clockStopped
        fontPx: 118 * u
        maxWidth: 316 * u
    }
    Item {                                           // «бегун» по дорожке
        visible: (w.mode === "clock" || w.mode === "chase") && !view.clockStopped
        x: 0; y: 160 * u; width: 336 * u; height: 4 * u
        clip: true
        Rectangle { anchors.fill: parent; color: "#1E1E1E" }
        Rectangle {
            id: runner
            width: 60 * u; height: parent.height
            gradient: Gradient { orientation: Gradient.Horizontal
                GradientStop { position: 0; color: "transparent" }
                GradientStop { position: 1; color: theme.accent } }
            NumberAnimation on x { from: -60 * u; to: 336 * u; duration: 2200; loops: Animation.Infinite; running: runner.visible }
        }
    }

    // ---------- стартовый ----------
    ScrollList {
        visible: w.mode === "start"
        x: 10 * u; y: 34 * u; width: 316 * u
        theme: w.theme; lane: true; visibleRows: 3; resetKey: w.heatKey + "|start"
        rows: w.mode === "start" ? w.rows : []
    }

    // ---------- финиш: победитель забега ----------
    Item {
        id: fin
        visible: w.mode === "finish" && !!w.winner
        anchors.fill: parent
        AthleteRow {
            id: finAth
            x: 10 * u; y: 34 * u; width: 316 * u
            theme: w.theme
            place: "1"
            surname: w.winner ? (w.winner.surname || "") : ""
            flag: w.winner ? (w.winner.flag || "") : ""
            flagLabel: w.winner ? (w.winner.flagLabel || "") : ""
        }
        Text {
            id: finTime
            anchors.horizontalCenter: parent.horizontalCenter
            y: 76 * u + (80 * u - height) / 2
            text: w.winner ? (w.winner.time || "") : ""
            color: theme.accent; font.family: theme.font; font.pixelSize: 78 * u
        }
    }

    // ---------- результаты: победитель стоит, остальные прокручиваются ----------
    Item {
        visible: w.mode === "results"
        anchors.fill: parent
        AthleteRow {
            x: 10 * u; y: 34 * u; width: 316 * u
            theme: w.theme; fs: 30; box: 34
            visible: !!w.winner
            place: "1"
            surname: w.winner ? (w.winner.surname || "") : ""
            flag: w.winner ? (w.winner.flag || "") : ""
            flagLabel: w.winner ? (w.winner.flagLabel || "") : ""
            rightText: w.winner ? (w.winner.time || "") : ""
        }
        ScrollList {
            x: 10 * u; y: (w.winner ? 78 : 34) * u; width: 316 * u
            theme: w.theme; visibleRows: w.winner ? 2 : 3; resetKey: w.heatKey + "|res"
            rows: w.mode === "results" ? (w.winner ? w.rows.slice(1) : w.rows) : []
        }
    }

    // ---------- длинные дистанции (> 1700 м), бегут ещё: победитель / следующие по одному / время ----------
    Item {
        visible: w.mode === "chase"
        anchors.fill: parent
        AthleteRow {
            x: 10 * u; y: 34 * u; width: 316 * u
            theme: w.theme; fs: 30; box: 34
            visible: !!w.winner
            place: "1"
            surname: w.winner ? (w.winner.surname || "") : ""
            flag: w.winner ? (w.winner.flag || "") : ""
            flagLabel: w.winner ? (w.winner.flagLabel || "") : ""
            rightText: w.winner ? (w.winner.time || "") : ""
        }
        ScrollList {                                 // 2-я строка: 2, 3, 4… по очереди
            x: 10 * u; y: 78 * u; width: 316 * u
            theme: w.theme; visibleRows: 1; resetKey: w.heatKey + "|chase"
            rows: w.mode === "chase" && w.winner ? w.rows.slice(1) : []
        }
        RollClock {                                  // 3-я строка: время забега идёт
            anchors.horizontalCenter: parent.horizontalCenter
            y: 122 * u + (38 * u - height) / 2
            theme: w.theme
            text: w.mode === "chase" ? (view.clockText || "") : ""
            stopped: false
            fontPx: 36 * u
            maxWidth: 316 * u
        }
    }

    // ---------- анимации ----------
    onModeChanged: {
        if (mode === "finish") finAnim.restart();
        headAnim.restart();
    }
    readonly property string heatKey: (view.eventName || "") + "|" + (view.heatLabel || "")
    onHeatKeyChanged: headAnim.restart()
    ParallelAnimation {
        id: headAnim
        NumberAnimation { target: head; property: "opacity"; from: 0; to: 1; duration: 450 }
        NumberAnimation { target: head; property: "x"; from: -14 * u; to: 10 * u; duration: 450; easing.type: Easing.OutCubic }
    }
    SequentialAnimation {
        id: finAnim
        ParallelAnimation {
            NumberAnimation { target: finAth; property: "opacity"; from: 0; to: 1; duration: 400 }
            NumberAnimation { target: finAth; property: "y"; from: 48 * u; to: 34 * u; duration: 450; easing.type: Easing.OutCubic }
        }
        ParallelAnimation {
            NumberAnimation { target: finTime; property: "opacity"; from: 0; to: 1; duration: 200 }
            NumberAnimation { target: finTime; property: "scale"; from: 0.6; to: 1.1; duration: 280; easing.type: Easing.OutCubic }
        }
        NumberAnimation { target: finTime; property: "scale"; to: 1.0; duration: 180 }
    }
}
