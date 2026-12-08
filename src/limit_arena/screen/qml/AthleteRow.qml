import QtQuick

// Место (лаймовый квадрат) · флаг · фамилия (влезает всегда) · справа номер попытки (серый квадрат).
Item {
    id: r
    property var theme
    property string place: ""
    property string surname: ""
    property string flag: ""
    property string flagLabel: ""
    property string attempt: ""
    property bool lane: false              // стартовый: дорожка в белой рамке
    property bool keepBadge: false         // списки: колонка места держится, даже если места нет
    property string rightText: ""            // результат / статус справа (списки бега)
    property color rightColor: theme.accent
    property real fs: 34
    property real box: 36
    readonly property real u: theme.u
    height: 40 * u

    Row {
        id: left
        anchors.verticalCenter: parent.verticalCenter
        spacing: 5 * r.u
        Rectangle {
            visible: r.place !== ""
            anchors.verticalCenter: parent.verticalCenter
            width: r.box * r.u; height: width
            // 1–3 — круги цветов пьедестала (как на Топ-3), дальше лаймовые квадраты
            readonly property bool podium: !r.lane && ["1", "2", "3"].indexOf(r.place) >= 0
            color: r.lane ? "transparent" : (podium ? ({ "1": "#F2C230", "2": "#D3D8DF", "3": "#D98A45" })[r.place] : r.theme.accent)
            radius: podium ? width / 2 : 0
            border.width: r.lane ? 3 * r.u : 0
            border.color: r.theme.text
            Text {
                anchors.centerIn: parent
                text: r.place
                color: r.lane ? r.theme.text : "#000000"
                font.family: r.theme.font
                font.pixelSize: r.box * r.u * (r.place.length >= 2 ? 0.6 : 0.8)
            }
        }
        Item {      // место пустое (статус) — держим колонку, чтобы фамилии стояли ровно
            visible: r.place === "" && (r.rightText !== "" || r.keepBadge)
            width: r.box * r.u; height: 1
        }
        FlagBox { theme: r.theme; key: r.flag; label: r.flagLabel; h: (r.box - 8) * r.u
                  anchors.verticalCenter: parent.verticalCenter }
        FitText {
            anchors.verticalCenter: parent.verticalCenter
            text: r.surname
            family: r.theme.font
            size: r.fs * r.u
            maxWidth: Math.max(10, r.width - left.x - (left.children[0].visible || left.children[1].visible ? (r.box + 5) * r.u : 0)
                                  - (left.children[2].visible ? left.children[2].width + 5 * r.u : 0)
                                  - (att.visible ? att.width + 6 * r.u : 0)
                                  - (rt.visible ? rt.width + 10 * r.u : 0))
        }
    }
    Rectangle {
        id: att
        visible: r.attempt !== "" && r.attempt !== "0"
        anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
        width: 36 * r.u; height: width
        color: r.theme.grey
        Text { anchors.centerIn: parent; text: r.attempt; color: r.theme.text
               font.family: r.theme.font; font.pixelSize: 29 * r.u }
    }
    Text {
        id: rt
        visible: r.rightText !== ""
        anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
        text: r.rightText
        color: r.rightColor
        font.family: r.theme.font
        font.pixelSize: 32 * r.u
    }
}
