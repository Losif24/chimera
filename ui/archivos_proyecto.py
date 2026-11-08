"""
archivos_proyecto.py — mirar y tocar los archivos de un proyecto desde el launcher.

Todo va relativo a la raíz del proyecto y nada puede salir de ella: una ruta
con `..` que apunte fuera se rechaza. Eliminar manda a la Papelera (se puede
deshacer desde Windows); copiar nunca pisa: pone «nombre - copia».
"""
from __future__ import annotations

import os
import re
import shutil
import sys
import time
from pathlib import Path

from PySide6.QtCore import QFile

#: Lo que no se enseña: ruido de herramientas, nunca código del usuario.
OCULTOS = frozenset({".git", "__pycache__", ".pytest_cache", ".mypy_cache", ".idea", ".vs"})
_PROHIBIDOS = re.compile(r'[\\/:*?"<>|]')
#: Windows no deja crear ni renombrar a estos (con o sin extensión).
_RESERVADOS = frozenset({"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)),
                         *(f"lpt{i}" for i in range(1, 10))})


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
    if nombre.endswith("."):
        raise ValueError("Nombre no válido: Windows no admite un punto al final.")
    if nombre.split(".")[0].lower() in _RESERVADOS:
        raise ValueError(f"«{nombre}» es un nombre reservado de Windows.")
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


def renombrar_ruta(origen: str | Path, nuevo: str) -> Path:
    """Renombra un archivo o carpeta por su ruta ABSOLUTA (el árbol de CODE no
    siempre cuelga de un proyecto). Mismas reglas que `renombrar`."""
    origen = Path(origen)
    if not origen.exists():
        raise ValueError("Ya no existe.")
    if origen.parent == origen:
        raise ValueError("Esa ruta no se renombra desde Chimera.")
    nuevo = validar_nombre(nuevo)
    destino = origen.with_name(nuevo)
    if destino.name == origen.name:
        return origen
    if destino.exists() and destino.name.lower() != origen.name.lower():
        raise ValueError(f"Ya existe «{nuevo}» en esa carpeta.")
    try:
        origen.rename(destino)
    except PermissionError:
        raise ValueError("Windows no deja renombrarlo: algo lo está usando (una terminal o un "
                         "programa con él abierto). Ciérralo y vuelve a intentarlo.") from None
    return destino


#: Tope de lo que se cuenta dentro de una carpeta, y de tiempo, para no colgar la ventana.
_TOPE_CUENTA = 5000
_TOPE_SEGUNDOS = 0.25
#: Un archivo de texto más grande que esto no se lee entero sólo para contar líneas.
_TOPE_LECTURA = 8 * 1024 * 1024


def _fecha(t: float) -> str:
    return time.strftime("%d/%m/%Y %H:%M:%S", time.localtime(t))


def propiedades(ruta: str | Path) -> dict:
    """La ficha de un archivo o carpeta tal como está en el disco."""
    from . import codificacion
    p = Path(ruta)
    info = p.stat()
    es_carpeta = p.is_dir()
    atributos = getattr(info, "st_file_attributes", 0)
    out = {
        "name": p.name or str(p), "path": str(p), "folder": str(p.parent), "isFolder": es_carpeta,
        "ext": "" if es_carpeta else p.suffix.lower().lstrip("."),
        "size": 0 if es_carpeta else info.st_size,
        "sizeText": "" if es_carpeta else f"{_tamano(info.st_size)} ({info.st_size:,} bytes)".replace(",", " "),
        "created": _fecha(info.st_ctime), "modified": _fecha(info.st_mtime), "accessed": _fecha(info.st_atime),
        "readOnly": bool(atributos & 0x1) or not (info.st_mode & 0o200),
        "hidden": bool(atributos & 0x2) or p.name.startswith("."),
        "lines": -1, "encoding": "", "newline": "", "files": 0, "folders": 0, "truncated": False,
    }
    if es_carpeta:
        t0, archivos_n, carpetas_n, total, pila = time.monotonic(), 0, 0, 0, [p]
        while pila and not out["truncated"]:
            try:
                with os.scandir(pila.pop()) as it:
                    for e in it:
                        if e.name in OCULTOS:
                            continue
                        if e.is_dir(follow_symlinks=False):
                            carpetas_n += 1
                            pila.append(e.path)
                        else:
                            archivos_n += 1
                            try:
                                total += e.stat(follow_symlinks=False).st_size
                            except OSError:
                                pass
                        if archivos_n + carpetas_n >= _TOPE_CUENTA or time.monotonic() - t0 > _TOPE_SEGUNDOS:
                            out["truncated"] = True
                            break
            except OSError:
                continue
        out.update(files=archivos_n, folders=carpetas_n,
                   sizeText=f"{_tamano(total)}" + ("+" if out["truncated"] else ""))
    elif info.st_size <= _TOPE_LECTURA:
        try:
            crudo = p.read_bytes()
        except OSError:
            return out
        leido = codificacion.leer(crudo)
        if leido is not None and "\0" not in leido[0]:      # con ceros es binario
            texto, nombre = leido
            out["encoding"] = nombre
            out["lines"] = (texto.count("\n") + (0 if not texto or texto.endswith("\n") else 1))
            crlf, lf = texto.count("\r\n"), texto.count("\n")
            out["newline"] = "" if not lf else ("CRLF" if crlf * 2 > lf else "LF")
    return out


def mover(raiz: str | Path, rel: str, rel_carpeta: str) -> str:
    """Mueve un archivo o carpeta a otra carpeta del proyecto, sin pisar nada ni salir de la raíz."""
    origen = dentro(raiz, rel)
    carpeta = dentro(raiz, rel_carpeta)
    if origen == Path(raiz).resolve():
        raise ValueError("La carpeta del proyecto no se mueve desde Chimera.")
    if not origen.exists():
        raise ValueError("Ya no existe.")
    if not carpeta.is_dir():
        raise ValueError("Esa carpeta ya no existe.")
    if carpeta == origen.parent:
        raise ValueError("Ya está en esa carpeta.")
    if origen.is_dir() and carpeta.is_relative_to(origen):
        raise ValueError(f"No se puede mover «{origen.name}» dentro de sí misma.")
    destino = carpeta / origen.name
    if destino.exists():
        raise ValueError(f"Ya existe «{origen.name}» en {rel_carpeta or 'la raíz'}.")
    shutil.move(str(origen), str(destino))
    return _relativa(raiz, destino)


def renombrar_raiz(raiz: str | Path, nuevo: str) -> Path:
    """Renombra la carpeta del proyecto EN DISCO (lo que ve el Explorador).

    Windows no deja si algo trabaja dentro —una terminal con esa carpeta como
    directorio actual, un archivo abierto en otro programa—; se reintenta un
    momento por si es algo pasajero (un antivirus, git) y luego se explica."""
    origen = Path(raiz).resolve()
    if not origen.is_dir():
        raise ValueError("La carpeta del proyecto ya no existe: reubícala primero.")
    if origen.parent == origen or origen == Path.home().resolve():
        raise ValueError("Esa carpeta no se renombra desde Chimera.")
    nuevo = validar_nombre(nuevo)
    destino = origen.with_name(nuevo)
    if destino.name == origen.name:
        return origen
    if destino.exists() and destino.name.lower() != origen.name.lower():
        raise ValueError(f"Ya existe una carpeta «{nuevo}» en {origen.parent}.")
    for intento in range(6):
        try:
            origen.rename(destino)
            return destino
        except PermissionError:
            if intento == 5:
                raise ValueError(
                    "Windows no deja renombrar la carpeta porque algo la está usando: una terminal abierta "
                    "dentro (también la de CODE), un archivo abierto en otro programa o un proceso que "
                    "corre desde ahí. Ciérralo y vuelve a intentarlo.") from None
            time.sleep(0.3)
    return destino


def entorno_virtual(raiz: str | Path) -> str:
    """El nombre de un entorno virtual de Python dentro (`.venv`…), o `""`. Sus
    scripts (`pip.exe`, `activate`) guardan la ruta de la carpeta al crearlo."""
    try:
        for hijo in Path(raiz).iterdir():
            if hijo.is_dir() and (hijo / "pyvenv.cfg").is_file():
                return hijo.name
    except OSError:
        pass
    return ""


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


def crear_carpetas(raiz: str | Path, rel_padre: str, ruta: str) -> str:
    """Una carpeta nueva, o varias anidadas de una vez («modelos/usuarios»), sin salir de la raíz."""
    partes = [validar_nombre(p) for p in (ruta or "").replace("\\", "/").split("/") if p.strip()]
    if not partes:
        raise ValueError("Escribe el nombre de la carpeta.")
    destino = dentro(raiz, "/".join([p for p in [(rel_padre or "").strip("/")] if p] + partes))
    if destino.exists():
        raise ValueError(f"Ya existe «{_relativa(raiz, destino)}».")
    destino.mkdir(parents=True)
    return _relativa(raiz, destino)


def crear_en_ruta(destino: str | Path, carpeta: bool) -> Path:
    """Crea un archivo o carpeta en una ruta ABSOLUTA cualquiera, con las carpetas
    intermedias que falten. Sólo se validan los tramos nuevos: los que ya existen
    (la unidad, «Program Files»…) se respetan tal cual."""
    destino = Path(os.path.normpath(str(destino)))
    if not destino.is_absolute():
        raise ValueError("Falta la ubicación completa.")
    if destino.exists():
        raise ValueError(f"Ya existe «{destino.name}» en {destino.parent}.")
    existente = destino
    while not existente.exists() and existente.parent != existente:
        existente = existente.parent
    if not existente.is_dir():
        raise ValueError(f"«{existente.name}» es un archivo, no una carpeta.")
    for parte in destino.relative_to(existente).parts:
        validar_nombre(parte)
    try:
        if carpeta:
            destino.mkdir(parents=True)
        else:
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.touch(exist_ok=False)
    except PermissionError:
        raise ValueError(f"Windows no deja escribir en {existente}: elige otra carpeta.") from None
    return destino


def sugerir_carpetas(base: str | Path, escrito: str, tope: int = 12) -> list[dict]:
    """Carpetas para completar lo escrito en «Ubicación», como una terminal:
    «src/ut» → hijas de src que empiezan (o contienen) «ut». Relativo a `base`
    salvo que lo escrito ya sea una ruta absoluta."""
    escrito = (escrito or "").replace("\\", "/")
    corte = escrito.rfind("/")
    padre_txt, parcial = (escrito[:corte + 1], escrito[corte + 1:]) if corte >= 0 else ("", escrito)
    padre = Path(padre_txt) if Path(padre_txt or ".").is_absolute() else Path(base) / padre_txt
    try:
        hijas = [h.name for h in padre.iterdir() if h.is_dir() and h.name not in OCULTOS]
    except OSError:
        return []
    clave = parcial.casefold()
    empiezan = sorted((n for n in hijas if n.casefold().startswith(clave)), key=str.casefold)
    contienen = sorted((n for n in hijas if clave and clave in n.casefold() and n not in empiezan), key=str.casefold)
    return [{"nombre": n, "ruta": padre_txt + n} for n in (empiezan + contienen)[:tope]]


def carpetas_vacias(raiz: str | Path, saltar: frozenset[str], tope: int = 40) -> list[str]:
    """Las carpetas sin un solo archivo dentro (las recién creadas para ordenar), relativas a la raíz."""
    import os

    base = Path(raiz)
    vacias: list[str] = []
    for actual, dirs, files in os.walk(base):
        dirs[:] = sorted(d for d in dirs if d not in saltar and d not in OCULTOS and not d.startswith("."))
        if Path(actual) != base and not dirs and not files:
            vacias.append(Path(actual).relative_to(base).as_posix())
            if len(vacias) >= tope:
                break
    return vacias


def a_papelera(raiz: str | Path, rel: str, ventana: int = 0) -> None:
    ruta = dentro(raiz, rel)
    if ruta == Path(raiz).resolve():
        raise ValueError("La carpeta entera se elimina con «Eliminar el proyecto».")
    if not ruta.exists():
        raise ValueError("Ya no existe.")
    mandar_a_papelera(ruta, ventana)


def eliminar_proyecto(raiz: str | Path, ventana: int = 0) -> None:
    """La carpeta ENTERA del proyecto a la Papelera."""
    carpeta = Path(raiz).resolve()
    if not carpeta.is_dir():
        raise ValueError("La carpeta del proyecto ya no existe.")
    if carpeta.parent == carpeta or carpeta == Path.home().resolve():
        raise ValueError("Esa carpeta no se elimina desde Chimera.")
    mandar_a_papelera(carpeta, ventana)


def mandar_a_papelera(ruta: Path, ventana: int = 0) -> None:
    """A la Papelera de Windows y nunca borrado del todo sin preguntar: si no
    cabe en ella, Windows avisa (`FOF_WANTNUKEWARNING`) en vez de borrarlo en
    silencio, que es lo que puede hacer `QFile.moveToTrash`."""
    if sys.platform == "win32":
        codigo, cancelado = _shfileop(_FO_DELETE, ruta, None, ventana,
                                      _FOF_ALLOWUNDO | _FOF_NOCONFIRMATION | _FOF_SILENT
                                      | _FOF_NOERRORUI | _FOF_WANTNUKEWARNING)
        if cancelado:
            raise ValueError("Cancelado: no se ha eliminado nada más.")
        if codigo or ruta.exists():
            raise ValueError("Windows no dejó mandarlo todo a la Papelera "
                             "(¿hay algo abierto en otro programa, como CODE o ANÁLISIS?).")
        return
    resultado = QFile.moveToTrash(str(ruta))
    ok = resultado[0] if isinstance(resultado, tuple) else resultado
    if not ok:
        raise ValueError("No se pudo mandar a la Papelera.")


_FO_COPY, _FO_DELETE = 2, 3
_FOF_SILENT, _FOF_NOCONFIRMATION, _FOF_ALLOWUNDO = 0x0004, 0x0010, 0x0040
_FOF_NOCONFIRMMKDIR, _FOF_NOERRORUI, _FOF_WANTNUKEWARNING = 0x0200, 0x0400, 0x4000


def _shfileop(operacion: int, origen: Path, destino: Path | None, ventana: int, banderas: int) -> tuple[int, bool]:
    import ctypes
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT),
                    ("pFrom", ctypes.c_void_p), ("pTo", ctypes.c_void_p),
                    ("fFlags", ctypes.c_uint16), ("fAnyOperationsAborted", wintypes.BOOL),
                    ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]

    # Listas terminadas en doble nulo: la ruta, un nulo propio y el del búfer.
    desde = ctypes.create_unicode_buffer(str(origen) + "\0")
    hacia = ctypes.create_unicode_buffer(str(destino) + "\0") if destino is not None else None
    op = SHFILEOPSTRUCTW(hwnd=ventana or None, wFunc=operacion,
                         pFrom=ctypes.cast(desde, ctypes.c_void_p),
                         pTo=ctypes.cast(hacia, ctypes.c_void_p) if hacia is not None else None,
                         fFlags=banderas)
    codigo = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    return codigo, bool(op.fAnyOperationsAborted)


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
