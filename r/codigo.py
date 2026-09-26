"""
codigo.py — qué trozo de un script de R se manda a la consola.

Ctrl+Intro ejecuta la orden del cursor aunque ocupe varias líneas: una función,
una tubería con `|>` al final de cada línea, una llamada con los argumentos
repartidos. Se cuentan paréntesis, corchetes y llaves fuera de cadenas y
comentarios, y una línea que acaba en operador sigue en la de abajo. No es el
analizador de R: basta con acertar dónde empieza y acaba cada orden.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

#: Una línea que acaba así no está completa: R pide la siguiente («+ »).
_SIGUE = re.compile(r"(?:<<?-|->>?|\|>|%[^%\s]*%|[-+*/^|&,~=!<>(\[{\\]|\bif|\belse|\bfunction)\s*$")
#: Hasta aquí se escribe en la consola; más, se pasa por un archivo (ver `para_consola`).
MAX_LINEAS_CONSOLA = 40
MAX_ANCHO_CONSOLA = 1000


_CABECERA = re.compile(r"\b(?:if|for|while|function)\s*\(")


def _cabecera_sin_cuerpo(codigo: str) -> bool:
    """`if (x > 0)`, `for (i in 1:3)` o `function(x)` sin nada detrás: el cuerpo va abajo."""
    for m in reversed(list(_CABECERA.finditer(codigo))):
        nivel = 0
        for j in range(m.end() - 1, len(codigo)):
            if codigo[j] == "(":
                nivel += 1
            elif codigo[j] == ")":
                nivel -= 1
                if nivel == 0:
                    return not codigo[j + 1:].strip()
    return False


@dataclass
class Linea:
    profundidad: int        # paréntesis y llaves abiertos al acabar la línea
    en_cadena: bool         # una cadena sigue abierta en la línea de abajo
    codigo: str             # la línea sin comentario ni cadenas
    vacia: bool             # en blanco o sólo comentario


def lineas(texto: str) -> list[Linea]:
    salida: list[Linea] = []
    profundidad, comilla = 0, ""
    for linea in texto.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        codigo, i, n = [], 0, len(linea)
        while i < n:
            c = linea[i]
            if comilla:
                if c == "\\" and comilla != "`":
                    i += 2
                    continue
                if c == comilla:
                    comilla = ""
                    codigo.append("S")          # la cadena cuenta como un valor
                i += 1
                continue
            if c == "#":
                break
            if c in "\"'`":
                comilla = c
            elif c in "([{":
                profundidad += 1
                codigo.append(c)
            elif c in ")]}":
                profundidad = max(0, profundidad - 1)
                codigo.append(c)
            else:
                codigo.append(c)
            i += 1
        limpio = "".join(codigo).strip()
        salida.append(Linea(profundidad, bool(comilla), limpio, not limpio and not comilla))
    return salida


def ordenes(texto: str) -> list[tuple[int, int]]:
    """Las órdenes de primer nivel: (primera línea, última línea), desde 0."""
    info = lineas(texto)
    salida, inicio = [], None
    for i, linea in enumerate(info):
        if inicio is None:
            if linea.vacia:
                continue
            inicio = i
        abierta = (linea.profundidad > 0 or linea.en_cadena or bool(_SIGUE.search(linea.codigo))
                   or _cabecera_sin_cuerpo(linea.codigo))
        if not abierta:
            salida.append((inicio, i))
            inicio = None
    if inicio is not None:                        # la última sin cerrar: hasta el final
        fin = max(j for j in range(inicio, len(info)) if not info[j].vacia or info[j].en_cadena)
        salida.append((inicio, fin))
    return salida


def orden_en(texto: str, linea: int) -> tuple[int, int] | None:
    """La orden que contiene la línea; en una línea vacía o de comentario, la siguiente."""
    for desde, hasta in ordenes(texto):
        if hasta >= linea:
            return desde, hasta
    return None


def siguiente_linea(texto: str, despues_de: int) -> int:
    """Dónde se deja el cursor tras ejecutar: el principio de la orden siguiente."""
    for desde, _hasta in ordenes(texto):
        if desde > despues_de:
            return desde
    return min(despues_de + 1, texto.count("\n"))


def trozo(texto: str, desde: int, hasta: int) -> str:
    partes = texto.replace("\r\n", "\n").split("\n")
    return "\n".join(partes[desde:hasta + 1])


def para_consola(codigo: str) -> str | None:
    """El texto tal como se teclea en la consola (Intro = «\\r»), o `None` si conviene
    pasarlo por un archivo con `source()`: muchas líneas, líneas larguísimas (la consola
    de R corta a 4.096 bytes) o tabuladores (en la consola, el tabulador completa)."""
    lineas_ = codigo.replace("\r\n", "\n").rstrip("\n").split("\n")
    while lineas_ and not lineas_[0].strip():
        lineas_.pop(0)
    if not lineas_:
        return ""
    if len(lineas_) > MAX_LINEAS_CONSOLA or "\t" in codigo \
            or any(len(x.encode("utf-8")) > MAX_ANCHO_CONSOLA for x in lineas_):
        return None
    return "\r".join(lineas_)


def orden_source(ruta: str, eco: bool = True) -> str:
    """`source()` de un archivo, con barras de las de R y el texto en UTF-8."""
    ruta = ruta.replace("\\", "/").replace('"', '\\"')
    return f'source("{ruta}", echo = {"TRUE" if eco else "FALSE"}, max.deparse.length = Inf, encoding = "UTF-8")'
