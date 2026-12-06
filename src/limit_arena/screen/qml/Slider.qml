import QtQuick

// Слайдер логотипов (спонсоры, партнёры) на любое табло: LED 336×168, ТВ, большой экран.
// Логотип вписывается в середину на чёрном; смена каждые view.sec секунд (по умолчанию 6),
// переходы по очереди: наплыв с увеличением, сдвиг, шторка с лаймовой линией.
Item {
    id: s
    property var view
    property var theme
    readonly property var items: view.items || []
    readonly property int sec: Math.max(2, view.sec || 6)
    readonly property string base: (typeof mediaUrl !== "undefined" ? mediaUrl : "")
    property int idx: 0
    property int fx: 0
    property bool aFront: true
    clip: true

    function src(i) { return s.items.length ? s.base + encodeURIComponent(s.items[i % s.items.length]) : "" }
    onItemsChanged: { idx = 0; a.source = src(0); a.opacity = 1; a.x = 0; a.scale = 1; b.opacity = 0; aFront = true }

    Item {
        id: box
        anchors.centerIn: parent
        width: parent.width * 0.78; height: parent.height * 0.72
        Image { id: a; width: parent.width; height: parent.height; fillMode: Image.PreserveAspectFit
                smooth: true; mipmap: true; asynchronous: true; source: s.src(0) }
        Image { id: b; width: parent.width; height: parent.height; fillMode: Image.PreserveAspectFit
                smooth: true; mipmap: true; asynchronous: true; opacity: 0 }
    }
    // шторка
    Rectangle { id: curtain; color: "#000000"; height: parent.height; width: 0; x: 0 }
    Rectangle { id: sweep; color: theme.accent; height: parent.height; width: Math.max(2, parent.width * 0.012)
                x: -width; visible: false }

    Timer {
        interval: s.sec * 1000; repeat: true
        running: s.items.length > 1 && s.visible
        onTriggered: {
            s.idx = (s.idx + 1) % s.items.length;
            var nxt = s.aFront ? b : a, cur = s.aFront ? a : b;
            nxt.source = s.src(s.idx);
            s.fx = (s.fx + 1) % 3;
            if (s.fx === 0) { zoomIn.cur = cur; zoomIn.nxt = nxt; zoomIn.restart(); }
            else if (s.fx === 1) { slide.cur = cur; slide.nxt = nxt; slide.restart(); }
            else { wipe.cur = cur; wipe.nxt = nxt; wipe.restart(); }
            s.aFront = !s.aFront;
        }
    }
    // 1) наплыв: старый тает и уменьшается, новый проявляется из чуть увеличенного
    ParallelAnimation {
        id: zoomIn
        property Item cur; property Item nxt
        NumberAnimation { target: zoomIn.cur; property: "opacity"; to: 0; duration: 700; easing.type: Easing.InOutQuad }
        NumberAnimation { target: zoomIn.cur; property: "scale"; to: 0.85; duration: 700; easing.type: Easing.InQuad }
        NumberAnimation { target: zoomIn.nxt; property: "opacity"; from: 0; to: 1; duration: 900; easing.type: Easing.OutQuad }
        NumberAnimation { target: zoomIn.nxt; property: "scale"; from: 1.15; to: 1; duration: 1000; easing.type: Easing.OutCubic }
        NumberAnimation { target: zoomIn.nxt; property: "x"; to: 0; duration: 1 }
    }
    // 2) сдвиг: старый уезжает влево, новый приходит справа
    ParallelAnimation {
        id: slide
        property Item cur; property Item nxt
        NumberAnimation { target: slide.cur; property: "x"; to: -s.width; duration: 800; easing.type: Easing.InOutCubic }
        NumberAnimation { target: slide.cur; property: "opacity"; to: 0; duration: 800 }
        NumberAnimation { target: slide.nxt; property: "x"; from: s.width; to: 0; duration: 800; easing.type: Easing.InOutCubic }
        NumberAnimation { target: slide.nxt; property: "opacity"; from: 1; to: 1; duration: 1 }
        NumberAnimation { target: slide.nxt; property: "scale"; to: 1; duration: 1 }
    }
    // 3) шторка: лаймовая линия проходит слева направо, закрывая старый, затем открывая новый
    SequentialAnimation {
        id: wipe
        property Item cur; property Item nxt
        ScriptAction { script: { sweep.visible = true; curtain.x = 0; curtain.width = 0; } }
        ParallelAnimation {
            NumberAnimation { target: curtain; property: "width"; from: 0; to: s.width; duration: 550; easing.type: Easing.InOutQuad }
            NumberAnimation { target: sweep; property: "x"; from: -sweep.width; to: s.width; duration: 550; easing.type: Easing.InOutQuad }
        }
        ScriptAction { script: { wipe.cur.opacity = 0; wipe.nxt.opacity = 1; wipe.nxt.x = 0; wipe.nxt.scale = 1; } }
        ParallelAnimation {
            NumberAnimation { target: curtain; property: "x"; from: 0; to: s.width; duration: 550; easing.type: Easing.InOutQuad }
            NumberAnimation { target: curtain; property: "width"; from: s.width; to: 0; duration: 550; easing.type: Easing.InOutQuad }
            NumberAnimation { target: sweep; property: "x"; from: -sweep.width; to: s.width; duration: 550; easing.type: Easing.InOutQuad }
        }
        ScriptAction { script: sweep.visible = false }
    }
}
