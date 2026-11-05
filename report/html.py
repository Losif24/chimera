"""html.py — el mismo informe como documento para el panel de ANÁLISIS (el HTML que entiende Qt).
Tablas con columnas de verdad, cifras en fichas y avisos por peso, no por color: el serio va invertido."""
from __future__ import annotations

import re
from html import escape

from .blocks import (Bullets, Document, Fields, Note, Paragraph, Section,
                     Table, Tree, TreeItem)

#: «113 archivos · 30.882 líneas · …»: un subtítulo así son cifras, y se pintan como fichas.
_CIFRA = re.compile(r"^([\d.,]+ ?%?)\s+(.+)$")
_CODIGO = re.compile(r"`([^`]+)`")


class HtmlRenderer:
    """Convierte un informe en HTML con los colores del tema (`tema`: el diccionario de QML)."""

    def __init__(self, tema: dict, ancho: float = 0.0):
        self.t = tema
        #: Ancho del panel en puntos (0 = sin límite): decide cuántas fichas de cifras van por fila.
        self.ancho = ancho
        self._out: list[str] = []

    # ── entrada ─────────────────────────────────────────────────────────────
    def render(self, document: Document) -> str:
        t = self.t
        self._out = [f'<body style="color:{t["ink_dim"]}">']
        self._out.append(f'<p style="margin:0;font-size:{t["large"] + 1}px;font-weight:600;'
                         f'color:{t["ink"]}">{self._texto(document.title)}</p>')
        if document.subtitle:
            self._subtitulo(document.subtitle)
        for section in document.sections:
            section.accept(self)
        self._out.append("</body>")
        return "".join(self._out)

    def _subtitulo(self, texto: str) -> None:
        t = self.t
        partes = [p.strip() for p in texto.split(" · ")]
        cifras = [_CIFRA.match(p) for p in partes]
        if len(partes) < 2 or not all(cifras):
            self._out.append(f'<p style="margin:4px 0 0 0;color:{t["ink_faint"]}">'
                             f'{self._texto(texto)}</p>')
            return
        # Unos 110 puntos por ficha, y filas parejas: cuatro que no caben van 2 + 2, nunca 3 + 1.
        caben = len(cifras) if not self.ancho else max(2, min(len(cifras), int((self.ancho - 32) // 110)))
        filas_n = -(-len(cifras) // caben)
        por_fila = -(-len(cifras) // filas_n)
        celdas = [
            f'<td style="padding:8px 14px 8px 12px;border:1px solid {t["border_strong"]}">'
            f'<span style="font-size:{t["large"] + 1}px;font-weight:600;color:{t["ink"]}">'
            f'{escape(m.group(1))}</span><br>'
            f'<span style="font-size:{t["tiny"]}px;letter-spacing:1.1px;color:{t["ink_faint"]}">'
            f'{escape(m.group(2).upper())}</span></td>'
            for m in cifras]
        filas = "".join("<tr>" + "".join(celdas[i:i + por_fila]) + "</tr>"
                        for i in range(0, len(celdas), por_fila))
        self._out.append(f'<table cellspacing="0" cellpadding="0" style="margin-top:10px;'
                         f'border-collapse:collapse">{filas}</table>')

    # ── bloques ─────────────────────────────────────────────────────────────
    def section(self, block: Section) -> None:
        t = self.t
        if block.level <= 1:
            self._out.append(
                f'<p style="margin:22px 0 2px 0;font-size:{t["tiny"]}px;font-weight:600;'
                f'letter-spacing:1.4px;color:{t["ink_faint"]}">{escape(block.title.upper())}</p>'
                f'<table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse">'
                f'<tr><td style="border-bottom:1px solid {t["border_strong"]}"></td></tr></table>')
        else:
            self._out.append(f'<p style="margin:14px 0 2px 0;font-weight:600;color:{t["ink"]}">'
                             f'{self._texto(block.title)}</p>')
        if block.subtitle:
            self._out.append(f'<p style="margin:6px 0 0 0;color:{t["ink_faint"]};line-height:140%">'
                             f'{self._texto(block.subtitle)}</p>')
        for child in block.blocks:
            child.accept(self)

    def paragraph(self, block: Paragraph) -> None:
        for trozo in block.text.split("\n"):
            if trozo.strip():
                self._out.append(f'<p style="margin:8px 0 0 0;line-height:145%">{self._texto(trozo)}</p>')

    def fields(self, block: Fields) -> None:
        if not block.pairs:
            return
        t = self.t
        filas = "".join(
            f'<tr><td style="padding:4px 16px 4px 0;color:{t["ink_faint"]}">{escape(k)}</td>'
            f'<td style="padding:4px 0;color:{t["ink"]}">{self._texto(v)}</td></tr>'
            for k, v in block.pairs)
        self._out.append(f'<table cellspacing="0" cellpadding="0" style="margin-top:8px">{filas}</table>')

    def bullets(self, block: Bullets) -> None:
        items, rest = block.visible()
        t = self.t
        if not items:
            self._vacio(block.empty)
            return
        filas = "".join(
            f'<tr><td style="padding:3px 8px 3px 0;color:{t["ink_faint"]}">·</td>'
            f'<td style="padding:3px 0">{self._texto(item)}</td></tr>' for item in items)
        if rest:
            filas += (f'<tr><td></td><td style="padding:3px 0;color:{t["ink_faint"]}">'
                      f'… y {rest} más</td></tr>')
        self._out.append(f'<table cellspacing="0" cellpadding="0" style="margin-top:8px">{filas}</table>')

    def table(self, block: Table) -> None:
        if not block.rows:
            self._vacio(block.empty)
            return
        t = self.t
        n = len(block.headers)

        def lado(i: int) -> str:
            return "right" if block.alignment(i) == "right" else "left"

        def hueco(i: int) -> str:
            # Aire a los dos lados de una cifra: pegada a la derecha chocaba con la columna siguiente.
            ultima = i == n - 1
            if lado(i) == "right":
                return "0 0 0 12px" if ultima else "0 18px 0 12px"
            return "0 0 0 0" if ultima else "0 12px 0 0"

        cabecera = "".join(
            f'<th align="{lado(i)}" style="padding:{_con_alto(hueco(i), 6)};font-size:{t["tiny"]}px;'
            f'font-weight:600;letter-spacing:1px;color:{t["ink_faint"]};'
            f'border-bottom:1px solid {t["border_strong"]}">{escape(h.upper())}</th>'
            for i, h in enumerate(block.headers))
        filas = []
        for fila in block.rows:
            celdas = []
            for i in range(n):
                valor = fila[i] if i < len(fila) else ""
                tinta = t["ink"] if i == 0 else t["ink_dim"]
                celdas.append(f'<td align="{lado(i)}" valign="top" style="padding:{_con_alto(hueco(i), 5)};'
                              f'color:{tinta};border-bottom:1px solid {t["border"]}">{self._texto(valor)}</td>')
            filas.append("<tr>" + "".join(celdas) + "</tr>")
        self._out.append(f'<table width="100%" cellspacing="0" cellpadding="0" style="margin-top:8px;'
                         f'border-collapse:collapse"><tr>{cabecera}</tr>{"".join(filas)}</table>')

    def note(self, block: Note) -> None:
        """De menos a más serio: fondo tenue, contorno gris, contorno blanco, bloque invertido."""
        t = self.t
        estilo = {
            "info": f'background-color:{t["raised"]};color:{t["ink_dim"]}',
            "good": f'border:1px solid {t["border_strong"]};color:{t["ink_dim"]}',
            "warning": f'border:1px solid {t["ink"]};color:{t["ink"]}',
            "danger": f'background-color:{t["ink"]};color:{t["canvas"]};font-weight:600',
        }.get(block.tone, f'background-color:{t["raised"]}')
        self._out.append(f'<table width="100%" cellspacing="0" cellpadding="0" style="margin-top:8px;'
                         f'border-collapse:collapse"><tr><td style="padding:8px 12px;{estilo};'
                         f'line-height:140%">{self._texto(block.text)}</td></tr></table>')

    def tree(self, block: Tree) -> None:
        self._out.append('<p style="margin:8px 0 0 0"></p>')
        for i, root in enumerate(block.roots):
            self._rama(root, "", i == len(block.roots) - 1)

    def _rama(self, item: TreeItem, prefijo: str, ultimo: bool) -> None:
        t = self.t
        codo = "└─ " if ultimo else "├─ "
        carpeta = bool(item.children)
        nombre = (f'<span style="color:{t["ink"]};font-weight:600">{escape(item.label)}</span>'
                  if carpeta else f'<span style="color:{t["ink_dim"]}">{escape(item.label)}</span>')
        detalle = (f'&nbsp;&nbsp;<span style="color:{t["ink_faint"]}">{escape(item.detail)}</span>'
                   if item.detail else "")
        guia = escape(prefijo + codo).replace(" ", "&nbsp;")
        self._out.append(f'<p style="margin:0;white-space:pre"><span style="font-family:\'{t["mono"]}\';'
                         f'color:{t["border_strong"]}">{guia}</span>{nombre}{detalle}</p>')
        canal = "   " if ultimo else "│  "
        for i, hijo in enumerate(item.children):
            self._rama(hijo, prefijo + canal, i == len(item.children) - 1)

    # ── utilidades ──────────────────────────────────────────────────────────
    def _vacio(self, texto: str) -> None:
        self._out.append(f'<p style="margin:8px 0 0 0;color:{self.t["ink_faint"]}">{escape(texto)}</p>')

    def _texto(self, texto: str) -> str:
        """Escapado, con `código` en la letra fija y sobre un fondo apenas más claro."""
        t = self.t
        return _CODIGO.sub(
            lambda m: (f'<span style="font-family:\'{t["mono"]}\';color:{t["ink"]};'
                       f'background-color:{t["raised"]}">&nbsp;{m.group(1)}&nbsp;</span>'),
            escape(texto, quote=False))


def _con_alto(hueco: str, alto: int) -> str:
    """«0 12px 0 0» con `alto` arriba y abajo: el relleno de una celda."""
    partes = hueco.split()
    return f"{alto}px {partes[1]} {alto}px {partes[3]}"
