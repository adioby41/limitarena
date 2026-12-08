import QtQuick

// Обратный отсчёт до начала вида: сверху «ДО НАЧАЛА» и название вида, крупно мм:сс; ноль — «СТАРТ».
// view.at — момент начала по часам этого экрана (Контроллер пересчитал на его часы).
Item {
    id: cd
    property var view
    property var theme
    readonly property real u: theme.u
    property real remain: Math.max(0, (view.at || 0) - Date.now() / 1000)
    Timer { interval: 200; running: true; repeat: true; triggeredOnStart: true
            onTriggered: cd.remain = Math.max(0, (cd.view.at || 0) - Date.now() / 1000) }
    function fmt(s) {
        s = Math.ceil(s);
        var h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = s % 60;
        return (h > 0 ? h + ":" + (m < 10 ? "0" : "") : "") + m + ":" + (x < 10 ? "0" : "") + x;
    }
    FitText {
        x: 6 * u; y: 6 * u
        text: "ДО НАЧАЛА" + (cd.view.title ? " · " + cd.view.title.toUpperCase() : "")
        family: theme.font; size: 26 * u; maxWidth: 324 * u
        color: theme.accent
    }
    Text {
        anchors.horizontalCenter: parent.horizontalCenter
        y: 40 * u
        width: 324 * u; height: 122 * u
        horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
        fontSizeMode: Text.Fit; minimumPixelSize: 20 * u
        text: cd.remain > 0 ? cd.fmt(cd.remain) : "СТАРТ"
        color: cd.remain > 0 && cd.remain <= 60 ? theme.yellow : theme.text
        font.family: theme.font; font.pixelSize: 120 * u
    }
}
