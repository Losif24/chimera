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

#: Carpetas que no se recorren: dependencias, compilados y herramientas.
IGNORADAS = frozenset({".git", "node_modules", "__pycache__", ".venv", "venv", ".idea", ".vs", ".mypy_cache",
                       ".pytest_cache", ".gradle", ".next", ".dart_tool", "dist", "build", "out", "bin", "obj",
                       "target", "coverage"})
MAX_BYTES = 2 * 1024 * 1024
_CODIFICACIONES = ("utf-8-sig", "utf-8", "cp1252")

#: ruta → (bytes de antes, bytes que se escribieron), del último `aplicar`.
_ULTIMO: dict[str, tuple[bytes, bytes]] = {}


def patron(consulta: str, mayusculas: bool = False, palabra: bool = False) -> re.Pattern:
    cuerpo = re.escape(consulta)
    if palabra:
        cuerpo = rf"(?<!\w){cuerpo}(?!\w)"
    return re.compile(cuerpo, 0 if mayusculas else re.IGNORECASE)


def _leer(ruta: Path) -> tuple[str, str, bytes] | None:
    try:
        if ruta.stat().st_size > MAX_BYTES:
            return None
        crudo = ruta.read_bytes()
    except OSError:
        return None
    if b"\0" in crudo[:8000]:
        return None
    # utf-8-sig también lee sin BOM, pero al escribir lo añadiría.
    for codificacion in _CODIFICACIONES if crudo.startswith(b"\xef\xbb\xbf") else _CODIFICACIONES[1:]:
        try:
            return crudo.decode(codificacion), codificacion, crudo
        except UnicodeDecodeError:
            continue
    return None


def archivos(raiz: str | Path):
    for carpeta, subcarpetas, nombres in os.walk(raiz):
        subcarpetas[:] = sorted(s for s in subcarpetas if s not in IGNORADAS and not s.startswith("."))
        for nombre in sorted(nombres):
            yield Path(carpeta) / nombre


def _coincidencias(texto: str, expresion: re.Pattern):
    """(línea desde 1, columna, inicio, fin, texto de la línea) de cada coincidencia."""
    linea, inicio_linea = 1, 0
    for m in expresion.finditer(texto):
        if m.start() == m.end():
            continue
        linea += texto.count("\n", inicio_linea, m.start())
        inicio_linea = texto.rfind("\n", 0, m.start()) + 1
        fin_linea = texto.find("\n", m.start())
        contenido = texto[inicio_linea:fin_linea if fin_linea >= 0 else len(texto)].rstrip("\r")
        yield linea, m.start() - inicio_linea, m.start(), m.end(), contenido


def buscar(raiz: str | Path, consulta: str, reemplazo: str = "", mayusculas: bool = False,
           palabra: bool = False, limite: int = 1000) -> dict:
    """Las coincidencias con su vista previa (antes, lo encontrado, después)."""
    salida = {"hits": [], "total": 0, "files": 0, "truncated": False}
    if not consulta or not raiz or not Path(raiz).is_dir():
        return salida
    expresion = patron(consulta, mayusculas, palabra)
    for ruta in archivos(raiz):
        leido = _leer(ruta)
        if leido is None:
            continue
        en_archivo = 0
        for linea, columna, inicio, fin, contenido in _coincidencias(leido[0], expresion):
            en_archivo += 1
            salida["total"] += 1
            if len(salida["hits"]) >= limite:
                salida["truncated"] = True
                continue
            rel = ruta.relative_to(raiz).as_posix()
            recorte = max(0, columna - 40)
            salida["hits"].append({
                "path": ruta.as_posix(), "rel": rel, "line": linea, "col": columna,
                "key": f"{rel}:{linea}:{columna}", "text": contenido.strip(),
                "before": ("…" if recorte else "") + contenido[recorte:columna].lstrip(),
                "match": leido[0][inicio:fin], "after": contenido[columna + fin - inicio:][:80],
            })
        if en_archivo:
            salida["files"] += 1
    return salida


def aplicar(raiz: str | Path, consulta: str, reemplazo: str, mayusculas: bool = False, palabra: bool = False,
            excluidas=(), saltar=()) -> dict:
    """Reemplaza las coincidencias salvo las claves `excluidas` y los archivos
    `saltar` (rutas; los abiertos con cambios sin guardar)."""
    resultado = {"files": 0, "count": 0, "changed": [], "skipped": []}
    if not consulta or not raiz or not Path(raiz).is_dir():
        return resultado
    excluidas = set(excluidas)
    saltar = {os.path.normcase(os.path.abspath(s)) for s in saltar}
    expresion = patron(consulta, mayusculas, palabra)
    _ULTIMO.clear()
    for ruta in archivos(raiz):
        leido = _leer(ruta)
        if leido is None:
            continue
        texto, codificacion, crudo = leido
        rel = ruta.relative_to(raiz).as_posix()
        partes, ultimo, cuantas = [], 0, 0
        for linea, columna, inicio, fin, _ in _coincidencias(texto, expresion):
            if f"{rel}:{linea}:{columna}" in excluidas:
                continue
            partes.append(texto[ultimo:inicio])
            partes.append(reemplazo)
            ultimo, cuantas = fin, cuantas + 1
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
