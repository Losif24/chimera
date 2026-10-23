"""
db_grafica.py — la gráfica de Chimera DB, pintada con QPainter en blanco y negro.

QtCharts y QtGraphs se quedan fuera del instalador a propósito (pesan); para barras,
líneas y puntos basta con esto. Cada serie se distingue por su TRAMA (llena, rayada,
hueca, punteada…) y no por un color, que la paleta de Chimera no tiene; lo elegido va
en bloque invertido y lo demás se apaga.

Sólo dibuja y dice qué hay bajo el ratón: los datos llegan hechos de `db/graficas.py`.
Lo fijo (rejilla, series, leyenda) se pinta una vez en una imagen y se reutiliza; al
mover el ratón sólo se repinta encima lo resaltado.
"""
from __future__ import annotations

import datetime
import math

from PySide6.QtCore import Property, QPointF, QRectF, Qt, Signal, Slot
from PySide6.QtGui import (QBrush, QColor, QFont, QFontMetricsF, QImage, QLinearGradient, QPainter,
                           QPainterPath, QPen, QPolygonF)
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
#: Con una sola serie y hasta tantas barras, cada barra lleva su cifra encima.
CIFRAS_HASTA = 12
#: El PNG se dibuja a esta escala (nítido, no una ampliación de la pantalla).
ESCALA_PNG = 2.0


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


def _raya(v: float) -> float:
    """Una raya de 1 px cae en el centro de un píxel: nítida, no repartida en dos grises."""
    return math.floor(v) + 0.5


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
        # Lo medido (rayas, fuentes, área) vale mientras no cambien datos, estilo ni tamaño;
        # la capa (imagen de lo fijo), además, mientras no cambie lo elegido.
        self._medido: tuple | None = None
        self._capa: QImage | None = None
        self._rayas: list[float] = []
        self._texto, self._mono_f = QFont(), QFont()
        self._fm_texto = self._fm_mono = QFontMetricsF(QFont())
        self._largo_cat = 0.0
        self._px: list[tuple[float, float]] = []

    # ── propiedades ─────────────────────────────────────────────────────────
    def _get_datos(self):
        return self._datos

    def _set_datos(self, datos):
        self._datos = dict(datos or {})
        self._encima, self._pista = None, {}
        self._invalidar(medidas=True)
        self.datosChanged.emit()
        self.pistaChanged.emit()

    datos = Property("QVariantMap", _get_datos, _set_datos, notify=datosChanged)

    def _estilo(nombre):
        def leer(self):
            return getattr(self, nombre)

        def poner(self, valor):
            setattr(self, nombre, valor)
            self._invalidar(medidas=True)
            self.estiloChanged.emit()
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
                self._invalidar()
                self.eleccionChanged.emit()
        return leer, poner

    #: Lo elegido (la barra que filtra la tabla): serie y categoría; en puntos, −1 y el índice.
    serieElegida = Property(int, *_eleccion("_serie"), notify=eleccionChanged)
    categoriaElegida = Property(int, *_eleccion("_categoria"), notify=eleccionChanged)

    #: Lo que hay bajo el ratón, para la etiqueta de QML: {x, y, titulo, valor}.
    pista = Property("QVariantMap", lambda self: self._pista, notify=pistaChanged)
    del _estilo, _eleccion

    def _invalidar(self, medidas: bool = False) -> None:
        if medidas:
            self._medido = None
        self._capa = None
        self.update()

    def geometryChange(self, nueva: QRectF, vieja: QRectF) -> None:
        super().geometryChange(nueva, vieja)
        if nueva.size() != vieja.size():
            self._invalidar(medidas=True)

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

    def _preparar(self) -> None:
        """Mide una sola vez lo que no cambia al mover el ratón."""
        if self._medido == (self.width(), self.height()):
            return
        self._texto, self._mono_f = self._fuentes()
        self._fm_texto, self._fm_mono = QFontMetricsF(self._texto), QFontMetricsF(self._mono_f)
        self._rayas = self._disponer()
        cats = self._datos.get("categorias") or []
        self._largo_cat = max((self._fm_mono.horizontalAdvance(c) for c in cats[:200]), default=0.0) + 10
        self._px = [(self._x(pt["x"]), self._y(pt["y"])) for pt in self._datos.get("puntos") or []] \
            if self._datos.get("tipo") == "puntos" else []
        self._medido = (self.width(), self.height())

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
        izquierda = max(self._fm_mono.horizontalAdvance(numero_legible(r)) for r in rayas) + 16
        arriba = 30 if self._hay_leyenda() else 14
        # Con cifras sobre las barras, un poco más de aire arriba para la más alta.
        if self._cifras_en_barras():
            arriba += 8
        self._area = QRectF(izquierda, arriba, max(10.0, self.width() - izquierda - 18),
                            max(10.0, self.height() - arriba - 34))
        return rayas

    def _cifras_en_barras(self) -> bool:
        d = self._datos
        return (d.get("tipo") == "barras" and len(d.get("valores") or []) == 1
                and 0 < len(d.get("categorias") or []) <= CIFRAS_HASTA)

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
    def _se_dibuja(self) -> bool:
        d = self._datos
        return bool(d) and not d.get("error") and self.width() >= 40 and self.height() >= 40

    def paint(self, p: QPainter) -> None:
        if not self._se_dibuja():
            return
        self._preparar()
        ventana = self.window()
        dpr = ventana.effectiveDevicePixelRatio() if ventana else 1.0
        if self._capa is None or self._capa.devicePixelRatio() != dpr:
            self._capa = QImage(max(1, math.ceil(self.width() * dpr)), max(1, math.ceil(self.height() * dpr)),
                                QImage.Format.Format_ARGB32_Premultiplied)
            self._capa.setDevicePixelRatio(dpr)
            self._capa.fill(Qt.GlobalColor.transparent)
            lienzo = QPainter(self._capa)
            self._pintar_fijo(lienzo)
            lienzo.end()
        p.drawImage(QPointF(0, 0), self._capa)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._pintar_encima(p)

    def _pintar_fijo(self, p: QPainter) -> None:
        """Todo lo que no depende del ratón: rejilla, ejes, series y leyenda."""
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        d = self._datos
        a = self._area
        # Rejilla y eje Y; el cero, en tinta (es la base de las barras).
        p.setFont(self._mono_f)
        for r in self._rayas:
            y = self._y(r)
            p.setPen(QPen(self._tinta if r == 0 else self._rejilla, 1))
            p.drawLine(QPointF(a.left(), _raya(y)), QPointF(a.right(), _raya(y)))
            p.setPen(self._tenue)
            p.drawText(QRectF(0, y - 9, a.left() - 8, 18), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       numero_legible(r))
        tipo = d.get("tipo")
        if tipo == "puntos":
            self._pintar_puntos(p)
        else:
            self._pintar_categorias(p)
            if tipo == "lineas":
                self._pintar_lineas(p)
            else:
                self._pintar_barras(p)
        if self._hay_leyenda():
            self._pintar_leyenda(p, tipo)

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
        cifras = self._cifras_en_barras()
        p.setFont(self._mono_f)
        for si, valores in enumerate(self._datos.get("valores") or []):
            for ci, v in enumerate(valores):
                if v is None:
                    continue
                r = self._rect_barra(si, ci, v)
                tinta = self._con_alfa(self._tinta, self._apagada(si, ci))
                self._rellenar(p, r, si, tinta)
                if cifras:
                    self._cifra_barra(p, r, v, self._apagada(si, ci))

    def _cifra_barra(self, p: QPainter, r: QRectF, v: float, apagada: bool) -> None:
        """La cifra de una barra: fuera, junto a su extremo; si no cabe fuera, dentro y en negativo."""
        texto = numero_legible(v)
        ancho = self._fm_mono.horizontalAdvance(texto)
        if ancho > self._banda() - 2:
            return
        alto = 16.0
        x = r.center().x() - ancho / 2 - 2
        if v >= 0:
            fuera = QRectF(x, r.top() - alto - 2, ancho + 4, alto)
            dentro = QRectF(x, r.top() + 2, ancho + 4, alto)
            cabe = fuera.top() >= 0
        else:
            fuera = QRectF(x, r.bottom() + 2, ancho + 4, alto)
            dentro = QRectF(x, r.bottom() - alto - 2, ancho + 4, alto)
            cabe = fuera.bottom() <= self._area.bottom() + 6
        if cabe:
            p.setPen(self._con_alfa(self._tenue if apagada else self._tinta, apagada))
            p.drawText(fuera, Qt.AlignmentFlag.AlignCenter, texto)
        elif r.height() >= alto + 4:
            p.setPen(self._con_alfa(self._fondo, apagada))
            p.drawText(dentro, Qt.AlignmentFlag.AlignCenter, texto)

    def _rellenar(self, p: QPainter, r: QRectF, si: int, tinta: QColor) -> None:
        trama = TRAMAS[si % len(TRAMAS)]
        p.setBrush(QBrush(tinta, trama) if trama != Qt.BrushStyle.NoBrush else Qt.BrushStyle.NoBrush)
        p.setPen(Qt.PenStyle.NoPen if trama == Qt.BrushStyle.SolidPattern else QPen(tinta, 1.2))
        p.drawRect(r)

    def _tramos(self, valores: list) -> list[list[QPointF]]:
        """Los tramos seguidos de una serie: un hueco en los datos es un hueco en la línea."""
        tramos, actual = [], []
        for ci, v in enumerate(valores):
            if v is None:
                if actual:
                    tramos.append(actual)
                actual = []
            else:
                actual.append(self._punto_linea(ci, v))
        if actual:
            tramos.append(actual)
        return tramos

    def _pintar_lineas(self, p: QPainter) -> None:
        cats = self._datos.get("categorias") or []
        series = self._datos.get("valores") or []
        for si, valores in enumerate(series):
            apagada = self._hay_eleccion() and self._serie >= 0 and si != self._serie
            tinta = self._con_alfa(self._tinta, apagada)
            tramos = self._tramos(valores)
            # Con una sola serie, un velo bajo la línea que se desvanece hacia la base.
            if len(series) == 1:
                base = self._y(min(max(0.0, self._ymin), self._ymax))
                velo = QLinearGradient(0, self._area.top(), 0, base)
                arriba = QColor(tinta)
                arriba.setAlphaF(tinta.alphaF() * 0.16)
                abajo = QColor(tinta)
                abajo.setAlphaF(0.0)
                velo.setColorAt(0, arriba)
                velo.setColorAt(1, abajo)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(velo))
                for tramo in tramos:
                    if len(tramo) < 2:
                        continue
                    relleno = QPainterPath(QPointF(tramo[0].x(), base))
                    for punto in tramo:
                        relleno.lineTo(punto)
                    relleno.lineTo(tramo[-1].x(), base)
                    relleno.closeSubpath()
                    p.drawPath(relleno)
            camino = QPainterPath()
            for tramo in tramos:
                camino.moveTo(tramo[0])
                for punto in tramo[1:]:
                    camino.lineTo(punto)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(tinta, 1.6, TRAZOS[si % len(TRAZOS)], Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawPath(camino)
            if len(cats) <= MARCAS_HASTA:
                for ci, v in enumerate(valores):
                    if v is not None:
                        grande = si == self._serie and ci == self._categoria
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

    def _pintar_categorias(self, p: QPainter) -> None:
        """Las etiquetas del eje X: las que caben sin pisarse, y la elegida siempre (invertida)."""
        cats = self._datos.get("categorias") or []
        if not cats:
            return
        fm = self._fm_mono
        banda = self._banda()
        cada = max(1, math.ceil(min(self._largo_cat, 140) / max(banda, 1)))
        y = self._area.bottom() + 8
        p.setFont(self._mono_f)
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

    def _pintar_puntos(self, p: QPainter) -> None:
        d = self._datos
        a = self._area
        fecha = bool(d.get("fechaX"))
        p.setFont(self._mono_f)
        for r in marcas(self._xmin, self._xmax):
            if r < self._xmin or r > self._xmax:
                continue
            x = self._x(r)
            p.setPen(QPen(self._rejilla, 1))
            p.drawLine(QPointF(_raya(x), a.top()), QPointF(_raya(x), a.bottom()))
            etiqueta = (datetime.datetime.fromtimestamp(r).strftime("%Y-%m-%d") if fecha else numero_legible(r))
            p.setPen(self._tenue)
            p.drawText(QRectF(x - 60, a.bottom() + 8, 120, 18), Qt.AlignmentFlag.AlignCenter, etiqueta)
        # Todos los puntos en dos tandas (vivos y apagados): un trazo redondo por tanda,
        # en vez de un círculo y un pincel por punto.
        vivos, apagados = [], []
        for i, (x, y) in enumerate(self._px):
            (apagados if self._hay_eleccion() and i != self._categoria else vivos).append(QPointF(x, y))
        for tanda, apagada in ((apagados, True), (vivos, False)):
            if not tanda:
                continue
            tinta = self._con_alfa(self._tinta, apagada)
            tinta.setAlphaF(tinta.alphaF() * 0.75)
            p.setPen(QPen(tinta, 5.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawPoints(QPolygonF(tanda))
        if 0 <= self._categoria < len(self._px):
            x, y = self._px[self._categoria]
            p.setPen(QPen(self._tinta, 1.5))
            p.setBrush(QBrush(self._tinta))
            p.drawEllipse(QPointF(x, y), 5.5, 5.5)

    def _pintar_leyenda(self, p: QPainter, tipo: str) -> None:
        fm = self._fm_texto
        p.setFont(self._texto)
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

    def _pintar_encima(self, p: QPainter) -> None:
        """Lo que está bajo el ratón, sobre la capa fija: barato de repintar a cada paso."""
        que = self._encima
        if not que:
            return
        d = self._datos
        a = self._area
        if que[0] == "punto":
            if que[1] < len(self._px):
                x, y = self._px[que[1]]
                p.setPen(QPen(self._tinta, 1.5))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(QPointF(x, y), 5.5, 5.5)
            return
        _, si, ci = que
        banda = self._banda()
        v = d["valores"][si][ci]
        if que[0] == "barra":
            # Un velo tenue sobre toda la banda y un contorno en la barra.
            velo = QColor(self._tinta)
            velo.setAlphaF(0.06)
            p.fillRect(QRectF(a.left() + ci * banda, a.top(), banda, a.height()), velo)
            p.setPen(QPen(self._tinta, 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(self._rect_barra(si, ci, v).adjusted(-1.5, -1.5, 1.5, 1.5))
            return
        # Línea: una guía vertical punteada y la marca de ese punto, más grande.
        x = _raya(a.left() + (ci + 0.5) * banda)
        guia = QColor(self._tenue)
        guia.setAlphaF(0.7)
        p.setPen(QPen(guia, 1, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(x, a.top()), QPointF(x, a.bottom()))
        self._marca(p, self._punto_linea(ci, v), si, self._tinta, 5.5)

    # ── el ratón ────────────────────────────────────────────────────────────
    def _que_hay(self, pos: QPointF) -> tuple | None:
        if not self._se_dibuja():
            return None
        self._preparar()
        d = self._datos
        if self._area.isEmpty():
            return None
        tipo = d.get("tipo")
        if tipo == "puntos":
            mejor, distancia = None, 9.0
            px, py = pos.x(), pos.y()
            for i, (x, y) in enumerate(self._px):
                dx, dy = x - px, y - py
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
        # Sólo cambia lo resaltado: la capa fija sigue valiendo.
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

    # ── guardar ─────────────────────────────────────────────────────────────
    @Slot(str, result=bool)
    def guardar(self, ruta: str) -> bool:
        """La gráfica a PNG, dibujada de nuevo a doble resolución sobre el fondo y con margen."""
        if not self._se_dibuja():
            return False
        self._preparar()
        margen = 8
        imagen = QImage(math.ceil((self.width() + 2 * margen) * ESCALA_PNG),
                        math.ceil((self.height() + 2 * margen) * ESCALA_PNG), QImage.Format.Format_ARGB32_Premultiplied)
        imagen.setDevicePixelRatio(ESCALA_PNG)
        imagen.fill(self._fondo)
        p = QPainter(imagen)
        p.translate(margen, margen)
        self._pintar_fijo(p)
        p.end()
        return imagen.save(ruta, "PNG")

    # ── para las pruebas ────────────────────────────────────────────────────
    @Slot(int, int, result=QPointF)
    def centroDe(self, serie: int, categoria: int) -> QPointF:
        """Dónde está (en coordenadas de este elemento) la barra, el punto de línea o el punto."""
        self._preparar()
        d = self._datos
        if d.get("tipo") == "puntos":
            pt = (d.get("puntos") or [])[categoria]
            return QPointF(self._x(pt["x"]), self._y(pt["y"]))
        if not d.get("valores"):                       # sin dibujo (un error): ninguna barra
            return QPointF()
        v = d["valores"][serie][categoria] or 0.0
        if d.get("tipo") == "lineas":
            return self._punto_linea(categoria, v)
        return self._rect_barra(serie, categoria, v).center()
