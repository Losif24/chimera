"""
ayuda.py — las páginas de ayuda de R, para leerlas dentro de Chimera R.

`?mean` no abre el navegador: `sesion.R` pasa la dirección a la ventana, que la
pide al servidor de ayuda del propio R y la enseña como texto enriquecido de Qt.
Ese texto no entiende scripts ni hojas de estilo, y los enlaces llegan relativos
(`../../stats/html/sd.html`): aquí se quita lo primero y se completan los segundos.
"""
from __future__ import annotations

import re
from urllib.parse import urljoin

#: Fuera también las imágenes: el logo de R de la cabecera (la marca es la de Chimera) y las
#: fórmulas, que el texto de Qt no sabe pedir a un servidor.
_FUERA = (re.compile(r"<script\b.*?</script\s*>", re.S | re.I),
          re.compile(r"<style\b.*?</style\s*>", re.S | re.I),
          re.compile(r"<(?:link|meta|img)\b[^>]*>", re.I),
          re.compile(r"<!DOCTYPE[^>]*>", re.I))
_ENLACE = re.compile(r'(<a\b[^>]*?\bhref\s*=\s*")([^"]*)(")', re.I)
_TITULO = re.compile(r"<title>(.*?)</title>", re.S | re.I)


def titulo(html: str) -> str:
    """«R: Arithmetic Mean» → «Arithmetic Mean»."""
    m = _TITULO.search(html or "")
    texto = re.sub(r"\s+", " ", m.group(1)).strip() if m else ""
    return texto[3:] if texto.startswith("R: ") else texto


def limpiar(html: str, base: str) -> str:
    for patron in _FUERA:
        html = patron.sub("", html)
    html = _TITULO.sub("", html)

    def absoluto(m: re.Match) -> str:
        destino = m.group(2)
        if destino.startswith(("#", "http://", "https://", "mailto:")):
            return m.group(0)
        return m.group(1) + urljoin(base, destino) + m.group(3)

    return _ENLACE.sub(absoluto, html)


def es_de_r(url: str, puerto: int) -> bool:
    """Un enlace que se sigue dentro (del servidor de ayuda de esta sesión) o fuera (el navegador)."""
    return bool(puerto) and url.startswith((f"http://127.0.0.1:{puerto}/", f"http://localhost:{puerto}/"))
