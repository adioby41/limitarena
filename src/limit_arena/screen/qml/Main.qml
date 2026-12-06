import QtQuick

// Корень экрана LIMIT Арена. Сцена нарисована в базовом размере раскладки
// (16:9 — 1920×1080, LED — 336×168) и равномерно масштабируется под окно,
// поэтому на LED-табло она выводится пиксель в пиксель.
Item {
    id: root
    property var view: (typeof screenView !== "undefined" && screenView) ? screenView.data : ({ mode: "idle" })
    property string layout: (typeof screenLayout !== "undefined") ? screenLayout : "standard"
    property color bg: (typeof screenBackground !== "undefined") ? screenBackground : "#0C0D0E"
    readonly property bool compact: layout === "compact"
    readonly property real baseW: compact ? 336 : 1920
    readonly property real baseH: compact ? 168 : 1080

    FontLoader { id: fUnbounded; source: assetsUrl + "/fonts/Unbounded.ttf" }
    FontLoader { id: fOnest; source: assetsUrl + "/fonts/Onest.ttf" }
    FontLoader { id: fMono; source: assetsUrl + "/fonts/JetBrainsMono.ttf" }

    QtObject {
        id: th
        readonly property color text: "#ECEBE4"
        readonly property color text2: "#8E8E93"
        readonly property color accent: "#C6F432"
        readonly property color live: "#EC602F"
        readonly property color warn: "#FF9F0A"
        readonly property color card: "#16181A"
        readonly property color sep: "#252729"
        readonly property color gold: "#EDC168"
        readonly property string display: fUnbounded.status === FontLoader.Ready ? fUnbounded.font.family : "sans-serif"
        readonly property string body: fOnest.status === FontLoader.Ready ? fOnest.font.family : "sans-serif"
        readonly property string mono: fMono.status === FontLoader.Ready ? fMono.font.family : "monospace"
    }

    Rectangle { anchors.fill: parent; color: root.bg }

    Item {
        id: stage
        width: root.baseW; height: root.baseH
        scale: Math.min(root.width / root.baseW, root.height / root.baseH)
        transformOrigin: Item.Center
        anchors.centerIn: parent

        Loader {
            id: content
            anchors.fill: parent
            sourceComponent: {
                var m = root.view ? root.view.mode : "idle";
                if (m === "field") return root.compact ? fieldCompact : fieldStandard;
                if (m === "clock" || m === "start" || m === "results") return root.compact ? runCompact : runStandard;
                return idle;
            }
            opacity: 1
        }
    }

    // Метка «нет связи» (ТЗ п. 7.5): последний кадр держится, таймеры скрыты
    Rectangle {
        visible: root.view && root.view.connected === false && root.view.mode !== "idle"
        anchors.top: parent.top; anchors.right: parent.right
        anchors.margins: Math.max(4, parent.height * 0.02)
        width: Math.max(6, parent.height * 0.025); height: width; radius: width / 2
        color: th.live
    }

    Component { id: fieldStandard; FieldStandard { view: root.view; theme: th } }
    Component { id: fieldCompact; FieldCompact { view: root.view; theme: th } }
    Component { id: runStandard; RunStandard { view: root.view; theme: th } }
    Component { id: runCompact; RunCompact { view: root.view; theme: th } }
    Component { id: idle; Idle { view: root.view; theme: th; compact: root.compact } }
}
