import QtQuick

// Цифра-«барабан»: при смене лента плавно уезжает вверх. 9 → 0 крутится вперёд (через 10-ю ячейку).
Item {
    id: d
    property int digit: 0
    property real cellH: 100
    property real cellW: 50
    property real fontPx: 90
    property color color: "#FFFFFF"
    property string family: ""
    property int duration: 450
    property bool continuous: false       // десятые: ровно, без разгона
    width: cellW; height: cellH
    clip: true
    property int _prev: 0
    property bool _ready: false
    // первое появление — цифра сразу на месте, без прокрутки от нуля
    Component.onCompleted: { strip.y = -digit * cellH; _prev = digit; _ready = true }
    onCellHChanged: if (!roll.running) strip.y = -(_prev % 10) * cellH
    Column {
        id: strip
        y: 0
        Repeater {
            model: 11
            Text {
                width: d.cellW; height: d.cellH
                horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
                text: index % 10; color: d.color; font.family: d.family; font.pixelSize: d.fontPx
            }
        }
    }
    NumberAnimation {
        id: roll
        target: strip; property: "y"
        duration: d.duration
        easing.type: d.continuous ? Easing.Linear : Easing.InOutCubic
        onFinished: if (strip.y <= -10 * d.cellH + 0.5) strip.y = 0
    }
    onDigitChanged: {
        if (!_ready) return;
        var target = digit;
        if (digit === 0 && _prev === 9) target = 10;          // вперёд, а не назад
        else if (digit < _prev) {                              // скачок назад (новый забег) — сразу, без «отмотки»
            roll.stop(); strip.y = -digit * cellH; _prev = digit; return;
        }
        roll.stop();
        roll.from = strip.y;
        roll.to = -target * cellH;
        roll.start();
        _prev = digit;
    }
}
