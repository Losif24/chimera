"""
icons.py — los iconos, dibujados con trazos.  Cero emojis.

Un emoji no es un icono.  Se pinta con la fuente de emojis del sistema, así que
cambia de aspecto entre Windows, macOS y Linux; llega en color y no se puede
teñir con el color del tema; no tiene el mismo peso de trazo que el resto de la
interfaz; y al copiarlo a un tíquet o a un `commit` unas veces sale y otras sale
un cuadrado.  Además le pone cara de simpático a una herramienta que sirve para
decir que hay diecinueve archivos enredados entre sí.

La alternativa habitual es traerse una librería de iconos entera.  Aquí no hace
falta: son veintitantos dibujos de líneas rectas y arcos sobre una rejilla de 24
píxeles.  Se pintan con `QPainterPath`, así que se ven nítidos a cualquier
tamaño y a cualquier densidad de pantalla, y se tiñen del color que se pida
porque el color es un argumento y no parte del dibujo.

Añadir un icono es añadir una función a la tabla de abajo.
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QTransform

GRID = 24.0
Draw = Callable[[QPainterPath], None]


def _line(path: QPainterPath, x1: float, y1: float, x2: float, y2: float) -> None:
    path.moveTo(x1, y1)
    path.lineTo(x2, y2)


def _rect(path: QPainterPath, x: float, y: float, w: float, h: float,
          radius: float = 2.0) -> None:
    path.addRoundedRect(QRectF(x, y, w, h), radius, radius)


def _circle(path: QPainterPath, cx: float, cy: float, r: float) -> None:
    path.addEllipse(QPointF(cx, cy), r, r)


# ── la tabla ────────────────────────────────────────────────────────────────
def _search(p: QPainterPath) -> None:
    _circle(p, 10.5, 10.5, 6.0)
    _line(p, 15, 15, 20, 20)


def _zoom_in(p: QPainterPath) -> None:
    """La lupa con un más dentro.

    El botón de acercar era un `+` a secas y el de alejar era la cruz de cerrar
    girada cuarenta y cinco grados — que es otro `+`.  Dos botones pegados uno
    encima del otro con el mismo dibujo: para saber cuál alejaba había que
    pulsarlo.  Una lupa dice «esto es el zoom» antes de leer nada, y el signo de
    dentro dice hacia dónde.
    """
    _circle(p, 10.5, 10.5, 6.0)
    _line(p, 15, 15, 20.5, 20.5)
    _line(p, 7.6, 10.5, 13.4, 10.5)
    _line(p, 10.5, 7.6, 10.5, 13.4)


def _zoom_out(p: QPainterPath) -> None:
    """La misma lupa con un menos: la única diferencia es la barra vertical."""
    _circle(p, 10.5, 10.5, 6.0)
    _line(p, 15, 15, 20.5, 20.5)
    _line(p, 7.6, 10.5, 13.4, 10.5)


def _minus(p: QPainterPath) -> None:
    _line(p, 5, 12, 19, 12)


def _refresh(p: QPainterPath) -> None:
    p.arcMoveTo(QRectF(4, 4, 16, 16), 60)
    p.arcTo(QRectF(4, 4, 16, 16), 60, 280)
    p.moveTo(19, 3)
    p.lineTo(19, 9)
    p.lineTo(13, 9)


def _folder(p: QPainterPath) -> None:
    p.moveTo(3, 19)
    p.lineTo(3, 6)
    p.lineTo(9.5, 6)
    p.lineTo(11.5, 8.5)
    p.lineTo(21, 8.5)
    p.lineTo(21, 19)
    p.closeSubpath()


def _file(p: QPainterPath) -> None:
    p.moveTo(6, 3)
    p.lineTo(14, 3)
    p.lineTo(19, 8)
    p.lineTo(19, 21)
    p.lineTo(6, 21)
    p.closeSubpath()
    p.moveTo(14, 3)
    p.lineTo(14, 8)
    p.lineTo(19, 8)


def _file_plus(p: QPainterPath) -> None:
    """Nuevo archivo: la hoja abierta abajo a la derecha, donde va el «+»."""
    p.moveTo(13, 21)
    p.lineTo(6, 21)
    p.lineTo(6, 3)
    p.lineTo(14, 3)
    p.lineTo(19, 8)
    p.lineTo(19, 13)
    p.moveTo(14, 3)
    p.lineTo(14, 8)
    p.lineTo(19, 8)
    _line(p, 18, 15.5, 18, 21.5)
    _line(p, 15, 18.5, 21, 18.5)


def _folder_plus(p: QPainterPath) -> None:
    """Nueva carpeta: igual, con la carpeta."""
    p.moveTo(12, 19)
    p.lineTo(3, 19)
    p.lineTo(3, 6)
    p.lineTo(9.5, 6)
    p.lineTo(11.5, 8.5)
    p.lineTo(21, 8.5)
    p.lineTo(21, 13)
    _line(p, 18, 15, 18, 21)
    _line(p, 15, 18, 21, 18)


def _plus(p: QPainterPath) -> None:
    _line(p, 12, 5, 12, 19)
    _line(p, 5, 12, 19, 12)


def _trash(p: QPainterPath) -> None:
    _line(p, 4, 6.5, 20, 6.5)
    p.moveTo(6.5, 6.5)
    p.lineTo(7.5, 20.5)
    p.lineTo(16.5, 20.5)
    p.lineTo(17.5, 6.5)
    _line(p, 9.5, 6.5, 9.5, 3.5)
    _line(p, 9.5, 3.5, 14.5, 3.5)
    _line(p, 14.5, 3.5, 14.5, 6.5)
    _line(p, 10.5, 10, 10.5, 17)
    _line(p, 13.5, 10, 13.5, 17)


def _back(p: QPainterPath) -> None:
    p.moveTo(14.5, 5)
    p.lineTo(7.5, 12)
    p.lineTo(14.5, 19)


def _forward(p: QPainterPath) -> None:
    p.moveTo(9.5, 5)
    p.lineTo(16.5, 12)
    p.lineTo(9.5, 19)


def _more(p: QPainterPath) -> None:
    """Tres puntos: lo que no cupo, recogido en un sitio en vez de cortado."""
    for cx in (5.5, 12, 18.5):
        _circle(p, cx, 12, 1.8)


def _eye(p: QPainterPath) -> None:
    """El ojo del panel colapsable: mismo dibujo tanto para abrir como para
    cerrar, que es un interruptor y no dos acciones distintas."""
    p.moveTo(2.2, 12)
    p.cubicTo(6, 5, 18, 5, 21.8, 12)
    p.cubicTo(18, 19, 6, 19, 2.2, 12)
    p.closeSubpath()
    _circle(p, 12, 12, 3.4)


def _close(p: QPainterPath) -> None:
    _line(p, 6, 6, 18, 18)
    _line(p, 18, 6, 6, 18)


def _pin(p: QPainterPath) -> None:
    _circle(p, 12, 9.5, 4.0)
    p.moveTo(12, 13.5)
    p.lineTo(12, 21)


def _copy(p: QPainterPath) -> None:
    _rect(p, 8, 8, 12, 13)
    p.moveTo(16, 8)
    p.lineTo(16, 4)
    p.lineTo(4, 4)
    p.lineTo(4, 16)
    p.lineTo(8, 16)


def _image(p: QPainterPath) -> None:
    _rect(p, 3.5, 5, 17, 14)
    _circle(p, 9, 10, 1.6)
    p.moveTo(4.5, 17)
    p.lineTo(10, 12)
    p.lineTo(14, 15.5)
    p.lineTo(16.5, 13)
    p.lineTo(19.5, 16)


def _save(p: QPainterPath) -> None:
    _line(p, 12, 3, 12, 15)
    p.moveTo(7.5, 10.5)
    p.lineTo(12, 15)
    p.lineTo(16.5, 10.5)
    p.moveTo(4, 18.5)
    p.lineTo(4, 21)
    p.lineTo(20, 21)
    p.lineTo(20, 18.5)


def _settings(p: QPainterPath) -> None:
    _circle(p, 12, 12, 3.2)
    for index in range(6):
        from math import cos, pi, sin
        angle = pi * index / 3
        _line(p, 12 + cos(angle) * 6.0, 12 + sin(angle) * 6.0,
              12 + cos(angle) * 9.2, 12 + sin(angle) * 9.2)


def _layers(p: QPainterPath) -> None:
    p.moveTo(12, 3.5)
    p.lineTo(21, 8)
    p.lineTo(12, 12.5)
    p.lineTo(3, 8)
    p.closeSubpath()
    p.moveTo(3, 12.5)
    p.lineTo(12, 17)
    p.lineTo(21, 12.5)
    p.moveTo(3, 16.5)
    p.lineTo(12, 21)
    p.lineTo(21, 16.5)


def _tree(p: QPainterPath) -> None:
    _line(p, 5, 4, 5, 19)
    _line(p, 5, 8, 12, 8)
    _line(p, 5, 13, 12, 13)
    _line(p, 5, 18, 12, 18)
    _rect(p, 12, 5.5, 7, 5)
    _rect(p, 12, 10.5, 7, 5)
    _rect(p, 12, 15.5, 7, 5)


def _weight(p: QPainterPath) -> None:
    _rect(p, 3.5, 3.5, 10, 10)
    _rect(p, 15, 3.5, 5.5, 6)
    _rect(p, 15, 11, 5.5, 9.5)
    _rect(p, 3.5, 15, 10, 5.5)


def _target(p: QPainterPath) -> None:
    _circle(p, 12, 12, 8.0)
    _circle(p, 12, 12, 3.4)
    _line(p, 12, 1.5, 12, 5)
    _line(p, 12, 19, 12, 22.5)
    _line(p, 1.5, 12, 5, 12)
    _line(p, 19, 12, 22.5, 12)


def _warning(p: QPainterPath) -> None:
    p.moveTo(12, 3.5)
    p.lineTo(21.5, 20)
    p.lineTo(2.5, 20)
    p.closeSubpath()
    _line(p, 12, 9.5, 12, 14.5)
    _line(p, 12, 17, 12, 17.6)


def _info(p: QPainterPath) -> None:
    _circle(p, 12, 12, 8.6)
    _line(p, 12, 11, 12, 16.5)
    _line(p, 12, 7.6, 12, 8.2)


def _branch(p: QPainterPath) -> None:
    """La rama de git: un tronco y una rama que sale y se curva hacia él."""
    _circle(p, 7, 5.5, 2.2)
    _circle(p, 7, 18.5, 2.2)
    _circle(p, 17, 7.5, 2.2)
    _line(p, 7, 7.7, 7, 16.3)
    p.moveTo(17, 9.7)
    p.cubicTo(17, 14, 8, 11.5, 7.2, 16)


def _chevron_down(p: QPainterPath) -> None:
    p.moveTo(6, 9.5)
    p.lineTo(12, 15.5)
    p.lineTo(18, 9.5)


def _chevron_right(p: QPainterPath) -> None:
    p.moveTo(9.5, 6)
    p.lineTo(15.5, 12)
    p.lineTo(9.5, 18)


def _cycle(p: QPainterPath) -> None:
    p.arcMoveTo(QRectF(4, 4, 16, 16), 120)
    p.arcTo(QRectF(4, 4, 16, 16), 120, -240)
    p.moveTo(6.5, 4.5)
    p.lineTo(4.5, 8.5)
    p.lineTo(9, 9.5)


def _link(p: QPainterPath) -> None:
    """Dos eslabones: «copiar la ruta» (el de copiar ya es copiar el archivo)."""
    giro = QTransform().translate(12, 12).rotate(-45)
    for x in (-8.5, -1.5):
        eslabon = QPainterPath()
        eslabon.addRoundedRect(QRectF(x, -3.4, 10, 6.8), 3.4, 3.4)
        p.addPath(giro.map(eslabon))


def _external(p: QPainterPath) -> None:
    p.moveTo(13, 4.5)
    p.lineTo(19.5, 4.5)
    p.lineTo(19.5, 11)
    _line(p, 19.5, 4.5, 11, 13)
    p.moveTo(16, 14.5)
    p.lineTo(16, 19.5)
    p.lineTo(4.5, 19.5)
    p.lineTo(4.5, 8)
    p.lineTo(9.5, 8)


def _filter(p: QPainterPath) -> None:
    p.moveTo(3.5, 5)
    p.lineTo(20.5, 5)
    p.lineTo(14, 12.5)
    p.lineTo(14, 19.5)
    p.lineTo(10, 17)
    p.lineTo(10, 12.5)
    p.closeSubpath()


def _book(p: QPainterPath) -> None:
    p.moveTo(4, 4.5)
    p.lineTo(11, 4.5)
    p.lineTo(11, 20)
    p.lineTo(4, 20)
    p.closeSubpath()
    p.moveTo(13, 4.5)
    p.lineTo(20, 4.5)
    p.lineTo(20, 20)
    p.lineTo(13, 20)
    p.closeSubpath()


def _expand(p: QPainterPath) -> None:
    """Dos flechas hacia las esquinas: «esto crece hasta llenar la pantalla».

    Distinto de `_fit` a propósito —ese es «encaja el dibujo en el hueco que
    ya hay», éste es «agranda el hueco»— aunque los dos tengan que ver con
    ocupar más sitio.
    """
    p.moveTo(9, 9)
    p.lineTo(3.5, 3.5)
    p.moveTo(3.5, 3.5)
    p.lineTo(3.5, 8)
    p.moveTo(3.5, 3.5)
    p.lineTo(8, 3.5)
    p.moveTo(15, 15)
    p.lineTo(20.5, 20.5)
    p.moveTo(20.5, 20.5)
    p.lineTo(20.5, 16)
    p.moveTo(20.5, 20.5)
    p.lineTo(16, 20.5)


def _compress(p: QPainterPath) -> None:
    """La misma pareja de flechas de `_expand`, mirando hacia dentro."""
    p.moveTo(3.5, 3.5)
    p.lineTo(9, 9)
    p.moveTo(9, 9)
    p.lineTo(9, 4.5)
    p.moveTo(9, 9)
    p.lineTo(4.5, 9)
    p.moveTo(20.5, 20.5)
    p.lineTo(15, 15)
    p.moveTo(15, 15)
    p.lineTo(15, 19.5)
    p.moveTo(15, 15)
    p.lineTo(19.5, 15)


def _scatter(p: QPainterPath) -> None:
    """Puntos sueltos sobre dos ejes: el mapa de calor.

    Los puntos son círculos de radio 1,6 y el trazo mide 1,7, así que a
    cualquier tamaño salen macizos —que es lo que tiene que parecer un punto de
    una nube— sin tener que meterlos en `FILLED` y perder el contorno.
    """
    _line(p, 4, 3.5, 4, 20)
    _line(p, 4, 20, 20.5, 20)
    _circle(p, 8.5, 15.5, 1.6)
    _circle(p, 12, 10, 1.6)
    _circle(p, 16.5, 13, 1.6)
    _circle(p, 17.5, 6, 1.6)


def _share(p: QPainterPath) -> None:
    """Tres barras tumbadas de largo distinto: el reparto por zonas."""
    _rect(p, 3.5, 5, 16, 3.8, 1.4)
    _rect(p, 3.5, 10.1, 11, 3.8, 1.4)
    _rect(p, 3.5, 15.2, 6.5, 3.8, 1.4)


def _histogram(p: QPainterPath) -> None:
    """Tres barras de pie sobre el suelo: la distribución de tamaños.

    De pie y no tumbadas para que no se confunda con `_share` a 14 píxeles,
    que es el tamaño al que se ven las dos en la misma fila de pestañas.
    """
    _line(p, 3.5, 20.5, 20.5, 20.5)
    _rect(p, 5.5, 14, 3.6, 6.5, 1.0)
    _rect(p, 10.2, 7.5, 3.6, 13, 1.0)
    _rect(p, 14.9, 11, 3.6, 9.5, 1.0)


def _history(p: QPainterPath) -> None:
    """Una línea que pasa por cuatro commits sobre el suelo: la historia."""
    _line(p, 3.5, 20.5, 20.5, 20.5)
    p.moveTo(4.5, 15.5)
    p.lineTo(9.5, 12)
    p.lineTo(14, 14)
    p.lineTo(19.5, 6.5)
    for x, y in ((4.5, 15.5), (9.5, 12), (14, 14), (19.5, 6.5)):
        _circle(p, x, y, 1.3)


def _fit(p: QPainterPath) -> None:
    p.moveTo(3.5, 9)
    p.lineTo(3.5, 3.5)
    p.lineTo(9, 3.5)
    p.moveTo(15, 3.5)
    p.lineTo(20.5, 3.5)
    p.lineTo(20.5, 9)
    p.moveTo(20.5, 15)
    p.lineTo(20.5, 20.5)
    p.lineTo(15, 20.5)
    p.moveTo(9, 20.5)
    p.lineTo(3.5, 20.5)
    p.lineTo(3.5, 15)


def _terminal(p: QPainterPath) -> None:
    _rect(p, 3, 4, 18, 16, 2.5)
    p.moveTo(7, 9.5)
    p.lineTo(10.5, 12.5)
    p.lineTo(7, 15.5)
    _line(p, 12.5, 15.5, 17, 15.5)


def _check(p: QPainterPath) -> None:
    p.moveTo(5, 12.5)
    p.lineTo(10, 17.5)
    p.lineTo(19, 7)


# Los tres botones de ventana, finos y a la escala de los de Windows: un icono
# de 10 px en un botón de 46×30.
def _win_minimize(p: QPainterPath) -> None:
    _line(p, 5, 12, 19, 12)


def _win_maximize(p: QPainterPath) -> None:
    _rect(p, 5, 5, 14, 14, 1.2)


def _win_restore(p: QPainterPath) -> None:
    _rect(p, 5, 8, 11, 11, 1.2)
    p.moveTo(8, 5)
    p.lineTo(19, 5)
    p.lineTo(19, 16)


# Mostrar/ocultar paneles, como la esquina de VS Code: el marco de la ventana
# con la raya que separa el panel de la izquierda, de abajo o de la derecha.
def _panel_left(p: QPainterPath) -> None:
    _rect(p, 3, 4.5, 18, 15, 2.5)
    _line(p, 9, 4.5, 9, 19.5)


def _panel_bottom(p: QPainterPath) -> None:
    _rect(p, 3, 4.5, 18, 15, 2.5)
    _line(p, 3, 14, 21, 14)


def _panel_right(p: QPainterPath) -> None:
    _rect(p, 3, 4.5, 18, 15, 2.5)
    _line(p, 15, 4.5, 15, 19.5)


def _run(p: QPainterPath) -> None:
    """Ejecutar: el triángulo de «play», para los comandos del proyecto."""
    p.moveTo(7, 5)
    p.lineTo(19, 12)
    p.lineTo(7, 19)
    p.closeSubpath()


def _build(p: QPainterPath) -> None:
    """Compilar: un martillo (mango en diagonal y cabeza), el de los botones de construir."""
    _line(p, 5, 19.5, 13.5, 11)
    p.moveTo(10.5, 5.5)
    p.lineTo(15.5, 4.5)
    p.lineTo(19.5, 8.5)
    p.lineTo(16, 12)
    p.lineTo(12, 8)
    p.closeSubpath()


def _pause(p: QPainterPath) -> None:
    """Pausar: dos barras."""
    _rect(p, 7, 5, 3.5, 14, 1)
    _rect(p, 13.5, 5, 3.5, 14, 1)


def _stop(p: QPainterPath) -> None:
    """Detener: un cuadrado."""
    _rect(p, 6, 6, 12, 12, 2)


def _step_over(p: QPainterPath) -> None:
    """Pasar por encima: un arco que salta sobre el punto."""
    p.arcMoveTo(QRectF(4, 5, 16, 14), 180)
    p.arcTo(QRectF(4, 5, 16, 14), 180, -180)
    p.moveTo(16.5, 9)
    p.lineTo(20, 12)
    p.lineTo(23, 8.5)
    _circle(p, 12, 18.5, 1.8)


def _step_into(p: QPainterPath) -> None:
    """Entrar: una flecha que baja hasta el punto."""
    _line(p, 12, 3, 12, 13)
    p.moveTo(8, 9.5)
    p.lineTo(12, 13.5)
    p.lineTo(16, 9.5)
    _circle(p, 12, 19, 1.8)


def _step_out(p: QPainterPath) -> None:
    """Salir: una flecha que sube desde el punto."""
    _line(p, 12, 15, 12, 4)
    p.moveTo(8, 8)
    p.lineTo(12, 4)
    p.lineTo(16, 8)
    _circle(p, 12, 19.5, 1.8)


def _bug(p: QPainterPath) -> None:
    """Depurar: un bicho sencillo (cuerpo, cabeza y patas)."""
    p.addRoundedRect(QRectF(7.5, 8.5, 9, 11), 4.5, 4.5)
    _line(p, 12, 11, 12, 19.5)
    p.arcMoveTo(QRectF(9, 4, 6, 6), 0)
    p.arcTo(QRectF(9, 4, 6, 6), 0, 180)
    for y in (11, 14.5, 18):
        _line(p, 7.5, y, 4, y - 1.5)
        _line(p, 16.5, y, 20, y - 1.5)


def _acoplar(p: QPainterPath) -> None:
    """Devolver un panel suelto a su ventana: una flecha que entra en el marco."""
    _rect(p, 3, 4.5, 18, 15, 2.5)
    _line(p, 20, 1.5, 12, 9.5)
    p.moveTo(12, 5.5)
    p.lineTo(12, 9.5)
    p.lineTo(16, 9.5)


def _mini(p: QPainterPath) -> None:
    """Modo mini: la ventana encogida en una esquina del marco."""
    _rect(p, 3, 4.5, 18, 15, 2.5)
    _rect(p, 11.5, 11.5, 7, 5.5, 1.2)


def _split(p: QPainterPath) -> None:
    """Un marco partido en dos: varias terminales a la vista, lado a lado."""
    _rect(p, 3, 4, 18, 16, 2.5)
    _line(p, 12, 4, 12, 20)


def _code(p: QPainterPath) -> None:
    p.moveTo(9, 6.5)
    p.lineTo(3.5, 12)
    p.lineTo(9, 17.5)
    p.moveTo(15, 6.5)
    p.lineTo(20.5, 12)
    p.lineTo(15, 17.5)


def _map(p: QPainterPath) -> None:
    """El minimapa: unas líneas cortas —código a lo lejos— y el marco que
    marca qué trozo de todo eso se está viendo ahora mismo."""
    _rect(p, 3, 3, 18, 18, 2.5)
    for y, w in ((7.5, 7), (10.5, 9.5), (13.5, 5), (16.5, 8)):
        _line(p, 6, y, 6 + w, y)
    _rect(p, 16, 9, 3, 6, 1)


def _home(p: QPainterPath) -> None:
    """Volver a la pestaña ANÁLISIS/CODE del arranque: la casa de siempre,
    tejado y puerta, sin nada más que decir de sí misma."""
    p.moveTo(3.5, 12)
    p.lineTo(12, 4)
    p.lineTo(20.5, 12)
    p.moveTo(6, 10)
    p.lineTo(6, 20)
    p.lineTo(18, 20)
    p.lineTo(18, 10)
    p.moveTo(10, 20)
    p.lineTo(10, 14)
    p.lineTo(14, 14)
    p.lineTo(14, 20)


def _edit(p: QPainterPath) -> None:
    """Un lápiz: renombrar."""
    p.moveTo(4.5, 19.5)
    p.lineTo(5.5, 15)
    p.lineTo(15.5, 5)
    p.lineTo(19, 8.5)
    p.lineTo(9, 18.5)
    p.closeSubpath()
    _line(p, 13.5, 7, 17, 10.5)


def _database(p: QPainterPath) -> None:
    """Un cilindro con dos juntas: la forma con la que se dibuja una base de datos."""
    p.addEllipse(QRectF(5, 3.5, 14, 5))
    _line(p, 5, 6, 5, 18)
    _line(p, 19, 6, 19, 18)
    p.moveTo(5, 12)
    p.arcTo(QRectF(5, 9.5, 14, 5), 180, 180)
    p.moveTo(5, 18)
    p.arcTo(QRectF(5, 15.5, 14, 5), 180, 180)


def _table(p: QPainterPath) -> None:
    """Una tabla: la fila de cabecera y la rejilla."""
    _rect(p, 3.5, 5, 17, 14, 1.5)
    _line(p, 3.5, 9.5, 20.5, 9.5)
    _line(p, 3.5, 14.25, 20.5, 14.25)
    _line(p, 10, 9.5, 10, 19)


def _move(p: QPainterPath) -> None:
    """Una carpeta con una flecha que entra: mover a otra carpeta."""
    p.moveTo(3, 19)
    p.lineTo(3, 6)
    p.lineTo(9.5, 6)
    p.lineTo(11.5, 8.5)
    p.lineTo(21, 8.5)
    p.lineTo(21, 19)
    p.closeSubpath()
    _line(p, 7.5, 14, 15.5, 14)
    p.moveTo(12.5, 11)
    p.lineTo(15.5, 14)
    p.lineTo(12.5, 17)


def _flujo(p: QPainterPath) -> None:
    """Diagrama de flujo: una caja arriba, un rombo de decisión y otra caja abajo, enlazados."""
    _rect(p, 7, 2.5, 10, 4.5, 1.2)
    _line(p, 12, 7, 12, 8.5)
    p.moveTo(12, 8.5)
    p.lineTo(16, 12)
    p.lineTo(12, 15.5)
    p.lineTo(8, 12)
    p.closeSubpath()
    _line(p, 12, 15.5, 12, 17)
    _rect(p, 7, 17, 10, 4.5, 1.2)


def _arbol(p: QPainterPath) -> None:
    """Árbol de carpetas desplegado: la raíz arriba y tres ramas que bajan a sus hijos."""
    _rect(p, 9, 2.5, 6, 4.5, 1.2)
    _line(p, 12, 7, 12, 11)
    _line(p, 5, 11, 19, 11)
    for x in (5.0, 12.0, 19.0):
        _line(p, x, 11, x, 15)
        _rect(p, x - 2.5, 15, 5, 5, 1.0)


ICONS: dict[str, Draw] = {
    "edit": _edit, "move": _move, "flujo": _flujo, "arbol": _arbol,
    "search": _search, "refresh": _refresh, "folder": _folder, "file": _file,
    "file-plus": _file_plus, "folder-plus": _folder_plus,
    "zoom-in": _zoom_in, "zoom-out": _zoom_out, "minus": _minus,
    "plus": _plus, "trash": _trash, "back": _back, "forward": _forward,
    "close": _close, "pin": _pin, "copy": _copy, "image": _image,
    "save": _save, "settings": _settings, "layers": _layers, "tree": _tree,
    "weight": _weight, "target": _target,
    "warning": _warning, "info": _info, "chevron-down": _chevron_down,
    "chevron-right": _chevron_right, "cycle": _cycle, "external": _external,
    "filter": _filter, "book": _book, "fit": _fit, "more": _more, "eye": _eye,
    "terminal": _terminal, "split": _split, "code": _code, "map": _map,
    "home": _home, "check": _check, "run": _run, "branch": _branch,
    "pause": _pause, "stop": _stop, "step-over": _step_over, "step-into": _step_into,
    "step-out": _step_out, "bug": _bug,
    "win-minimize": _win_minimize, "win-maximize": _win_maximize,
    "win-restore": _win_restore, "panel-left": _panel_left,
    "panel-bottom": _panel_bottom, "panel-right": _panel_right,
    "expand": _expand, "compress": _compress, "link": _link,
    "scatter": _scatter, "share": _share, "histogram": _histogram, "history": _history,
    "build": _build, "database": _database, "table": _table,
    "acoplar": _acoplar, "mini": _mini,
}

#: Los que se rellenan en vez de trazarse.  Un icono de carpeta con relleno se
#: lee mejor a tamaño pequeño; uno de lupa con relleno es una mancha.
FILLED = frozenset({"back", "forward", "filter", "more", "pause", "stop"})


#: Los que no son trazos: una imagen blanca sobre transparente que se tiñe igual que
#: los demás. La quimera del sello (la saca `packaging/identidad/emblemas.py icono`).
IMAGENES: dict[str, Path] = {
    "quimera": Path(__file__).resolve().parent.parent / "resources" / "icons" / "quimera.png",
}
_cargadas: dict[str, QImage] = {}


def _imagen(name: str, image: QImage, color: str) -> QImage:
    fuente = _cargadas.get(name)
    if fuente is None:
        fuente = _cargadas[name] = QImage(str(IMAGENES[name]))
    if fuente.isNull():
        return image
    lado = image.width()
    painter = QPainter(image)
    try:
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        painter.drawImage(0, 0, fuente.scaled(lado, lado, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        painter.setCompositionMode(QPainter.CompositionMode_SourceIn)
        painter.fillRect(image.rect(), QColor(color))
    finally:
        painter.end()
    return image


def render(name: str, size: int, color: str, ratio: float = 1.0) -> QImage:
    """Un icono como imagen del tamaño y el color que se pidan."""
    pixels = max(1, int(size * ratio))
    image = QImage(pixels, pixels, QImage.Format_ARGB32_Premultiplied)
    image.setDevicePixelRatio(ratio)
    image.fill(Qt.transparent)

    if name in IMAGENES:
        return _imagen(name, image, color)
    draw = ICONS.get(name)
    if draw is None:
        return image

    painter = QPainter(image)
    try:
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.scale(pixels / GRID, pixels / GRID)
        path = QPainterPath()
        draw(path)
        tint = QColor(color)
        if name in FILLED:
            painter.setPen(Qt.NoPen)
            painter.setBrush(tint)
        else:
            # Trazo de grosor CONSTANTE en pantalla (no en la rejilla): a 12 px un 1,7/24 se
            # quedaba en 0,85 px y se emborronaba. Esquinas vivas y remates planos: la firma.
            px = 1.2 if size <= 13 else 1.4 if size <= 16 else 1.6
            pen = QPen(tint, px * GRID / max(1, size))
            pen.setCapStyle(Qt.SquareCap)
            pen.setJoinStyle(Qt.MiterJoin)
            pen.setMiterLimit(2.5)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
        painter.drawPath(path)
    finally:
        painter.end()
    return image


def names() -> list[str]:
    return sorted([*ICONS, *IMAGENES])
