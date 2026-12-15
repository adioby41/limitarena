import QtQuick

// Линейка (длина, тройной) на ряду из 4–5 табло сектора (1344×168, 1680×168).
// Слева — попытка и спортсмен, справа — его место. Посередине увеличенная шкала вокруг результатов:
// сверху крупно результат попытки с ветром (оранжевый), под шкалой полосы попытки и лидера,
// на шкале метки 2 и 3 мест и рекорда РБ. Фамилий у мест нет — только результат.
Item {
    id: r
    property var view
    property var theme
    readonly property real k: height / 168
    readonly property real lo: view.from || 6
    readonly property real hi: view.to || 8
    readonly property var cur: view.current || null
    readonly property var marks: view.marks || []
    readonly property var leader: marks.filter(function(m) { return m.kind === "1" })[0] || null
    readonly property color navy: "#232357"
    readonly property color orange: "#EC602F"
    readonly property color gold: "#EDC168"
    readonly property color red: "#FF5A4E"
    readonly property string fnt: theme.font

    // шкала между боковыми плашками
    readonly property real sideL: 250 * k
    readonly property real sideR: 210 * k
    readonly property real x0: sideL + 30 * k
    readonly property real x1: width - sideR - 30 * k
    readonly property real span: Math.max(0.5, hi - lo)
    // подписи крупно и не тесно: на 2 м — через 20 см, штрихи через 5 см
    readonly property real step: span <= 1.2 ? 0.1 : (span <= 3 ? 0.2 : 0.5)
    readonly property real tick: span <= 1.2 ? 0.02 : (span <= 3 ? 0.05 : 0.1)
    readonly property real lineY: 86 * k

    function xOf(v) {
        var t = (v - lo) / span;
        if (view.flip) t = 1 - t;
        return x0 + Math.max(0, Math.min(1, t)) * (x1 - x0);
    }
    function inRange(v) { return v >= lo - 1e-6 && v <= hi + 1e-6 }
    function windText(w) {
        if (w === undefined || w === null || w === "") return "";
        var s = String(w); return "ВЕТЕР: " + (s[0] === "-" || s[0] === "+" ? s : "+" + s);
    }

    Rectangle { anchors.fill: parent; color: r.navy }
    Image {
        anchors.fill: parent; visible: !!view.bg; asynchronous: true
        source: view.bg ? (typeof mediaUrl !== "undefined" ? mediaUrl : "") + encodeURIComponent(view.bg) : ""
        fillMode: Image.PreserveAspectCrop
    }

    // ---------- слева: попытка и спортсмен ----------
    Rectangle {
        x: 14 * r.k; y: 14 * r.k; width: r.sideL - 14 * r.k; height: r.height - 28 * r.k
        radius: 10 * r.k; color: "#2E2E6A"
        Column {
            anchors.verticalCenter: parent.verticalCenter; x: 16 * r.k; width: parent.width - 32 * r.k
            spacing: 2 * r.k
            Text {
                text: r.cur ? (r.cur.attempt ? "ПОПЫТКА " + r.cur.attempt : "") : (view.eventName || "").toUpperCase()
                color: r.gold; font.family: r.fnt; font.pixelSize: (r.cur ? 30 : 24) * r.k
                width: parent.width; elide: Text.ElideRight; wrapMode: r.cur ? Text.NoWrap : Text.WordWrap
                maximumLineCount: 3
            }
            Text {
                visible: !!r.cur
                text: r.cur ? r.cur.surname + (r.cur.initial ? " " + r.cur.initial.toUpperCase() : "") : ""
                color: "#FFFFFF"; font.family: r.fnt; font.pixelSize: 40 * r.k
                width: parent.width; fontSizeMode: Text.HorizontalFit; minimumPixelSize: 20 * r.k
            }
            Row {
                visible: !!r.cur && !!r.cur.team
                spacing: 8 * r.k
                width: parent.width
                Image {                                      // флаг команды; «Флаги» в Контроллере выключают
                    id: rflag
                    readonly property string fk: r.cur ? String(r.cur.flag || "") : ""
                    visible: fk !== "" && typeof availableFlags !== "undefined" && availableFlags.indexOf(fk) >= 0
                    height: 26 * r.k; width: visible ? height * 1.5 : 0
                    anchors.verticalCenter: parent.verticalCenter
                    source: visible ? r.theme.flags + fk + ".png" : ""
                    fillMode: Image.PreserveAspectCrop; smooth: true
                }
                Text {
                    text: r.cur ? r.cur.team : ""
                    color: "#B9B9D9"; font.family: r.fnt; font.pixelSize: 26 * r.k
                    width: parent.width - rflag.width - 8 * r.k; elide: Text.ElideRight
                }
            }
        }
    }

    // ---------- справа: место ----------
    Rectangle {
        x: r.width - r.sideR; y: 14 * r.k; width: r.sideR - 14 * r.k; height: r.height - 28 * r.k
        radius: 10 * r.k; color: "#2E2E6A"
        Column {
            anchors.centerIn: parent
            Text { anchors.horizontalCenter: parent.horizontalCenter; text: "МЕСТО"
                   color: "#B9B9D9"; font.family: r.fnt; font.pixelSize: 26 * r.k }
            Text { anchors.horizontalCenter: parent.horizontalCenter
                   text: r.cur && r.cur.place ? r.cur.place : "—"
                   color: "#FFFFFF"; font.family: r.fnt; font.pixelSize: 80 * r.k; lineHeight: 0.85 }
        }
    }

    // ---------- шкала ----------
    Canvas {
        id: scale
        anchors.fill: parent
        onPaint: {
            var c = getContext("2d"); c.reset();
            var n0 = Math.ceil(r.lo / r.tick - 1e-6), n1 = Math.floor(r.hi / r.tick + 1e-6);
            var per = Math.round(r.step / r.tick);
            for (var n = n0; n <= n1; n++) {
                var x = r.xOf(n * r.tick), big = n % per === 0;
                c.fillStyle = big ? "#FFFFFF" : "#8C8CB8";
                var h = (big ? 22 : 11) * r.k, w = Math.max(1, (big ? 3 : 1.5) * r.k);
                c.fillRect(x - w / 2, r.lineY - h, w, h);
            }
        }
        Connections { target: r
            function onLoChanged() { scale.requestPaint() } function onHiChanged() { scale.requestPaint() }
            function onWidthChanged() { scale.requestPaint() } function onHeightChanged() { scale.requestPaint() } }
    }
    Repeater {                                          // подписи: 7.0  7.1 … (целые метры — «м»)
        model: { var a = []; var n0 = Math.ceil(r.lo / r.step - 1e-6), n1 = Math.floor(r.hi / r.step + 1e-6);
                 for (var n = n0; n <= n1; n++) a.push(n * r.step); return a }
        Text {
            readonly property bool whole: Math.abs(modelData - Math.round(modelData)) < 1e-6
            x: r.xOf(modelData) - width / 2; y: r.lineY + 2 * r.k
            text: modelData.toFixed(1) + (whole ? " м" : "")
            color: whole ? "#FFFFFF" : "#DADAF0"; font.family: r.fnt; font.pixelSize: (whole ? 38 : 34) * r.k
        }
    }

    // метки 2, 3 мест и рекорда РБ: близкие — во второй ряд, чтобы не налезали
    readonly property var badges: {
        var ms = r.marks.filter(function(m) { return m.kind !== "1" })
                 .sort(function(a, b) { return a.value - b.value });
        // близкие ярлыки раздвигаются вбок (у каждого своя черта к месту и свой цвет)
        var end = -1e9, out = [];
        for (var i = 0; i < ms.length; i++) {
            var x = r.xOf(Math.max(r.lo, Math.min(r.hi, ms[i].value)));
            var w = ((ms[i].mark.length + 4) * 13 + 14) * r.k;
            var left = Math.max(x - w / 2, end + 6 * r.k);
            end = left + w;
            out.push({ m: ms[i], left: left, w: w });
        }
        return out;
    }
    Repeater {
        model: r.badges
        Item {
            readonly property var d: modelData.m
            readonly property real bx: modelData.left
            readonly property bool nr: d.kind === "nr"
            readonly property bool inside: r.inRange(d.value)
            readonly property color col: nr ? r.red : (d.kind === "2" ? "#D3D8DE" : "#D99A62")
            readonly property real xx: inside ? r.xOf(d.value) : (d.value > r.hi !== !!view.flip ? r.x1 : r.x0)
            // черта через полосы до низа — видно, сколько не хватает
            Rectangle { visible: inside; x: xx - width / 2; y: r.lineY + 40 * r.k; width: Math.max(2, 3 * r.k)
                        height: r.height - y; color: col; opacity: 0.9 }
            Rectangle { visible: inside; x: xx - width / 2; y: r.lineY - 4 * r.k; width: Math.max(2, 3 * r.k)
                        height: 8 * r.k; color: col }
            Rectangle {
                x: Math.max(r.x0 - 20 * r.k, Math.min(r.x1 + 20 * r.k - width, bx)); y: r.lineY - 32 * r.k
                width: lbl.implicitWidth + 14 * r.k; height: 28 * r.k; radius: 14 * r.k
                color: col
                Text { id: lbl; anchors.centerIn: parent
                       readonly property bool toRight: d.value > r.hi !== !!view.flip
                       text: (inside ? "" : (toRight ? "" : "◀ ")) + (nr ? "РБ " : d.kind + " · ") + d.mark
                             + (inside ? "" : (toRight ? " ▶" : ""))
                       color: nr ? "#FFFFFF" : r.navy; font.family: r.fnt; font.pixelSize: 24 * r.k }
            }
        }
    }

    // полоса лидера и подпись
    Item {
        visible: !!r.leader
        readonly property real xe: r.leader ? r.xOf(r.leader.value) : 0
        Rectangle { x: Math.min(r.x0, parent.xe); y: 146 * r.k; width: Math.abs(parent.xe - r.x0); height: 12 * r.k
                    radius: 7 * r.k; color: r.gold }
        Text {
            readonly property real want: parent.xe + 10 * r.k
            x: want + implicitWidth > r.x1 + 24 * r.k ? parent.xe - implicitWidth - 10 * r.k : want
            y: 152 * r.k - height / 2
            text: r.leader ? "ЛИДЕР " + r.leader.mark + " м" : ""
            color: r.gold; font.family: r.fnt; font.pixelSize: 26 * r.k
            style: Text.Outline; styleColor: r.navy
        }
    }
    // полоса попытки
    Rectangle {
        visible: !!r.cur && !!r.cur.value
        readonly property real xe: r.cur && r.cur.value ? r.xOf(r.cur.value) : r.x0
        x: Math.min(r.x0, xe); y: 129 * r.k; width: Math.abs(xe - r.x0); height: 12 * r.k
        radius: 7 * r.k; color: r.orange
    }

    // результат попытки — крупно сверху, над своим местом
    Item {
        id: cb
        visible: !!r.cur && (!!r.cur.value || !!r.cur.mark)
        readonly property real xx: r.cur && r.cur.value ? r.xOf(r.cur.value) : (r.x0 + r.x1) / 2
        Rectangle { visible: !!(r.cur && r.cur.value); x: cb.xx - width / 2; y: box.height
                    width: Math.max(3, 4 * r.k); height: r.lineY - y; color: r.orange }
        Rectangle {
            id: box
            x: Math.max(r.x0 - 30 * r.k, Math.min(r.x1 + 30 * r.k - width, cb.xx - width / 2)); y: 0
            // результат и ветер в одну строку — не налезает на шкалу
            width: resRow.implicitWidth + 28 * r.k; height: 54 * r.k
            radius: 6 * r.k; color: r.orange
            Row {
                id: resRow
                anchors.centerIn: parent; spacing: 14 * r.k
                Text { id: res; anchors.verticalCenter: parent.verticalCenter
                       text: r.cur ? r.cur.mark + (r.cur.value ? " м" : "") : ""
                       color: "#FFFFFF"; font.family: r.fnt; font.pixelSize: 50 * r.k }
                Text { id: wnd; anchors.verticalCenter: parent.verticalCenter; visible: text !== ""
                       text: r.cur ? r.windText(r.cur.wind).replace(": ", "\n") : ""
                       horizontalAlignment: Text.AlignHCenter; lineHeight: 0.9
                       color: "#FFFFFF"; font.family: r.fnt; font.pixelSize: 18 * r.k }
            }
        }
    }
}
