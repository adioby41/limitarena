import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import "../../screen/qml" as Scr

// Контроллер LIMIT Арена: все экраны в сети, живой предпросмотр каждого (тот же QML, что на табло)
// и команды поверх live: Победитель, Топ-3, Логотип, Пусто, Текст, Медиа; «Live» — вернуть результаты.
// Группы экранов, свои названия, картинки/видео и расписание вывода.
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
    readonly property var groups: (control && control.groups) || []
    readonly property var mediaFiles: (control && control.media) || []
    readonly property var catalog: (control && control.catalog) || []
    readonly property var recs: (control && control.recs) || []
    // размер карточек экранов (кнопки − / +): 5 и больше экранов помещаются на одном окне
    property real zoom: (control && control.uiZoom) || 1.0
    readonly property real cardMin: 360 * zoom
    function setZoom(z) { zoom = Math.max(0.5, Math.min(1.6, Math.round(z * 10) / 10)); if (control) control.uiZoom = zoom }
    // куда отправлять рекомендации: [подпись, цель]; по умолчанию — большой экран, если он есть
    readonly property var recTargets: {
        var out = [["Все экраны", "group:"]];
        for (var i = 0; i < groups.length; i++) out.push(["Группа: " + groups[i], "group:" + groups[i]]);
        for (var j = 0; j < screens.length; j++) out.push([screens[j].name + (screens[j].layout === "big" ? " (большой)" : ""), screens[j].addr]);
        return out;
    }
    property string recTarget: ""
    // рекомендации — на группу «Большой экран» (большие экраны попадают в неё сами)
    readonly property string recTargetEff: recTarget !== "" ? recTarget : "group:@big"
    readonly property var images: mediaFiles.filter(function(n) { return !/\.(mp4|mov|m4v|webm|avi|mkv|wmv)$/i.test(n) })
    readonly property var widgets: [["live", "Live"], ["winner", "Победитель"], ["top3", "Топ-3"],
                                    ["logo", "Логотип"], ["blank", "Пусто"]]
    readonly property var schedWidgets: [["live", "Live"], ["logo", "Логотип"], ["blank", "Пусто"], ["text", "Текст"],
                                         ["media", "Картинка / видео"], ["winner", "Победитель"], ["top3", "Топ-3"]]
    property string group: ""            // выбранная группа; "" — все экраны
    // что показано на экране одним словом: live | winner | top3 | logo | blank | text | media | logos | item
    function shownKey(s) {
        var o = s.override || "";
        if (o === "" && (s.origin === "queue" || s.origin === "main")) return "program";
        if (o === "") return "live";
        if (o === "item") return (s.view && s.view.mode === "slider") ? "logos" : "item";
        return o;
    }
    // одинаково на всех экранах группы (на связи) — эта кнопка горит, пока кто-то не переключится
    // вид группы: all — все экраны; big — «Большой экран»; small — «Маленький экран» и свои группы
    readonly property string gkind: group === "" ? "all" : (group === "@big" ? "big" : "small")
    // "@big" / "@small" — тип экрана (⚙ на карточке), остальное — созданные группы
    function gname(g) { return g === "" ? "все экраны" : (g === "@big" ? "Большой экран" : (g === "@small" ? "Маленький экран" : g)) }
    // худшее состояние портала среди Сборщиков с ключом: red > yellow > green
    readonly property string portalLevel: {
        var lv = "";
        for (var i = 0; i < collectors.length; i++) {
            var p = collectors[i].portal || {};
            if (p.level === "red") return "red";
            if (p.level === "yellow") lv = "yellow";
            else if (p.level === "green" && lv === "") lv = "green";
        }
        return lv;
    }
    function online(g) { return screens.filter(function(s) { return s.online && root.inG(s, g) }).length }
    function inG(s, g) { return g === "" || (g === "@big" || g === "@small" ? "@" + s.size === g : s.group === g) }
    readonly property string groupShown: {
        var keys = screens.filter(function(s) { return s.online && root.inG(s, group) })
                          .map(shownKey);
        if (!keys.length) return "";
        for (var i = 1; i < keys.length; i++) if (keys[i] !== keys[0]) return "";
        return keys[0];
    }
    readonly property int shown: screens.filter(function(s) { return root.inG(s, root.group) }).length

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
    component DarkCombo: ComboBox {
        id: dc
        background: Rectangle { radius: 10; color: "#16181A"; border.color: root.line }
        contentItem: Text { leftPadding: 12; text: dc.displayText; color: root.ecru
                            font.pixelSize: 13; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight }
    }
    component Field: TextField {
        color: root.ecru; placeholderTextColor: root.muted
        selectByMouse: true
        background: Rectangle { radius: 10; color: "#16181A"; border.color: parent.activeFocus ? root.lime : root.line }
    }

    // ---------- выбор картинки / видео ----------
    // target: адрес экрана или "group:<имя>" ("group:" — все экраны)
    FileDialog {
        id: fileDlg
        title: "Картинка или видео для экранов"
        nameFilters: ["Картинки и видео (*.png *.jpg *.jpeg *.bmp *.gif *.webp *.mp4 *.mov *.m4v *.webm *.avi *.mkv *.wmv)"]
        onAccepted: {
            var n = control.addMedia(selectedFile.toString());
            if (n && mediaPop.target !== "") mediaPop.send(n);
        }
    }
    Popup {
        id: mediaPop
        objectName: "mediaPop"
        property string target: ""
        property string title: ""
        function openFor(t, title) { target = t; mediaPop.title = title; open() }
        function send(name) {
            if (target.indexOf("group:") === 0) control.mediaGroup(target.substring(6), name);
            else control.sendMedia(target, name);
            close();
        }
        anchors.centerIn: Overlay.overlay
        width: 520; height: Math.min(560, 150 + root.mediaFiles.length * 44)
        modal: true; padding: 20
        background: Rectangle { radius: 16; color: root.panel; border.color: root.line }
        ColumnLayout {
            anchors.fill: parent; spacing: 10
            Text { text: "КАРТИНКА / ВИДЕО · " + mediaPop.title; color: root.ecru; font.family: root.head; font.pixelSize: 18 }
            Text { visible: root.mediaFiles.length === 0; color: root.muted; font.pixelSize: 13; wrapMode: Text.WordWrap
                   Layout.fillWidth: true
                   text: "Файлов пока нет. Нажмите «Добавить файл…» — он скопируется в папку media Контроллера, экран скачает его сам." }
            ListView {
                Layout.fillWidth: true; Layout.fillHeight: true
                clip: true; spacing: 6
                model: root.mediaFiles
                delegate: Rectangle {
                    width: ListView.view.width; height: 38; radius: 10
                    color: mm.containsMouse ? "#2A2E32" : "#24282C"
                    Text { anchors.verticalCenter: parent.verticalCenter; x: 14; width: parent.width - 28
                           text: modelData; color: root.ecru; font.pixelSize: 14; elide: Text.ElideMiddle }
                    MouseArea { id: mm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                onClicked: mediaPop.send(modelData) }
                }
            }
            RowLayout {
                Pill { label: "Добавить файл"; onClicked: fileDlg.open() }
                Item { Layout.fillWidth: true }
                Pill { label: "Закрыть"; onClicked: mediaPop.close() }
            }
        }
    }

    Popup {
        id: portalPop
        objectName: "portalPop"
        anchors.centerIn: Overlay.overlay
        width: Math.min(root.width - 40, 640); modal: true; padding: 20
        background: Rectangle { radius: 16; color: root.panel; border.color: root.line }
        ColumnLayout {
            anchors.fill: parent; spacing: 12
            Text { text: "ПОРТАЛ БФЛА · КЛЮЧ СОРЕВНОВАНИЯ"; color: root.ecru; font.family: root.head; font.pixelSize: 18 }
            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: root.muted; font.pixelSize: 12
                   text: "Ключ берётся на портале: настройки соревнования → «Ключ для Сборщика». Введите его один раз здесь — "
                         + "Контроллер сам передаст его всем Сборщикам в сети (и тем, что включатся позже)." }
            Text { color: root.ecru; font.pixelSize: 13
                   text: "Сейчас: " + ((control && control.portalKey) ? control.portalKey : "ключа нет") }
            RowLayout {
                Layout.fillWidth: true
                Field { id: portalIn; Layout.fillWidth: true; placeholderText: "BFLA-…"; echoMode: TextInput.Password
                        onAccepted: portalSave.clicked() }
                Pill { id: portalSave; label: "Сохранить и раздать"; active: true
                       onClicked: { portalOk.text = ""; portalErr.text = control.setPortalKey(portalIn.text)
                                    if (!portalErr.text) { portalIn.text = ""; portalOk.text = control.portalKeyNote() } } }
            }
            Text { id: portalErr; color: root.red; font.pixelSize: 13; visible: text !== "" }
            Text { id: portalOk; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: root.lime; font.pixelSize: 13; visible: text !== "" }
            Text { text: "СБОРЩИКИ"; color: root.muted; font.family: root.head; font.pixelSize: 14 }
            Repeater {
                model: root.collectors
                RowLayout {
                    Layout.fillWidth: true
                    readonly property var p: modelData.portal || {}
                    Rectangle { width: 10; height: 10; radius: 5
                                color: ({ "green": "#3CCB5A", "yellow": "#F2C230", "red": root.red })[p.level] || root.muted }
                    Text { text: modelData.name; color: root.ecru; font.pixelSize: 13; Layout.preferredWidth: 160; elide: Text.ElideRight }
                    Text { Layout.fillWidth: true; color: root.muted; font.pixelSize: 13; elide: Text.ElideRight
                           text: p.text || "старая версия Сборщика — обновите" }
                }
            }
            Text { visible: root.collectors.length === 0; color: root.muted; font.pixelSize: 13; text: "Сборщиков в сети пока нет." }
            RowLayout {
                Item { Layout.fillWidth: true }
                Pill { label: "Закрыть"; onClicked: portalPop.close() }
            }
        }
    }

    // при открытии: «Сейчас введён ключ соревнования …» — ОК (раздать) или ввести другой
    Popup {
        id: portalAskPop
        objectName: "portalAskPop"
        anchors.centerIn: Overlay.overlay
        width: Math.min(root.width - 40, 560); modal: true; padding: 22
        closePolicy: Popup.NoAutoClose
        visible: !!control && control.portalAsk && !(control.locked)
        background: Rectangle { radius: 16; color: root.panel; border.color: root.line }
        ColumnLayout {
            anchors.fill: parent; spacing: 12
            Text { text: "ПОРТАЛ БФЛА · КЛЮЧ СОРЕВНОВАНИЯ"; color: root.ecru; font.family: root.head; font.pixelSize: 18 }
            Text { color: root.muted; font.pixelSize: 13; text: "Сейчас введён ключ соревнования:" }
            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: root.lime; font.pixelSize: 22
                   text: control ? control.portalAskText : "" }
            Text { color: root.muted; font.pixelSize: 13; text: "Ключ: " + (control ? control.portalKey : "") }
            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: root.red; font.pixelSize: 13
                   visible: text !== ""; text: control ? control.portalAskNote : "" }
            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: root.muted; font.pixelSize: 12
                   text: "Пока не нажмёте «ОК», Сборщики не отправляют данные на портал и не берут стартовые — "
                         + "всё копится и уйдёт после подтверждения." }
            RowLayout {
                Layout.fillWidth: true
                Pill { label: "Ввести другой ключ"
                       onClicked: { portalIn.text = ""; portalErr.text = ""; portalOk.text = ""; portalPop.open() } }
                Item { Layout.fillWidth: true }
                Pill { label: "ОК — работаем с ним"; active: true; onClicked: control.confirmPortal() }
            }
        }
    }

    Popup {
        id: heatsPop
        property string url: ""
        property string name: ""
        property var list: []
        property var ask: null
        anchors.centerIn: Overlay.overlay
        width: Math.min(root.width - 40, 640); height: Math.min(root.height - 60, 620); modal: true; padding: 20
        background: Rectangle { radius: 16; color: root.panel; border.color: root.line }
        ColumnLayout {
            anchors.fill: parent; spacing: 10
            Text { text: "ЗАБЕГИ С РЕЗУЛЬТАТАМИ · " + heatsPop.name; color: root.ecru; font.family: root.head; font.pixelSize: 18 }
            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: root.muted; font.pixelSize: 12
                   text: "Судья тестово запустил забег и закрыл его в FinishLynx, а результаты остались здесь — очистите забег. "
                         + "Стартовый протокол остаётся; новые результаты придут из Lynx как обычно." }
            ListView {
                Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 6
                model: heatsPop.list
                delegate: RowLayout {
                    width: ListView.view.width; spacing: 8
                    Text { Layout.fillWidth: true; color: root.ecru; font.pixelSize: 14; elide: Text.ElideRight
                           text: modelData.name + " · вид " + modelData.event_no + " · раунд " + modelData.round + " · забег " + modelData.heat }
                    Pill { label: "Очистить"; danger: true; onClicked: { heatsPop.ask = modelData; clearAsk.open() } }
                }
            }
            Text { visible: heatsPop.list.length === 0; color: root.muted; font.pixelSize: 13; text: "Забегов с результатами нет." }
            RowLayout { Item { Layout.fillWidth: true } Pill { label: "Закрыть"; onClicked: heatsPop.close() } }
        }
    }
    Popup {
        id: clearAsk
        anchors.centerIn: Overlay.overlay
        width: 460; modal: true; padding: 20
        background: Rectangle { radius: 16; color: root.panel; border.color: root.red }
        ColumnLayout {
            anchors.fill: parent; spacing: 12
            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: root.ecru; font.pixelSize: 15
                   text: heatsPop.ask ? "Очистить результаты: " + heatsPop.ask.name + ", забег " + heatsPop.ask.heat + "?" : "" }
            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: root.muted; font.pixelSize: 12
                   text: "Экраны сразу перестанут их показывать. Запись Lynx (raw) остаётся — данные можно восстановить." }
            RowLayout {
                Item { Layout.fillWidth: true }
                Pill { label: "Отмена"; onClicked: clearAsk.close() }
                Pill { label: "Очистить"; danger: true
                       onClicked: { var a = heatsPop.ask;
                                    control.clearHeat(heatsPop.url, String(a.event_no), String(a.round), String(a.heat));
                                    heatsPop.list = heatsPop.list.filter(function(x) { return x !== a });
                                    clearAsk.close() } }
            }
        }
    }

    // ---------- «План»: Таблицы · Программа · Расписание · Текст — одно окно с вкладками ----------
    property var plan: ({ target: "", title: "", prog: null, sched: [] })
    function startPlan(tab, t, title, prog, sched) {
        plan = { target: t, title: title, prog: prog || null, sched: sched || [] };
        openPlan(tab);
    }
    function openPlan(tab) {
        if (tab === "tables" || tab === "program") progPop.openFor(plan.target, plan.title, plan.prog, plan.sched);
        else if (tab === "schedule") schedPop.openFor(plan.target, plan.title, plan.sched);
        else if (tab === "text") planText.openFor(plan.target, plan.title);
    }
    component PlanTabs: Row {
        id: pt
        property string cur: ""
        property var host
        spacing: 8
        Repeater {
            model: [["tables", "Таблицы"], ["program", "Программа"], ["schedule", "Расписание"], ["text", "Текст"]]
            Pill { label: modelData[1]; active: pt.cur === modelData[0]
                   onClicked: if (pt.cur !== modelData[0]) { pt.host.close(); root.openPlan(modelData[0]) } }
        }
    }
    Popup {
        id: planText
        property string target: ""
        property string title: ""
        function openFor(t, ttl) { target = t; title = ttl; planTxt.text = ""; open(); planTxt.forceActiveFocus() }
        anchors.centerIn: Overlay.overlay
        width: 760; modal: true; padding: 20
        background: Rectangle { radius: 16; color: root.panel; border.color: root.line }
        ColumnLayout {
            anchors.fill: parent; spacing: 12
            PlanTabs { cur: "text"; host: planText }
            Text { text: "ТЕКСТ · " + planText.title; color: root.ecru; font.family: root.head; font.pixelSize: 18 }
            Field { id: planTxt; Layout.fillWidth: true; placeholderText: "Текст на экран"; onAccepted: planTxtBtn.clicked() }
            RowLayout {
                Item { Layout.fillWidth: true }
                Pill { label: "Отмена"; onClicked: planText.close() }
                Pill { id: planTxtBtn; label: "Показать"; active: true
                       onClicked: {
                           if (!planTxt.text) return;
                           if (planText.target.indexOf("group:") === 0) root.guard(planText.target.substring(6), "text", planTxt.text);
                           else control.show(planText.target, "text", planTxt.text);
                           planText.close();
                       } }
            }
        }
    }

    // ---------- расписание вывода ----------
    ListModel { id: schedModel }
    Popup {
        id: schedPop
        objectName: "schedPop"
        property string target: ""
        property string title: ""
        function openFor(t, title, items) {
            target = t; schedPop.title = title; schedModel.clear();
            for (var i = 0; i < (items || []).length; i++)
                schedModel.append({ at: items[i].at, widget: items[i].widget, text: items[i].text || "", name: items[i].name || "" });
            if (schedModel.count === 0) schedModel.append({ at: "", widget: "logo", text: "", name: "" });
            open();
        }
        function save() {
            var items = [];
            for (var i = 0; i < schedModel.count; i++) {
                var r = schedModel.get(i);
                if (r.at) items.push({ at: r.at, widget: r.widget, text: r.text, name: r.name });
            }
            var js = JSON.stringify(items);
            if (target.indexOf("group:") === 0) control.scheduleGroup(target.substring(6), js);
            else control.setSchedule(target, js);
            close();
        }
        anchors.centerIn: Overlay.overlay
        width: 760; height: Math.min(680, 250 + schedModel.count * 50)
        modal: true; padding: 20
        background: Rectangle { radius: 16; color: root.panel; border.color: root.line }
        ColumnLayout {
            anchors.fill: parent; spacing: 10
            PlanTabs { cur: "schedule"; host: schedPop }
            Text { text: "РАСПИСАНИЕ · " + schedPop.title; color: root.ecru; font.family: root.head; font.pixelSize: 18 }
            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: root.muted; font.pixelSize: 12
                   text: "В указанное время экран сам переключится. Идёт забег или попытка — переключится сразу после. "
                         + "Расписание хранится на самом экране и работает без Контроллера. Пустое время — строка не сохраняется." }
            ListView {
                Layout.fillWidth: true; Layout.fillHeight: true
                clip: true; spacing: 8
                model: schedModel
                delegate: RowLayout {
                    id: sr
                    // свои копии полей строки: у ComboBox своё свойство model, оно перекрыло бы модель расписания
                    readonly property int ri: index
                    readonly property string ra: model.at
                    readonly property string rw: model.widget
                    readonly property string rt: model.text
                    readonly property string rn: model.name
                    width: ListView.view.width; spacing: 8
                    Field {
                        Layout.preferredWidth: 90
                        placeholderText: "ЧЧ:ММ"; text: sr.ra
                        maximumLength: 5
                        onTextEdited: schedModel.setProperty(sr.ri, "at", text)
                    }
                    DarkCombo {
                        id: wbox
                        Layout.preferredWidth: 190
                        model: root.schedWidgets.map(function(w) { return w[1] })
                        currentIndex: Math.max(0, root.schedWidgets.findIndex(function(w) { return w[0] === sr.rw }))
                        onActivated: function(i) { schedModel.setProperty(sr.ri, "widget", root.schedWidgets[i][0]) }
                    }
                    Field {
                        visible: sr.rw === "text"
                        Layout.fillWidth: true
                        placeholderText: "Текст на экран"; text: sr.rt
                        onTextEdited: schedModel.setProperty(sr.ri, "text", text)
                    }
                    DarkCombo {
                        visible: sr.rw === "media"
                        Layout.fillWidth: true
                        model: root.mediaFiles
                        displayText: sr.rn || (root.mediaFiles.length ? "выберите файл" : "нет файлов — добавьте в «Медиа»")
                        onActivated: function(i) { schedModel.setProperty(sr.ri, "name", root.mediaFiles[i]) }
                    }
                    Item { visible: sr.rw !== "text" && sr.rw !== "media"; Layout.fillWidth: true }
                    Pill { label: "✕"; danger: true; onClicked: schedModel.remove(sr.ri) }
                }
            }
            RowLayout {
                Pill { label: "+ Строка"; onClicked: schedModel.append({ at: "", widget: "logo", text: "", name: "" }) }
                Pill { label: "Очистить"; danger: true; onClicked: schedModel.clear() }
                Item { Layout.fillWidth: true }
                Pill { label: "Отмена"; onClicked: schedPop.close() }
                Pill { label: "Сохранить"; active: true; onClicked: schedPop.save() }
            }
        }
    }



    // ---------- защита от случайного нажатия: на экранах идёт вид ----------
    // Команда на группу («Все экраны»), а где-то идёт забег или попытка — сначала спросить.
    function guard(group, widget, text) {
        if (widget === "live") { control.showGroup(group, widget, text); return; }
        var b = control.busyIn(group);
        if (!b.length) { run(group, widget, text, false); return; }
        busyPop.group = group; busyPop.widget = widget; busyPop.text = text; busyPop.list = b;
        busyPop.open();
    }
    function run(group, widget, text, skip) {
        if (widget === "logos") control.showLogosEx("group:" + group, skip);
        else control.showGroupEx(group, widget, text, skip);
    }
    Popup {
        id: busyPop
        objectName: "busyPop"
        property string group: ""
        property string widget: ""
        property string text: ""
        property var list: []
        anchors.centerIn: Overlay.overlay
        width: 560; modal: true; padding: 22
        background: Rectangle { radius: 16; color: root.panel; border.color: root.red; border.width: 2 }
        ColumnLayout {
            anchors.fill: parent; spacing: 12
            Text { text: "ИДЁТ ВИД — ПЕРЕБИТЬ?"; color: root.red; font.family: root.head; font.pixelSize: 20 }
            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: root.ecru; font.pixelSize: 14
                   text: "Команда на " + (busyPop.group ? "группу «" + busyPop.group + "»" : "все экраны")
                         + ", но на этих экранах сейчас идёт соревнование:" }
            Repeater {
                model: busyPop.list
                Text { text: "•  " + modelData.name + (modelData.now ? " — " + modelData.now : ""); color: root.ecru
                       font.pixelSize: 14; Layout.fillWidth: true; elide: Text.ElideRight }
            }
            RowLayout {
                spacing: 8
                Pill { label: "Отмена"; onClicked: busyPop.close() }
                Item { Layout.fillWidth: true }
                Pill { label: "Только свободным"; active: true
                       onClicked: { root.run(busyPop.group, busyPop.widget, busyPop.text, true); busyPop.close() } }
                Pill { label: "Всем, подтверждаю"; danger: true
                       onClicked: { root.run(busyPop.group, busyPop.widget, busyPop.text, false); busyPop.close() } }
            }
        }
    }

    Popup {
        id: repPop
        property string url: ""
        anchors.centerIn: Overlay.overlay
        width: 560; modal: true; padding: 20
        background: Rectangle { radius: 16; color: root.panel; border.color: root.line }
        ColumnLayout {
            anchors.fill: parent; spacing: 12
            Text { text: "ОТЧЁТ О СОРЕВНОВАНИИ"; color: root.ecru; font.family: root.head; font.pixelSize: 18 }
            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: repPop.url ? root.ecru : root.red; font.pixelSize: 13
                   text: repPop.url ? "Готово: " + decodeURIComponent(repPop.url.replace("file:///", "").replace("file://", ""))
                                    : "Нет Сборщиков на связи — отчёт собирается из их журналов. Включите Сборщики и повторите." }
            RowLayout {
                Item { Layout.fillWidth: true }
                Pill { label: "Закрыть"; onClicked: repPop.close() }
                Pill { visible: repPop.url !== ""; label: "Открыть PDF"; active: true
                       onClicked: { Qt.openUrlExternally(repPop.url); repPop.close() } }
            }
        }
    }

    // ---------- справка о спортсменах (представление) ----------
    FileDialog {
        id: athDlg
        title: "Спортсмены: athletes.zip с портала или athletes.csv"
        nameFilters: ["Выгрузка с портала или таблица (*.zip *.csv)"]
        onAccepted: athPop.text = control.importAthletes(selectedFile.toString())
    }
    Popup {
        id: athPop
        objectName: "athPop"
        property string text: ""
        anchors.centerIn: Overlay.overlay
        width: 560; modal: true; padding: 20
        background: Rectangle { radius: 16; color: root.panel; border.color: root.line }
        ColumnLayout {
            anchors.fill: parent; spacing: 12
            Text { text: "СПОРТСМЕНЫ ДЛЯ ПРЕДСТАВЛЕНИЯ"; color: root.ecru; font.family: root.head; font.pixelSize: 18 }
            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: root.ecru; font.pixelSize: 13; text: athPop.text }
            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: root.muted; font.pixelSize: 12
                   text: "На портале: Старт → «Спортсмены для Арены (zip)». Номера, PB и SB по видам и фото подхватятся сами." }
            RowLayout {
                Item { Layout.fillWidth: true }
                Pill { label: "Закрыть"; onClicked: athPop.close() }
                Pill { label: "Загрузить файл"; active: true; onClicked: athDlg.open() }
            }
        }
    }

    // ---------- QR-код пульта ----------
    Popup {
        id: qrPop
        anchors.centerIn: Overlay.overlay
        width: 420; modal: true; padding: 22
        background: Rectangle { radius: 16; color: root.panel; border.color: root.line }
        ColumnLayout {
            anchors.fill: parent; spacing: 12
            Text { text: "ПУЛЬТ НА ТЕЛЕФОНЕ"; color: root.ecru; font.family: root.head; font.pixelSize: 20 }
            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: root.muted; font.pixelSize: 13
                   text: "Наведите камеру телефона на код — откроется пульт, код входа уже внутри. Телефон должен быть в той же сети (Wi-Fi), что и этот ноутбук." }
            Image {
                Layout.alignment: Qt.AlignHCenter
                Layout.preferredWidth: 320; Layout.preferredHeight: 320
                source: (control && control.remote) ? control.remote.qr : ""
                fillMode: Image.PreserveAspectFit; smooth: false
            }
            Text { Layout.alignment: Qt.AlignHCenter; color: root.ecru; font.pixelSize: 14
                   text: (control && control.remote) ? control.remote.url + "   код " + control.remote.code : "" }
            Pill { Layout.alignment: Qt.AlignRight; label: "Закрыть"; onClicked: qrPop.close() }
        }
    }

    // ---------- мероприятия ----------
    Popup {
        id: profNew
        anchors.centerIn: Overlay.overlay
        width: 520; modal: true; padding: 20
        background: Rectangle { radius: 16; color: root.panel; border.color: root.line }
        ColumnLayout {
            anchors.fill: parent; spacing: 12
            Text { text: "НОВОЕ МЕРОПРИЯТИЕ"; color: root.ecru; font.family: root.head; font.pixelSize: 18 }
            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: root.muted; font.pixelSize: 13
                   text: "Например «Чемпионат РБ 2026 · Минск». Одна база на все дни соревнований: забеги вчера, финал сегодня — общая таблица и состав финала видят всё. Свои логотипы, программы и расписания экранов. Прошлые мероприятия остаются в списке." }
            Field { id: newProf; Layout.fillWidth: true; placeholderText: "Название мероприятия"; onAccepted: newOk.clicked() }
            RowLayout {
                Item { Layout.fillWidth: true }
                Pill { label: "Отмена"; onClicked: profNew.close() }
                Pill { id: newOk; label: "Создать и включить"; active: true
                       onClicked: if (newProf.text.trim()) { control.setProfile(newProf.text.trim()); profNew.close() } }
            }
        }
    }
    Popup {
        id: profAsk
        property string name: ""
        anchors.centerIn: Overlay.overlay
        width: 520; modal: true; padding: 20
        background: Rectangle { radius: 16; color: root.panel; border.color: root.line }
        ColumnLayout {
            anchors.fill: parent; spacing: 12
            Text { text: "ПЕРЕКЛЮЧИТЬ МЕРОПРИЯТИЕ?"; color: root.ecru; font.family: root.head; font.pixelSize: 18 }
            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: root.ecru; font.pixelSize: 14
                   text: "«" + (profAsk.name || "По дням (без мероприятия)") + "» — все Сборщики и экраны в сети переключатся на него. Данные текущего мероприятия сохранятся, к нему можно вернуться." }
            RowLayout {
                Item { Layout.fillWidth: true }
                Pill { label: "Отмена"; onClicked: profAsk.close() }
                Pill { label: "Переключить"; active: true; onClicked: { control.setProfile(profAsk.name); profAsk.close() } }
            }
        }
    }
    // ---------- программа экрана: основной экран + очередь; таблицы для большого экрана ----------
    ListModel { id: queueModel }      // строки плана: js (пункт JSON), title, sec, at (ЧЧ:ММ — по времени; пусто — по порядку)
    Popup {
        id: progPop
        objectName: "progPop"
        property string target: ""
        property string title: ""
        property bool now: false               // true — «Показать сейчас», false — «В очередь»
        property bool tablesOnly: false        // «Таблицы…»: только выбрать и сразу показать, без очереди
        property bool introMode: false         // «Представление…»: выбрать забег / вид — представить участников
        property string mainWhat: "live"
        property string mainName: ""
        property string mainText: ""
        property bool loop: false
        function titleFor(it) {
            var n = { "live": "Live", "logo": "Логотип", "blank": "Пусто", "slider": "Логотипы (слайдер)" };
            if (n[it.what]) return n[it.what];
            if (it.what === "text") return "Текст: " + (it.text || "");
            if (it.what === "media") return "Медиа: " + (it.name || "");
            return it.title || it.what;
        }
        function openTables(t, title) { openFor(t, title, null); tablesOnly = true; now = true; }
        function openIntro(t, title) { openTables(t, title); introMode = true; }
        // один план: строки без времени — очередь по порядку, со временем — расписание (работает и без Контроллера)
        function openFor(t, title, prog, sched) {
            target = t; progPop.title = title; now = false; tablesOnly = false; introMode = false;
            queueModel.clear();
            var p = prog || {};
            var q = p.queue || [];
            for (var i = 0; i < q.length; i++)
                queueModel.append({ js: JSON.stringify(q[i]), title: titleFor(q[i]), sec: q[i].sec ? String(q[i].sec) : "", at: "" });
            var sc = sched || [];
            for (var j = 0; j < sc.length; j++) {
                var e = sc[j];
                var it = e.widget === "item" ? (e.item || {}) : (e.widget === "media" ? { what: "media", name: e.name }
                         : (e.widget === "text" ? { what: "text", text: e.text } : { what: e.widget }));
                queueModel.append({ js: JSON.stringify(it), title: titleFor(it), sec: it.sec ? String(it.sec) : "", at: e.at });
            }
            var m = p.main || { what: "live" };
            mainWhat = m.what || "live"; mainName = m.name || ""; mainText = m.text || "";
            loop = !!p.loop;
            open();
        }
        function add(it) {
            if (introMode) { control.startIntro(target, JSON.stringify(it)); close(); return; }
            if (progPop.now) { control.showItem(target, JSON.stringify(it)); if (tablesOnly) close(); return; }
            queueModel.append({ js: JSON.stringify(it), title: titleFor(it), sec: "", at: "" });
        }
        function mainItem() {
            if (mainWhat === "slider") return { what: "slider", items: root.images, sec: 6 };
            if (mainWhat === "media") return { what: "media", name: mainName };
            if (mainWhat === "text") return { what: "text", text: mainText };
            return { what: mainWhat };
        }
        function save() {
            var q = [], sc = [];
            for (var i = 0; i < queueModel.count; i++) {
                var r = queueModel.get(i), it = JSON.parse(r.js);
                var sec = parseFloat(r.sec);
                if (sec > 0) it.sec = sec; else delete it.sec;
                var at = (r.at || "").trim().replace(".", ":");
                if (!at) { q.push(it); continue; }
                if (["live", "logo", "blank"].indexOf(it.what) >= 0) sc.push({ at: at, widget: it.what });
                else if (it.what === "media") sc.push({ at: at, widget: "media", name: it.name });
                else if (it.what === "text") sc.push({ at: at, widget: "text", text: it.text });
                else sc.push({ at: at, widget: "item", item: it });
            }
            control.setProgram(target, JSON.stringify(mainItem()), JSON.stringify(q), loop);
            if (target.indexOf("group:") === 0) control.scheduleGroup(target.substring(6), JSON.stringify(sc));
            else control.setSchedule(target, JSON.stringify(sc));
            close();
        }
        anchors.centerIn: Overlay.overlay
        width: Math.min(root.width - 60, 1240); height: Math.min(root.height - 60, 820)
        modal: true; padding: 20
        background: Rectangle { radius: 16; color: root.panel; border.color: root.line }
        // узкое окно — колонки друг под другом
        readonly property bool narrow: width < 1050
        GridLayout {
            anchors.fill: parent; columnSpacing: 20; rowSpacing: 14
            columns: progPop.narrow || progPop.tablesOnly ? 1 : 3
            // ---- что можно вывести ----
            ColumnLayout {
                Layout.fillWidth: true; Layout.fillHeight: true; Layout.preferredWidth: 3
                Layout.preferredHeight: 3
                clip: true
                spacing: 10
                Text { text: (progPop.introMode ? "ПРЕДСТАВЛЕНИЕ · " : (progPop.tablesOnly ? "ПОКАЗАТЬ СЕЙЧАС · " : "ПЛАН · ")) + progPop.title
                       color: root.ecru; font.family: root.head; font.pixelSize: 20 }
                Flow {
                    Layout.fillWidth: true
                    spacing: 8
                    Pill { visible: !progPop.tablesOnly; label: "+ В план"; active: !progPop.now; onClicked: progPop.now = false }
                    Pill { visible: !progPop.tablesOnly; label: "▶ Сейчас на экран"; active: progPop.now; onClicked: progPop.now = true }
                    Text { visible: !progPop.tablesOnly; color: root.muted; font.pixelSize: 12; height: 34; verticalAlignment: Text.AlignVCenter
                           text: progPop.now ? "нажатое сразу идёт на экран, до «Live»" : "нажатое добавляется в план справа" }
                    Text { visible: progPop.tablesOnly; color: root.muted; font.pixelSize: 13
                           text: progPop.introMode ? "Выберите забег или вид — сначала заставка, дальше спортсмены по кнопке «Следующий»."
                                                   : "Выберите — сразу на экран, до кнопки «Live». Очередь не меняется." }
                    Item { width: 12 }
                    Pill { visible: progPop.tablesOnly; label: "Закрыть"; onClicked: progPop.close() }
                }
                Flow {
                    visible: !progPop.introMode
                    Layout.fillWidth: true; spacing: 8
                    Pill { label: "Логотипы (слайдер)"; onClicked: if (root.images.length) progPop.add({ what: "slider", items: root.images, sec: 6 }) }
                    Pill { label: "Логотип"; onClicked: progPop.add({ what: "logo" }) }
                    Pill { label: "Пусто"; onClicked: progPop.add({ what: "blank" }) }
                    DarkCombo {
                        width: 220
                        model: root.mediaFiles
                        displayText: "Картинка / видео…"
                        onActivated: function(i) { progPop.add({ what: "media", name: root.mediaFiles[i] }) }
                    }
                    Field { id: qText; width: 220; placeholderText: "Текст"; onAccepted: qTextBtn.clicked() }
                    Pill { id: qTextBtn; label: "+ Текст"; onClicked: if (qText.text) { progPop.add({ what: "text", text: qText.text }); qText.text = "" } }
                }
                Text { visible: root.catalog.length === 0; color: root.muted; font.pixelSize: 13; wrapMode: Text.WordWrap
                       Layout.fillWidth: true
                       text: "Сборщиков с данными пока нет. Таблицы забегов и итоги секторов появятся здесь, когда Сборщики в сети получат данные из Lynx." }
                ScrollView {
                    Layout.fillWidth: true; Layout.fillHeight: true; clip: true
                    contentWidth: availableWidth
                    Column {
                        width: parent.width; spacing: 14
                        Repeater {
                            model: root.catalog
                            Column {
                                id: colCat
                                width: parent.width; spacing: 6
                                readonly property var c: modelData
                                Text { text: (c.kind === "finish" ? "ФОТОФИНИШ · " : "СЕКТОР · ") + c.name
                                       color: root.lime; font.family: root.head; font.pixelSize: 16 }
                                Repeater {
                                    model: colCat.c.events
                                    Rectangle {
                                        width: colCat.width; height: evFlow.implicitHeight + 16; radius: 10; color: "#16181A"
                                        readonly property var e: modelData
                                        readonly property string ttl: e.name + (colCat.c.kind === "finish"
                                                                              ? (e.round === "3" ? " · финал" : (e.round === "2" ? " · полуфинал" : " · забеги")) : "")
                                        Flow {
                                            id: evFlow
                                            x: 10; y: 8; width: parent.width - 20; spacing: 6
                                            Text { text: parent.parent.ttl; color: root.ecru; font.pixelSize: 14; height: 30
                                                   verticalAlignment: Text.AlignVCenter; rightPadding: 8 }
                                            Repeater {
                                                model: colCat.c.kind === "finish" ? parent.parent.e.heats : []
                                                Pill { height: 30; label: "Забег " + modelData
                                                       onClicked: progPop.add({ what: "heat", src: colCat.c.url, event_no: evFlow.parent.e.event_no,
                                                                                round: evFlow.parent.e.round, heat: modelData,
                                                                                title: evFlow.parent.ttl + " · забег " + modelData }) }
                                            }
                                            Pill { visible: colCat.c.kind === "finish" && parent.parent.e.heats.length > 1 && !progPop.introMode; height: 30; label: "Общая таблица"
                                                   onClicked: progPop.add({ what: "summary", src: colCat.c.url, event_no: evFlow.parent.e.event_no,
                                                                            round: evFlow.parent.e.round, title: evFlow.parent.ttl + " · общая таблица" }) }
                                            Pill { visible: colCat.c.kind !== "finish"; height: 30; label: progPop.introMode ? "Участники" : "Итоги"
                                                   onClicked: progPop.add({ what: "field", src: colCat.c.url, event_no: evFlow.parent.e.event_no,
                                                                            round: evFlow.parent.e.round, title: evFlow.parent.e.name + " · итоги" }) }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
            Rectangle { visible: !progPop.tablesOnly && !progPop.narrow; Layout.fillHeight: true; width: 1; color: root.line }
            // ---- основной экран и очередь ----
            ColumnLayout {
                visible: !progPop.tablesOnly
                Layout.fillWidth: true; Layout.fillHeight: true; Layout.preferredWidth: 2
                Layout.preferredHeight: 2
                clip: true
                spacing: 10
                RowLayout {
                    Text { text: "ПЛАН · " + queueModel.count; color: root.muted; font.family: root.head; font.pixelSize: 16 }
                    Item { Layout.fillWidth: true }
                    Pill { label: "По кругу"; active: progPop.loop; onClicked: progPop.loop = !progPop.loop }
                }
                Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: root.muted; font.pixelSize: 12
                       text: "Время пустое — по порядку. Время 14:30 — в это время (работает и без Контроллера). "
                             + "Сек — сколько держать; пусто — таблица все страницы, остальное 12 с. Забег и попытка в секторе всегда важнее плана." }
                ListView {
                    id: planList
                    Layout.fillWidth: true; Layout.fillHeight: true
                    clip: true; spacing: 6
                    model: queueModel
                    delegate: RowLayout {
                        id: qr
                        readonly property int ri: index
                        readonly property string rt: model.title
                        readonly property string rs: model.sec
                        readonly property string ra: model.at || ""
                        width: ListView.view.width; spacing: 6
                        Text { text: (qr.ri + 1) + "."; color: root.muted; font.pixelSize: 13; Layout.preferredWidth: 22 }
                        Text { text: qr.rt; color: root.ecru; font.pixelSize: 13; Layout.fillWidth: true; elide: Text.ElideRight }
                        Field { Layout.preferredWidth: 70; placeholderText: "время"; text: qr.ra
                                onTextEdited: queueModel.setProperty(qr.ri, "at", text) }
                        Field { Layout.preferredWidth: 56; placeholderText: "сек"; text: qr.rs
                                onTextEdited: queueModel.setProperty(qr.ri, "sec", text) }
                        Pill { label: "↑"; width: 40; onClicked: if (qr.ri > 0) queueModel.move(qr.ri, qr.ri - 1, 1) }
                        Pill { label: "↓"; width: 40; onClicked: if (qr.ri < queueModel.count - 1) queueModel.move(qr.ri, qr.ri + 1, 1) }
                        Pill { label: "✕"; width: 40; danger: true; onClicked: queueModel.remove(qr.ri) }
                    }
                }
                Text { text: "КОГДА ПУСТО"; color: root.muted; font.family: root.head; font.pixelSize: 16 }
                Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: root.muted; font.pixelSize: 12
                       text: "Что показывать, когда в плане ничего нет и на стадионе ничего не идёт." }
                RowLayout {
                    DarkCombo {
                        Layout.preferredWidth: 230
                        readonly property var opts: [["live", "Live (результаты)"], ["slider", "Логотипы (слайдер)"], ["logo", "Логотип"],
                                                     ["media", "Картинка / видео"], ["text", "Текст"], ["blank", "Пусто"]]
                        model: opts.map(function(o) { return o[1] })
                        currentIndex: Math.max(0, opts.findIndex(function(o) { return o[0] === progPop.mainWhat }))
                        onActivated: function(i) { progPop.mainWhat = opts[i][0] }
                    }
                    DarkCombo {
                        visible: progPop.mainWhat === "media"; Layout.fillWidth: true
                        model: root.mediaFiles
                        displayText: progPop.mainName || "выберите файл"
                        onActivated: function(i) { progPop.mainName = root.mediaFiles[i] }
                    }
                    Field { visible: progPop.mainWhat === "text"; Layout.fillWidth: true; text: progPop.mainText
                            placeholderText: "Текст"; onTextEdited: progPop.mainText = text }
                    Item { visible: progPop.mainWhat !== "media" && progPop.mainWhat !== "text"; Layout.fillWidth: true }
                }
                RowLayout {
                    Pill { label: "Очистить"; danger: true; onClicked: queueModel.clear() }
                    Item { Layout.fillWidth: true }
                    Pill { label: "Отмена"; onClicked: progPop.close() }
                    Pill { label: "Сохранить"; active: true; onClicked: progPop.save() }
                }
            }
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 24
        spacing: 16

        // ---------- шапка: переносится на вторую строку, если окно узкое ----------
        Flow {
            Layout.fillWidth: true
            spacing: 14
            Row {
                spacing: 14; height: 40
                Image { source: logoUrl; height: 40; width: 80; anchors.verticalCenter: parent.verticalCenter
                        fillMode: Image.PreserveAspectFit; smooth: true; mipmap: true; visible: logoUrl !== "" }
                Text { text: "КОНТРОЛЛЕР"; color: root.ecru; font.family: root.head; font.pixelSize: 26
                       anchors.verticalCenter: parent.verticalCenter }
                Text { text: "v" + (typeof appVersion !== "undefined" ? appVersion : ""); color: root.muted; font.pixelSize: 12
                       anchors.verticalCenter: parent.verticalCenter }
                Text { text: (control && control.licence) || ""; color: root.muted; font.pixelSize: 12
                       anchors.verticalCenter: parent.verticalCenter }
            }
            // мероприятие: своя база в Сборщиках, свои логотипы, программы и расписания экранов
            Row {
                spacing: 8; height: 40
                Text { text: "Мероприятие:"; color: root.muted; font.pixelSize: 14; anchors.verticalCenter: parent.verticalCenter }
                DarkCombo {
                    id: profBox
                    width: 260; anchors.verticalCenter: parent.verticalCenter
                    readonly property var opts: [""].concat((control && control.profiles) || [])
                    model: opts.map(function(p) { return p || "По дням (без мероприятия)" })
                    displayText: (control && control.profile) || "По дням (без мероприятия)"
                    onActivated: function(i) { if (opts[i] !== control.profile) { profAsk.name = opts[i]; profAsk.open() } }
                }
                Pill { label: "Новое"; anchors.verticalCenter: parent.verticalCenter; onClicked: { newProf.text = ""; profNew.open() } }
                Pill { label: "Отчёт PDF"; anchors.verticalCenter: parent.verticalCenter
                       onClicked: { repPop.url = control.makeReport(); repPop.open() } }
                Row {                                         // настройка соревнования — для всех экранов
                    anchors.verticalCenter: parent.verticalCenter; spacing: 4
                    CheckBox { objectName: "flagsAll"; anchors.verticalCenter: parent.verticalCenter
                               checked: !!(control && control.flagsAll)
                               onToggled: control.setFlagsAll(checked) }
                    Text { text: "Флаги команд рядом с фамилией"; color: root.ecru; font.pixelSize: 14
                           anchors.verticalCenter: parent.verticalCenter }
                }
            }
            Row {
                spacing: 10; height: 40
                Rectangle {                                  // пульт с телефона: адрес и код
                    visible: !!(control && control.remote && control.remote.url)
                    anchors.verticalCenter: parent.verticalCenter
                    height: 34; radius: 17; color: "#24282C"; border.color: root.line
                    width: phoneTxt.implicitWidth + 28
                    Text { id: phoneTxt; anchors.centerIn: parent; font.pixelSize: 13; color: root.ecru
                           text: "Телефон: " + ((control && control.remote) ? control.remote.url.replace("http://", "") + "  ·  код " + control.remote.code : "") + "  ·  QR" }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: qrPop.open() }
                }
                Text { color: root.muted; font.pixelSize: 14; anchors.verticalCenter: parent.verticalCenter
                       text: "Экранов: " + root.screens.filter(function(s) { return s.online }).length + " из " + root.screens.length
                             + "  ·  Сборщиков: " + root.collectors.length }
                // портал БФЛА: один ключ на соревнование — Контроллер раздаёт его всем Сборщикам
                Rectangle {
                    anchors.verticalCenter: parent.verticalCenter
                    height: 34; radius: 17; color: "#24282C"
                    border.color: !control || !control.portalKey ? root.line : (root.portalLevel === "red" ? root.red : root.line)
                    width: portalTxt.implicitWidth + 40
                    Rectangle { x: 14; anchors.verticalCenter: parent.verticalCenter; width: 8; height: 8; radius: 4
                                color: ({ "green": "#3CCB5A", "yellow": "#F2C230", "red": root.red })[root.portalLevel] || root.muted }
                    Text { id: portalTxt; x: 28; anchors.verticalCenter: parent.verticalCenter; font.pixelSize: 13; color: root.ecru
                           text: "Портал: " + ((control && control.portalKey) ? control.portalKey : "нет ключа") }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                onClicked: { portalIn.text = ""; portalErr.text = ""; portalPop.open() } }
                }
            }
            Row {
                spacing: 8; height: 40
                Field {
                    id: addField
                    width: 220; anchors.verticalCenter: parent.verticalCenter
                    placeholderText: "IP экрана (если не нашёлся сам)"
                    onAccepted: addBtn.clicked()
                }
                Pill { id: addBtn; label: "Добавить"; anchors.verticalCenter: parent.verticalCenter
                       onClicked: { if (control.addScreen(addField.text)) addField.text = "" } }
            }
        }

        // ---------- группы ----------
        Flow {
            Layout.fillWidth: true
            spacing: 8
            Text { text: "ГРУППА"; color: root.muted; font.family: root.head; font.pixelSize: 16; height: 34
                   verticalAlignment: Text.AlignVCenter; rightPadding: 6 }
            Pill { label: "Все экраны (" + root.online("") + ")"; active: root.group === ""; onClicked: root.group = "" }
            Pill { label: "Большой экран (" + root.online("@big") + ")"; active: root.group === "@big"; onClicked: root.group = "@big" }
            Pill { label: "Маленький экран (" + root.online("@small") + ")"; active: root.group === "@small"; onClicked: root.group = "@small" }
            Repeater {
                model: root.groups
                Pill { label: modelData + " (" + root.online(modelData) + ")"; active: root.group === modelData; onClicked: root.group = modelData }
            }
            Pill { label: "+ Группа"; onClicked: { newGrp.text = ""; grpErr.text = ""; grpPop.open() } }
            Pill { visible: root.group !== "" && root.group[0] !== "@"; label: "✕ убрать «" + root.group + "»"; danger: true
                   onClicked: { control.removeGroup(root.group); root.group = "" } }
        }
        Popup {
            id: grpPop
            anchors.centerIn: Overlay.overlay
            width: 420; modal: true; padding: 18
            onOpened: newGrp.forceActiveFocus()
            background: Rectangle { radius: 16; color: root.panel; border.color: root.line }
            ColumnLayout {
                anchors.fill: parent; spacing: 10
                Text { text: "НОВАЯ ГРУППА"; color: root.ecru; font.family: root.head; font.pixelSize: 18 }
                Field { id: newGrp; Layout.fillWidth: true; placeholderText: "Например: Ядро, Финиш, Большие"
                        onAccepted: grpAddBtn.clicked() }
                Text { id: grpErr; color: root.red; font.pixelSize: 13; visible: text !== "" }
                Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: root.muted; font.pixelSize: 12
                       text: "Экран в группу — «⚙» на его карточке → Группа." }
                RowLayout {
                    Item { Layout.fillWidth: true }
                    Pill { label: "Отмена"; onClicked: grpPop.close() }
                    Pill { id: grpAddBtn; label: "Создать"; active: true
                           onClicked: { grpErr.text = control.addGroup(newGrp.text); if (!grpErr.text) grpPop.close() } }
                }
            }
        }

        // ---------- команды на группу: кнопки переносятся, если не влезают ----------
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: barFlow.implicitHeight + 24; radius: 14; color: root.panel
            Flow {
                id: barFlow
                x: 18; y: 12; width: parent.width - 36
                spacing: 10
                Text { text: root.gname(root.group).toUpperCase() + " · " + root.shown
                       color: root.muted; font.family: root.head; font.pixelSize: 16; height: 34
                       verticalAlignment: Text.AlignVCenter; width: Math.min(implicitWidth, 220); elide: Text.ElideRight }
                // набор кнопок по виду группы: все экраны / большой / маленькие (и свои группы)
                Pill { label: "Live"; active: root.groupShown === "live"; onClicked: root.guard(root.group, "live", "") }
                Pill { visible: root.gkind === "small"; label: "Слайдер"; active: root.groupShown === "logos"
                       onClicked: slidePop.openFor("group:" + root.group, root.gname(root.group)) }
                Pill { visible: root.gkind !== "all"; label: "Медиа"; active: root.groupShown === "media"
                       onClicked: mediaPop.openFor("group:" + root.group, root.gname(root.group)) }
                Pill { visible: root.gkind === "big"; label: "План"
                       onClicked: root.startPlan("tables", "group:" + root.group, root.gname(root.group), null, []) }
                Pill { visible: root.gkind !== "big"; label: "LIMIT"; active: root.groupShown === "logo"
                       onClicked: root.guard(root.group, "logo", "") }
                Pill { visible: root.gkind !== "big"; label: "Пусто"; active: root.groupShown === "blank"
                       onClicked: root.guard(root.group, "blank", "") }
                Pill { label: "▶ Продолжить программу"
                       visible: root.screens.some(function(x) { return root.inG(x, root.group)
                                                                && x.program && x.program.paused })
                       onClicked: control.resume("group:" + root.group) }
                Pill { label: "■ Стоп очереди"; danger: true
                       visible: root.screens.some(function(x) { return root.inG(x, root.group)
                                                                && x.program && x.program.queue && x.program.queue.length })
                       onClicked: control.stopQueue("group:" + root.group) }
                Row {
                    spacing: 8
                    Field {
                        id: allText
                        width: 280
                        placeholderText: "Текст на экраны группы"
                        onAccepted: allTextBtn.clicked()
                    }
                    Pill { id: allTextBtn; label: "Текст"; active: root.groupShown === "text"
                           onClicked: if (allText.text) root.guard(root.group, "text", allText.text) }
                }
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
                    // щелчок — переименовать Сборщик («Длина», «Ядро», «Высота»…): название видно везде
                    height: 30; radius: 15; color: root.panel; border.color: colEdit.visible ? root.lime : root.line
                    width: (colEdit.visible ? 200 + 60 : cl.implicitWidth) + 30
                    Row {
                        id: cl; anchors.centerIn: parent; spacing: 8
                        visible: !colEdit.visible
                        Rectangle { width: 8; height: 8; radius: 4; color: root.lime; anchors.verticalCenter: parent.verticalCenter }
                        Text { color: root.ecru; font.pixelSize: 13
                               text: modelData.name + "  ✎" + (modelData.kind === "finish" ? " · фотофиниш" : " · сектор")
                                     + " · " + modelData.url.replace("ws://", "") + " · экранов " + modelData.screens }
                    }
                    MouseArea { anchors.fill: parent; visible: !colEdit.visible; cursorShape: Qt.PointingHandCursor
                                onClicked: { colEdit.text = modelData.name; colEdit.visible = true; colEdit.forceActiveFocus(); colEdit.selectAll() } }
                    Field {
                        id: colEdit
                        visible: false
                        anchors.left: parent.left; anchors.leftMargin: 10; anchors.verticalCenter: parent.verticalCenter
                        width: 200; height: 26
                        placeholderText: "Название, напр. «Длина»"
                        onAccepted: { if (text.trim()) control.renameCollector(modelData.url, text.trim()); visible = false }
                        Keys.onEscapePressed: visible = false
                        onActiveFocusChanged: if (!activeFocus) visible = false
                    }
                    Text { visible: colEdit.visible; anchors.right: parent.right; anchors.rightMargin: 12
                           anchors.verticalCenter: parent.verticalCenter; text: "Enter"; color: root.muted; font.pixelSize: 11 }
                }
            }
            Repeater {                                    // фотофиниш: забеги с результатами — очистить тестовый
                model: root.collectors.filter(function(c) { return c.kind === "finish" })
                Pill { height: 30; label: "Забеги · " + modelData.name
                       onClicked: { heatsPop.url = modelData.url; heatsPop.name = modelData.name;
                                    heatsPop.list = control.finishHeats(modelData.url); heatsPop.open() } }
            }
        }

        ColumnLayout {
            Layout.fillWidth: true; Layout.fillHeight: true
            spacing: 12
            // размер карточек экранов
            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                Text { text: "Размер экранов:"; color: root.muted; font.pixelSize: 13 }
                Pill { height: 30; width: 34; label: "−"; onClicked: root.setZoom(root.zoom - 0.1) }
                Text { text: Math.round(root.zoom * 100) + "%"; color: root.ecru; font.pixelSize: 13
                       Layout.preferredWidth: 40; horizontalAlignment: Text.AlignHCenter }
                Pill { height: 30; width: 34; label: "+"; onClicked: root.setZoom(root.zoom + 0.1) }
            }
            // ---------- экраны ----------
            ScrollView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                contentWidth: availableWidth
                Flow {
                    id: screensFlow
                    width: parent.width
                    spacing: 18
                    Text {
                        visible: root.screens.length === 0
                        width: 700
                        color: root.muted; font.pixelSize: 16; wrapMode: Text.WordWrap
                        text: "Экранов пока нет. Запустите на ноутбуке экрана «Screen.vbs» — он появится здесь сам "
                              + "через пару секунд. Если сеть не пропускает автопоиск, введите IP экрана сверху."
                    }
                    // модель — число экранов, а не сам список: при каждом обновлении состояния
                    // карточки и предпросмотр не пересоздаются, анимации не перезапускаются
                    Repeater {
                        model: root.screens.length
                        Rectangle {
                            id: card
                            readonly property var s: root.screens[index] || ({})
                            readonly property var qi: s.qinfo || ({})
                            property bool showSettings: false
                            property bool showMore: false
                            property bool showText: false
                            // ширина по окну: столько карточек в ряд, сколько влезает (не уже 360)
                            readonly property int cols: Math.max(1, Math.floor((screensFlow.width + 18) / (root.cardMin + 18)))
                            visible: root.inG(s, root.group)
                            width: Math.floor((screensFlow.width - 18 * (cols - 1)) / cols)
                            height: col.implicitHeight + 28
                            radius: 16; color: root.panel
                            border.color: s.online ? root.line : "#4A2A26"
                            ColumnLayout {
                                id: col
                                x: 14; y: 14; width: parent.width - 28
                                spacing: 10
                                // предпросмотр
                                Rectangle {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: Math.min(width * (card.s.layout === "big" ? 9 / 16 : 0.5), 220)
                                    radius: 8; color: "#000000"; clip: true
                                    Scr.Main {
                                        anchors.fill: parent
                                        objectName: "preview:" + card.s.addr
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
                                // название: щелчок — переименовать; ⚙ — группа, Сборщик, адрес
                                RowLayout {
                                    Layout.fillWidth: true
                                    Rectangle { width: 10; height: 10; radius: 5
                                                color: card.s.online ? (card.s.connected ? root.lime : "#FFB21A") : root.red }
                                    Text {
                                        id: nameLbl
                                        visible: !nameEdit.visible
                                        text: card.s.name + "  ✎"; color: root.ecru; font.family: root.head; font.pixelSize: 20
                                        Layout.fillWidth: true; Layout.minimumWidth: 20; elide: Text.ElideRight
                                        MouseArea { anchors.fill: parent; cursorShape: Qt.IBeamCursor
                                                    onClicked: { nameEdit.text = card.s.name; nameEdit.visible = true; nameEdit.forceActiveFocus(); nameEdit.selectAll() } }
                                    }
                                    Field {
                                        id: nameEdit
                                        visible: false
                                        Layout.fillWidth: true
                                        placeholderText: "Название экрана"
                                        onAccepted: { if (text.trim()) control.rename(card.s.addr, text.trim()); visible = false }
                                        onActiveFocusChanged: if (!activeFocus) visible = false
                                        Keys.onEscapePressed: visible = false
                                    }
                                    Text { visible: card.s.online
                                           text: card.s.connected ? (card.s.node || "") : "нет связи со Сборщиком"
                                           color: card.s.connected ? root.muted : "#FFB21A"; font.pixelSize: 12
                                           Layout.fillWidth: true; Layout.minimumWidth: 0
                                           Layout.maximumWidth: Math.min(140, implicitWidth); elide: Text.ElideRight }
                                    // порядок карточек: влево / вправо (запоминается)
                                    Pill { label: "◀"; height: 30; width: 34; visible: index > 0
                                           onClicked: control.moveScreen(card.s.addr, -1) }
                                    Pill { label: "▶"; height: 30; width: 34; visible: index < root.screens.length - 1
                                           onClicked: control.moveScreen(card.s.addr, 1) }
                                    Pill { label: card.showMore ? "▴" : "▾"; height: 30; width: 34; active: card.showMore
                                           onClicked: card.showMore = !card.showMore }   // остальные кнопки экрана
                                    Pill { label: "⚙"; height: 30; active: card.showSettings
                                           // версия экрана не та, что у Контроллера, — ⚙ красная: обновите экран
                                           danger: !!card.s.version && typeof appVersion !== "undefined" && card.s.version !== appVersion
                                           onClicked: card.showSettings = !card.showSettings }
                                }
                                ColumnLayout {
                                    visible: card.showSettings
                                    Layout.fillWidth: true; spacing: 8
                                    RowLayout {
                                        Layout.fillWidth: true
                                        Text { text: "Тип:"; color: root.muted; font.pixelSize: 13; Layout.preferredWidth: 64 }
                                        ComboBox {
                                            id: sizeBox
                                            Layout.fillWidth: true; Layout.minimumWidth: 60; implicitWidth: 120
                                            model: ["Большой экран", "Маленький экран"]
                                            currentIndex: card.s.size === "big" ? 0 : 1
                                            onActivated: function(i) { control.setSize(card.s.addr, i === 0 ? "big" : "small") }
                                            background: Rectangle { radius: 10; color: "#16181A"; border.color: root.line }
                                            contentItem: Text { leftPadding: 12; text: sizeBox.displayText; color: root.ecru
                                                                font.pixelSize: 13; verticalAlignment: Text.AlignVCenter
                                                                elide: Text.ElideRight }
                                        }
                                    }
                                    RowLayout {
                                        Layout.fillWidth: true
                                        Text { text: "Группа:"; color: root.muted; font.pixelSize: 13; Layout.preferredWidth: 64 }
                                        ComboBox {
                                            id: grp
                                            Layout.fillWidth: true; Layout.minimumWidth: 60; implicitWidth: 120
                                            readonly property var opts: [""].concat(root.groups)
                                            model: opts.map(function(g) { return g || "без группы" })
                                            currentIndex: Math.max(0, opts.indexOf(card.s.group || ""))
                                            onActivated: function(i) { control.setGroup(card.s.addr, opts[i]) }
                                            background: Rectangle { radius: 10; color: "#16181A"; border.color: root.line }
                                            contentItem: Text { leftPadding: 12; text: grp.displayText; color: root.ecru
                                                                font.pixelSize: 13; verticalAlignment: Text.AlignVCenter
                                                                elide: Text.ElideRight }
                                        }
                                    }
                                    RowLayout {
                                        Layout.fillWidth: true
                                        Text { text: "Сборщик:"; color: root.muted; font.pixelSize: 13; Layout.preferredWidth: 64 }
                                        ComboBox {
                                            id: colBox
                                            Layout.fillWidth: true; Layout.minimumWidth: 60; implicitWidth: 120
                                            model: root.collectors.map(function(c) { return c.name + "  (" + c.url.replace("ws://", "") + ")" })
                                            displayText: card.s.connected ? (card.s.node || "?")
                                                                          : ("нет связи: " + (card.s.collector || "").replace("ws://", ""))
                                            onActivated: function(i) { control.setCollector(card.s.addr, root.collectors[i].url) }
                                            background: Rectangle { radius: 10; color: "#16181A"; border.color: root.line }
                                            contentItem: Text { leftPadding: 12; text: colBox.displayText; color: root.ecru
                                                                font.pixelSize: 13; verticalAlignment: Text.AlignVCenter
                                                                elide: Text.ElideRight }
                                        }
                                    }
                                    // линейка вдоль ямы: метры у краёв ряда табло, направление, фон с разметкой
                                    ColumnLayout {
                                        id: rulerBox
                                        property bool edit: false          // что-то поменяли — не перетирать до «Сохранить»
                                        visible: card.s.layout === "ruler"
                                        Layout.fillWidth: true; spacing: 6
                                        RowLayout {
                                            Layout.fillWidth: true
                                            Text { text: "Шкала, м — длина: от"; color: root.muted; font.pixelSize: 13 }
                                            Field { id: rLo; Layout.preferredWidth: 52; placeholderText: "5"
                                                    onTextEdited: rulerBox.edit = true
                                                    Binding on text { value: card.s.ruler && card.s.ruler.from != null ? String(card.s.ruler.from) : ""; when: !rulerBox.edit; restoreMode: Binding.RestoreNone } }
                                            Text { text: "до"; color: root.muted; font.pixelSize: 13 }
                                            Field { id: rHi; Layout.preferredWidth: 52; placeholderText: "9"
                                                    onTextEdited: rulerBox.edit = true
                                                    Binding on text { value: card.s.ruler && card.s.ruler.to != null ? String(card.s.ruler.to) : ""; when: !rulerBox.edit; restoreMode: Binding.RestoreNone } }
                                            Text { text: "тройной: от"; color: root.muted; font.pixelSize: 13 }
                                            Field { id: rLo3; Layout.preferredWidth: 52; placeholderText: "11"
                                                    onTextEdited: rulerBox.edit = true
                                                    Binding on text { value: card.s.ruler && card.s.ruler.from3 != null ? String(card.s.ruler.from3) : ""; when: !rulerBox.edit; restoreMode: Binding.RestoreNone } }
                                            Text { text: "до"; color: root.muted; font.pixelSize: 13 }
                                            Field { id: rHi3; Layout.preferredWidth: 52; placeholderText: "18"
                                                    onTextEdited: rulerBox.edit = true
                                                    Binding on text { value: card.s.ruler && card.s.ruler.to3 != null ? String(card.s.ruler.to3) : ""; when: !rulerBox.edit; restoreMode: Binding.RestoreNone } }
                                        }
                                        RowLayout {
                                            Layout.fillWidth: true
                                            CheckBox { id: rFlip; onToggled: rulerBox.edit = true
                                                       Binding on checked { value: !!(card.s.ruler && card.s.ruler.flip); when: !rulerBox.edit; restoreMode: Binding.RestoreNone } }
                                            Text { text: "метры растут справа налево"; color: root.muted; font.pixelSize: 13 }
                                        }
                                        RowLayout {
                                            Layout.fillWidth: true
                                            Text { text: "Фон:"; color: root.muted; font.pixelSize: 13 }
                                            ComboBox {
                                                id: rBg
                                                Layout.fillWidth: true
                                                readonly property var opts: [""].concat(root.images)
                                                model: opts.map(function(n) { return n || "без картинки" })
                                                onActivated: rulerBox.edit = true
                                                Binding on currentIndex { value: Math.max(0, rBg.opts.indexOf((card.s.ruler && card.s.ruler.bg) || ""))
                                                                          when: !rulerBox.edit; restoreMode: Binding.RestoreNone }
                                                background: Rectangle { radius: 10; color: "#16181A"; border.color: root.line }
                                                contentItem: Text { leftPadding: 12; text: rBg.displayText; color: root.ecru
                                                                    font.pixelSize: 13; verticalAlignment: Text.AlignVCenter
                                                                    elide: Text.ElideRight }
                                            }
                                            Pill { label: "Сохранить"; active: true
                                                   onClicked: { control.setRuler(card.s.addr, rLo.text, rHi.text, rLo3.text, rHi3.text, rFlip.checked, rBg.opts[rBg.currentIndex])
                                                              rulerBox.edit = false } }
                                        }
                                        Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: root.muted; font.pixelSize: 11
                                               text: "Шкала постоянная, выставляется до соревнований: видно, на сколько улетел спортсмен. Пусто — 5–9 м и 11–18 м." }
                                    }
                                    Text { text: card.s.addr + (card.s.version ? "  ·  v" + card.s.version : ""); font.pixelSize: 12
                                           color: card.s.version && typeof appVersion !== "undefined" && card.s.version !== appVersion ? root.red : root.muted }
                                }
                                // кнопки экрана по типу: три главные, остальное — «▾» в шапке карточки
                                Flow {
                                    Layout.fillWidth: true
                                    spacing: 8
                                    readonly property bool big: card.s.size === "big"
                                    Pill { label: "Live"; active: root.shownKey(card.s) === "live"; onClicked: control.show(card.s.addr, "live", "") }
                                    Pill { visible: !parent.big; label: "Победитель"; active: card.s.override === "winner"; onClicked: control.show(card.s.addr, "winner", "") }
                                    Pill { visible: !parent.big; label: "Топ-3"; active: card.s.override === "top3"; onClicked: control.show(card.s.addr, "top3", "") }
                                    Pill { visible: parent.big; label: "План"
                                           onClicked: root.startPlan("tables", card.s.addr, card.s.name, card.s.program, card.s.schedule) }
                                    Pill { visible: parent.big; label: "Медиа"; active: card.s.override === "media"; onClicked: mediaPop.openFor(card.s.addr, card.s.name) }
                                }
                                Flow {
                                    visible: card.showMore
                                    Layout.fillWidth: true
                                    spacing: 8
                                    readonly property bool big: card.s.size === "big"
                                    Pill { label: "Слайдер"; active: card.s.override === "item" && card.s.view && card.s.view.mode === "slider"
                                           onClicked: slidePop.openFor(card.s.addr, card.s.name) }
                                    Pill { visible: !parent.big; label: "Медиа"; active: card.s.override === "media"; onClicked: mediaPop.openFor(card.s.addr, card.s.name) }
                                    Pill { label: "Текст"; active: card.s.override === "text"
                                           onClicked: { card.showText = true; txt.forceActiveFocus() } }
                                    Pill { label: "Отсчёт"; active: card.s.override === "countdown"; onClicked: cdPop.openFor(card.s.addr, card.s.name) }
                                    Pill { visible: parent.big; label: "Победитель"; active: card.s.override === "winner"; onClicked: control.show(card.s.addr, "winner", "") }
                                    Pill { visible: parent.big; label: "Топ-3"; active: card.s.override === "top3"; onClicked: control.show(card.s.addr, "top3", "") }
                                    Pill { label: "LIMIT"; active: card.s.override === "logo"; onClicked: control.show(card.s.addr, "logo", "") }
                                    Pill { label: "Пусто"; active: card.s.override === "blank"; onClicked: control.show(card.s.addr, "blank", "") }
                                }
                                // что сейчас особого: представление, «показано сейчас», пауза
                                Flow {
                                    Layout.fillWidth: true; spacing: 8
                                    visible: introRow.on || card.s.origin === "pin" || card.s.override === "text"
                                             || !!(card.s.program && card.s.program.paused && card.qi.state === "none")
                                    Row {                                        // идёт представление — листать
                                        id: introRow
                                        readonly property bool on: !!(card.s.program && card.s.program.pin && card.s.program.pin.what === "intro")
                                        visible: on
                                        spacing: 6
                                        Pill { label: "◀"; onClicked: control.introStep(card.s.addr, "prev") }
                                        Pill { label: "Следующий ▶"; active: true; onClicked: control.introStep(card.s.addr, "next") }
                                        Pill { label: "Список"; onClicked: control.introStep(card.s.addr, "list") }
                                        Pill { label: "✕"; danger: true; onClicked: control.show(card.s.addr, "live", "") }
                                    }
                                    Pill {                                       // показано «сейчас» (таблица, итоги) — снять
                                        visible: card.s.origin === "pin" && !introRow.on
                                        active: true
                                        label: "Показано сейчас  ✕"
                                        onClicked: control.show(card.s.addr, "live", "")
                                    }
                                    Pill {
                                        visible: card.s.override === "text"
                                        active: true
                                        label: "Текст на экране  ✕"
                                        onClicked: control.show(card.s.addr, "live", "")
                                    }
                                    Pill {                                       // Live нажат — основной экран ждёт
                                        visible: !!(card.s.program && card.s.program.paused) && card.qi.state === "none"
                                        label: "Программа на паузе  ▶ Продолжить"
                                        onClicked: control.resume(card.s.addr)
                                    }
                                }
                                // очередь: что идёт, что дальше, почему стоит
                                Rectangle {
                                    visible: card.qi.state && card.qi.state !== "none"
                                    Layout.fillWidth: true; implicitHeight: qcol.implicitHeight + 16
                                    radius: 10; color: "#16181A"
                                    border.color: card.qi.state === "run" ? root.lime : (card.qi.state === "done" ? root.line : "#FFB21A")
                                    ColumnLayout {
                                        id: qcol
                                        x: 10; y: 8; width: parent.width - 20; spacing: 8
                                        Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; font.pixelSize: 13
                                               color: card.qi.state === "run" ? root.ecru : (card.qi.state === "done" ? root.muted : "#FFB21A")
                                               text: card.qi.text || "" }
                                        Flow {
                                            Layout.fillWidth: true
                                            spacing: 6
                                            Pill { visible: card.qi.state !== "pause" && card.qi.state !== "done"; label: "⏸ Пауза"
                                                   onClicked: control.queueOp(card.s.addr, "pause") }
                                            Pill { visible: card.qi.state === "pause"; label: "▶ Продолжить"; active: true
                                                   onClicked: control.resume(card.s.addr) }
                                            Pill { visible: card.qi.state !== "done"; label: "⏭ Пропустить"
                                                   onClicked: control.queueOp(card.s.addr, "skip") }
                                            Pill { label: card.qi.state === "done" ? "Убрать" : "■ Стоп"; danger: card.qi.state !== "done"
                                                   onClicked: control.stopQueue(card.s.addr) }
                                        }
                                    }
                                }
                                RowLayout {
                                    visible: card.showText
                                    Layout.fillWidth: true
                                    Field {
                                        id: txt
                                        Layout.fillWidth: true
                                        placeholderText: "Текст на этот экран"
                                        onAccepted: txtBtn.clicked()
                                        Keys.onEscapePressed: card.showText = false
                                    }
                                    Pill { id: txtBtn; label: "Показать"; active: true
                                           onClicked: if (txt.text) { control.show(card.s.addr, "text", txt.text); card.showText = false } }
                                    Pill { label: "✕"; onClicked: card.showText = false }
                                }
                            }
                        }
                    }
                }
            }

        }
    }

    // ---------- слайдер: какие логотипы показывать ----------
    Popup {
        id: slidePop
        objectName: "slidePop"
        property string target: ""
        property string title: ""
        property var picked: []
        function openFor(t, ttl) { target = t; title = ttl; picked = root.images.slice(); open() }
        anchors.centerIn: Overlay.overlay
        width: Math.min(560, root.width - 40); height: Math.min(560, root.height - 60); modal: true; padding: 18
        background: Rectangle { radius: 16; color: root.panel; border.color: root.line }
        ColumnLayout {
            anchors.fill: parent; spacing: 10
            Text { text: "СЛАЙДЕР · " + (slidePop.title || "экран").toUpperCase(); color: root.ecru; font.family: root.head; font.pixelSize: 18 }
            Text { visible: !root.images.length; color: root.muted; font.pixelSize: 13; wrapMode: Text.WordWrap; Layout.fillWidth: true
                   text: "Картинок нет: добавьте логотипы в «Медиа…» (png, jpg)." }
            RowLayout {
                Pill { height: 30; label: "Все"; onClicked: slidePop.picked = root.images.slice() }
                Pill { height: 30; label: "Ни одного"; onClicked: slidePop.picked = [] }
                Item { Layout.fillWidth: true }
                Text { text: "секунд на логотип"; color: root.muted; font.pixelSize: 13 }
                Field { id: slideSec; Layout.preferredWidth: 50; text: "6" }
            }
            ListView {
                Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 4
                model: root.images
                delegate: Rectangle {
                    width: ListView.view.width; height: 44; radius: 8; color: "#16181A"
                    readonly property bool on: slidePop.picked.indexOf(modelData) >= 0
                    border.color: on ? root.lime : root.line
                    Row {
                        anchors.verticalCenter: parent.verticalCenter; x: 10; spacing: 10
                        Rectangle { width: 18; height: 18; radius: 4; anchors.verticalCenter: parent.verticalCenter
                                    color: parent.parent.on ? root.lime : "transparent"; border.color: root.lime }
                        Text { text: modelData; color: root.ecru; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter }
                    }
                    MouseArea { anchors.fill: parent
                                onClicked: { var p = slidePop.picked.slice(), i = p.indexOf(modelData)
                                             if (i >= 0) p.splice(i, 1); else p.push(modelData); slidePop.picked = p } }
                }
            }
            RowLayout {
                Item { Layout.fillWidth: true }
                Pill { label: "Отмена"; onClicked: slidePop.close() }
                Pill { label: "Показать (" + slidePop.picked.length + ")"; active: true; enabled: slidePop.picked.length > 0
                       onClicked: { control.showSlider(slidePop.target, JSON.stringify(slidePop.picked), Number(slideSec.text) || 6)
                                    slidePop.close() } }
            }
        }
    }

    // ---------- обратный отсчёт до начала вида ----------
    Popup {
        id: cdPop
        objectName: "cdPop"
        property string target: ""
        property string title: ""
        function openFor(t, ttl) { target = t; title = ttl; cdErr.text = ""; open() }
        anchors.centerIn: Overlay.overlay
        width: Math.min(root.width - 40, 600); modal: true; padding: 20
        background: Rectangle { radius: 16; color: root.panel; border.color: root.line }
        ColumnLayout {
            anchors.fill: parent; spacing: 12
            Text { Layout.fillWidth: true; elide: Text.ElideRight
                   text: "ОТСЧЁТ ДО НАЧАЛА · " + (cdPop.title || "").toUpperCase(); color: root.ecru; font.family: root.head; font.pixelSize: 18 }
            Field { id: cdTitle; Layout.fillWidth: true; placeholderText: "Вид, например «Бег 100 м · Женщины»" }
            Flow {
                Layout.fillWidth: true; spacing: 8
                Text { text: "Через, мин:"; color: root.muted; font.pixelSize: 13; height: 32; width: 90
                       verticalAlignment: Text.AlignVCenter }
                Repeater { model: ["1", "2", "3", "5", "10", "15"]
                           Pill { height: 32; width: 52; label: modelData; active: cdWhen.text === modelData; onClicked: cdWhen.text = modelData } }
            }
            RowLayout {
                Layout.fillWidth: true; spacing: 8
                Text { text: "или в:"; color: root.muted; font.pixelSize: 13; Layout.preferredWidth: 90 }
                Field { id: cdWhen; Layout.preferredWidth: 110; placeholderText: "14:30" }
                Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; text: "минуты или время старта (чч:мм)"
                       color: root.muted; font.pixelSize: 12 }
            }
            Text { id: cdErr; color: root.red; font.pixelSize: 13; visible: text !== "" }
            RowLayout {
                Item { Layout.fillWidth: true }
                Pill { label: "Отмена"; onClicked: cdPop.close() }
                Pill { label: "Запустить"; active: true
                       onClicked: { cdErr.text = control.countdown(cdPop.target, cdTitle.text, cdWhen.text || "5")
                                    if (!cdErr.text) cdPop.close() } }
            }
        }
    }

    // ---------- рекомендации: всплывают сверху и висят, пока не нажмут ----------
    Column {
        id: recPop
        objectName: "recPop"
        property bool folded: false                        // «Свернуть» — висит одной строкой
        visible: root.recs.length > 0
        z: 900
        anchors.horizontalCenter: parent.horizontalCenter
        y: 70
        width: Math.min(620, root.width - 40)
        spacing: 8
        Rectangle {
            width: parent.width; height: 40; radius: 12; color: "#24282C"; border.color: root.lime
            RowLayout {
                anchors.fill: parent; anchors.leftMargin: 14; anchors.rightMargin: 8; spacing: 10
                Text { text: "РЕКОМЕНДАЦИИ · " + root.recs.length; color: root.lime; font.family: root.head; font.pixelSize: 15 }
                Item { Layout.fillWidth: true }
                Text { text: "на «Большой экран»"; color: root.muted; font.pixelSize: 13 }
                Pill { height: 28; label: recPop.folded ? "Развернуть ▾" : "Свернуть ▴"; onClicked: recPop.folded = !recPop.folded }
            }
        }
        Repeater {
            model: recPop.folded ? [] : root.recs.slice(0, 3)  // не больше трёх сразу, новые сверху
            Rectangle {
                width: recPop.width; height: rc.implicitHeight + 22; radius: 12
                color: "#24282C"; border.color: index === 0 ? root.lime : root.line
                ColumnLayout {
                    id: rc
                    x: 14; y: 11; width: parent.width - 28; spacing: 6
                    Text { text: modelData.time + "  ·  " + modelData.source; color: root.muted; font.pixelSize: 12 }
                    Text { text: modelData.text; color: root.ecru; font.pixelSize: 17; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                    RowLayout {
                        spacing: 8
                        Pill { label: "Показать"; active: true; onClicked: control.recAction(modelData.id, "show", root.recTargetEff) }
                        Pill { label: "В очередь"; onClicked: control.recAction(modelData.id, "queue", root.recTargetEff) }
                        Item { Layout.fillWidth: true }
                        Pill { label: "Скрыть"; danger: true; onClicked: control.recAction(modelData.id, "dismiss", "") }
                    }
                }
            }
        }
        Text { visible: !recPop.folded && root.recs.length > 3; text: "и ещё " + (root.recs.length - 3) ; color: root.muted
               font.pixelSize: 12; anchors.horizontalCenter: parent.horizontalCenter }
    }

    // ---------- ключ: без действующего Контроллер не работает ----------
    FileDialog {
        id: keyDlg
        title: "Файл с ключом LIMIT Арены"
        nameFilters: ["Ключ (*.txt *.key)", "Все файлы (*)"]
        onAccepted: keyGate.err = control.applyKey(selectedFile.toString())
    }
    Rectangle {
        id: keyGate
        objectName: "keyGate"
        property string err: ""
        visible: !!(control && control.locked)
        anchors.fill: parent; z: 1000
        color: "#16181A"
        MouseArea { anchors.fill: parent; hoverEnabled: true }       // окно под заслонкой не нажимается
        ColumnLayout {
            anchors.centerIn: parent
            width: Math.min(parent.width - 60, 720); spacing: 14
            Text { text: "LIMIT АРЕНА"; color: root.lime; font.family: root.head; font.pixelSize: 16 }
            Text { text: "Нужен ключ"; color: root.ecru; font.family: root.head; font.pixelSize: 34 }
            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: root.red; font.pixelSize: 14
                   text: keyGate.err || (control ? control.licence : "") }
            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: root.muted; font.pixelSize: 13
                   text: "Ключ выдаёт владелец программы на даты соревнования. Вставьте его (Ctrl+V) или выберите файл. "
                         + "Экраны и Сборщики получат ключ от Контроллера сами." }
            Rectangle {
                Layout.fillWidth: true; Layout.preferredHeight: 110; radius: 10
                color: "#16181A"; border.color: keyIn.activeFocus ? root.lime : root.line
                TextArea {
                    id: keyIn
                    objectName: "keyIn"
                    anchors.fill: parent; anchors.margins: 6
                    wrapMode: TextEdit.WrapAnywhere; color: root.ecru; font.family: "Consolas"; font.pixelSize: 13
                    placeholderText: "LIMIT-…"; placeholderTextColor: root.muted
                    background: null
                }
            }
            RowLayout {                                  // или с телефона: QR-код пульта
                visible: !!(control && control.remote && control.remote.url)
                spacing: 14
                Image { source: (control && control.remote && control.remote.qr) || ""; Layout.preferredWidth: 110
                        Layout.preferredHeight: 110; fillMode: Image.PreserveAspectFit; smooth: false }
                Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: root.muted; font.pixelSize: 13
                       text: "С телефона (iPhone): наведите камеру на QR-код ("
                             + ((control && control.remote) ? control.remote.url + ", код " + control.remote.code : "")
                             + "). Если на телефоне загружен файл ключей на год — ключ недели подставится сам. "
                             + "Телефон в той же сети Wi-Fi." }
            }
            RowLayout {
                Item { Layout.fillWidth: true }
                Pill { label: "Из файла"; onClicked: keyDlg.open() }
                Pill { label: "Применить"; active: true
                       onClicked: { keyGate.err = control.applyKey(keyIn.text); if (!keyGate.err) keyIn.text = "" } }
            }
        }
    }
}
