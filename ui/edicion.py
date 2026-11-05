"""
edicion.py — plegar bloques y escribir con varios cursores en el editor.

`EditorPane.qml` usa un `TextEdit` de Qt Quick, que no sabe de plegados ni de
varios cursores. Las dos cosas se hacen aquí, sobre su `QTextDocument`.

**Plegar** es ocultar bloques (`QTextBlock.setVisible`): el texto sigue ahí
—se guarda, se busca y se deshace igual— y el `TextEdit` los salta al maquetar
(hay que pedirle que vuelva a maquetar: `EditorPane._remaquetar`). Qué se puede
plegar sale de la sangría, como en VS Code: una línea cuyo siguiente renglón con
texto está más adentro abre un bloque, que acaba donde vuelve la sangría. Con
líneas ocultas, fila en pantalla y número de línea dejan de coincidir:
`lineOfRow` y `rowOfLine` traducen.

**Varios cursores**: el panel guarda las posiciones (`{a, p}`: ancla y cursor)
y aquí se aplica cada tecla a todos en UN bloque de edición, así que Ctrl+Z
deshace la pulsación entera y no un cursor cada vez.
"""
from __future__ import annotations

import re
from bisect import bisect_right

import shiboken6
from PySide6.QtCore import Property, QObject, Signal, Slot
from PySide6.QtGui import QGuiApplication, QTextCursor, QTextDocument
from PySide6.QtQml import QmlElement

from . import enlaces, sangria_archivo
from . import transformar as _transformar

QML_IMPORT_NAME = "chimera"
QML_IMPORT_MAJOR_VERSION = 1

TAB = 4
#: Lo que cuenta como palabra para las sugerencias (lo mismo que buscaba el editor).
_PALABRA = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")
_LETRA_PALABRA = re.compile(r"[A-Za-z0-9_]")
_ASTRAL = re.compile("[\U00010000-\U0010FFFF]")


def sangria(texto: str) -> int | None:
    """Columnas de sangría de una línea, o `None` si está en blanco."""
    n = 0
    for c in texto:
        if c == " ":
            n += 1
        elif c == "\t":
            n += TAB - n % TAB
        else:
            return n
    return None


def _u16(texto: str) -> int:
    """Largo en unidades de QTextDocument (UTF-16), no en caracteres de Python."""
    return len(texto) if texto.isascii() else len(texto.encode("utf-16-le")) // 2


def _prefijo(x: str, y: str) -> int:
    """Cuántos caracteres iguales tienen `x` e `y` al principio (búsqueda binaria sobre trozos)."""
    bajo, alto = 0, min(len(x), len(y))
    while bajo < alto:
        medio = (bajo + alto + 1) // 2
        if x[:medio] == y[:medio]:
            bajo = medio
        else:
            alto = medio - 1
    return bajo


def _tramo_distinto(inicio: int, x: str, y: str) -> tuple[int, int, str]:
    """(desde, hasta, texto) para pasar de `x` (que empieza en `inicio`) a `y` cambiando sólo el
    tramo del medio, entre lo que coincide al principio y al final."""
    p = _prefijo(x, y)
    s = _prefijo(x[p:][::-1], y[p:][::-1])
    return inicio + _u16(x[:p]), inicio + _u16(x[:len(x) - s]), y[p:len(y) - s]


def _cambios_de(base: int, viejo: str, nuevo: str) -> list[tuple[int, int, str]]:
    """Los cambios (desde, hasta, texto) que llevan `viejo` (que empieza en `base`, en unidades
    del documento) a `nuevo`. Con las mismas líneas, uno por cada línea que cambia y por dentro;
    si no, un único tramo."""
    if viejo == nuevo:
        return []
    lv, ln = viejo.split("\n"), nuevo.split("\n")
    if len(lv) != len(ln):
        return [_tramo_distinto(base, viejo, nuevo)]
    cambios, inicio = [], base
    for x, y in zip(lv, ln):
        if x != y:
            cambios.append(_tramo_distinto(inicio, x, y))
        inicio += _u16(x) + 1
    return cambios


def _indice(texto: str, u16: int) -> int:
    """El índice de Python de la posición `u16` (UTF-16) dentro de `texto`."""
    if texto.isascii():
        return u16
    n = 0
    for i, c in enumerate(texto):
        if n >= u16:
            return i
        n += 2 if ord(c) > 0xFFFF else 1
    return len(texto)


@QmlElement
class EditorTools(QObject):
    """Lo que el `TextEdit` no trae: plegado y varios cursores (ver arriba)."""

    #: (línea donde fue el cambio, cuántas líneas más o menos, si fue al principio
    #: de esa línea): para mover los puntos de parada con el texto.
    lineasMovidas = Signal(int, int, bool)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._qdoc = None
        self._documento: QTextDocument | None = None
        self._visibles: list[int] | None = None
        self._sucio = True
        self._hay_ocultos = False
        self._bloques = 0
        self._palabras: list[str] = []
        self._ediciones = 0
        #: Ajuste de línea: una línea larga ocupa varias filas en pantalla, y el margen, el
        #: plegado y las marcas hablan de FILAS. (bloques visibles, su primera fila, filas totales).
        self._ajuste = False
        self._filas_mapa: tuple[list[int], list[int], int] | None = None

    # ── el documento ────────────────────────────────────────────────────────
    def _set_text_document(self, qdoc) -> None:
        self._qdoc = qdoc
        self.usar_documento(qdoc.textDocument() if qdoc is not None else None)

    textDocument = Property(QObject, fset=_set_text_document)

    @property
    def _doc(self) -> QTextDocument | None:
        """El documento, o None si Qt ya lo borró: al cerrar una pestaña, un temporizador o un
        enlace de QML aún podía llamar aquí y soltaba «Internal C++ object already deleted»."""
        doc = self._documento
        if doc is not None and not shiboken6.isValid(doc):
            self._documento = doc = None
        return doc

    def usar_documento(self, doc: QTextDocument | None) -> None:
        if self._doc is not None:
            try:
                self._doc.contentsChange.disconnect(self._cambio)
            except (RuntimeError, TypeError):
                pass
        self._documento = doc
        self._hay_ocultos = False
        self._sucio = True
        self._bloques = doc.blockCount() if doc is not None else 0
        if doc is not None:
            doc.contentsChange.connect(self._cambio)

    @Slot(int, int, int)
    def _cambio(self, posicion=0, quitados=0, puestos=0):
        self._sucio = True
        self._filas_mapa = None
        if quitados or puestos:
            self._ediciones += 1
        if self._doc is None:
            return
        # Qué bloques tocó (para `trasEscribir`): dos búsquedas O(log n), nada por línea.
        a = self._doc.findBlock(posicion).blockNumber()
        b = self._doc.findBlock(posicion + puestos).blockNumber()
        if b < 0:
            b = self._doc.blockCount() - 1
        tocado = getattr(self, "_tocado", None)
        self._tocado = (a, b) if tocado is None else (min(tocado[0], a), max(tocado[1], b))
        total = self._doc.blockCount()
        delta, self._bloques = total - self._bloques, total
        if delta:
            bloque = self._doc.findBlock(posicion)
            self.lineasMovidas.emit(bloque.blockNumber() + 1, delta, posicion == bloque.position())

    def _mapa(self) -> list[int] | None:
        """Los números de bloque visibles, o `None` si se ven todos."""
        if not self._hay_ocultos or self._doc is None:
            return None
        if self._sucio:
            visibles, oculto = [], False
            bloque = self._doc.begin()
            while bloque.isValid():
                if bloque.isVisible():
                    visibles.append(bloque.blockNumber())
                else:
                    oculto = True
                bloque = bloque.next()
            self._visibles = visibles
            self._hay_ocultos = oculto
            self._sucio = False
        return self._visibles if self._hay_ocultos else None

    # ── plegado ─────────────────────────────────────────────────────────────
    def _plegable(self, bloque) -> bool:
        propia = sangria(bloque.text())
        if propia is None:
            return False
        siguiente = bloque.next()
        while siguiente.isValid():
            s = sangria(siguiente.text())
            if s is not None:
                return s > propia
            siguiente = siguiente.next()
        return False

    def rango(self, numero: int) -> tuple[int, int] | None:
        """(primer, último) bloque que esconde plegar el bloque `numero`."""
        if self._doc is None:
            return None
        bloque = self._doc.findBlockByNumber(numero)
        propia = sangria(bloque.text()) if bloque.isValid() else None
        if propia is None:
            return None
        fin, siguiente = None, bloque.next()
        while siguiente.isValid():
            s = sangria(siguiente.text())
            if s is not None:
                if s <= propia:
                    break
                fin = siguiente.blockNumber()
            siguiente = siguiente.next()
        return (numero + 1, fin) if fin is not None else None

    # ── ajuste de línea ─────────────────────────────────────────────────────
    @Slot(bool)
    def ponerAjuste(self, ajuste: bool) -> None:
        self._ajuste = bool(ajuste)
        self._filas_mapa = None

    @Slot()
    def invalidarFilas(self) -> None:
        """Al volver a partir las líneas (otro ancho) cambian las filas sin cambiar el texto."""
        self._filas_mapa = None

    def _mapa_filas(self) -> tuple[list[int], list[int], int] | None:
        """Con ajuste: (bloques visibles, primera fila de cada uno, filas en total); si no, None.
        Una pasada por los bloques: sólo cuando cambia el texto, el ancho o lo plegado."""
        if not self._ajuste or self._doc is None:
            return None
        if self._filas_mapa is None:
            bloques, primeras, fila = [], [], 1
            bloque = self._doc.begin()
            while bloque.isValid():
                if bloque.isVisible():
                    bloques.append(bloque.blockNumber())
                    primeras.append(fila)
                    # Del `QTextLayout` del bloque: `QTextBlock.lineCount()` da 1 con la maquetación
                    # del TextEdit de QML aunque la línea ocupe varias filas.
                    maqueta = bloque.layout()
                    fila += max(1, maqueta.lineCount() if maqueta is not None else 1)
                bloque = bloque.next()
            self._filas_mapa = (bloques, primeras, fila - 1)
        return self._filas_mapa

    def _mostrar(self, desde: int, hasta: int, visible: bool) -> None:
        doc = self._doc
        primero = doc.findBlockByNumber(desde)
        if not primero.isValid():
            return
        bloque = ultimo = primero
        while bloque.isValid() and bloque.blockNumber() <= hasta:
            bloque.setVisible(visible)
            ultimo = bloque
            bloque = bloque.next()
        doc.markContentsDirty(primero.position(), ultimo.position() + ultimo.length() - primero.position())
        self._sucio = True
        self._filas_mapa = None
        if not visible:
            self._hay_ocultos = True

    @Slot(result=int)
    def hiddenCount(self) -> int:
        visibles = self._mapa()
        return 0 if visibles is None else self._doc.blockCount() - len(visibles)

    @Slot(int, result=int)
    def lineOfRow(self, fila: int) -> int:
        filas = self._mapa_filas()
        if filas is not None:
            bloques, primeras, _total = filas
            return bloques[max(0, bisect_right(primeras, fila) - 1)] + 1 if bloques else 1
        visibles = self._mapa()
        if visibles is None:
            return fila
        return visibles[max(0, min(fila, len(visibles)) - 1)] + 1 if visibles else 1

    @Slot(int, result=int)
    def rowOfLine(self, linea: int) -> int:
        """La fila donde se ve una línea (la primera, si está partida); si está plegada, la de su cabecera."""
        filas = self._mapa_filas()
        if filas is not None:
            bloques, primeras, _total = filas
            return primeras[max(0, bisect_right(bloques, linea - 1) - 1)] if bloques else 1
        visibles = self._mapa()
        if visibles is None:
            return linea
        return max(1, bisect_right(visibles, linea - 1))

    @Slot(int, int, result="QVariantList")
    def rows(self, primera_fila: int, cuantas: int) -> list:
        """Para el margen: número de línea, si se puede plegar y si lo está; con el ajuste de
        línea, `cont` en las filas que continúan una línea partida (no llevan número)."""
        if self._doc is None:
            return []
        filas = self._mapa_filas()
        visibles = self._mapa()
        if filas is not None:
            total = filas[2]
        else:
            total = self._doc.blockCount() if visibles is None else len(visibles)
        salida = []
        for fila in range(max(1, primera_fila), min(total, primera_fila + cuantas - 1) + 1):
            if filas is not None:
                k = max(0, bisect_right(filas[1], fila) - 1)
                numero = filas[0][k]
                if fila != filas[1][k]:
                    salida.append({"row": fila, "line": numero + 1, "foldable": False, "folded": False,
                                   "hidden": 0, "end": -1, "cont": True})
                    continue
            else:
                numero = (fila - 1) if visibles is None else visibles[fila - 1]
            bloque = self._doc.findBlockByNumber(numero)
            plegada = bloque.next().isValid() and not bloque.next().isVisible()
            ocultas = 0
            if plegada:
                siguiente = bloque.next()
                while siguiente.isValid() and not siguiente.isVisible():
                    ocultas += 1
                    siguiente = siguiente.next()
            salida.append({"row": fila, "line": numero + 1, "foldable": plegada or self._plegable(bloque),
                           "folded": plegada, "hidden": ocultas,
                           "end": bloque.position() + max(0, bloque.length() - 1), "cont": False})
        return salida

    @Slot(int, result="QVariantList")
    def foldRange(self, linea: int) -> list:
        """[cabecera, última] del bloque que abre `linea` (líneas desde 1), o []."""
        rango = self.rango(linea - 1)
        return [linea, rango[1] + 1] if rango else []

    @Slot(int, result="QVariantList")
    def enclosingHeaders(self, linea: int) -> list:
        """Como `enclosing`, con el texto de cada cabecera: [{line, text}]."""
        return [{"line": n, "text": self._doc.findBlockByNumber(n - 1).text().strip()} for n in self.enclosing(linea)]

    @Slot(int, result="QVariantList")
    def enclosing(self, linea: int) -> list:
        """Las cabeceras que contienen `linea`, de fuera adentro (por sangría)."""
        if self._doc is None:
            return []
        bloque = self._doc.findBlockByNumber(linea - 1)
        propia = sangria(bloque.text()) if bloque.isValid() else None
        salida, tope = [], propia
        if propia is None:                        # en blanco: la de la línea con texto de encima
            tope = None
        anterior = bloque.previous()
        while anterior.isValid():
            s = sangria(anterior.text())
            if s is not None and (tope is None or s < tope):
                if self._plegable(anterior):
                    salida.append(anterior.blockNumber() + 1)
                tope = s
                if s == 0:
                    break
            anterior = anterior.previous()
        if propia is not None and self._plegable(bloque):
            salida.insert(0, linea)                # la propia cabecera, si lo es
        return list(reversed(salida))

    @Slot(int, str, result=int)
    def skipFold(self, posicion: int, tecla: str) -> int:
        """Adónde va una flecha que entraría en algo plegado sin abrirlo, o -1.

        Derecha al final de una cabecera plegada: al principio de lo que sigue.
        Izquierda al principio de lo que sigue a un pliegue: al final de la
        cabecera. Arriba/abajo: la misma columna saltando lo oculto."""
        if self._doc is None or not self._hay_ocultos:
            return -1
        bloque = self._doc.findBlock(posicion)
        if not bloque.isValid():
            return -1
        fin_texto = bloque.position() + len(bloque.text())
        if tecla == "right" and posicion == fin_texto and bloque.next().isValid() and not bloque.next().isVisible():
            siguiente = bloque.next()
            while siguiente.isValid() and not siguiente.isVisible():
                siguiente = siguiente.next()
            return siguiente.position() if siguiente.isValid() else -1
        if tecla == "left" and posicion == bloque.position() and bloque.previous().isValid() \
                and not bloque.previous().isVisible():
            anterior = bloque.previous()
            while anterior.isValid() and not anterior.isVisible():
                anterior = anterior.previous()
            return anterior.position() + len(anterior.text()) if anterior.isValid() else -1
        if tecla in ("up", "down"):
            vecino = bloque.next() if tecla == "down" else bloque.previous()
            if vecino.isValid() and not vecino.isVisible():
                destino = self.vertical(posicion, 1 if tecla == "down" else -1)
                return destino if destino != posicion else -1
        return -1

    @Slot(int, result=int)
    def newlineAfterFold(self, posicion: int) -> int:
        """Intro al final de una cabecera plegada: la línea nueva va DESPUÉS de
        lo plegado, con la sangría de la cabecera. Devuelve el cursor, o -1."""
        if self._doc is None or not self._hay_ocultos:
            return -1
        bloque = self._doc.findBlock(posicion)
        if not bloque.isValid() or posicion != bloque.position() + len(bloque.text()):
            return -1
        ultimo = bloque.next()
        if not ultimo.isValid() or ultimo.isVisible():
            return -1
        while ultimo.next().isValid() and not ultimo.next().isVisible():
            ultimo = ultimo.next()
        texto = bloque.text()
        cursor = QTextCursor(self._doc)
        cursor.setPosition(ultimo.position() + len(ultimo.text()))
        cursor.beginEditBlock()
        cursor.insertText("\n" + texto[:len(texto) - len(texto.lstrip(" \t"))])
        cursor.endEditBlock()
        nuevo = cursor.block()
        if not nuevo.isVisible():                  # partir un bloque oculto no debe esconder el nuevo
            nuevo.setVisible(True)
            self._doc.markContentsDirty(nuevo.position(), nuevo.length())
        self._sucio = True
        return cursor.position()

    @Slot(int, result=int)
    def visibleAt(self, posicion: int) -> int:
        """`posicion`, o el final de la línea visible de encima si está oculta."""
        if self._doc is None:
            return posicion
        bloque = self._doc.findBlock(posicion)
        if not bloque.isValid() or bloque.isVisible():
            return posicion
        while bloque.isValid() and not bloque.isVisible():
            bloque = bloque.previous()
        return bloque.position() + max(0, bloque.length() - 1) if bloque.isValid() else 0

    @Slot(int, result=int)
    def fold(self, linea: int) -> int:
        """Pliega el bloque que abre `linea` o, si no abre ninguno, el que la
        contiene. Devuelve la línea de la cabecera plegada (0 si nada)."""
        if self._doc is None:
            return 0
        numero = linea - 1
        rango = self.rango(numero)
        if rango is None:
            propia = sangria(self._doc.findBlockByNumber(numero).text())
            bloque = self._doc.findBlockByNumber(numero).previous()
            while bloque.isValid():
                s = sangria(bloque.text())
                if s is not None and (propia is None or s < propia):
                    candidato = self.rango(bloque.blockNumber())
                    if candidato and candidato[0] <= numero <= candidato[1]:
                        numero, rango = bloque.blockNumber(), candidato
                        break
                    if s == 0:
                        break
                bloque = bloque.previous()
        if rango is None:
            return 0
        self._mostrar(rango[0], rango[1], False)
        return numero + 1

    @Slot(int, result=bool)
    def unfold(self, linea: int) -> bool:
        """Despliega la cabecera `linea`, o lo plegado que esconde `linea`."""
        if self._doc is None:
            return False
        bloque = self._doc.findBlockByNumber(linea - 1)
        while bloque.isValid() and not bloque.isVisible():
            bloque = bloque.previous()
        if not bloque.isValid() or not bloque.next().isValid() or bloque.next().isVisible():
            return False
        desde = hasta = bloque.next().blockNumber()
        siguiente = bloque.next()
        while siguiente.isValid() and not siguiente.isVisible():
            hasta = siguiente.blockNumber()
            siguiente = siguiente.next()
        self._mostrar(desde, hasta, True)
        return True

    @Slot(int, result=bool)
    def toggle(self, linea: int) -> bool:
        return self.unfold(linea) or self.fold(linea) > 0

    @Slot(int, result=bool)
    def unfoldAt(self, posicion: int) -> bool:
        """Si `posicion` cae en algo plegado, lo despliega (el cursor entró)."""
        if self._doc is None or not self._hay_ocultos:
            return False
        bloque = self._doc.findBlock(posicion)
        hecho = False
        while bloque.isValid() and not bloque.isVisible():
            if not self.unfold(bloque.blockNumber() + 1):
                break
            hecho = True
        return hecho

    @Slot()
    def foldAll(self) -> None:
        if self._doc is None:
            return
        bloque = self._doc.begin()
        while bloque.isValid():
            if bloque.isVisible() and self._plegable(bloque):
                rango = self.rango(bloque.blockNumber())
                if rango:
                    self._mostrar(rango[0], rango[1], False)
                    bloque = self._doc.findBlockByNumber(rango[1])
            bloque = bloque.next()

    @Slot()
    def unfoldAll(self) -> None:
        if self._doc is None or not self._hay_ocultos:
            return
        self._mostrar(0, self._doc.blockCount() - 1, True)
        self._hay_ocultos = False

    # ── varios cursores ─────────────────────────────────────────────────────
    def _limite(self) -> int:
        return max(0, self._doc.characterCount() - 1)

    def _cursores(self, cursores) -> list[tuple[int, int]]:
        tope = self._limite()
        return [(max(0, min(int(c["a"]), tope)), max(0, min(int(c["p"]), tope))) for c in cursores]

    def _aplicar(self, cambios: list[tuple[int, int, int, str]]) -> dict[int, int]:
        """`cambios` = (índice, inicio, fin, texto). Aplica sin solapes, del
        final al principio y en un solo bloque de edición; devuelve la
        posición final de cada índice."""
        orden = sorted(cambios, key=lambda c: (c[1], c[2]))
        limpios, destino = [], {}
        for indice, inicio, fin, texto in orden:
            if limpios and inicio < limpios[-1][2] or (limpios and (inicio, fin) == limpios[-1][1:3]):
                destino[indice] = limpios[-1][0]          # se funde con el anterior
                continue
            limpios.append((indice, inicio, fin, texto))
        cursor = QTextCursor(self._doc)
        cursor.beginEditBlock()
        for _, inicio, fin, texto in reversed(limpios):
            cursor.setPosition(inicio)
            cursor.setPosition(fin, QTextCursor.MoveMode.KeepAnchor)
            cursor.insertText(texto)
        cursor.endEditBlock()
        posiciones, delta = {}, 0
        for indice, inicio, fin, texto in limpios:
            largo = _u16(texto)
            posiciones[indice] = inicio + delta + largo
            delta += largo - (fin - inicio)
        return {i: posiciones[destino.get(i, i)] for i in [c[0] for c in cambios]}

    @staticmethod
    def _salida(posiciones: dict[int, int], cuantos: int) -> list:
        vistos, salida = set(), []
        for i in range(cuantos):
            p = posiciones[i]
            salida.append({"a": p, "p": p, "dup": p in vistos})
            vistos.add(p)
        return salida

    @Slot("QVariantList", "QVariantList", result="QVariantList")
    def insertEach(self, cursores, textos) -> list:
        """Escribe `textos[i]` en el cursor `i` (sustituyendo su selección)."""
        if self._doc is None or not cursores:
            return []
        pares = self._cursores(cursores)
        cambios = [(i, min(a, p), max(a, p), str(textos[i])) for i, (a, p) in enumerate(pares)]
        return self._salida(self._aplicar(cambios), len(pares))

    @Slot("QVariantList", str, result="QVariantList")
    def insertAll(self, cursores, texto: str) -> list:
        return self.insertEach(cursores, [texto] * len(cursores))

    @Slot("QVariantList", result="QVariantList")
    def newlineEach(self, cursores) -> list:
        """Intro en cada cursor, con la sangría de su línea."""
        if self._doc is None:
            return []
        textos = []
        for a, p in self._cursores(cursores):
            linea = self._doc.findBlock(min(a, p)).text()
            textos.append("\n" + linea[:len(linea) - len(linea.lstrip(" \t"))])
        return self.insertEach(cursores, textos)

    @Slot("QVariantList", bool, result="QVariantList")
    def deleteAt(self, cursores, adelante: bool) -> list:
        """Retroceso (o Supr) en cada cursor; con selección, borra la selección."""
        if self._doc is None or not cursores:
            return []
        tope = self._limite()
        cambios = []
        for i, (a, p) in enumerate(self._cursores(cursores)):
            if a != p:
                cambios.append((i, min(a, p), max(a, p), ""))
            elif adelante:
                cambios.append((i, p, min(tope, p + 1), ""))
            else:
                cambios.append((i, max(0, p - 1), p, ""))
        return self._salida(self._aplicar(cambios), len(cambios))

    @Slot(int, int, result=int)
    def vertical(self, posicion: int, delta: int) -> int:
        """La misma columna `delta` líneas visibles más arriba o abajo."""
        if self._doc is None:
            return posicion
        bloque = self._doc.findBlock(posicion)
        columna = posicion - bloque.position()
        destino = bloque
        for _ in range(abs(delta)):
            candidato = destino.next() if delta > 0 else destino.previous()
            while candidato.isValid() and not candidato.isVisible():
                candidato = candidato.next() if delta > 0 else candidato.previous()
            if not candidato.isValid():
                break
            destino = candidato
        return destino.position() + min(columna, destino.length() - 1)

    @Slot("QVariantList", str, bool, result="QVariantList")
    def moveAll(self, cursores, tecla: str, extender: bool) -> list:
        if self._doc is None:
            return []
        tope, salida = self._limite(), []
        for a, p in self._cursores(cursores):
            if tecla in ("left", "right") and a != p and not extender:
                destino = min(a, p) if tecla == "left" else max(a, p)
            elif tecla == "left":
                destino = max(0, p - 1)
            elif tecla == "right":
                destino = min(tope, p + 1)
            elif tecla in ("up", "down"):
                destino = self.vertical(p, -1 if tecla == "up" else 1)
            else:
                bloque = self._doc.findBlock(p)
                texto = bloque.text()
                if tecla == "home":
                    primero = bloque.position() + len(texto) - len(texto.lstrip(" \t"))
                    destino = bloque.position() if p == primero else primero
                else:
                    destino = bloque.position() + len(texto)
            salida.append({"a": a if extender else destino, "p": destino})
        return salida

    @Slot(result=str)
    def clipboardText(self) -> str:
        return QGuiApplication.clipboard().text()

    @Slot(str)
    def setClipboardText(self, texto: str) -> None:
        QGuiApplication.clipboard().setText(texto)

    # ── git: devolver un trozo a como estaba en el último commit ────────────
    @Slot("QVariantMap", result=int)
    def revertChange(self, marca) -> int:
        """Deshace una marca de `git_lineas.comparar` en un paso de deshacer.
        Devuelve dónde dejar el cursor (-1 si la marca ya no cuadra)."""
        doc = self._doc
        if doc is None:
            return -1
        tipo, linea = marca.get("kind"), int(marca.get("line", 0))
        cuantas, viejo = int(marca.get("count", 0)), str(marca.get("old", ""))
        primero = doc.findBlockByNumber(linea - 1)
        if not primero.isValid():
            return -1
        cursor = QTextCursor(doc)
        cursor.beginEditBlock()
        if tipo == "deleted":
            if marca.get("atEnd"):
                cursor.movePosition(QTextCursor.MoveOperation.End)
                inicio = cursor.position() + 1
                cursor.insertText("\n" + viejo)
            else:
                inicio = primero.position()
                cursor.setPosition(inicio)
                cursor.insertText(viejo + "\n")
        else:
            ultimo = doc.findBlockByNumber(linea + cuantas - 2)
            if not ultimo.isValid() or cuantas < 1:
                cursor.endEditBlock()
                return -1
            inicio, fin = primero.position(), ultimo.position() + ultimo.length() - 1
            if tipo == "added":
                if ultimo.next().isValid():
                    fin = ultimo.next().position()
                elif inicio > 0:
                    inicio -= 1                      # la última: se va el salto de antes
                viejo = ""
            cursor.setPosition(inicio)
            cursor.setPosition(fin, QTextCursor.MoveMode.KeepAnchor)
            cursor.insertText(viejo)
        cursor.endEditBlock()
        return inicio

    # ── la historia: traer bloques de otra versión ──────────────────────────
    @Slot("QVariantList", result=int)
    def reemplazarLineas(self, cambios) -> int:
        """Cada cambio {linea (desde 1), cuantas, texto, nuevas} cambia `cuantas` líneas enteras
        por las `nuevas` líneas de `texto` (con `cuantas` 0, las mete ANTES de `linea`; con
        `nuevas` 0, las quita). `nuevas` va aparte porque `texto` vacío es también UNA línea
        vacía. De abajo arriba —los números de los de arriba siguen valiendo— y en UN paso de
        deshacer: restaurar una versión entera se deshace con un solo Ctrl+Z.
        Devuelve dónde empieza el de más arriba (-1 si ninguno cuadra)."""
        doc = self._doc
        if doc is None or not cambios:
            return -1
        orden, salto = [], None
        for c in cambios:
            if c.get("salto") is not None and c.get("linea") is None:
                salto = bool(c["salto"])            # {salto}: que termine (o no) en salto de línea
                continue
            texto = str(c.get("texto", ""))
            nuevas = int(c["nuevas"]) if c.get("nuevas") is not None else (texto.count("\n") + 1 if texto else 0)
            orden.append((int(c.get("linea", 0)), int(c.get("cuantas", 0)), texto, nuevas))
        orden.sort(key=lambda c: c[0], reverse=True)
        vacio = doc.characterCount() <= 1
        cursor = QTextCursor(doc)
        cursor.beginEditBlock()
        primero = -1
        for linea, cuantas, texto, nuevas in orden:
            if linea < 1 or (cuantas == 0 and nuevas == 0):
                continue
            if cuantas > 0:
                ini, fin_b = doc.findBlockByNumber(linea - 1), doc.findBlockByNumber(linea + cuantas - 2)
                if not ini.isValid() or not fin_b.isValid():
                    continue
                inicio, fin, nuevo = ini.position(), fin_b.position() + fin_b.length() - 1, texto
                if nuevas == 0:                  # quitar líneas enteras: también su salto
                    if fin_b.next().isValid():
                        fin = fin_b.next().position()
                    elif inicio > 0:
                        inicio -= 1
            elif vacio:
                inicio = fin = 0
                nuevo = texto
            elif linea <= doc.blockCount():
                inicio = fin = doc.findBlockByNumber(linea - 1).position()
                nuevo = texto + "\n"
            else:                                # detrás de la última línea (sin salto final)
                ultimo = doc.lastBlock()
                inicio = fin = ultimo.position() + ultimo.length() - 1
                nuevo = "\n" + texto
            cursor.setPosition(inicio)
            cursor.setPosition(fin, QTextCursor.MoveMode.KeepAnchor)
            cursor.insertText(nuevo)
            primero = inicio
        # {salto}: la comparación sabe cómo terminaba cada lado y sólo lo manda si difieren; aquí
        # no se adivina (mirando el documento, «acaba en salto» y «la última línea está vacía»
        # son lo mismo), se pone o se quita el del final.
        if salto is not None:
            ultimo = doc.lastBlock()
            if salto:
                cursor.movePosition(QTextCursor.MoveOperation.End)
                cursor.insertText("\n")
            elif doc.blockCount() > 1 and ultimo.length() == 1:
                cursor.setPosition(ultimo.position() - 1)
                cursor.setPosition(ultimo.position(), QTextCursor.MoveMode.KeepAnchor)
                cursor.removeSelectedText()
        cursor.endEditBlock()
        return primero

    # ── leer un bloque, no el documento ─────────────────────────────────────
    # Un enlace de QML que lee `editor.text` se evalúa en plena pulsación, y ahí
    # convertir el documento entero costaba ~150 ms por tecla en un .hpp de 4.500
    # líneas. Columna, llaves y «¿cambió de verdad?» se contestan con un bloque.
    @Slot(result=int)
    def ediciones(self) -> int:
        """Cuántas veces ha cambiado el texto de verdad. Seleccionar desde código o recolorear
        también emiten `textChanged` (y hasta suben la revisión), pero no `contentsChange`."""
        return self._ediciones

    def _letra(self, posicion: int) -> str:
        if self._doc is None or not 0 <= posicion < self._limite():
            return ""
        bloque = self._doc.findBlock(posicion)
        texto = bloque.text()
        i = _indice(texto, posicion - bloque.position())
        return texto[i] if i < len(texto) else "\n"

    @Slot(int, int, result=str)
    def texto(self, inicio: int, fin: int) -> str:
        """El texto de [inicio, fin) sin convertir el documento entero (con sus saltos de línea)."""
        if self._doc is None or fin <= inicio:
            return ""
        bloque, trozos = self._doc.findBlock(inicio), []
        while bloque.isValid() and bloque.position() < fin:
            linea = bloque.text() + ("\n" if bloque.next().isValid() else "")
            base = bloque.position()
            trozos.append(linea[_indice(linea, max(0, inicio - base)):_indice(linea, fin - base)])
            bloque = bloque.next()
        return "".join(trozos)

    def _borde_palabra(self, posicion: int, paso: int) -> int:
        """Hasta dónde llega la palabra desde `posicion`, hacia atrás (-1) o hacia delante (1)."""
        if self._doc is None:
            return posicion
        bloque = self._doc.findBlock(posicion)
        linea, base = bloque.text(), bloque.position()
        i = _indice(linea, posicion - base)
        if paso < 0:
            while i > 0 and _LETRA_PALABRA.match(linea[i - 1]):
                i -= 1
        else:
            while i < len(linea) and _LETRA_PALABRA.match(linea[i]):
                i += 1
        return base + _u16(linea[:i])

    @Slot(int, result=int)
    def wordStart(self, posicion: int) -> int:
        return self._borde_palabra(posicion, -1)

    @Slot(int, result=int)
    def wordEnd(self, posicion: int) -> int:
        return self._borde_palabra(posicion, 1)

    #: Las líneas más largas (un .min.js) no se miran: copiarlas entera en cada movimiento del ratón.
    LINEA_MAX_ENLACE = 20000

    @Slot(int, result="QVariantMap")
    def urlEn(self, posicion: int) -> dict:
        """El enlace web bajo `posicion`: {a, b, url} (a y b en unidades del editor), o {}.
        Lee sólo esa línea: se pregunta en cada movimiento del ratón con Ctrl pulsado."""
        if self._doc is None or not 0 <= posicion < self._limite():
            return {}
        bloque = self._doc.findBlock(posicion)
        if bloque.length() > self.LINEA_MAX_ENLACE:
            return {}
        linea, base = bloque.text(), bloque.position()
        hallado = enlaces.en_columna(linea, _indice(linea, posicion - base))
        if hallado is None:
            return {}
        desde, hasta, url = hallado
        return {"a": base + _u16(linea[:desde]), "b": base + _u16(linea[:hasta]), "url": url}

    @Slot()
    def refrescarPalabras(self) -> None:
        """Las palabras del archivo, para las sugerencias: al abrir (al escribir, `trasEscribir`)."""
        texto = self._doc.toPlainText() if self._doc is not None else ""
        self._palabras = list(dict.fromkeys(_PALABRA.findall(texto)))
        self._conocidas = set(self._palabras)
        self._bajas = None
        self._tocado = None

    # ── lo que antes leía `editor.text` entero al dejar de escribir ──────────
    # En un archivo grande eran tres copias del documento (minimapa, tabla de líneas y palabras):
    # cientos de ms congelado en cada pausa. Ahora se lee por bloques y sólo lo que cambió.
    def texto_completo(self) -> str:
        """El documento entero para mandarlo al proceso aparte (en Python: no pasa por QML)."""
        return self._doc.toPlainText() if self._doc is not None else ""

    @Slot(result=int)
    def lineas(self) -> int:
        return self._doc.blockCount() if self._doc is not None else 1

    @Slot(int, result="QVariantMap")
    def limitesDeLinea(self, posicion: int) -> dict:
        """{start, end} de la línea de `posicion` (end = antes del salto), leyendo un bloque."""
        if self._doc is None:
            return {"start": 0, "end": 0}
        bloque = self._doc.findBlock(max(0, posicion))
        if not bloque.isValid():
            bloque = self._doc.lastBlock()
        return {"start": bloque.position(), "end": bloque.position() + bloque.length() - 1}

    @Slot(int, int, result="QVariantMap")
    def lineasDeTramo(self, inicio: int, fin: int) -> dict:
        """Las líneas COMPLETAS que toca [inicio, fin); si `fin` cae al principio de una línea,
        ésa no cuenta (seleccionar «hasta el principio de la de abajo» no la toca)."""
        if self._doc is None:
            return {"start": 0, "end": 0}
        if fin > inicio and self._letra(fin - 1) == "\n":
            fin -= 1
        a = self._doc.findBlock(max(0, inicio))
        b = self._doc.findBlock(max(0, fin))
        if not b.isValid():
            b = self._doc.lastBlock()
        if not a.isValid():
            a = b
        return {"start": a.position(), "end": b.position() + b.length() - 1}

    # ── órdenes de texto: ordenar, unir, JSON, sangría… (ver `transformar.py`) ──
    def _ambito(self, ambito: str, inicio: int, fin: int) -> tuple[int, int]:
        """El tramo del documento que toca una orden, según su ámbito y lo elegido."""
        tope = self._limite()
        a, b = sorted((max(0, min(inicio, tope)), max(0, min(fin, tope))))
        if ambito == "todo" or (a == b and ambito in ("lineas", "seleccion_o_todo")):
            return 0, tope
        if ambito == "seleccion_o_todo":
            return a, b
        if ambito == "palabra":
            return (a, b) if a != b else (self.wordStart(a), self.wordEnd(a))
        if ambito == "unir" and a == b:                          # esta línea y la de abajo
            bloque = self._doc.findBlock(a)
            siguiente = bloque.next() if bloque.isValid() else bloque
            if not siguiente.isValid():
                return bloque.position(), bloque.position() + bloque.length() - 1
            return bloque.position(), siguiente.position() + siguiente.length() - 1
        tramo = self.lineasDeTramo(a, b)
        return tramo["start"], tramo["end"]

    @Slot(str, int, int, int, result="QVariantMap")
    @Slot(str, int, int, int, bool, result="QVariantMap")
    def transformar(self, nombre: str, inicio: int, fin: int, ancho: int, tabs: bool = False) -> dict:
        """Aplica una orden de `transformar.py` a lo elegido ([inicio, fin)) o, sin selección, a lo que
        la orden pida (el archivo entero, la línea, la palabra). Un solo paso de deshacer, tocando
        sólo lo que cambia. `{ok, cambiado, inicio, fin, mensaje}`: la selección que debe quedar
        (-1 = no tocar el cursor) y la frase para el aviso."""
        nada = {"ok": False, "cambiado": False, "inicio": -1, "fin": -1}
        orden = _transformar.ORDENES.get(nombre)
        if self._doc is None or orden is None:
            return {**nada, "mensaje": "Esa orden no se puede hacer aquí"}
        a, b = self._ambito(orden.ambito, inicio, fin)
        viejo = self.texto(a, b)
        try:
            nuevo, mensaje = _transformar.aplicar(nombre, viejo, ancho or sangria_archivo.ANCHO_POR_DEFECTO, tabs)
        except _transformar.Imposible as error:
            return {**nada, "mensaje": str(error)}
        if nuevo == viejo:
            return {**nada, "ok": True, "mensaje": mensaje}
        cursor = QTextCursor(self._doc)
        cursor.beginEditBlock()
        for desde, hasta, texto in reversed(_cambios_de(a, viejo, nuevo)):
            cursor.setPosition(desde)
            cursor.setPosition(hasta, QTextCursor.MoveMode.KeepAnchor)
            cursor.insertText(texto)
        cursor.endEditBlock()
        # Qué queda elegido: lo transformado si se pidió un tramo; si fue el archivo entero, nada.
        fin_nuevo = a + _u16(nuevo)
        if orden.ambito == "unir":
            elegido = (fin_nuevo, fin_nuevo)
        elif orden.ambito == "todo" or (a == 0 and b == self._limite() and inicio == fin):
            elegido = (-1, -1)
        else:
            elegido = (a, fin_nuevo)
        return {"ok": True, "cambiado": True, "inicio": elegido[0], "fin": elegido[1], "mensaje": mensaje}

    @Slot(result="QVariantMap")
    def detectarSangria(self) -> dict:
        """Cómo está sangrado el archivo: `{estilo, ancho}`, o `{}` si no se puede saber."""
        if self._doc is None:
            return {}
        lineas, bloque = [], self._doc.begin()
        while bloque.isValid() and len(lineas) < sangria_archivo.LIMITE_LINEAS:
            lineas.append(bloque.text())
            bloque = bloque.next()
        hallado = sangria_archivo.detectar("\n".join(lineas))
        return {"estilo": hallado[0], "ancho": hallado[1]} if hallado else {}

    @Slot(str, result="QVariantMap")
    def detectarSangriaEn(self, texto: str) -> dict:
        """Lo mismo, sobre un texto que aún no está en el editor: al abrir hace falta saber cuánto
        mide una tabulación ANTES de maquetar, o el archivo se maqueta dos veces."""
        hallado = sangria_archivo.detectar(texto)
        return {"estilo": hallado[0], "ancho": hallado[1]} if hallado else {}

    @Slot(str, bool, result="QVariantList")
    def posicionesDe(self, aguja: str, mayusculas: bool) -> list:
        """Dónde aparece `aguja` en el documento (posiciones del editor): buscar en el archivo."""
        if self._doc is None or not aguja:
            return []
        texto = self._doc.toPlainText()
        if not mayusculas:
            texto, aguja = texto.lower(), aguja.lower()
        salida, i, paso = [], texto.find(aguja), max(1, len(aguja))
        while i >= 0 and len(salida) < 100_000:
            salida.append(i)
            i = texto.find(aguja, i + paso)
        # Fuera del plano básico (emojis) el editor cuenta dos unidades por carácter.
        astrales = [m.start() for m in _ASTRAL.finditer(texto)] if _ASTRAL.search(texto) else []
        if astrales:
            salida = [p + bisect_right(astrales, p - 1) for p in salida]
        return salida

    @Slot(int, result=int)
    def inicioDeLinea(self, linea: int) -> int:
        """Dónde empieza la línea `linea` (desde 1); pasada la última, el final del texto."""
        if self._doc is None:
            return 0
        bloque = self._doc.findBlockByNumber(max(0, linea - 1))
        return bloque.position() if bloque.isValid() else self._limite()

    @Slot(int, result=str)
    def primerasLineas(self, n: int) -> str:
        if self._doc is None:
            return ""
        trozos, bloque = [], self._doc.begin()
        while bloque.isValid() and len(trozos) < n:
            trozos.append(bloque.text())
            bloque = bloque.next()
        return "\n".join(trozos)

    @staticmethod
    def _ancho(texto: str, cw: float, parada: float) -> float:
        if "\t" not in texto:
            return len(texto) * cw
        resto = texto.lstrip("\t")
        x = (len(texto) - len(resto)) * parada            # la sangría con tabuladores, de una vez
        if "\t" not in resto:
            return x + len(resto) * cw
        for c in resto:
            x = (x // parada + 1) * parada if c == "\t" else x + cw
        return x

    @Slot(float, float, result=float)
    def anchoMaximo(self, cw: float, parada: float) -> float:
        """El ancho de la línea más larga (al abrir): columnas × ancho de letra, tabuladores aparte."""
        lineas = self._doc.toPlainText().split("\n") if self._doc is not None else []
        larga = max(lineas, key=len, default="")
        ancho = len(larga) * cw
        for linea in lineas:
            if "\t" in linea:
                ancho = max(ancho, self._ancho(linea, cw, parada))
        self._ancho_max = ancho
        return ancho

    # ── abrir por tramos (ver `EditorPane._cargarTexto`) ────────────────────
    # El texto se guarda aquí una vez y QML pide trozos: leerlo desde una propiedad de QML lo
    # copiaba entero (1,2 MB) en cada trozo y el recolector de JS paraba la ventana casi 1 s.
    @Slot(str, int, result=str)
    def primerTramo(self, texto: str, lineas: int) -> str:
        self._resto, self._resto_desde = texto, 0
        return self.siguienteTramo(lineas)

    @Slot(int, result=str)
    def siguienteTramo(self, lineas: int) -> str:
        resto, desde = getattr(self, "_resto", ""), getattr(self, "_resto_desde", 0)
        if not resto or desde >= len(resto):
            self._resto = ""
            return ""
        pos = desde
        for _ in range(lineas):
            pos = resto.find("\n", pos + 1)
            if pos < 0:
                pos = len(resto)
                break
        self._resto_desde = pos
        if pos >= len(resto):
            self._resto = ""
        return resto[desde:pos]

    @Slot(result=bool)
    def quedaResto(self) -> bool:
        return bool(getattr(self, "_resto", ""))

    @Slot(str, float, float, result=float)
    def anchoDeTexto(self, texto: str, cw: float, parada: float) -> float:
        """El ancho de la línea más larga de un texto ANTES de ponerlo en el editor: con el ancho
        ya bueno se maqueta una vez (cambiarlo después re-maquetaba el archivo entero)."""
        lineas = texto.split("\n")
        self._lineas_medidas = len(lineas)
        ancho = len(max(lineas, key=len, default="")) * cw
        for linea in lineas:
            if "\t" in linea:
                ancho = max(ancho, self._ancho(linea, cw, parada))
        self._ancho_max = ancho
        return ancho

    @Slot(result=int)
    def lineasMedidas(self) -> int:
        """Cuántas líneas tenía el último texto medido con `anchoDeTexto` (el archivo entero)."""
        return getattr(self, "_lineas_medidas", 0)

    @Slot(bool)
    def deshacerActivo(self, activo: bool) -> None:
        """Lo que llega al abrir un archivo grande por tramos no es una edición: sin deshacer."""
        if self._doc is not None:
            self._doc.setUndoRedoEnabled(activo)

    @Slot(float, float, result=float)
    def trasEscribir(self, cw: float, parada: float) -> float:
        """Al dejar de escribir: las palabras nuevas y el ancho de lo que se tocó, nada más."""
        tocado, self._tocado = getattr(self, "_tocado", None), None
        ancho = getattr(self, "_ancho_max", 0.0)
        if tocado is None or self._doc is None:
            return ancho
        conocidas = self.__dict__.setdefault("_conocidas", set(self._palabras))
        bloque = self._doc.findBlockByNumber(tocado[0])
        while bloque.isValid() and bloque.blockNumber() <= tocado[1]:
            texto = bloque.text()
            ancho = max(ancho, self._ancho(texto, cw, parada))
            for palabra in _PALABRA.findall(texto):
                if palabra not in conocidas:
                    conocidas.add(palabra)
                    self._palabras.append(palabra)
            bloque = bloque.next()
        self._ancho_max = ancho
        return ancho

    @Slot(str, int, result="QVariantList")
    def palabrasParecidas(self, prefijo: str, tope: int) -> list:
        """Las palabras del archivo que casan con `prefijo` como en BUSCAR (también por iniciales:
        «gtv» → getTotalValue), de mejor a peor, con las letras que casan."""
        from ..core.analysis.explorar import puntuar
        q = prefijo.lower()
        if not q:
            return []
        bajas = self.__dict__.get("_bajas")
        if bajas is None or len(bajas) != len(self._palabras):
            bajas = self._bajas = [p.lower() for p in self._palabras]
            # Todas juntas, una por línea: buscar por iniciales es UNA pasada de regex en C.
            self._bajas_texto = "\n".join(bajas)
            self._bajas_inicios, pos = [], 0
            for b in bajas:
                self._bajas_inicios.append(pos)
                pos += len(b) + 1
        # Primero lo que contiene lo escrito (`in`, en C); por iniciales sólo si hace falta.
        elegidas = [i for i, b in enumerate(bajas) if q in b and len(b) > len(q)]
        if len(elegidas) < tope and len(q) >= 2:
            letras = "".join(re.escape(c) + "[^\\n]*?" for c in q)
            patron = re.compile("^[^\\n]*?" + letras + "$", re.MULTILINE)
            vistos = set(elegidas)
            for m in patron.finditer(self._bajas_texto):
                i = bisect_right(self._bajas_inicios, m.start()) - 1
                if i not in vistos:
                    elegidas.append(i)
                if len(elegidas) >= 400:
                    break
        hallados = []
        for i in elegidas[:400]:
            puntos, marcas = puntuar(q, self._palabras[i], bajas[i])
            if puntos > 0:
                hallados.append((puntos, self._palabras[i], marcas))
        hallados.sort(key=lambda h: (-h[0], len(h[1])))
        return [{"texto": p, "puntos": n, "marcas": m} for n, p, m in hallados[:tope]]

    @Slot(str, int, result="QVariantList")
    def palabras(self, prefijo: str, tope: int) -> list:
        """Las palabras del archivo que empiezan por `prefijo` (sin distinguir mayúsculas), en orden."""
        prefijo, salida = prefijo.lower(), []
        for palabra in self._palabras:
            baja = palabra.lower()
            if baja.startswith(prefijo) and baja != prefijo:
                salida.append(palabra)
                if len(salida) >= tope:
                    break
        return salida

    @Slot(int, result=int)
    def lineaDe(self, posicion: int) -> int:
        """La línea (desde 1) de `posicion`."""
        if self._doc is None:
            return 1
        return self._doc.findBlock(max(0, posicion)).blockNumber() + 1

    @Slot(int, result=int)
    def columnOf(self, posicion: int) -> int:
        """La columna (desde 1) de `posicion`, en unidades del editor."""
        if self._doc is None:
            return 1
        return posicion - self._doc.findBlock(posicion).position() + 1

    @Slot(int, str, result=int)
    def bracketNear(self, posicion: int, llaves: str) -> int:
        """`posicion`, o la de antes, si ahí hay una de `llaves`; -1 si no."""
        for p in (posicion, posicion - 1):
            letra = self._letra(p)
            if letra and letra in llaves:
                return p
        return -1

    @Slot(int, str, str, result=int)
    def matchBracket(self, posicion: int, abren: str, cierran: str) -> int:
        """Dónde está la pareja de la llave de `posicion` (contando las anidadas), o -1."""
        letra = self._letra(posicion)
        if letra and letra in abren:
            pareja, paso = cierran[abren.index(letra)], 1
        elif letra and letra in cierran:
            pareja, paso = abren[cierran.index(letra)], -1
        else:
            return -1
        bloque = self._doc.findBlock(posicion)
        texto = bloque.text()
        i = _indice(texto, posicion - bloque.position()) + paso
        profundidad = 1
        while True:
            if letra in texto or pareja in texto:       # los bloques sin ninguna, de un salto
                for k in (range(i, len(texto)) if paso > 0 else range(i, -1, -1)):
                    if texto[k] == letra:
                        profundidad += 1
                    elif texto[k] == pareja:
                        profundidad -= 1
                        if profundidad == 0:
                            return bloque.position() + _u16(texto[:k])
            bloque = bloque.next() if paso > 0 else bloque.previous()
            if not bloque.isValid():
                return -1
            texto = bloque.text()
            i = 0 if paso > 0 else len(texto) - 1

    @Slot(str, bool, result="QVariantList")
    def occurrences(self, texto: str, mayusculas: bool) -> list:
        """[inicio, fin] de cada aparición de `texto` (hasta mil)."""
        if self._doc is None or not texto:
            return []
        banderas = QTextDocument.FindFlag.FindCaseSensitively if mayusculas else QTextDocument.FindFlag(0)
        salida, cursor = [], QTextCursor(self._doc)
        while len(salida) < 1000:
            cursor = self._doc.find(texto, cursor, banderas)
            if cursor.isNull():
                break
            salida.append([cursor.selectionStart(), cursor.selectionEnd()])
        return salida

