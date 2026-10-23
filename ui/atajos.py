"""
atajos.py — los atajos de teclado de CODE, con los del usuario encima.

Los de fábrica viven aquí, uno por acción; lo que el usuario cambie se guarda
aparte en `atajos.json` (sólo las diferencias) y se suma encima. Así una versión
nueva puede añadir atajos sin pisar los que alguien ya se ha puesto.
"""
from __future__ import annotations

import json
import os

from PySide6.QtGui import QKeySequence

from ..core.store import registry

#: id → (grupo, etiqueta, secuencias de fábrica)
FABRICA: dict[str, tuple[str, str, list[str]]] = {
    "terminal.alternar": ("Terminal", "Abrir / ocultar la terminal", ["Ctrl+Shift+Ñ"]),
    "terminal.nueva": ("Terminal", "Nueva terminal", ["Ctrl+Shift+`"]),
    "archivo.nuevo": ("Archivo", "Nuevo archivo de texto", ["Ctrl+N"]),
    "archivo.nuevoEnCarpeta": ("Archivo", "Nuevo archivo en la carpeta", ["Ctrl+Alt+N"]),
    "archivo.abrir": ("Archivo", "Abrir archivo…", ["Ctrl+O"]),
    "carpeta.abrir": ("Archivo", "Abrir carpeta…", ["Ctrl+K, Ctrl+O"]),
    "carpeta.cerrar": ("Archivo", "Cerrar carpeta", ["Ctrl+K, F"]),
    "archivo.guardar": ("Archivo", "Guardar", ["Ctrl+S"]),
    "archivo.guardarComo": ("Archivo", "Guardar como…", ["Ctrl+Shift+S"]),
    "archivo.guardarTodo": ("Archivo", "Guardar todo", ["Ctrl+K, S"]),
    "ventana.nueva": ("Archivo", "Nueva ventana", ["Ctrl+Shift+N"]),
    "pestana.cerrar": ("Pestañas", "Cerrar pestaña", ["Ctrl+W", "Ctrl+F4"]),
    "pestana.cerrarTodas": ("Pestañas", "Cerrar todas las pestañas", ["Ctrl+K, W"]),
    "pestana.reabrir": ("Pestañas", "Reabrir pestaña cerrada", ["Ctrl+Shift+T"]),
    "pestana.siguiente": ("Pestañas", "Pestaña siguiente", ["Ctrl+Tab"]),
    "pestana.anterior": ("Pestañas", "Pestaña anterior", ["Ctrl+Shift+Tab"]),
    "editor.dividir": ("Pestañas", "Dividir: llevar la pestaña a la otra mitad", ["Ctrl+\\", "Ctrl+K, D"]),
    "editor.unir": ("Pestañas", "Unir las dos mitades", ["Ctrl+K, U"]),
    "editor.mitadIzquierda": ("Pestañas", "Ir a la mitad izquierda", ["Ctrl+1"]),
    "editor.mitadDerecha": ("Pestañas", "Ir a la mitad derecha", ["Ctrl+2"]),
    "paleta.archivos": ("Buscar", "Ir a un archivo (paleta)", ["Ctrl+P"]),
    "paleta.ordenes": ("Buscar", "Todas las órdenes (paleta)", ["Ctrl+Shift+P", "F1"]),
    "paleta.simbolos": ("Buscar", "Ir a un símbolo del archivo", ["Ctrl+Shift+O"]),
    "buscar.archivo": ("Buscar", "Buscar en el archivo", ["Ctrl+F"]),
    "buscar.proyecto": ("Buscar", "Buscar en el proyecto", ["Ctrl+Shift+F"]),
    "buscar.reemplazarProyecto": ("Buscar", "Reemplazar en el proyecto", ["Ctrl+Shift+H"]),
    "buscar.simbolos": ("Buscar", "BUSCAR: nombres, funciones, clases y comentarios", ["Ctrl+T"]),
    "buscar.relacionado": ("Buscar", "Todo lo relacionado con lo del cursor", ["Alt+F12"]),
    "buscar.pendientes": ("Buscar", "Pendientes del proyecto (TODO, FIXME…)", ["Ctrl+K, T"]),
    "ir.linea": ("Código", "Ir a la línea…", ["Ctrl+G"]),
    "codigo.definicion": ("Código", "Ir a la definición", ["F12"]),
    "codigo.referencias": ("Código", "Buscar referencias", ["Shift+F12"]),
    "codigo.usos": ("Código", "Posibles usos", ["Ctrl+F12"]),
    "codigo.renombrar": ("Código", "Renombrar símbolo", ["F2"]),
    "linea.comentar": ("Código", "Comentar / descomentar", ["Ctrl+/"]),
    "linea.duplicar": ("Código", "Duplicar línea", ["Ctrl+D"]),
    "linea.subir": ("Código", "Subir línea", ["Alt+Up"]),
    "linea.bajar": ("Código", "Bajar línea", ["Alt+Down"]),
    "codigo.plegar": ("Código", "Plegar bloque", ["Ctrl+Shift+["]),
    "codigo.desplegar": ("Código", "Desplegar bloque", ["Ctrl+Shift+]"]),
    "codigo.plegarTodo": ("Código", "Plegar todo", ["Ctrl+K, Ctrl+0"]),
    "codigo.desplegarTodo": ("Código", "Desplegar todo", ["Ctrl+K, Ctrl+J"]),
    "codigo.parejaLlave": ("Código", "Ir a la llave pareja: ( ) [ ] { }", ["Ctrl+Shift+\\"]),
    "cursor.arriba": ("Cursores", "Añadir cursor arriba", ["Ctrl+Alt+Up"]),
    "cursor.abajo": ("Cursores", "Añadir cursor abajo", ["Ctrl+Alt+Down"]),
    "cursor.siguiente": ("Cursores", "Añadir un cursor en la siguiente aparición", ["Ctrl+Alt+D"]),
    "cursor.apariciones": ("Cursores", "Un cursor en cada aparición", ["Ctrl+Shift+L"]),
    "ejecutar.depurar": ("Ejecutar", "Ejecutar (para en errores y puntos) · Continuar", ["F5"]),
    "ejecutar.seguido": ("Ejecutar", "Ejecutar sin pausas · Ejecutar o reiniciar el proyecto", ["Ctrl+F5"]),
    "ejecutar.paso": ("Ejecutar", "Paso a paso · Pasar por encima", ["F10"]),
    "ejecutar.entrar": ("Ejecutar", "Entrar en la función", ["F11"]),
    "ejecutar.salir": ("Ejecutar", "Salir de la función", ["Shift+F11"]),
    "ejecutar.detener": ("Ejecutar", "Detener · Cortar lo que corre en la terminal", ["Shift+F5"]),
    "ejecutar.reiniciar": ("Ejecutar", "Reiniciar · Reiniciar lo que corre en la terminal", ["Ctrl+Shift+F5"]),
    "ejecutar.punto": ("Ejecutar", "Poner o quitar punto de parada", ["F9"]),
    # En un .sql, contra la base elegida, en Chimera DB (los mismos que su editor; F5 también).
    "sql.actual": ("Ejecutar", "SQL en Chimera DB: la sentencia del cursor", ["Ctrl+Return", "Ctrl+Enter"]),
    "sql.todo": ("Ejecutar", "SQL en Chimera DB: lo elegido o el archivo entero",
                 ["Ctrl+Shift+Return", "Ctrl+Shift+Enter"]),
    "proyecto.compilar": ("Ejecutar", "Compilar el proyecto", ["Ctrl+Shift+B"]),
    "proyecto.ejecutar": ("Ejecutar", "Ejecutar el proyecto", ["Ctrl+Shift+R"]),
    "vista.acercar": ("Vista", "Acercar", ["Ctrl+=", "Ctrl++"]),
    "vista.alejar": ("Vista", "Alejar", ["Ctrl+-"]),
    "vista.restablecer": ("Vista", "Restablecer el zoom", ["Ctrl+0"]),
    "vista.arbol": ("Vista", "Mostrar / ocultar el árbol de archivos", ["Ctrl+B"]),
    "vista.ajuste": ("Vista", "Ajuste de línea (para este tipo de archivo)", ["Alt+Z"]),
    "vista.mini": ("Vista", "Modo mini: ventana pequeña sólo para escribir", ["Ctrl+Alt+M"]),
    "vista.enfoque": ("Vista", "Enfoque: sólo el código", ["Ctrl+K, Z"]),
    "vista.encima": ("Vista", "Siempre por encima de las demás ventanas", ["Ctrl+K, P"]),
    "analisis.ver": ("Vista", "Ver en ANÁLISIS", ["Ctrl+Alt+A"]),
    "historia.ver": ("Vista", "Historia del archivo", ["Ctrl+Alt+H"]),
}


def archivo():
    return registry.HOME / "atajos.json"


def normalizar(secuencia: str) -> str:
    """El texto canónico de Qt («ctrl+shift+ñ» → «Ctrl+Shift+Ñ»)."""
    texto = QKeySequence(secuencia.strip()).toString(QKeySequence.SequenceFormat.PortableText)
    return texto or secuencia.strip()


def _cargar_propios() -> dict[str, list[str]]:
    try:
        datos = json.loads(archivo().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(datos, dict):
        return {}
    return {k: [str(s) for s in v] for k, v in datos.items() if k in FABRICA and isinstance(v, list)}


def _guardar_propios(propios: dict[str, list[str]]) -> None:
    ruta = archivo()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_suffix(".json.tmp")
    temporal.write_text(json.dumps(propios, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(temporal, ruta)


def vigentes() -> dict[str, list[str]]:
    propios = _cargar_propios()
    return {k: propios.get(k, fabrica) for k, (_g, _e, fabrica) in FABRICA.items()}


def lista() -> list[dict]:
    """Para la ventana de atajos: todo, con lo propio marcado."""
    propios = _cargar_propios()
    return [{"id": k, "grupo": g, "etiqueta": e, "secuencias": propios.get(k, fabrica),
             "fabrica": fabrica, "cambiado": k in propios}
            for k, (g, e, fabrica) in FABRICA.items()]


def cambiar(accion: str, secuencia: str) -> str:
    """Pone `secuencia` a `accion` (y se la quita a quien la tuviera).
    Devuelve la etiqueta de la acción que la perdió, o `""`."""
    if accion not in FABRICA:
        raise KeyError(accion)
    nueva = normalizar(secuencia)
    actuales = vigentes()
    propios = _cargar_propios()
    quitada = ""
    for otra, secuencias in actuales.items():
        if otra != accion and nueva in secuencias:
            propios[otra] = [s for s in secuencias if s != nueva]
            quitada = FABRICA[otra][1]
    propios[accion] = [nueva] if nueva else []
    _guardar_propios(_limpios(propios))
    return quitada


def restablecer(accion: str | None = None) -> None:
    if accion is None:
        _guardar_propios({})
        return
    propios = _cargar_propios()
    propios.pop(accion, None)
    _guardar_propios(propios)


def _limpios(propios: dict[str, list[str]]) -> dict[str, list[str]]:
    """Fuera las entradas que ya coinciden con las de fábrica."""
    return {k: v for k, v in propios.items() if v != FABRICA[k][2]}


def texto_tecla(tecla: int, modificadores: int) -> str:
    """Una pulsación (Qt.Key + modificadores) como texto de secuencia."""
    from PySide6.QtCore import QKeyCombination, Qt
    combinacion = QKeyCombination(Qt.KeyboardModifier(modificadores), Qt.Key(tecla))
    return QKeySequence(combinacion).toString(QKeySequence.SequenceFormat.PortableText)
