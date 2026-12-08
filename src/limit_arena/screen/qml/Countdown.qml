import QtQuick

// Обратный отсчёт до начала вида — в стиле табло сектора: шапка с названием вида (полоса и лаймовая метка
// рисует Main), «ДО НАЧАЛА», крупно мм:сс, внизу полоса убывает. Ноль — «СТАРТ».
// view.at — момент начала по часам этого экрана (Контроллер пересчитал на его часы).
Item {
    id: cd
    property var view
    property var theme
    readonly property real u: theme.u
    property real remain: Math.max(0, (view.at || 0) - Date.now() / 1000)
    property real total: 1
    onRemainChanged: if (remain > total) total = remain
    Timer { interval: 200; running: true; repeat: true; triggeredOnStart: true
            onTriggered: cd.remain = Math.max(0, (cd.view.at || 0) - Date.now() / 1000) }
    function fmt(s) {
        s = Math.ceil(s);
        var h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = s % 60;
        return (h > 0 ? h + ":" + (m < 10 ? "0" : "") : "") + m + ":" + (x < 10 ? "0" : "") + x;
    }
    FitText {
        x: 7 * u; y: 2 * u
        text: (cd.view.title || "").toUpperCase()
        family: theme.font; size: 24 * u; maxWidth: 325 * u
    }
    Text {
        anchors.horizontalCenter: parent.horizontalCenter
        y: 38 * u
        text: cd.remain > 0 ? "ДО НАЧАЛА" : ""
        color: theme.accent; font.family: theme.font; font.pixelSize: 20 * u
    }
    Text {
        anchors.horizontalCenter: parent.horizontalCenter
        y: 58 * u
        width: 324 * u; height: 96 * u
        horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
        fontSizeMode: Text.Fit; minimumPixelSize: 20 * u
        text: cd.remain > 0 ? cd.fmt(cd.remain) : "СТАРТ"
        color: cd.remain > 0 && cd.remain <= 60 ? theme.yellow : (cd.remain > 0 ? theme.text : theme.accent)
        font.family: theme.font; font.pixelSize: 100 * u
    }
    Rectangle {                                   // полоса: сколько осталось
        visible: cd.remain > 0
        x: 0; y: 158 * u; width: 336 * u; height: 10 * u
        color: theme.card
        Rectangle {
            height: parent.height
            width: parent.width * Math.max(0, Math.min(1, cd.remain / Math.max(1, cd.total)))
            color: cd.remain <= 60 ? theme.yellow : theme.accent
            Behavior on width { NumberAnimation { duration: 200; easing.type: Easing.Linear } }
        }
    }
}
