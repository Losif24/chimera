// Perezoso.qml — un diálogo o panel que no se compila ni se crea hasta que hace falta.
//
// Abrir CODE compilaba todos sus diálogos aunque nadie los abriera (medido: casi la
// mitad de los ~2,4 s de crear la ventana). Éste lo deja para el primer `cargar()`;
// `precompilar()` lo adelanta en el hilo de carga de Qt, con la ventana ya a la vista.
import QtQuick

QtObject {
    id: perezoso

    //: El .qml, en esta misma carpeta.
    property string archivo: ""
    //: Dónde cuelga al crearse (el contenido de la ventana, como uno declarado dentro).
    property Item padre: null
    //: Lo creado (null hasta el primer `cargar`).
    property var objeto: null
    property var _componente: null

    //: Recién creado: para conectar sus señales.
    signal creado(var objeto)

    function cargar() {
        if (perezoso.objeto)
            return perezoso.objeto;
        // Si la precompilación aún va de camino, se carga ya: el usuario lo está pidiendo.
        if (!perezoso._componente || perezoso._componente.status === Component.Loading)
            perezoso._componente = Qt.createComponent(Qt.resolvedUrl(perezoso.archivo), Component.PreferSynchronous);
        if (perezoso._componente.status !== Component.Ready) {
            console.warn("Perezoso: " + perezoso.archivo + ": " + perezoso._componente.errorString());
            return null;
        }
        perezoso.objeto = perezoso._componente.createObject(perezoso.padre);
        perezoso.creado(perezoso.objeto);
        return perezoso.objeto;
    }

    function precompilar() {
        if (!perezoso._componente)
            perezoso._componente = Qt.createComponent(Qt.resolvedUrl(perezoso.archivo), Component.Asynchronous);
    }
}
