// IconoFundido.qml — un Icon que cambia de color (o de dibujo) con un fundido de 110 ms.
//
// Animar `tint` pediría una imagen nueva al proveedor en cada fotograma. Aquí sólo hay
// dos imágenes ya hechas: la de antes se queda encima y se desvanece sobre la nueva.
// Para botones y pestañas; en filas de listas largas, el Icon de siempre (una capa menos).
import QtQuick

Icon {
    id: icono

    property string _ultima: ""
    onSourceChanged: {
        var ahora = String(source);
        if (_ultima !== "" && ahora !== "" && ahora !== _ultima) {
            anterior.source = _ultima;
            fundido.restart();
        }
        _ultima = ahora;
    }

    Image {
        id: anterior
        anchors.fill: parent
        sourceSize: icono.sourceSize
        smooth: true
        mipmap: true
        fillMode: Image.PreserveAspectFit
        cache: true
        opacity: 0
        visible: opacity > 0
    }
    NumberAnimation {
        id: fundido
        target: anterior
        property: "opacity"
        from: 1
        to: 0
        duration: theme.fast
        easing.type: Easing.OutCubic
        //: Sólo al terminar solo: un `restart` encadenado no debe borrar la imagen recién puesta.
        onFinished: anterior.source = ""
    }
}
