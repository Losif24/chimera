"""cuaderno.py — el informe con aspecto de cuaderno .ipynb: celdas Markdown, [n]: y tablas como un DataFrame.
La celda de código es el comando real que reproduce el informe (`!ch …`); el resto son salidas, sin código inventado."""
from __future__ import annotations

from html import escape

from .blocks import Bullets, Document, Fields, Note, Paragraph, Section, Table, Tree
from .html import _CIFRA, HtmlRenderer

#: Como pandas: una fila por línea y lo más largo que esto, recortado con «…».
MAX_CELDA = 50
#: Cuando la tabla no cabe y el texto baja de renglón, se enseña más antes de recortar.
MAX_CELDA_AJUSTADA = 140
#: Ancho medio de una letra a 12 px (estimación con holgura) y lo mínimo que se deja a una columna de texto.
PX_LETRA = 6.8
MIN_FLEX = 90
#: En un panel ancho el cuaderno no se estira: columna centrada, como el de Jupyter.
MAX_COLUMNA = 880
PROMPT_W = 38


class CuadernoRenderer(HtmlRenderer):
    """Visitante de bloques que agrupa el informe en celdas: Markdown para lo que se lee, salidas para los datos."""

    def __init__(self, tema: dict, ancho: float = 0.0, comando: str = ""):
        super().__init__(tema, ancho)
        #: El comando de `ch` que da este mismo informe en la terminal ("" si no hay uno).
        self.comando = comando
        self._celdas: list[tuple[str, str, list[str]]] = []
        self._n = 0

    # ── entrada ─────────────────────────────────────────────────────────────
    def render(self, document: Document) -> str:
        t = self.t
        self._celdas, self._n = [], 0
        partes = [p.strip() for p in document.subtitle.split(" · ")] if document.subtitle else []
        cifras = [_CIFRA.match(p) for p in partes]
        numerico = len(partes) >= 2 and all(cifras)
        cabecera = [f'<p style="margin:0;font-size:{t["large"] + 1}px;font-weight:600;color:{t["ink"]}">'
                    f'{self._texto(document.title)}</p>']
        if document.subtitle and not numerico:
            cabecera.append(f'<p style="margin:6px 0 0 0;color:{t["ink_dim"]}">{self._texto(document.subtitle)}</p>')
        self._celdas.append(("md", "", cabecera))
        if self.comando:
            self._n = 1
            self._celdas.append(("code", "[1]:", [self._codigo(self.comando)]))
            if numerico:
                # Las cifras del subtítulo, como la fila de un DataFrame; si no caben de lado, traspuestas (df.T).
                nombres, valores = [m.group(2) for m in cifras], [m.group(1) for m in cifras]
                largo = sum(max(len(n), len(v)) * PX_LETRA * 1.1 + 20 for n, v in zip(nombres, valores))
                if self._disponible() and largo + len(document.title) * PX_LETRA * 1.1 + 20 > self._disponible():
                    tabla = self._dataframe([document.title], [[v] for v in valores], ["right"], nombres, pie=False)
                else:
                    tabla = self._dataframe(nombres, [valores], ["right"] * len(cifras), [document.title], pie=False)
                self._celdas.append(("out", "[1]:", [tabla]))
        for section in document.sections:
            section.accept(self)
        return self._montar()

    # ── bloques ─────────────────────────────────────────────────────────────
    def section(self, block: Section) -> None:
        t = self.t
        tam = t["medium"] + 1 if block.level <= 1 else t["medium"]
        md = [f'<p style="margin:0;font-size:{tam}px;font-weight:600;color:{t["ink"]}">'
              f'{self._texto(block.title)}</p>']
        if block.subtitle:
            md.append(f'<p style="margin:6px 0 0 0;color:{t["ink_dim"]};line-height:145%">'
                      f'{self._texto(block.subtitle)}</p>')
        self._celdas.append(("md", "", md))
        for child in block.blocks:
            child.accept(self)

    def paragraph(self, block: Paragraph) -> None:
        for trozo in block.text.split("\n"):
            if trozo.strip():
                self._en("md").append(f'<p style="margin:6px 0 0 0;line-height:145%;color:{self.t["ink_dim"]}">'
                                      f'{self._texto(trozo)}</p>')

    def bullets(self, block: Bullets) -> None:
        t = self.t
        celda = self._en("md")
        items, rest = block.visible()
        if not items:
            celda.append(f'<p style="margin:6px 0 0 0;color:{t["ink_faint"]}">{escape(block.empty)}</p>')
            return
        filas = "".join(f'<tr><td style="padding:2px 8px 2px 4px;color:{t["ink_dim"]}">•</td>'
                        f'<td style="padding:2px 0;color:{t["ink_dim"]}">{self._texto(i)}</td></tr>' for i in items)
        if rest:
            filas += f'<tr><td></td><td style="padding:2px 0;color:{t["ink_faint"]}">… y {rest} más</td></tr>'
        celda.append(f'<table cellspacing="0" cellpadding="0" style="margin-top:6px">{filas}</table>')

    def table(self, block: Table) -> None:
        celda = self._en("out")
        if not block.rows:
            celda.append(f'<p style="margin:0;color:{self.t["ink_faint"]}">{escape(block.empty)}</p>')
            return
        n = len(block.headers)
        celda.append(self._dataframe(block.headers, [list(r) + [""] * (n - len(r)) for r in block.rows],
                                     [block.alignment(i) for i in range(n)]))

    def fields(self, block: Fields) -> None:
        if block.pairs:
            self._en("out").append(self._dataframe(
                ["valor"], [[v] for _, v in block.pairs], ["left"], [k for k, _ in block.pairs], pie=False))

    def note(self, block: Note) -> None:
        # Como la salida de un aviso en Jupyter, pero por peso y no por color: el serio va invertido.
        viejo, self._out = self._out, self._en("out")
        super().note(block)
        self._out = viejo

    def tree(self, block: Tree) -> None:
        viejo, self._out = self._out, self._en("out")
        for i, root in enumerate(block.roots):
            self._rama(root, "", i == len(block.roots) - 1)
        self._out = viejo

    # ── celdas ──────────────────────────────────────────────────────────────
    def _en(self, tipo: str) -> list[str]:
        """La celda abierta de ese tipo, o una nueva detrás (cada salida nueva lleva su número)."""
        if self._celdas and self._celdas[-1][0] == tipo:
            return self._celdas[-1][2]
        prompt = ""
        if tipo == "out":
            self._n += 1
            prompt = f"[{self._n}]:"
        self._celdas.append((tipo, prompt, []))
        return self._celdas[-1][2]

    def _montar(self) -> str:
        t = self.t
        # Cada celda mide la columna del cuaderno, centrada si el panel es más ancho que ella.
        medida = f'width="{int(self._columna())}" align="center"' if self.ancho > 120 else 'width="100%"'
        partes = [f'<body style="color:{t["ink_dim"]}">']
        for i, (tipo, prompt, html) in enumerate(self._celdas):
            if not html:
                continue
            arriba = 0 if i == 0 else (12 if tipo == "md" else 4)
            relleno = "6px 0 4px 0" if tipo == "md" else ("0" if tipo == "code" else "2px 0 2px 0")
            partes.append(
                f'<table {medida} cellspacing="0" cellpadding="0" style="margin-top:{arriba}px"><tr>'
                f'<td width="{PROMPT_W}" valign="top" style="padding-top:{6 if tipo == "code" else 4}px;'
                f'font-family:\'{t["mono"]}\';font-size:{t["tiny"]}px;color:{t["ink_faint"]}">{prompt}</td>'
                f'<td valign="top" style="padding:{relleno}">{"".join(html)}</td></tr></table>')
        partes.append("</body>")
        return "".join(partes)

    def _codigo(self, comando: str) -> str:
        """La celda de entrada: el comando en letra fija, sobre la caja un punto más clara, como en Jupyter."""
        t = self.t
        trozos = comando.split(" ")
        pintado = [f'<span style="color:{t["ink"]};font-weight:600">{escape(trozos[0])}</span>']
        for trozo in trozos[1:]:
            tinta = t["ink_faint"] if trozo.startswith("-") else t["ink_dim"] if trozo.startswith(("\"", "'")) else t["ink"]
            pintado.append(f'<span style="color:{tinta}">{escape(trozo)}</span>')
        return (f'<table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse"><tr>'
                f'<td style="padding:5px 10px;background-color:{t["raised"]};border:1px solid {t["border_strong"]};'
                f'font-family:\'{t["mono"]}\';white-space:pre-wrap">{" ".join(pintado)}</td></tr></table>')

    def _disponible(self) -> float:
        """Lo que mide por dentro una celda de salida (0 = sin panel, sin límite)."""
        return self._columna() - PROMPT_W - 6 if self.ancho > 120 else 0.0

    def _columna(self) -> float:
        """Ancho de la columna del cuaderno: el panel, y en uno ancho, centrada como en Jupyter."""
        return min(self.ancho - 34, MAX_COLUMNA)

    def _dataframe(self, headers: list[str], filas: list[list[str]], lados: list[str],
                   indice: list[str] | None = None, pie: bool = True) -> str:
        """Una tabla como la de pandas en Jupyter: índice en negrita, filas alternas, una línea por fila.

        Si no cabe en el panel, las columnas de texto largas bajan de renglón con un ancho repartido;
        sólo si ni así cabe, la tabla se desliza de lado."""
        t = self.t
        base = "padding:3px 10px;white-space:nowrap"
        libre = "padding:3px 10px"
        raya = f"border-bottom:1px solid {t['border_strong']}"
        indice = indice or [str(j) for j in range(len(filas))]
        columnas = list(zip(*filas)) if filas else [()] * len(headers)
        naturales = [max([len(h) * 1.1] + [min(len(v), MAX_CELDA) for v in col]) * PX_LETRA + 20
                     for h, col in zip(headers, columnas)]
        total = max(len(e) for e in indice) * PX_LETRA * 1.1 + 20 + sum(naturales)
        disponible = self._disponible()
        anchos: dict[int, int] = {}
        if disponible and total > disponible:
            flexibles = [i for i, col in enumerate(columnas)
                         if lados[i] != "right" and max((len(v) for v in col), default=0) > 14]
            resto = disponible - (total - sum(naturales[i] for i in flexibles))
            if flexibles and resto >= MIN_FLEX * len(flexibles):
                peso = sum(naturales[i] for i in flexibles)
                anchos = {i: int(max(MIN_FLEX, resto * naturales[i] / peso)) for i in flexibles}
        tope = MAX_CELDA_AJUSTADA if anchos else MAX_CELDA
        cab = f'<th style="{base};{raya}"></th>' + "".join(
            f'<th align="{"right" if lados[i] == "right" else "left"}" style="{base};{raya};font-weight:600;'
            f'color:{t["ink"]}">{escape(h)}</th>' for i, h in enumerate(headers))
        cuerpo = []
        for j, fila in enumerate(filas):
            fondo = f"background-color:{t['raised']};" if j % 2 == 0 else ""
            celdas = [f'<th align="left" valign="top" style="{base};{fondo}font-weight:600;color:{t["ink"]}">'
                      f'{escape(indice[j])}</th>']
            for i, valor in enumerate(fila):
                corto = valor if len(valor) <= tope else valor[:tope - 1].rstrip() + "…"
                ancho = f' width="{anchos[i]}"' if i in anchos else ""
                celdas.append(f'<td align="{"right" if lados[i] == "right" else "left"}" valign="top"{ancho} '
                              f'style="{libre if i in anchos else base};{fondo}color:{t["ink_dim"]}">'
                              f'{self._texto(corto)}</td>')
            cuerpo.append("<tr>" + "".join(celdas) + "</tr>")
        medida = f' width="{int(disponible)}"' if anchos else ""
        html = (f'<table{medida} cellspacing="0" cellpadding="0" style="border-collapse:collapse;margin-top:2px">'
                f'<tr>{cab}</tr>{"".join(cuerpo)}</table>')
        if pie:
            html += (f'<p style="margin:4px 0 0 0;font-size:{t["tiny"]}px;color:{t["ink_faint"]}">'
                     f'{len(filas)} fila{"s" if len(filas) != 1 else ""} × {len(headers)} '
                     f'columna{"s" if len(headers) != 1 else ""}</p>')
        return html
