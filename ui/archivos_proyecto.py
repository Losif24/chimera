"""
archivos_proyecto.py — mirar y tocar los archivos de un proyecto desde el launcher.

Todo va relativo a la raíz del proyecto y nada puede salir de ella: una ruta
con `..` que apunte fuera se rechaza. Eliminar manda a la Papelera (se puede
deshacer desde Windows); copiar nunca pisa: pone «nombre - copia».
"""
from __future__ import annotations

import re
import shutil
import time
from pathlib import Path

from PySide6.QtCore import QFile

#: Lo que no se enseña: ruido de herramientas, nunca código del usuario.
OCULTOS = frozenset({".git", "__pycache__", ".pytest_cache", ".mypy_cache", ".idea", ".vs"})
_PROHIBIDOS = re.compile(r'[\\/:*?"<>|]')


def dentro(raiz: str | Path, rel: str = "") -> Path:
    base = Path(raiz).resolve()
    destino = (base / (rel or "")).resolve()
    try:
        destino.relative_to(base)
    except ValueError:
        raise ValueError("Esa ruta queda fuera del proyecto.") from None
    return destino


def _relativa(raiz: str | Path, ruta: Path) -> str:
    rel = ruta.resolve().relative_to(Path(raiz).resolve()).as_posix()
    return "" if rel == "." else rel


def _tamano(n: int) -> str:
    for unidad in ("B", "KB", "MB", "GB"):
        if n < 1024 or unidad == "GB":
            return f"{n:.0f} {unidad}" if unidad == "B" else f"{n:.1f} {unidad}"
        n /= 1024
    return ""


def listar(raiz: str | Path, rel: str = "") -> list[dict]:
    carpeta = dentro(raiz, rel)
    if not carpeta.is_dir():
        return []
    salida = []
    for hijo in carpeta.iterdir():
        if hijo.name in OCULTOS:
            continue
        try:
            info = hijo.stat()
        except OSError:
            continue
        es_carpeta = hijo.is_dir()
        salida.append({
            "name": hijo.name,
            "rel": _relativa(raiz, hijo),
            "dir": es_carpeta,
            "size": 0 if es_carpeta else info.st_size,
            "sizeText": "" if es_carpeta else _tamano(info.st_size),
            "modified": time.strftime("%d/%m/%Y %H:%M", time.localtime(info.st_mtime)),
            "ext": "" if es_carpeta else hijo.suffix.lower().lstrip("."),
        })
    salida.sort(key=lambda e: (not e["dir"], e["name"].casefold()))
    return salida


def validar_nombre(nombre: str) -> str:
    nombre = (nombre or "").strip()
    if not nombre or nombre in (".", "..") or _PROHIBIDOS.search(nombre):
        raise ValueError('Nombre no válido: no puede estar vacío ni llevar \\ / : * ? " < > |')
    return nombre


def renombrar(raiz: str | Path, rel: str, nuevo: str) -> str:
    origen = dentro(raiz, rel)
    if origen == Path(raiz).resolve():
        raise ValueError("La carpeta del proyecto se renombra desde fuera de Chimera.")
    nuevo = validar_nombre(nuevo)
    destino = origen.with_name(nuevo)
    solo_mayusculas = destino.name.lower() == origen.name.lower()
    if destino.exists() and not solo_mayusculas:
        raise ValueError(f"Ya existe «{nuevo}» en esa carpeta.")
    origen.rename(destino)
    return _relativa(raiz, destino)


def crear(raiz: str | Path, rel_carpeta: str, nombre: str, carpeta: bool) -> str:
    padre = dentro(raiz, rel_carpeta)
    destino = padre / validar_nombre(nombre)
    if destino.exists():
        raise ValueError(f"Ya existe «{destino.name}».")
    if carpeta:
        destino.mkdir()
    else:
        destino.touch()
    return _relativa(raiz, destino)


def a_papelera(raiz: str | Path, rel: str) -> None:
    ruta = dentro(raiz, rel)
    if ruta == Path(raiz).resolve():
        raise ValueError("No se elimina la carpeta entera del proyecto desde aquí.")
    if not ruta.exists():
        raise ValueError("Ya no existe.")
    resultado = QFile.moveToTrash(str(ruta))
    ok = resultado[0] if isinstance(resultado, tuple) else resultado
    if not ok:
        raise ValueError("Windows no dejó mandarlo a la Papelera (¿está abierto en otro programa?).")


def nombre_libre(carpeta: Path, nombre: str) -> Path:
    destino = carpeta / nombre
    if not destino.exists():
        return destino
    base, ext = (Path(nombre).stem, Path(nombre).suffix) if not (carpeta / nombre).is_dir() else (nombre, "")
    n = 1
    while True:
        candidato = carpeta / (f"{base} - copia{ext}" if n == 1 else f"{base} - copia ({n}){ext}")
        if not candidato.exists():
            return candidato
        n += 1


def copiar_a(origenes: list[Path], carpeta: Path) -> list[Path]:
    """Copia archivos y carpetas dentro de `carpeta` sin pisar nada."""
    hechos = []
    for origen in origenes:
        origen = Path(origen)
        if not origen.exists():
            continue
        destino = nombre_libre(carpeta, origen.name)
        if origen.is_dir():
            if carpeta.resolve().is_relative_to(origen.resolve()):
                raise ValueError(f"No se puede copiar «{origen.name}» dentro de sí misma.")
            shutil.copytree(origen, destino)
        else:
            shutil.copy2(origen, destino)
        hechos.append(destino)
    return hechos
