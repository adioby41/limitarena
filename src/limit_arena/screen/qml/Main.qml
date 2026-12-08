import QtQuick
import QtQuick.Window

// Корень экрана LIMIT Арена. Один макет для LED 336×168 и для экрана 16:9:
// всё задано в «пикселях LED» и умножается на u = min(W/336, H/168).
// На LED 336×168 это пиксель в пиксель, на 1920×1080 — ×5,71 с полями сверху и снизу.
// Размеры умножаются (а не масштабируется картинка), поэтому текст остаётся резким.
Item {
    id: root
    property var view: (typeof screenView !== "undefined" && screenView) ? screenView.data : ({ mode: "idle" })
    property color bg: (typeof screenBackground !== "undefined") ? screenBackground : "#000000"
    property bool interactive: true          // в предпросмотре Контроллера — false (без F11 и двойного щелчка)

    FontLoader { id: fOswald; source: assetsUrl + "/fonts/Oswald-Bold.ttf" }

    QtObject {
        id: th
        readonly property real u: Math.max(0.1, Math.min(root.width / 336, root.height / 168))
        readonly property color text: "#FFFFFF"
        readonly property color text2: "#9A9A9A"
        readonly property color accent: "#C6F432"      // лайм: место, результат
        readonly property color red: "#FF6A55"         // неудача, заступ, DQ/DNF/DNS
        readonly property color yellow: "#FFD400"      // ≤15 с — жёлтый флаг
        readonly property color gold: "#F5C84C"
        readonly property color card: "#1C1C1C"
        readonly property color grey: "#5A5A5A"
        readonly property color live: "#FF6A55"
        readonly property string font: fOswald.status === FontLoader.Ready ? fOswald.font.family : "sans-serif"
        // старые имена для Idle.qml
        readonly property string display: font
        readonly property string body: font
        readonly property string mono: font
        readonly property url flags: assetsUrl + "/flags/"
    }

    Rectangle { anchors.fill: parent; color: root.bg }

    // беговые дорожки — вираж стадиона на весь экран: дуги уходят за края и проходят под шапкой
    Canvas {
        id: lanes
        // подложка дорожек — и под Победителем / Топ-3
        visible: root.view && ["idle", "blank", "text", "media", "table", "slider", "intro", "ruler", "countdown"].indexOf(root.view.mode) < 0
        anchors.fill: parent
        renderStrategy: Canvas.Cooperative
        onWidthChanged: requestPaint()
        onHeightChanged: requestPaint()
        onPaint: {
            var c = getContext("2d"), u = th.u;
            c.reset();
            var cx = stage.x + 400 * u, cy = stage.y + 230 * u;   // центр виража — за правым нижним углом
            c.lineWidth = Math.max(4, 6.4 * u);
            for (var i = 0; i < 9; i++) {
                var r = (110 + i * 19) * u;
                c.strokeStyle = i === 0 ? "#34421A" : "#1D1D1D";   // внутренняя бровка чуть в лайм
                c.beginPath();
                c.arc(cx, cy, r, Math.PI * 0.9, Math.PI * 1.75, false);
                c.stroke();
            }
        }
    }

    Item {
        id: stage
        width: 336 * th.u; height: 168 * th.u
        anchors.centerIn: parent
        clip: true

        // ---- штрихи фона (чтобы чёрное поле не было пустым) ----
        // полоса шапки и лаймовая метка слева
        Rectangle {
            visible: root.view && ["idle", "blank", "winner", "top3", "text", "media", "table", "slider", "intro", "ruler", "countdown"].indexOf(root.view.mode) < 0
            x: 0; y: 0; width: 336 * th.u; height: 32 * th.u
            gradient: Gradient { orientation: Gradient.Horizontal
                GradientStop { position: 0; color: "#E61A1A1A" }
                GradientStop { position: 1; color: "#B30A0A0A" } }
        }
        Rectangle {
            visible: root.view && ["idle", "blank", "winner", "top3", "text", "media", "table", "slider", "intro", "ruler", "countdown"].indexOf(root.view.mode) < 0
            x: 0; y: 7.5 * th.u; width: 3 * th.u; height: 20.5 * th.u   // по высоте заглавных букв шапки
            color: th.accent
        }

        Loader {
            anchors.fill: parent
            sourceComponent: {
                var m = root.view ? root.view.mode : "idle";
                if (m === "field") return field;
                if (m === "clock" || m === "start" || m === "results" || m === "finish" || m === "chase") return run;
                if (m === "winner") return winner;
                if (m === "top3") return top3;
                if (m === "text") return textCard;
                if (m === "countdown") return countdown;
                if (m === "blank") return blank;
                if (m === "table" || m === "slider" || m === "media" || m === "intro" || m === "ruler") return blank;   // эти — на весь экран, ниже
                return idle;
            }
        }
    }

    // большой экран и логотипы — на всю площадь 16:9 (не в полосе 2:1)
    Loader {
        anchors.fill: parent
        active: root.view && ["table", "slider", "media", "intro"].indexOf(root.view.mode) >= 0
        sourceComponent: !root.view ? null : (root.view.mode === "slider" ? slider : (root.view.mode === "media" ? media
                         : (root.view.mode === "intro" ? intro : table)))
    }

    // линейка вдоль ямы — на всю ширину ряда табло (без полосы 2:1)
    Loader {
        anchors.fill: parent
        active: !!root.view && root.view.mode === "ruler"
        sourceComponent: Ruler { view: root.view; theme: th }
    }

    // «нет связи» (ТЗ п. 7.5): последний кадр держится, таймеры скрыты
    Rectangle {
        visible: root.view && root.view.connected === false && root.view.mode !== "idle"
        anchors.top: stage.top; anchors.right: stage.right
        anchors.margins: 3 * th.u
        width: 6 * th.u; height: width; radius: width / 2
        color: th.live
    }

    // F11 или двойной щелчок — во весь экран / обратно в окно; Esc — из полноэкранного в окно
    function toggleFull() {
        var win = Window.window;
        if (!win) return;
        if (win.visibility === Window.FullScreen) win.showNormal(); else win.showFullScreen();
    }
    focus: root.interactive
    Keys.onPressed: function(e) {
        if (e.key === Qt.Key_F11) { root.toggleFull(); e.accepted = true; }
        else if (e.key === Qt.Key_Escape && Window.window && Window.window.visibility === Window.FullScreen) {
            Window.window.showNormal(); e.accepted = true;
        }
    }
    MouseArea { enabled: root.interactive; anchors.fill: parent; acceptedButtons: Qt.LeftButton
                onDoubleClicked: root.toggleFull() }

    Component { id: field; Field { view: root.view; theme: th } }
    Component { id: run; Run { view: root.view; theme: th } }
    Component { id: winner; Winner { view: root.view; theme: th } }
    Component { id: top3; Top3 { view: root.view; theme: th } }
    Component { id: textCard; TextCard { view: root.view; theme: th } }
    Component { id: countdown; Countdown { view: root.view; theme: th } }
    Component { id: blank; Item {} }
    Component { id: media; Media { view: root.view; theme: th; muted: !root.interactive } }
    Component { id: table; Table { view: root.view; theme: th } }
    Component { id: slider; Slider { view: root.view; theme: th } }
    Component { id: intro; Intro { view: root.view; theme: th } }
    Component { id: idle; Idle { view: root.view; theme: th; compact: true } }
}
