"""
reemplazar.py — buscar y reemplazar texto en todos los archivos de una carpeta.

No usa el índice (funciona igual en una carpeta suelta) y no toca lo que no
debe: se salta binarios, archivos de más de 2 MB y carpetas de dependencias o
de compilación. Cada coincidencia tiene su clave `ruta:línea:columna`; se
aplica sólo a las marcadas, conservando la codificación y los saltos de línea
de cada archivo, y se guarda lo que había para deshacer el último reemplazo.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from ..core.analysis.recorrer import archivos  # el recorrido, compartido con «dónde se usa» de DB
from ..core.analysis.recorrer import coincidencias as _coincidencias
from ..core.analysis.recorrer import leer as _leer
from ..core.analysis.search import PatronInvalido, patron  # noqa: F401  (el motor, compartido)

#: ruta → (bytes de antes, bytes que se escribieron), del último `aplicar`.
_ULTIMO: dict[str, tuple[bytes, bytes]] = {}


_DOLAR = re.compile(r"\$(?:(\$)|(\d+)|\{(\w+)\})")


def plantilla(reemplazo: str) -> str:
    r"""El reemplazo de una expresión regular con los grupos también como en VS Code: `$1`,
    `${nombre}` y `$$` (un dólar) pasan a `\g<1>`, `\g<nombre>` y `$`; `\1` sigue valiendo."""
    return _DOLAR.sub(lambda m: "$" if m.group(1) else f"\\g<{m.group(2) or m.group(3)}>", reemplazo)


def _nuevo(m: re.Match, reemplazo: str, regex: bool) -> str:
    """Lo que queda en lugar de una coincidencia: el texto tal cual o, con regex, con sus grupos."""
    if not regex:
        return reemplazo
    try:
        return m.expand(reemplazo)
    except (re.error, IndexError) as error:
        raise PatronInvalido(f"en el reemplazo: {error}") from error


def buscar(raiz: str | Path, consulta: str, reemplazo: str = "", mayusculas: bool = False,
           palabra: bool = False, limite: int = 1000, regex: bool = False) -> dict:
    """Las coincidencias con su vista previa (antes, lo encontrado, lo nuevo, después).
    Una regex o un reemplazo mal escritos lanzan `PatronInvalido`."""
    salida = {"hits": [], "total": 0, "files": 0, "truncated": False}
    if not consulta or not raiz or not Path(raiz).is_dir():
        return salida
    expresion = patron(consulta, mayusculas, palabra, regex)
    reemplazo = plantilla(reemplazo) if regex else reemplazo
    for ruta in archivos(raiz):
        leido = _leer(ruta)
        if leido is None:
            continue
        en_archivo = 0
        for linea, columna, m, contenido in _coincidencias(leido[0], expresion):
            en_archivo += 1
            salida["total"] += 1
            if len(salida["hits"]) >= limite:
                salida["truncated"] = True
                continue
            rel = ruta.relative_to(raiz).as_posix()
            recorte = max(0, columna - 40)
            # Una coincidencia que sigue en otras líneas (regex con \n) se ve hasta el fin de la suya;
            # `span`, sobre `text` (la línea sin sangría), para resaltarla en el panel.
            visible = min(m.end() - m.start(), len(contenido) - columna)
            sangria = len(contenido) - len(contenido.lstrip())
            salida["hits"].append({
                "path": ruta.as_posix(), "rel": rel, "line": linea, "col": columna,
                "key": f"{rel}:{linea}:{columna}", "text": contenido.strip(),
                "before": ("…" if recorte else "") + contenido[recorte:columna].lstrip(),
                "match": m.group(0), "nuevo": _nuevo(m, reemplazo, regex),
                "after": contenido[columna + visible:][:80],
                "span": [max(0, columna - sangria), max(0, columna + visible - sangria)],
            })
        if en_archivo:
            salida["files"] += 1
    return salida


def aplicar(raiz: str | Path, consulta: str, reemplazo: str, mayusculas: bool = False, palabra: bool = False,
            excluidas=(), saltar=(), regex: bool = False) -> dict:
    """Reemplaza las coincidencias salvo las claves `excluidas` y los archivos
    `saltar` (rutas; los abiertos con cambios sin guardar).  Con `regex`, el
    reemplazo admite grupos (`\\1`, `$1`, `${nombre}`)."""
    resultado = {"files": 0, "count": 0, "changed": [], "skipped": []}
    if not consulta or not raiz or not Path(raiz).is_dir():
        return resultado
    excluidas = set(excluidas)
    saltar = {os.path.normcase(os.path.abspath(s)) for s in saltar}
    expresion = patron(consulta, mayusculas, palabra, regex)
    reemplazo = plantilla(reemplazo) if regex else reemplazo
    _ULTIMO.clear()
    for ruta in archivos(raiz):
        leido = _leer(ruta)
        if leido is None:
            continue
        texto, codificacion, crudo = leido
        rel = ruta.relative_to(raiz).as_posix()
        partes, ultimo, cuantas = [], 0, 0
        for linea, columna, m, _ in _coincidencias(texto, expresion):
            if f"{rel}:{linea}:{columna}" in excluidas:
                continue
            partes.append(texto[ultimo:m.start()])
            partes.append(_nuevo(m, reemplazo, regex))
            ultimo, cuantas = m.end(), cuantas + 1
        if not cuantas:
            continue
        if os.path.normcase(os.path.abspath(ruta)) in saltar:
            resultado["skipped"].append({"path": ruta.as_posix(), "reason": "tiene cambios sin guardar"})
            continue
        partes.append(texto[ultimo:])
        try:
            nuevo = "".join(partes).encode(codificacion)
        except UnicodeEncodeError:
            resultado["skipped"].append({"path": ruta.as_posix(), "reason": f"el texto nuevo no cabe en {codificacion}"})
            continue
        temporal = ruta.with_name(ruta.name + ".chimera-tmp")
        try:
            temporal.write_bytes(nuevo)
            os.replace(temporal, ruta)
        except OSError as error:
            temporal.unlink(missing_ok=True)
            resultado["skipped"].append({"path": ruta.as_posix(), "reason": str(error)})
            continue
        _ULTIMO[str(ruta)] = (crudo, nuevo)
        resultado["files"] += 1
        resultado["count"] += cuantas
        resultado["changed"].append(ruta.as_posix())
    return resultado


def puede_deshacer() -> bool:
    return bool(_ULTIMO)


def deshacer() -> dict:
    """Vuelve atrás el último reemplazo en los archivos que no se han tocado desde entonces."""
    resultado = {"restored": [], "skipped": []}
    for ruta, (antes, escrito) in list(_ULTIMO.items()):
        destino = Path(ruta)
        try:
            if destino.read_bytes() != escrito:
                resultado["skipped"].append(destino.as_posix())
                continue
            destino.write_bytes(antes)
            resultado["restored"].append(destino.as_posix())
        except OSError:
            resultado["skipped"].append(destino.as_posix())
    _ULTIMO.clear()
    return resultado
