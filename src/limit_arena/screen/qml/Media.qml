import QtQuick
import QtMultimedia

// Картинка или видео с Контроллера: файл лежит в cache/ экрана (у Контроллера — в media/).
// Вписывается целиком, по краям чёрное. Видео идёт по кругу; в предпросмотре Контроллера — без звука.
Item {
    id: m
    property var view
    property var theme
    property bool muted: false
    readonly property string src: (typeof mediaUrl !== "undefined" ? mediaUrl : "") + encodeURIComponent(view.media || "")
    Image {
        anchors.fill: parent
        visible: view.mediaKind !== "video"
        source: view.mediaKind !== "video" && view.media ? m.src : ""
        fillMode: Image.PreserveAspectFit
        asynchronous: true; smooth: true; mipmap: true
    }
    Loader {
        anchors.fill: parent
        active: view.mediaKind === "video" && !!view.media
        sourceComponent: Video {
            source: m.src
            autoPlay: true
            loops: MediaPlayer.Infinite
            fillMode: VideoOutput.PreserveAspectFit
            muted: m.muted
        }
    }
}
