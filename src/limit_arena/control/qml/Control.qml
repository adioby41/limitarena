import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../screen/qml" as Scr

// Контроллер LIMIT Арена: все экраны в сети, живой предпросмотр каждого (тот же QML, что на табло)
// и команды поверх live: Победитель, Топ-3, Логотип, Пусто, Текст; «Live» — вернуть результаты.
// Цвета — брендбук LIMIT: графит, экрю, лайм.
Rectangle {
    id: root
    color: "#16181A"
    readonly property color panel: "#1E2124"
    readonly property color line: "#2D3135"
    readonly property color ecru: "#ECEBE4"
    readonly property color muted: "#9A9C96"
    readonly property color lime: "#C6F432"
    readonly property color red: "#FF6A55"
    readonly property var screens: (control && control.screens) || []
    readonly property var collectors: (control && control.collectors) || []
    readonly property var widgets: [["live", "Live"], ["winner", "Победитель"], ["top3", "Топ-3"],
                                    ["logo", "Логотип"], ["blank", "Пусто"]]

    FontLoader { id: osw; source: assetsUrl + "/fonts/Oswald-Bold.ttf" }
    readonly property string head: osw.status === FontLoader.Ready ? osw.font.family : "sans-serif"

    component Pill: Rectangle {
        id: pill
        property string label
        property bool active: false
        property bool danger: false
        signal clicked()
        height: 34; radius: 17
        width: Math.max(64, lbl.implicitWidth + 28)
        color: active ? root.lime : (ma.containsMouse ? "#2A2E32" : "#24282C")
        border.color: active ? root.lime : root.line
        Text { id: lbl; anchors.centerIn: parent; text: pill.label; font.pixelSize: 14; font.weight: Font.DemiBold
               color: pill.active ? "#16181A" : (pill.danger ? root.red : root.ecru) }
        MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: pill.clicked() }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 24
        spacing: 18

        // ---------- шапка ----------
        RowLayout {
            Layout.fillWidth: true
            spacing: 16
            Image { source: logoUrl; Layout.preferredHeight: 40; Layout.preferredWidth: 80
                    fillMode: Image.PreserveAspectFit; smooth: true; mipmap: true; visible: logoUrl !== "" }
            Text { text: "КОНТРОЛЛЕР"; color: root.ecru; font.family: root.head; font.pixelSize: 26 }
            Item { Layout.fillWidth: true }
            Text { color: root.muted; font.pixelSize: 14
                   text: "Экранов: " + root.screens.filter(function(s) { return s.online }).length + " из " + root.screens.length
                         + "   ·   Сборщиков: " + root.collectors.length }
            TextField {
                id: addField
                placeholderText: "IP экрана (если не нашёлся сам)"
                Layout.preferredWidth: 240
                color: root.ecru; placeholderTextColor: root.muted
                background: Rectangle { radius: 10; color: root.panel; border.color: root.line }
                onAccepted: addBtn.clicked()
            }
            Pill { id: addBtn; label: "Добавить"; onClicked: { if (control.addScreen(addField.text)) addField.text = "" } }
        }

        // ---------- все экраны сразу ----------
        Rectangle {
            Layout.fillWidth: true
            height: 58; radius: 14; color: root.panel
            RowLayout {
                anchors.fill: parent; anchors.leftMargin: 18; anchors.rightMargin: 18
                spacing: 10
                Text { text: "ВСЕ ЭКРАНЫ"; color: root.muted; font.family: root.head; font.pixelSize: 16 }
                Repeater {
                    model: root.widgets
                    Pill { label: modelData[1]; onClicked: control.showAll(modelData[0], "") }
                }
                Item { width: 14 }
                TextField {
                    id: allText
                    placeholderText: "Текст на все экраны"
                    Layout.fillWidth: true
                    color: root.ecru; placeholderTextColor: root.muted
                    background: Rectangle { radius: 10; color: "#16181A"; border.color: root.line }
                    onAccepted: allTextBtn.clicked()
                }
                Pill { id: allTextBtn; label: "Показать текст"; onClicked: if (allText.text) control.showAll("text", allText.text) }
            }
        }

        // ---------- Сборщики ----------
        Flow {
            Layout.fillWidth: true
            spacing: 10
            visible: root.collectors.length > 0
            Repeater {
                model: root.collectors
                Rectangle {
                    height: 30; radius: 15; color: root.panel; border.color: root.line
                    width: cl.implicitWidth + 30
                    Row {
                        id: cl; anchors.centerIn: parent; spacing: 8
                        Rectangle { width: 8; height: 8; radius: 4; color: root.lime; anchors.verticalCenter: parent.verticalCenter }
                        Text { color: root.ecru; font.pixelSize: 13
                               text: modelData.name + (modelData.kind === "finish" ? " · фотофиниш" : " · сектор")
                                     + " · экранов " + modelData.screens }
                    }
                }
            }
        }

        // ---------- экраны ----------
        ScrollView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            contentWidth: availableWidth
            Flow {
                width: parent.width
                spacing: 18
                Text {
                    visible: root.screens.length === 0
                    width: 700
                    color: root.muted; font.pixelSize: 16; wrapMode: Text.WordWrap
                    text: "Экранов пока нет. Запустите на ноутбуке экрана «Экран.bat» — он появится здесь сам "
                          + "через пару секунд. Если сеть не пропускает автопоиск, введите IP экрана сверху."
                }
                // модель — число экранов, а не сам список: при каждом обновлении состояния
                // карточки и предпросмотр не пересоздаются, анимации не перезапускаются
                Repeater {
                    model: root.screens.length
                    Rectangle {
                        id: card
                        readonly property var s: root.screens[index] || ({})
                        width: 452; height: col.implicitHeight + 32
                        radius: 16; color: root.panel
                        border.color: s.online ? root.line : "#4A2A26"
                        ColumnLayout {
                            id: col
                            x: 16; y: 16; width: parent.width - 32
                            spacing: 12
                            // предпросмотр
                            Rectangle {
                                Layout.preferredWidth: 420; Layout.preferredHeight: 210
                                radius: 8; color: "#000000"; clip: true
                                Scr.Main {
                                    anchors.fill: parent
                                    objectName: "preview"
                                    interactive: false
                                    view: card.s.view
                                }
                                Rectangle {
                                    visible: !card.s.online
                                    anchors.fill: parent; color: "#B0000000"
                                    Text { anchors.centerIn: parent; text: "НЕТ СВЯЗИ"; color: root.red
                                           font.family: root.head; font.pixelSize: 24 }
                                }
                            }
                            RowLayout {
                                Layout.fillWidth: true
                                Rectangle { width: 10; height: 10; radius: 5
                                            color: card.s.online ? (card.s.connected ? root.lime : "#FFB21A") : root.red }
                                Text { text: card.s.name; color: root.ecru; font.family: root.head; font.pixelSize: 20
                                       Layout.fillWidth: true; elide: Text.ElideRight }
                                Text { text: card.s.addr; color: root.muted; font.pixelSize: 12 }
                            }
                            RowLayout {
                                Layout.fillWidth: true
                                Text { text: "Сборщик:"; color: root.muted; font.pixelSize: 13 }
                                ComboBox {
                                    id: colBox
                                    Layout.fillWidth: true
                                    model: root.collectors.map(function(c) { return c.name + "  (" + c.url.replace("ws://", "") + ")" })
                                    displayText: card.s.connected ? ((card.s.node || "?") + "  (" + card.s.collector.replace("ws://", "") + ")")
                                                                  : ("нет связи: " + card.s.collector.replace("ws://", ""))
                                    onActivated: function(i) { control.setCollector(card.s.addr, root.collectors[i].url) }
                                    background: Rectangle { radius: 10; color: "#16181A"; border.color: root.line }
                                    contentItem: Text { leftPadding: 12; text: colBox.displayText; color: root.ecru
                                                        font.pixelSize: 13; verticalAlignment: Text.AlignVCenter
                                                        elide: Text.ElideRight }
                                }
                            }
                            Flow {
                                Layout.fillWidth: true
                                spacing: 8
                                Repeater {
                                    model: root.widgets
                                    Pill {
                                        label: modelData[1]
                                        active: modelData[0] === "live" ? card.s.override === "" : card.s.override === modelData[0]
                                        onClicked: control.show(card.s.addr, modelData[0], "")
                                    }
                                }
                            }
                            RowLayout {
                                Layout.fillWidth: true
                                TextField {
                                    id: txt
                                    Layout.fillWidth: true
                                    placeholderText: "Текст на этот экран"
                                    color: root.ecru; placeholderTextColor: root.muted
                                    background: Rectangle { radius: 10; color: "#16181A"; border.color: root.line }
                                    onAccepted: txtBtn.clicked()
                                }
                                Pill { id: txtBtn; label: "Текст"; active: card.s.override === "text"
                                       onClicked: if (txt.text) control.show(card.s.addr, "text", txt.text) }
                            }
                        }
                    }
                }
            }
        }
    }
}
