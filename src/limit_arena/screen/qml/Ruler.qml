import QtQuick

// Линейка вдоль ямы: 4–5 табло сектора в ряд (1344×168, 1680×168), стоят у песка.
// Как разметка ямы: крупные метры и штрихи вниз к песку (каждые 10 см), фон — своя картинка (view.bg).
// Сверху крупно — результат попытки того, кто прыгает (и ветер), над своим местом в яме.
// Ниже — метки 1, 2, 3 мест и рекорда РБ: только значок и результат, без фамилий.
Item {
    id: r
    property var view
    property var theme
    readonly property real k: height / 168
    readonly property real lo: view.from || 3
    readonly property real hi: view.to || 10
    readonly property var colors: ({ "1": "#F5C84C", "2": "#D3D8DE", "3": "#D99A62", "nr": "#FF6A55", "cur": "#C6F432" })

    // края ряда табло — это from и to (замерено у ямы)
    function xOf(v) {
        var t = (v - lo) / Math.max(0.01, hi - lo);
        if (view.flip) t = 1 - t;
        return t * width;
    }
    function label(m) { return m.mark }
    function windText(w) {
        if (w === undefined || w === null || w === "") return "";
        var s = String(w); return "ветер " + (s[0] === "-" || s[0] === "+" ? s : "+" + s);
    }
    // ярлыки в два ряда сверху, чтобы соседние не налезали
    readonly property var placed: {
        var ms = (view.marks || []).filter(function(m) { return m.kind !== "cur" && m.value >= r.lo && m.value <= r.hi })
                 .sort(function(a, b) { return r.xOf(a.value) - r.xOf(b.value) });
        var ends = [-1e9, -1e9], out = [];
        for (var i = 0; i < ms.length; i++) {
            var m = ms[i], x = xOf(m.value);
            var w = (label(m).length * 13 + 46) * k;
            var left = Math.max(0, Math.min(width - w, x - w / 2));
            var row = ends[0] <= left ? 0 : (ends[1] <= left ? 1 : (ends[0] < ends[1] ? 0 : 1));
            ends[row] = left + w + 6 * k;
            out.push({ m: m, x: x, left: left, row: row });
        }
        return out;
    }

    // фон: картинка оформления (если задана) или тёмный градиент
    Rectangle {
        anchors.fill: parent
        gradient: Gradient { orientation: Gradient.Horizontal
            GradientStop { position: 0; color: "#0B0716" }
            GradientStop { position: 0.5; color: "#1C0E33" }
            GradientStop { position: 1; color: "#0B0716" } }
    }
    Image {
        anchors.fill: parent
        visible: !!view.bg
        source: view.bg ? (typeof mediaUrl !== "undefined" ? mediaUrl : "") + encodeURIComponent(view.bg) : ""
        fillMode: Image.PreserveAspectCrop
        asynchronous: true
    }

    // крупные метры и штрихи — свои, если на фоне их нет (картинка с разметкой: view.bg)
    Repeater {
        model: view.bg ? [] : (function() { var a = []; for (var n = Math.ceil(r.lo - 1e-6); n <= Math.floor(r.hi + 1e-6); n++) a.push(n); return a })()
        Text {
            x: r.xOf(modelData) - width / 2; y: 46 * r.k
            text: modelData
            color: "#FFFFFF"; font.family: theme.font; font.pixelSize: 84 * r.k
        }
    }
    // штрихи вниз к песку: каждые 10 см, на 50 см длиннее, на метре — самый длинный
    Canvas {
        id: ticks
        anchors.fill: parent
        onPaint: {
            var c = getContext("2d"); c.reset();
            if (r.view.bg) return;
            c.fillStyle = "#FFFFFF";
            var n0 = Math.ceil(r.lo * 10 - 1e-6), n1 = Math.floor(r.hi * 10 + 1e-6);
            for (var n = n0; n <= n1; n++) {
                var x = r.xOf(n / 10), h = (n % 10 === 0 ? 26 : (n % 5 === 0 ? 18 : 11)) * r.k;
                var w = Math.max(2, (n % 10 === 0 ? 7 : 5) * r.k);
                c.fillRect(x - w / 2, r.height - h, w, h);
            }
        }
        Connections { target: r
            function onLoChanged() { ticks.requestPaint() } function onHiChanged() { ticks.requestPaint() }
            function onWidthChanged() { ticks.requestPaint() } function onHeightChanged() { ticks.requestPaint() }
            function onViewChanged() { ticks.requestPaint() } }
    }

    // метки
    Repeater {
        model: r.placed
        Item {
            readonly property var m: modelData.m
            readonly property color col: r.colors[m.kind] || "#FFFFFF"
            readonly property real ty: (74 + modelData.row * 30) * r.k
            Rectangle {                                   // черта ровно над своим местом в яме
                x: modelData.x - width / 2; y: ty + 28 * r.k
                width: Math.max(3, 4 * r.k); height: r.height - y
                color: col
            }
            Rectangle {
                x: modelData.left; y: ty
                width: row.implicitWidth + 12 * r.k; height: 28 * r.k; radius: 4 * r.k
                color: "#E6101010"
                border.color: col; border.width: Math.max(1, 2 * r.k)
                Row {
                    id: row
                    x: 3 * r.k; anchors.verticalCenter: parent.verticalCenter; spacing: 7 * r.k
                    Rectangle {
                        width: 23 * r.k; height: 23 * r.k; radius: 3 * r.k; color: col
                        Text { anchors.centerIn: parent; text: m.kind === "nr" ? "РБ" : m.kind
                               color: "#000000"; font.family: theme.font; font.pixelSize: (m.kind === "nr" ? 12 : 18) * r.k }
                    }
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        text: r.label(m)
                        color: "#FFFFFF"
                        font.family: theme.font; font.pixelSize: 20 * r.k
                    }
                }
                SequentialAnimation on opacity {        // последняя попытка — мигает
                    running: !!m.cur; loops: Animation.Infinite
                    NumberAnimation { to: 0.55; duration: 600 }
                    NumberAnimation { to: 1; duration: 600 }
                }
            }
        }
    }

    // результат попытки — крупно сверху, стрелкой вниз на своё место
    Item {
        id: curBox
        readonly property var c: (view.marks || []).filter(function(m) { return m.kind === "cur" })[0] || null
        visible: !!c && c.value >= r.lo && c.value <= r.hi
        readonly property real x0: c ? r.xOf(c.value) : 0
        Rectangle {                                     // черта до песка
            x: curBox.x0 - width / 2; y: box.height + 8 * r.k
            width: Math.max(3, 5 * r.k); height: r.height - y; color: r.colors.cur
        }
        Canvas {                                        // носик вниз
            x: curBox.x0 - 10 * r.k; y: box.height; width: 20 * r.k; height: 10 * r.k
            onPaint: { var g = getContext("2d"); g.reset(); g.fillStyle = r.colors.cur
                       g.beginPath(); g.moveTo(0, 0); g.lineTo(width, 0); g.lineTo(width / 2, height); g.fill() }
        }
        Rectangle {
            id: box
            x: Math.max(0, Math.min(r.width - width, curBox.x0 - width / 2)); y: 0
            width: col.implicitWidth + 26 * r.k; height: 66 * r.k; radius: 6 * r.k
            color: r.colors.cur
            Column {
                id: col
                anchors.centerIn: parent; spacing: 0
                Text { anchors.horizontalCenter: parent.horizontalCenter
                       text: curBox.c ? curBox.c.mark + " м" : ""
                       color: "#000000"; font.family: theme.font; font.pixelSize: 36 * r.k; lineHeight: 0.9 }
                Text { anchors.horizontalCenter: parent.horizontalCenter
                       visible: text !== ""
                       text: curBox.c ? r.windText(curBox.c.wind).toUpperCase() : ""
                       color: "#000000"; font.family: theme.font; font.pixelSize: 15 * r.k }
            }
        }
    }
}

