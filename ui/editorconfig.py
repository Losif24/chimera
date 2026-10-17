"""
editorconfig.py — las reglas de `.editorconfig` que valen para un archivo.

Sin Qt. Cada proyecto dice allí cómo se sangra, qué saltos de línea usa y si se recortan los
espacios del final; CODE lo respeta sin que nadie toque ajustes. Sólo lo que CODE sabe usar:
sangría, saltos, codificación, espacios finales y salto final.
"""
from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path

NOMBRE = ".editorconfig"
_SALTOS = {"lf": "LF", "crlf": "CRLF", "cr": "CR"}
_CODIFICACIONES = {"utf-8": "UTF-8", "utf-8-bom": "UTF-8 con BOM", "utf-16le": "UTF-16 LE",
                   "utf-16be": "UTF-16 BE", "latin1": "Latin-1"}
_FLAGS = re.IGNORECASE if os.name == "nt" else 0


def _cierre(patron: str, i: int) -> int:
    """El índice de la `}` que cierra la `{` de `i` (o -1)."""
    nivel = 0
    k = i
    while k < len(patron):
        c = patron[k]
        if c == "\\":
            k += 2
            continue
        nivel += (c == "{") - (c == "}")
        if nivel == 0:
            return k
        k += 1
    return -1


def _partir(cuerpo: str) -> list[str]:
    """`a,b{c,d},e` → [`a`, `b{c,d}`, `e`]: sólo las comas de primer nivel."""
    partes, nivel, inicio, k = [], 0, 0, 0
    while k < len(cuerpo):
        c = cuerpo[k]
        if c == "\\":
            k += 2
            continue
        nivel += (c == "{") - (c == "}")
        if c == "," and nivel == 0:
            partes.append(cuerpo[inicio:k])
            inicio = k + 1
        k += 1
    partes.append(cuerpo[inicio:])
    return partes


def _traducir(p: str) -> str:
    salida, i = [], 0
    while i < len(p):
        c = p[i]
        if c == "\\" and i + 1 < len(p):
            salida.append(re.escape(p[i + 1]))
            i += 2
        elif p.startswith("**/", i):
            salida.append(r"(?:.*/)?")
            i += 3
        elif p.startswith("**", i):
            salida.append(".*")
            i += 2
        elif c == "*":
            salida.append("[^/]*")
            i += 1
        elif c == "?":
            salida.append("[^/]")
            i += 1
        elif c == "[":
            j = p.find("]", i + 2)
            if j < 0 or "/" in p[i:j]:
                salida.append(r"\[")
                i += 1
            else:
                cuerpo = p[i + 1:j]
                cuerpo = "^" + cuerpo[1:] if cuerpo.startswith("!") else cuerpo
                salida.append("[" + cuerpo.replace("\\", "\\\\") + "]")
                i = j + 1
        elif c == "{":
            j = _cierre(p, i)
            if j < 0:
                salida.append(r"\{")
                i += 1
                continue
            cuerpo = p[i + 1:j]
            rango = re.fullmatch(r"(-?\d+)\.\.(-?\d+)", cuerpo)
            alternativas = _partir(cuerpo)
            if rango:
                a, b = sorted((int(rango[1]), int(rango[2])))
                salida.append("(?:" + "|".join(re.escape(str(k)) for k in range(a, min(b, a + 1000) + 1)) + ")")
            elif len(alternativas) == 1:                       # sin comas son llaves de verdad
                salida.append(r"\{" + _traducir(cuerpo) + r"\}")
            else:
                salida.append("(?:" + "|".join(_traducir(a) for a in alternativas) + ")")
            i = j + 1
        else:
            salida.append(re.escape(c))
            i += 1
    return "".join(salida)


@lru_cache(maxsize=256)
def _regex(patron: str) -> re.Pattern:
    patron = "**/" + patron if "/" not in patron else patron.lstrip("/")
    return re.compile(r"\A" + _traducir(patron) + r"\Z", _FLAGS)


@lru_cache(maxsize=64)
def _leer(ruta: str, huella: int) -> tuple[bool, tuple]:
    """(es raíz, ((patrón, propiedades), …)) de un `.editorconfig`; `huella` sólo invalida la caché."""
    try:
        texto = Path(ruta).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return False, ()
    raiz, secciones, actual = False, [], None
    for linea in texto.splitlines():
        linea = linea.strip()
        if not linea or linea[0] in "#;":
            continue
        if linea[0] == "[" and linea.endswith("]"):
            actual = {}
            secciones.append((linea[1:-1], actual))
        elif "=" in linea:
            clave, _, valor = linea.partition("=")
            clave, valor = clave.strip().lower(), valor.strip()
            if actual is None:
                raiz = raiz or (clave == "root" and valor.lower() == "true")
            else:
                actual[clave] = valor
    return raiz, tuple(secciones)


def _huella(ruta: Path) -> int:
    try:
        return ruta.stat().st_mtime_ns
    except OSError:
        return 0


def crudas(archivo: str | os.PathLike) -> dict[str, str]:
    """Las propiedades tal cual (claves y valores en minúsculas) que valen para `archivo`.
    Las de la carpeta más cercana mandan; un `.editorconfig` con `root = true` corta la búsqueda."""
    ruta = Path(os.path.abspath(archivo))
    encontrados = []
    for carpeta in ruta.parents:
        config = carpeta / NOMBRE
        if config.is_file():
            raiz, secciones = _leer(str(config), _huella(config))
            encontrados.append((carpeta, secciones))
            if raiz:
                break
    resultado: dict[str, str] = {}
    for carpeta, secciones in reversed(encontrados):
        try:
            relativa = ruta.relative_to(carpeta).as_posix()
        except ValueError:
            continue
        for patron, propiedades in secciones:
            if _regex(patron).match(relativa):
                resultado.update({k: v.lower() for k, v in propiedades.items()})
    return {k: v for k, v in resultado.items() if v != "unset"}


def _entero(valor: str | None) -> int | None:
    return int(valor) if valor and valor.isdigit() and 1 <= int(valor) <= 16 else None


def para_el_editor(archivo: str | os.PathLike) -> dict:
    """Lo que vale para CODE, con sus nombres: `estilo` («tabs»/«espacios»), `ancho`, `saltos`
    («LF»/«CRLF»/«CR»), `codificacion`, `recortar` y `saltoFinal`. Sólo las claves que el
    proyecto fija."""
    p = crudas(archivo)
    salida: dict = {}
    if p.get("indent_style") in ("tab", "space"):
        salida["estilo"] = "tabs" if p["indent_style"] == "tab" else "espacios"
    tab = _entero(p.get("tab_width"))
    ancho = tab if p.get("indent_size") == "tab" else _entero(p.get("indent_size"))
    if ancho is None and p.get("indent_style") == "tab":
        ancho = tab
    if ancho:
        salida["ancho"] = ancho
    if p.get("end_of_line") in _SALTOS:
        salida["saltos"] = _SALTOS[p["end_of_line"]]
    if p.get("charset") in _CODIFICACIONES:
        salida["codificacion"] = _CODIFICACIONES[p["charset"]]
    for clave, nombre in (("trim_trailing_whitespace", "recortar"), ("insert_final_newline", "saltoFinal")):
        if p.get(clave) in ("true", "false"):
            salida[nombre] = p[clave] == "true"
    return salida
