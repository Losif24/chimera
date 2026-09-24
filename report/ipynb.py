"""ipynb.py — el informe como cuaderno de Jupyter de verdad (nbformat 4.5): se abre en Jupyter, VS Code o GitHub.
Portada y apartados en Markdown; la única celda de código es el comando real que lo regenera, sin salidas inventadas."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone

from .blocks import Document, Fields
from .html import _CIFRA
from .markdown import MarkdownRenderer, escapar

#: La hora del pie, la de Bogotá (sin horario de verano: un desfase fijo basta y no depende de tzdata).
BOGOTA = timezone(timedelta(hours=-5), "Bogotá")


def como_ipynb(document: Document, comando: str = "", proyecto: str = "", informe: str = "",
               ahora: datetime | None = None) -> dict:
    """El cuaderno como diccionario listo para `json.dumps`."""
    ahora = ahora or datetime.now(BOGOTA)
    portada = [f"# {escapar(document.title)}", ""]
    partes = [p.strip() for p in document.subtitle.split(" · ")] if document.subtitle else []
    cifras = [_CIFRA.match(p) for p in partes]
    if len(partes) >= 2 and all(cifras):
        # Las cifras del proyecto en una fila, con el proyecto de índice: como un DataFrame de una fila.
        portada += ["| | " + " | ".join(escapar(m.group(2)) for m in cifras) + " |",
                    "|---|" + "---:|" * len(cifras),
                    f"| **{escapar(proyecto or document.title)}** | "
                    + " | ".join(m.group(1) for m in cifras) + " |", ""]
    elif document.subtitle:
        portada += [f"*{escapar(document.subtitle)}*", ""]
    pie = f"Generado con Chimera el {ahora:%d/%m/%Y} a las {ahora:%H:%M} (hora de Bogotá), a partir del índice."
    if comando:
        pie += " La celda de abajo lo vuelve a sacar en texto."
    portada.append(f"*{pie}*")

    celdas = [_markdown("portada", "\n".join(portada))]
    if comando:
        celdas.append({"cell_type": "code", "id": "comando", "metadata": {}, "execution_count": None,
                       "outputs": [], "source": [comando]})
    pintor = _MarkdownCuaderno(base_level=1)
    for i, apartado in enumerate(document.sections, 1):
        celdas.append(_markdown(f"apartado-{i}", pintor.seccion(apartado)))
    return {
        "cells": celdas,
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {"name": "python"},
            "chimera": {"proyecto": proyecto, "informe": informe, "comando": comando,
                        "generado": ahora.isoformat(timespec="seconds")},
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }


def texto_ipynb(cuaderno: dict) -> str:
    """El archivo tal cual lo escribe Jupyter: JSON con sangría de 1 y salto final."""
    return json.dumps(cuaderno, ensure_ascii=False, indent=1) + "\n"


def nombre_archivo(*trozos: str) -> str:
    """«TradingTuff_archivo_ChartWidget.ipynb»: sin lo que Windows no admite en un nombre."""
    limpio = "_".join(t for t in trozos if t)
    return re.sub(r'[\\/:*?"<>|\s]+', "_", limpio).strip("._") + ".ipynb"


class _MarkdownCuaderno(MarkdownRenderer):
    """El Markdown del README, con las fichas en tabla: en Jupyter se ven como las del panel (un DataFrame)."""

    def fields(self, block: Fields) -> None:
        if not block.pairs:
            return
        self._line("| | valor |")
        self._line("|---|---|")
        for clave, valor in block.pairs:
            self._line(f"| **{escapar(clave)}** | {escapar(valor.replace('|', '·'))} |")
        self._line("")


def _markdown(ident: str, texto: str) -> dict:
    # nbformat guarda el texto en renglones, cada uno con su salto (menos el último).
    return {"cell_type": "markdown", "id": ident, "metadata": {}, "source": texto.splitlines(keepends=True)}
