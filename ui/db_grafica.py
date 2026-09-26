"""
db_grafica.py — la gráfica de Chimera DB, pintada con QPainter en blanco y negro.

QtCharts y QtGraphs se quedan fuera del instalador a propósito (pesan); para barras,
líneas y puntos basta con esto. Cada serie se distingue por su TRAMA (llena, rayada,
hueca, punteada…) y no por un color, que la paleta de Chimera no tiene; lo elegido va
en bloque invertido y lo demás se apaga.

Sólo dibuja y dice qué hay bajo el ratón: los datos llegan hechos de `db/graficas.py`.
"""
from __future__ import annotations

import datetime
import math

from PySide6.QtCore import Property, QPointF, QRectF, Qt, Signal, Slot
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen
from PySide6.QtQml import QmlElement
from PySide6.QtQuick import QQuickPaintedItem

QML_IMPORT_NAME = "chimera"
QML_IMPORT_MAJOR_VERSION = 1

#: Una por serie, en este orden: la primera, llena (la que más se ve, para la serie mayor).
TRAMAS = (Qt.BrushStyle.SolidPattern, Qt.BrushStyle.BDiagPattern, Qt.BrushStyle.NoBrush,
          Qt.BrushStyle.Dense5Pattern, Qt.BrushStyle.DiagCrossPattern, Qt.BrushStyle.HorPattern)
TRAZOS = (Qt.PenStyle.SolidLine, Qt.PenStyle.DashLine, Qt.PenStyle.DotLine, Qt.PenStyle.DashDotLine,
          Qt.PenStyle.DashDotDotLine, Qt.PenStyle.SolidLine)
#: Con más puntos que esto por serie, las líneas van sin marcas (serían una mancha).
MARCAS_HASTA = 60


def numero_legible(v) -> str:
    """Como se lee en Colombia: punto de miles, coma decimal; lo muy grande, en millones."""
    if v is None:
        return ""
    v = float(v)
    if abs(v) >= 1e6:
        return f"{v / 1e6:.1f} M".replace(".", ",")
    if v.is_integer():
        return f"{int(v):,}".replace(",", ".")
    texto = f"{v:,.2f}" if abs(v) >= 1 else f"{v:.4g}"
    return texto.replace(",", "_").replace(".", ",").replace("_", ".")


def marcas(minimo: float, maximo: float, cuantas: int = 5) -> list[float]:
    """Las rayas de un eje en números redondos (1, 2, 2,5, 5 × 10ⁿ)."""
    if maximo <= minimo:
        maximo = minimo + (abs(minimo) or 1)
    bruto = (maximo - minimo) / cuantas
    base = 10 ** math.floor(math.log10(bruto))
    paso = next(m * base for m in (1, 2, 2.5, 5, 10) if bruto <= m * base * (1 + 1e-9))
    inicio, fin = math.floor(minimo / paso) * paso, math.ceil(maximo / paso) * paso
    return [inicio + i * paso for i in range(int(round((fin - inicio) / paso)) + 1)]


@QmlElement
class GraficaDb(QQuickPaintedItem):
    #: Clic en una barra, o en un punto de una línea: (serie, categoría).
    pulsada = Signal(int, int)
    #: Clic en un punto de una gráfica de puntos: su índice.
    pulsadoPunto = Signal(int)
    pulsadoFondo = Signal()
    datosChanged = Signal()
    estiloChanged = Signal()
    eleccionChanged = Signal()
    pistaChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptedMouseButtons(Qt.MouseButton.LeftButton)
        self.setAcceptHoverEvents(True)
        self.setAntialiasing(True)
        self._datos: dict = {}
        self._tinta, self._tenue = QColor("#e6e6e6"), QColor("#7a7a7a")
        self._rejilla, self._fondo = QColor("#2c2c2c"), QColor("#161616")
        self._familia, self._mono, self._tamano = "", "", 11
        self._serie, self._categoria = -1, -1
        self._encima: tuple | None = None
        self._pulsado: tuple | None = None
        self._pista: dict = {}
        self._area = QRectF()
        self._ymin, self._ymax, self._xmin, self._xmax = 0.0, 1.0, 0.0, 1.0

    # ── propiedades ─────────────────────────────────────────────────────────
    def _get_datos(self):
        return self._datos

    def _set_datos(self, datos):
        self._datos = dict(datos or {})
        self._encima, self._pista = None, {}
        self.datosChanged.emit()
        self.pistaChanged.emit()
        self.update()

    datos = Property("QVariantMap", _get_datos, _set_datos, notify=datosChanged)

    def _estilo(nombre):
        def leer(self):
            return getattr(self, nombre)

        def poner(self, valor):
            setattr(self, nombre, valor)
            self.estiloChanged.emit()
            self.update()
        return leer, poner

    tinta = Property(QColor, *_estilo("_tinta"), notify=estiloChanged)
    tenue = Property(QColor, *_estilo("_tenue"), notify=estiloChanged)
    rejilla = Property(QColor, *_estilo("_rejilla"), notify=estiloChanged)
    fondo = Property(QColor, *_estilo("_fondo"), notify=estiloChanged)
    familia = Property(str, *_estilo("_familia"), notify=estiloChanged)
    mono = Property(str, *_estilo("_mono"), notify=estiloChanged)
    tamano = Property(int, *_estilo("_tamano"), notify=estiloChanged)

    def _eleccion(nombre):
        def leer(self):
            return getattr(self, nombre)

        def poner(self, valor):
            if getattr(self, nombre) != valor:
                setattr(self, nombre, int(valor))
                self.eleccionChanged.emit()
                self.update()
        return leer, poner

    #: Lo elegido (la barra que filtra la tabla): serie y categoría; en puntos, −1 y el índice.
    serieElegida = Property(int, *_eleccion("_serie"), notify=eleccionChanged)
    categoriaElegida = Property(int, *_eleccion("_categoria"), notify=eleccionChanged)

    #: Lo que hay bajo el ratón, para la etiqueta de QML: {x, y, titulo, valor}.
    pista = Property("QVariantMap", lambda self: self._pista, notify=pistaChanged)
    del _estilo, _eleccion

    # ── geometría ───────────────────────────────────────────────────────────
    def _fuentes(self) -> tuple[QFont, QFont]:
        texto = QFont(self._familia) if self._familia else QFont()
        texto.setPixelSize(self._tamano)
        mono = QFont(self._mono) if self._mono else QFont()
        mono.setPixelSize(max(9, self._tamano - 1))
        return texto, mono

    def _series(self) -> list[str]:
        return list(self._datos.get("series") or [])

    def _hay_leyenda(self) -> bool:
        s = self._series()
        return len(s) > 1 or (len(s) == 1 and s[0] != "")

    def _disponer(self) -> list[float]:
        """El área de dibujo y las rayas del eje Y (dependen de las etiquetas que caben)."""
        d = self._datos
        if d.get("tipo") == "puntos":
            puntos = d.get("puntos") or []
            ys = [p["y"] for p in puntos] or [0.0]
            xs = [p["x"] for p in puntos] or [0.0]
            self._xmin, self._xmax = min(xs), max(xs)
            if self._xmax == self._xmin:
                self._xmax = self._xmin + 1
            rayas = marcas(min(ys), max(ys))
        else:
            valores = [v for serie in d.get("valores") or [] for v in serie if v is not None] or [0.0]
            bajo, alto = min(valores), max(valores)
            # Barras desde el cero (si no, mienten); líneas lejos del cero, a su escala.
            if d.get("tipo") == "barras" or bajo >= 0 and bajo < alto * 0.5:
                bajo = min(0.0, bajo)
            rayas = marcas(bajo, max(alto, bajo + 1e-9))
        self._ymin, self._ymax = rayas[0], rayas[-1]
        _, mono = self._fuentes()
        fm = QFontMetricsF(mono)
        izquierda = max(fm.horizontalAdvance(numero_legible(r)) for r in rayas) + 16
        arriba = 30 if self._hay_leyenda() else 14
        self._area = QRectF(izquierda, arriba, max(10.0, self.width() - izquierda - 18),
                            max(10.0, self.height() - arriba - 34))
        return rayas

    def _y(self, v: float) -> float:
        a = self._area
        return a.bottom() - (v - self._ymin) / ((self._ymax - self._ymin) or 1) * a.height()

    def _x(self, v: float) -> float:
        a = self._area
        return a.left() + (v - self._xmin) / ((self._xmax - self._xmin) or 1) * a.width()

    def _banda(self) -> float:
        return self._area.width() / max(1, len(self._datos.get("categorias") or []))

    def _rect_barra(self, si: int, ci: int, v: float) -> QRectF:
        banda = self._banda()
        grupo = max(2.0, banda * 0.72)
        ancho = grupo / max(1, len(self._series()))
        x0 = self._area.left() + ci * banda + (banda - grupo) / 2 + si * ancho
        y0, y1 = self._y(max(v, 0.0)), self._y(min(v, 0.0))
        return QRectF(x0 + 0.5, y0, max(1.0, ancho - 1.0), max(1.0, y1 - y0))

    def _punto_linea(self, ci: int, v: float) -> QPointF:
        return QPointF(self._area.left() + (ci + 0.5) * self._banda(), self._y(v))

    # ── pintar ──────────────────────────────────────────────────────────────
    def paint(self, p: QPainter) -> None:
        d = self._datos
        if not d or d.get("error") or self.width() < 40 or self.height() < 40:
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rayas = self._disponer()
        texto, mono = self._fuentes()
        a = self._area
        # Rejilla y eje Y.
        p.setFont(mono)
        for r in rayas:
            y = self._y(r)
            p.setPen(QPen(self._tinta if r == 0 else self._rejilla, 1))
            p.drawLine(QPointF(a.left(), y), QPointF(a.right(), y))
            p.setPen(self._tenue)
            p.drawText(QRectF(0, y - 9, a.left() - 8, 18), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       numero_legible(r))
        tipo = d.get("tipo")
        if tipo == "puntos":
            self._pintar_puntos(p, mono)
        else:
            self._pintar_categorias(p, mono)
            if tipo == "lineas":
                self._pintar_lineas(p)
            else:
                self._pintar_barras(p)
        if self._hay_leyenda():
            self._pintar_leyenda(p, texto, tipo)

    def _hay_eleccion(self) -> bool:
        return self._categoria >= 0

    def _apagada(self, si: int, ci: int) -> bool:
        if not self._hay_eleccion():
            return False
        return ci != self._categoria or (self._serie >= 0 and si != self._serie)

    def _con_alfa(self, color: QColor, apagada: bool) -> QColor:
        c = QColor(color)
        if apagada:
            c.setAlphaF(0.28)
        return c

    def _pintar_barras(self, p: QPainter) -> None:
        for si, valores in enumerate(self._datos.get("valores") or []):
            for ci, v in enumerate(valores):
                if v is None:
                    continue
                r = self._rect_barra(si, ci, v)
                tinta = self._con_alfa(self._tinta, self._apagada(si, ci))
                self._rellenar(p, r, si, tinta)
                if self._encima == ("barra", si, ci):
                    p.setPen(QPen(self._tinta, 2))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawRect(r.adjusted(-1.5, -1.5, 1.5, 1.5))

    def _rellenar(self, p: QPainter, r: QRectF, si: int, tinta: QColor) -> None:
        trama = TRAMAS[si % len(TRAMAS)]
        p.setBrush(QBrush(tinta, trama) if trama != Qt.BrushStyle.NoBrush else Qt.BrushStyle.NoBrush)
        p.setPen(Qt.PenStyle.NoPen if trama == Qt.BrushStyle.SolidPattern else QPen(tinta, 1.2))
        p.drawRect(r)

    def _pintar_lineas(self, p: QPainter) -> None:
        cats = self._datos.get("categorias") or []
        for si, valores in enumerate(self._datos.get("valores") or []):
            apagada = self._hay_eleccion() and self._serie >= 0 and si != self._serie
            tinta = self._con_alfa(self._tinta, apagada)
            camino, abierto = QPainterPath(), False
            for ci, v in enumerate(valores):
                if v is None:
                    abierto = False             # un hueco en los datos es un hueco en la línea
                    continue
                punto = self._punto_linea(ci, v)
                if abierto:
                    camino.lineTo(punto)
                else:
                    camino.moveTo(punto)
                    abierto = True
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(tinta, 1.6, TRAZOS[si % len(TRAZOS)], Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawPath(camino)
            if len(cats) <= MARCAS_HASTA:
                for ci, v in enumerate(valores):
                    if v is not None:
                        grande = self._encima == ("linea", si, ci) or (si == self._serie and ci == self._categoria)
                        self._marca(p, self._punto_linea(ci, v), si, tinta, 5.5 if grande else 3.2)

    def _marca(self, p: QPainter, c: QPointF, si: int, tinta: QColor, r: float) -> None:
        forma = si % 6
        p.setPen(QPen(tinta, 1.4))
        p.setBrush(QBrush(tinta) if forma in (0, 3) else QBrush(self._fondo))
        if forma in (0, 5):
            p.drawEllipse(c, r, r)
        elif forma in (1, 3):
            p.drawRect(QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r))
        elif forma == 2:
            camino = QPainterPath(QPointF(c.x(), c.y() - r))
            camino.lineTo(c.x() + r, c.y() + r)
            camino.lineTo(c.x() - r, c.y() + r)
            camino.closeSubpath()
            p.drawPath(camino)
        else:
            camino = QPainterPath(QPointF(c.x(), c.y() - r))
            camino.lineTo(c.x() + r, c.y())
            camino.lineTo(c.x(), c.y() + r)
            camino.lineTo(c.x() - r, c.y())
            camino.closeSubpath()
            p.drawPath(camino)

    def _pintar_categorias(self, p: QPainter, mono: QFont) -> None:
        """Las etiquetas del eje X: las que caben sin pisarse, y la elegida siempre (invertida)."""
        cats = self._datos.get("categorias") or []
        if not cats:
            return
        fm = QFontMetricsF(mono)
        banda = self._banda()
        largo = max(fm.horizontalAdvance(c) for c in cats[:200]) + 10
        cada = max(1, math.ceil(min(largo, 140) / max(banda, 1)))
        y = self._area.bottom() + 8
        p.setFont(mono)
        for ci, etiqueta in enumerate(cats):
            elegida = ci == self._categoria
            if ci % cada and not elegida:
                continue
            ancho = max(banda * cada, 30) - 4
            texto = fm.elidedText(etiqueta, Qt.TextElideMode.ElideRight, ancho)
            caja = QRectF(self._area.left() + (ci + 0.5) * banda - ancho / 2, y, ancho, 18)
            if elegida:
                caja = QRectF(caja.center().x() - (fm.horizontalAdvance(texto) + 12) / 2, y,
                              fm.horizontalAdvance(texto) + 12, 18)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(self._tinta)
                p.drawRoundedRect(caja, 3, 3)
                p.setPen(self._fondo)
            else:
                p.setPen(self._tenue)
            p.drawText(caja, Qt.AlignmentFlag.AlignCenter, texto)

    def _pintar_puntos(self, p: QPainter, mono: QFont) -> None:
        d = self._datos
        a = self._area
        fecha = bool(d.get("fechaX"))
        p.setFont(mono)
        for r in marcas(self._xmin, self._xmax):
            if r < self._xmin or r > self._xmax:
                continue
            x = self._x(r)
            p.setPen(QPen(self._rejilla, 1))
            p.drawLine(QPointF(x, a.top()), QPointF(x, a.bottom()))
            etiqueta = (datetime.datetime.fromtimestamp(r).strftime("%Y-%m-%d") if fecha else numero_legible(r))
            p.setPen(self._tenue)
            p.drawText(QRectF(x - 60, a.bottom() + 8, 120, 18), Qt.AlignmentFlag.AlignCenter, etiqueta)
        for i, pt in enumerate(d.get("puntos") or []):
            c = QPointF(self._x(pt["x"]), self._y(pt["y"]))
            apagada = self._hay_eleccion() and i != self._categoria
            tinta = self._con_alfa(self._tinta, apagada)
            tinta.setAlphaF(tinta.alphaF() * 0.75)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(tinta)
            p.drawEllipse(c, 2.6, 2.6)
        for i in {self._categoria, self._encima[1] if self._encima and self._encima[0] == "punto" else -1}:
            puntos = d.get("puntos") or []
            if 0 <= i < len(puntos):
                c = QPointF(self._x(puntos[i]["x"]), self._y(puntos[i]["y"]))
                p.setPen(QPen(self._tinta, 1.5))
                p.setBrush(QBrush(self._tinta) if i == self._categoria else Qt.BrushStyle.NoBrush)
                p.drawEllipse(c, 5.5, 5.5)

    def _pintar_leyenda(self, p: QPainter, texto: QFont, tipo: str) -> None:
        fm = QFontMetricsF(texto)
        p.setFont(texto)
        x, y = self._area.left(), 6.0
        for si, nombre in enumerate(self._series()):
            muestra = QRectF(x, y + 2, 14, 12)
            tinta = self._con_alfa(self._tinta, self._hay_eleccion() and self._serie >= 0 and si != self._serie)
            if tipo == "lineas":
                p.setPen(QPen(tinta, 1.6, TRAZOS[si % len(TRAZOS)]))
                p.drawLine(QPointF(x, y + 8), QPointF(x + 22, y + 8))
                self._marca(p, QPointF(x + 11, y + 8), si, tinta, 3.2)
                muestra = QRectF(x, y + 2, 22, 12)
            else:
                self._rellenar(p, muestra, si, tinta)
            etiqueta = fm.elidedText(nombre or "—", Qt.TextElideMode.ElideRight, 160)
            p.setPen(tinta)
            p.drawText(QRectF(muestra.right() + 6, y, 170, 16), Qt.AlignmentFlag.AlignVCenter, etiqueta)
            x = muestra.right() + 6 + fm.horizontalAdvance(etiqueta) + 18
            if x > self.width() - 60:
                break

    # ── el ratón ────────────────────────────────────────────────────────────
    def _que_hay(self, pos: QPointF) -> tuple | None:
        d = self._datos
        if not d or d.get("error") or self._area.isEmpty():
            return None
        tipo = d.get("tipo")
        if tipo == "puntos":
            mejor, distancia = None, 9.0
            for i, pt in enumerate(d.get("puntos") or []):
                dx, dy = self._x(pt["x"]) - pos.x(), self._y(pt["y"]) - pos.y()
                if abs(dx) < distancia and abs(dy) < distancia:
                    dist = math.hypot(dx, dy)
                    if dist < distancia:
                        mejor, distancia = ("punto", i), dist
            return mejor
        cats = d.get("categorias") or []
        if not cats or not (self._area.left() <= pos.x() <= self._area.right()) \
                or not (self._area.top() - 10 <= pos.y() <= self._area.bottom()):
            return None
        banda = self._banda()
        ci = min(len(cats) - 1, int((pos.x() - self._area.left()) / banda))
        valores = d.get("valores") or []
        if tipo == "lineas":
            mejor, distancia = None, 16.0
            for si, serie in enumerate(valores):
                v = serie[ci] if ci < len(serie) else None
                if v is not None and abs(self._y(v) - pos.y()) < distancia:
                    mejor, distancia = ("linea", si, ci), abs(self._y(v) - pos.y())
            return mejor
        # Una sola serie: toda la banda es la barra (una barra fina también se acierta).
        if len(valores) == 1:
            return ("barra", 0, ci) if valores[0][ci] is not None else None
        grupo = max(2.0, banda * 0.72)
        x0 = self._area.left() + ci * banda + (banda - grupo) / 2
        if not x0 <= pos.x() < x0 + grupo:
            return None
        si = min(len(valores) - 1, int((pos.x() - x0) / (grupo / len(valores))))
        return ("barra", si, ci) if valores[si][ci] is not None else None

    def _poner_pista(self, que: tuple | None, pos: QPointF) -> None:
        if que == self._encima and (not que or self._pista):
            if que:
                self._pista = {**self._pista, "x": pos.x(), "y": pos.y()}
                self.pistaChanged.emit()
            return
        self._encima = que
        d = self._datos
        if que is None:
            self._pista = {}
        elif que[0] == "punto":
            pt = d["puntos"][que[1]]
            self._pista = {"x": pos.x(), "y": pos.y(), "titulo": pt["etiqueta"],
                           "valor": f"{d.get('ejeX', '')} · {d.get('ejeY', '')}",
                           "filtra": bool(pt.get("filtro"))}
        else:
            _, si, ci = que
            serie = self._series()[si] if si < len(self._series()) else ""
            v = d["valores"][si][ci]
            self._pista = {"x": pos.x(), "y": pos.y(),
                           "titulo": d["categorias"][ci] + (f"  ·  {serie}" if serie else ""),
                           "valor": f"{numero_legible(v)}  {d.get('ejeY', '')}",
                           "filtra": bool(d["filtros"][si][ci])}
        self.pistaChanged.emit()
        self.update()

    def hoverEnterEvent(self, evento) -> None:
        # Se puede entrar ya encima de una barra: sin esto, la etiqueta esperaba a moverse otra vez.
        self.hoverMoveEvent(evento)

    def hoverMoveEvent(self, evento) -> None:
        self._poner_pista(self._que_hay(evento.position()), evento.position())

    def hoverLeaveEvent(self, evento) -> None:
        self._poner_pista(None, QPointF())

    def mousePressEvent(self, evento) -> None:
        self._pulsado = self._que_hay(evento.position())
        evento.accept()

    def mouseReleaseEvent(self, evento) -> None:
        que = self._que_hay(evento.position())
        if que is not None and que == self._pulsado:
            if que[0] == "punto":
                self.pulsadoPunto.emit(que[1])
            else:
                self.pulsada.emit(que[1], que[2])
        elif que is None and self._pulsado is None:
            self.pulsadoFondo.emit()
        self._pulsado = None

    # ── para las pruebas ────────────────────────────────────────────────────
    @Slot(int, int, result=QPointF)
    def centroDe(self, serie: int, categoria: int) -> QPointF:
        """Dónde está (en coordenadas de este elemento) la barra, el punto de línea o el punto."""
        self._disponer()
        d = self._datos
        if d.get("tipo") == "puntos":
            pt = (d.get("puntos") or [])[categoria]
            return QPointF(self._x(pt["x"]), self._y(pt["y"]))
        v = d["valores"][serie][categoria] or 0.0
        if d.get("tipo") == "lineas":
            return self._punto_linea(categoria, v)
        return self._rect_barra(serie, categoria, v).center()
