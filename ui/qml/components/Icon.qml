// Icon.qml — un icono vectorial, del color que se le pida.
//
// El dibujo lo hace Python y llega por el proveedor de imágenes, así que aquí
// sólo se decide el tamaño y el color.  Ninguna parte de esta interfaz usa un
// emoji como icono: cambian de aspecto entre sistemas, llegan en color y no se
// pueden teñir.
import QtQuick

Image {
    id: icon

    property string name: ""
    property color tint: theme.ink_dim
    property int size: 16

    // El color va dentro de la dirección de la imagen, así que cambiar de
    // color es pedir otra imagen — y por eso puede animarse como cualquier
    // otra propiedad sin que exista un segundo archivo con la versión ámbar.
    source: name ? "image://icono/" + name + "/" + tintHex : ""
    readonly property string tintHex: {
        var value = tint.toString();     // "#rrggbb" o "#aarrggbb"
        return value.length > 7 ? value.substr(3) : value.substr(1);
    }

    sourceSize.width: size * Screen.devicePixelRatio
    sourceSize.height: size * Screen.devicePixelRatio
    width: size
    height: size
    smooth: true
    mipmap: true
    fillMode: Image.PreserveAspectFit
    cache: true

    Behavior on opacity { NumberAnimation { duration: theme.fast } }
}
