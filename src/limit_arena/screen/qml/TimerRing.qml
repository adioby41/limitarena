import QtQuick

// Анимированный таймер попытки: кольцо прогресса + цифры (ТЗ п. 7.5).
// FieldLynx шлёт кадр раз в секунду — кольцо плавно доезжает за 1 с.
Item {
    id: ring
    property var theme
    property real frac: 0            // 1 — полное время, 0 — время вышло
    property string text: ""
    property bool low: false
    property real thickness: width * 0.07
    property real shown: frac
    Behavior on shown { NumberAnimation { duration: 950; easing.type: Easing.Linear } }
    property color tone: low ? (frac < 0.15 ? theme.live : theme.warn) : theme.accent
    Behavior on tone { ColorAnimation { duration: 400 } }
    onShownChanged: canvas.requestPaint()
    onToneChanged: canvas.requestPaint()

    Canvas {
        id: canvas
        anchors.fill: parent
        onPaint: {
            var ctx = getContext("2d");
            ctx.reset();
            var r = Math.min(width, height) / 2 - ring.thickness / 2;
            ctx.lineWidth = ring.thickness;
            ctx.lineCap = "round";
            ctx.strokeStyle = ring.theme.sep;
            ctx.beginPath(); ctx.arc(width / 2, height / 2, r, 0, 2 * Math.PI); ctx.stroke();
            if (ring.shown > 0) {
                ctx.strokeStyle = ring.tone;
                ctx.beginPath();
                ctx.arc(width / 2, height / 2, r, -Math.PI / 2, -Math.PI / 2 + 2 * Math.PI * ring.shown);
                ctx.stroke();
            }
        }
    }
    Text {
        anchors.centerIn: parent
        text: ring.text
        color: ring.low ? ring.tone : ring.theme.text
        font.family: ring.theme.mono
        font.pixelSize: ring.height * 0.26
        font.weight: Font.DemiBold
    }
}
