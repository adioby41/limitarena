import QtQuick

// Представление участников (ТЗ п. 6.11) — большой экран Full HD, на весь экран 16:9.
// stage "title" — заставка вида: крупно вид и забег; "athlete" — карточка спортсмена: фото,
// дорожка, фамилия, имя, команда, PB / SB. Листает оператор кнопками (Контроллер, телефон).
// Общий список — обычная таблица (Table.qml).
Item {
    id: r
    property var view
    property var theme
    readonly property real v: Math.max(0.05, Math.min(width / 1920, height / 1080))
    readonly property real ox: (width - 1920 * v) / 2
    readonly property real oy: (height - 1080 * v) / 2
    readonly property string stage: view.stage || "title"
    readonly property bool run: view.runKind === "finish"
    readonly property string photoSrc: view.photo ? ((typeof mediaUrl !== "undefined" ? mediaUrl : "")
                                                    + view.photo.split("/").map(encodeURIComponent).join("/")) : ""

    // ---------- заставка вида ----------
    Item {
        id: titleCard
        visible: r.stage === "title"
        x: r.ox; y: r.oy; width: 1920 * r.v; height: 1080 * r.v
        Text {
            x: 150 * r.v; y: 300 * r.v
            text: "ПРЕДСТАВЛЕНИЕ УЧАСТНИКОВ"; color: r.theme.accent
            font.family: r.theme.font; font.pixelSize: 44 * r.v; font.letterSpacing: 6 * r.v
        }
        Rectangle { x: 150 * r.v; y: 380 * r.v; width: 14 * r.v; height: 300 * r.v; color: r.theme.accent }
        FitText {
            x: 200 * r.v; y: 380 * r.v
            text: (r.view.title || "").toUpperCase(); family: r.theme.font; size: 170 * r.v; maxWidth: 1600 * r.v
        }
        Text {
            x: 204 * r.v; y: 600 * r.v
            text: (r.view.subtitle || "").toUpperCase(); color: r.theme.text2
            font.family: r.theme.font; font.pixelSize: 72 * r.v
        }
        Text {
            x: 150 * r.v; y: 860 * r.v
            text: (r.view.count || 0) + " " + r.plural(r.view.count || 0); color: r.theme.text2
            font.family: r.theme.font; font.pixelSize: 48 * r.v
        }
    }
    function plural(n) {
        var a = n % 10, b = n % 100;
        if (a === 1 && b !== 11) return "УЧАСТНИК";
        if (a >= 2 && a <= 4 && (b < 12 || b > 14)) return "УЧАСТНИКА";
        return "УЧАСТНИКОВ";
    }

    // ---------- карточка спортсмена ----------
    Item {
        id: card
        visible: r.stage === "athlete"
        x: r.ox; y: r.oy; width: 1920 * r.v; height: 1080 * r.v
        // фото или крупная дорожка
        Rectangle {
            id: pic
            x: 120 * r.v; y: 130 * r.v; width: 640 * r.v; height: 820 * r.v
            radius: 24 * r.v; clip: true
            color: r.photoSrc ? "#111111" : r.theme.accent
            Image {
                anchors.fill: parent
                visible: !!r.photoSrc
                source: r.photoSrc
                fillMode: Image.PreserveAspectCrop; smooth: true; mipmap: true
            }
            Column {
                visible: !r.photoSrc
                anchors.centerIn: parent
                Text { anchors.horizontalCenter: parent.horizontalCenter; text: r.run ? "ДОРОЖКА" : "№"
                       color: "#000000"; font.family: r.theme.font; font.pixelSize: 64 * r.v }
                Text { anchors.horizontalCenter: parent.horizontalCenter; text: r.view.order || ""
                       color: "#000000"; font.family: r.theme.font; font.pixelSize: 420 * r.v }
            }
        }
        // дорожка / порядок над фамилией (если фото есть)
        Rectangle {
            visible: !!r.photoSrc && !!r.view.order
            x: 840 * r.v; y: 150 * r.v; height: 84 * r.v; width: laneTxt.implicitWidth + 50 * r.v
            color: r.theme.accent
            Text { id: laneTxt; anchors.centerIn: parent
                   text: (r.run ? "ДОРОЖКА " : "№ ") + (r.view.order || "")
                   color: "#000000"; font.family: r.theme.font; font.pixelSize: 52 * r.v }
        }
        FitText {
            x: 840 * r.v; y: 270 * r.v
            text: r.view.surname || ""; family: r.theme.font; size: 170 * r.v; maxWidth: 980 * r.v
        }
        Text {
            x: 846 * r.v; y: 480 * r.v
            text: r.view.firstname || ""; color: r.theme.text
            font.family: r.theme.font; font.pixelSize: 80 * r.v
        }
        Rectangle {
            visible: !!(r.view.flagLabel || r.view.team)
            x: 846 * r.v; y: 600 * r.v; height: 76 * r.v; width: teamTxt.implicitWidth + 50 * r.v
            color: "#2A2A2A"
            Text { id: teamTxt; anchors.centerIn: parent; text: r.view.team || r.view.flagLabel || ""
                   color: "#D8D8D8"; font.family: r.theme.font; font.pixelSize: 46 * r.v }
        }
        Row {
            x: 846 * r.v; y: 700 * r.v
            spacing: 90 * r.v
            Repeater {
                model: [["PB", r.view.pb || ""], ["SB", r.view.sb || ""]]
                Column {
                    visible: modelData[1] !== ""
                    Text { text: modelData[0]; color: r.theme.text2; font.family: r.theme.font; font.pixelSize: 44 * r.v }
                    Text { text: modelData[1]; color: r.theme.accent; font.family: r.theme.font; font.pixelSize: 120 * r.v }
                }
            }
        }
        Text {
            anchors.right: parent.right; anchors.rightMargin: 120 * r.v
            y: 960 * r.v
            text: (r.view.title || "").toUpperCase() + "   ·   " + (r.view.index || 0) + " / " + (r.view.count || 0)
            color: r.theme.text2; font.family: r.theme.font; font.pixelSize: 40 * r.v
        }
        Text {
            visible: !!r.view.bib
            x: 846 * r.v; y: 960 * r.v
            text: "№ " + (r.view.bib || ""); color: r.theme.text2; font.family: r.theme.font; font.pixelSize: 40 * r.v
        }
    }

    // ---------- анимация смены: заставка / спортсмен ----------
    readonly property string key: r.stage + "|" + (r.view.index || 0)
    onKeyChanged: enter.restart()
    Component.onCompleted: enter.restart()
    ParallelAnimation {
        id: enter
        NumberAnimation { target: titleCard; property: "opacity"; from: 0; to: 1; duration: 500 }
        NumberAnimation { target: card; property: "opacity"; from: 0; to: 1; duration: 450 }
        NumberAnimation { target: pic; property: "x"; from: 40 * r.v; to: 120 * r.v; duration: 600; easing.type: Easing.OutCubic }
    }
}
