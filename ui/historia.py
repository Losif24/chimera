"""
historia.py — la historia de UN archivo en git, para CODE.

Tres preguntas; lo de arriba no usa Qt y se prueba solo:

- `historial(ruta)`: los commits que tocaron el archivo, siguiendo los
  renombrados, con autor, fecha a la hora de Bogotá, cuántas líneas entraron y
  salieron y cómo se llamaba el archivo en cada uno.  `historial_de_lineas`
  hace lo mismo para un tramo (`git log -L`): la historia de UNA función.
- `diferencias(antes, despues)`: las filas listas para pintar, con el número de
  cada lado, y los bloques con lo que había y lo que hay, para devolverlos al
  texto del editor (`ubicar` encuentra dónde está hoy lo que cambió un commit).
- `autoria(ruta)`: quién escribió cada línea del último commit (`git blame`);
  `linea_en_head` la cruza con lo que se lleva escrito sin confirmar.

Nada de esto escribe en el repositorio: sólo `log`, `show`, `blame`, `rev-list`,
`config` y un `diff --no-index` entre dos archivos temporales.  Sin git, o con
el archivo fuera de git, el estado lo dice; nunca es un error en el editor.
"""
from __future__ import annotations

import bisect
import difflib
import os
import re
import tempfile
import threading
import time
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from PySide6.QtCore import Property, QObject, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QmlElement

from ..core.analysis.churn import VENTANA_MAX_DIAS, VENTANA_MIN_DIAS, VENTANA_PARTE, tendencia
from . import git_lineas as G

QML_IMPORT_NAME = "chimera"
QML_IMPORT_MAJOR_VERSION = 1

#: Colombia no cambia de hora: UTC-5 todo el año.
BOGOTA = timezone(timedelta(hours=-5))
MESES = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")
#: Commits que se leen de una vez; más atrás, «ver más» (la lista no pesa, git sí).
LIMITE = 300
#: Hasta este tamaño del tramo que difiere se compara aquí; más grande, con git (10× más rápido).
DIFFLIB_MAX = 1500
CONTEXTO = 3
#: Bloques de más líneas por lado no llevan marcadas las palabras (ver `_parejas`).
PALABRAS_MAX = 40
_TIMEOUT = 20.0
_CERO = "0" * 40
_TOKEN = re.compile(r"\w+|\s+|[^\w\s]")


# ── git ─────────────────────────────────────────────────────────────────────
def ubicar_repo(ruta: str | Path) -> tuple[Path, str] | None:
    """(raíz del repositorio, ruta relativa con `/`) o `None` si no está en uno."""
    repo = G.repo_de(Path(ruta).parent)
    if repo is None:
        return None
    try:
        return repo, Path(ruta).resolve().relative_to(repo).as_posix()
    except ValueError:
        return None


def _texto(r) -> str:
    return r.stdout.decode("utf-8", errors="replace") if r is not None and r.returncode == 0 else ""


_YO: dict[str, tuple[str, str]] = {}


def _yo(repo: Path) -> tuple[str, str]:
    """(`user.email`, `user.name`) del repositorio, en minúsculas: sus commits salen como «Tú».
    Por los dos: quien cambió de correo sigue siendo él (en Chimera hay commits con dos)."""
    clave = str(repo)
    if clave not in _YO:
        _YO[clave] = (_texto(G._git(repo, "config", "user.email")).strip().lower(),
                      _texto(G._git(repo, "config", "user.name")).strip().lower())
    return _YO[clave]


def _es_mio(yo: tuple[str, str], correo: str, nombre: str) -> bool:
    return bool(yo[0] and correo.lower() == yo[0]) or bool(yo[1] and nombre.lower() == yo[1])


_FECHAS: dict[tuple[str, str], list[int]] = {}
#: Tope de commits del repositorio que se leen para la tendencia (en uno como CPython serían 100.000).
_FECHAS_MAX = 20000


_VERSIONES: OrderedDict[tuple[str, str, str], str | None] = OrderedDict()
_CANDADO = threading.Lock()


def version(repo: Path, commit: str, rel: str) -> str | None:
    """El archivo tal como quedó en `commit` (saltos de línea a `\\n`), o `None` si no existía.
    Guardado: moverse por la lista vuelve a pedir las mismas versiones una y otra vez."""
    if not commit or not rel:
        return None
    clave = (str(repo), commit, rel)
    with _CANDADO:
        if clave in _VERSIONES:
            _VERSIONES.move_to_end(clave)
            return _VERSIONES[clave]
    r = G._git(repo, "show", f"{commit}:{rel}", timeout=_TIMEOUT)
    texto = None
    if r is not None and r.returncode == 0:
        texto = r.stdout.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    with _CANDADO:
        _VERSIONES[clave] = texto
        while len(_VERSIONES) > 48:
            _VERSIONES.popitem(last=False)
    return texto


# ── fechas ──────────────────────────────────────────────────────────────────
def cuando(ts: int, ahora: float | None = None) -> str:
    """«hace 5 min», «ayer», «12 sep», «3 mar 2025»: lo que se lee de un vistazo."""
    ahora = time.time() if ahora is None else ahora
    s = max(0.0, ahora - ts)
    if s < 60:
        return "ahora mismo"
    if s < 3600:
        return f"hace {int(s // 60)} min"
    dia = datetime.fromtimestamp(ts, BOGOTA).date()
    hoy = datetime.fromtimestamp(ahora, BOGOTA).date()
    if s < 86400 and dia == hoy:
        return f"hace {int(s // 3600)} h"
    dias = (hoy - dia).days
    if dias <= 1:
        return "ayer"
    if dias < 7:
        return f"hace {dias} días"
    if dia.year == hoy.year:
        return f"{dia.day} {MESES[dia.month - 1]}"
    return f"{dia.day} {MESES[dia.month - 1]} {dia.year}"


def fecha_larga(ts: int) -> str:
    """«24 sep 2026, 21:22», a la hora de Bogotá."""
    d = datetime.fromtimestamp(ts, BOGOTA)
    return f"{d.day} {MESES[d.month - 1]} {d.year}, {d.hour:02d}:{d.minute:02d}"


# ── la lista de commits ─────────────────────────────────────────────────────
#: `%x1d` cierra la cabecera: el cuerpo del mensaje puede traer saltos de línea.
_FORMATO = "%x1e%H%x1f%P%x1f%an%x1f%ae%x1f%at%x1f%s%x1f%b%x1d"


def _commit(campos: list[str], yo: tuple[str, str], ahora: float) -> dict:
    h, padres, autor, mail, ts, asunto, cuerpo = (campos + [""] * 7)[:7]
    ts_i = int(ts) if ts.strip().isdigit() else 0
    lista_padres = padres.split()
    return {
        "hash": h, "corto": h[:7], "padre": lista_padres[0] if lista_padres else "",
        "fusion": len(lista_padres) > 1, "autor": autor, "correo": mail,
        "tuyo": _es_mio(yo, mail, autor),
        "fecha": ts_i, "cuando": cuando(ts_i, ahora), "fechaLarga": fecha_larga(ts_i) if ts_i else "",
        "asunto": asunto.strip(), "cuerpo": cuerpo.strip(),
        "mas": 0, "menos": 0, "binario": False, "ruta": "", "rutaAntes": "", "renombrado": False,
    }


def leer_log(salida: str, rel: str, yo: tuple[str, str] = ("", ""), ahora: float | None = None) -> list[dict]:
    """Los commits de `git log --follow --numstat -z` con `_FORMATO`, del más nuevo al más viejo.

    Cada uno sabe cómo se llamaba el archivo en él (`ruta`) y en su padre (`rutaAntes`): con un
    renombrado por medio, pedir la versión con el nombre de hoy daría «no existe»."""
    ahora = time.time() if ahora is None else ahora
    commits: list[dict] = []
    actual = rel
    for trozo in salida.split("\x1e")[1:]:
        cabeza, _, resto = trozo.partition("\x1d")
        c = _commit(cabeza.split("\x1f"), yo, ahora)
        partes = resto.split("\0")
        i, vista = 0, False
        while i < len(partes):
            linea = partes[i].strip("\n")
            i += 1
            campos = linea.split("\t")
            if len(campos) < 3:
                continue
            a, b, ruta = campos[0], campos[1], "\t".join(campos[2:])
            antes = ruta
            if ruta == "" and i + 1 < len(partes):     # renombrado: vieja\0nueva\0
                antes, ruta = partes[i], partes[i + 1]
                i += 2
            if vista:
                continue                                # un solo archivo: el primero manda
            vista = True
            c["binario"] = a == "-" or b == "-"
            c["mas"] = int(a) if a.isdigit() else 0
            c["menos"] = int(b) if b.isdigit() else 0
            c["ruta"], c["rutaAntes"], c["renombrado"] = ruta, antes, antes != ruta
        if not vista:                                   # una fusión: sin números, el nombre de ese momento
            c["ruta"] = c["rutaAntes"] = actual
        actual = c["rutaAntes"] or c["ruta"] or actual
        commits.append(c)
    return commits


def resumen(commits: list[dict], total_repo: int = 0, en_ventana_repo: int = 0,
            ventana_dias: int = 0, desde_ventana: int = 0, truncado: bool = False) -> dict:
    """Lo que se cuenta arriba del panel: cuántos cambios, quién, desde cuándo y si se calienta."""
    if not commits:
        return {"total": 0}
    # Por nombre y no por correo: la misma persona con dos correos no son dos autores.
    autores: dict[str, dict] = {}
    for c in commits:
        clave = c["autor"].strip().lower() or c["correo"].lower()
        fila = autores.setdefault(clave, {"nombre": c["autor"], "correo": c["correo"], "commits": 0,
                                          "tuyo": False, "mas": 0, "menos": 0})
        fila["commits"] += 1
        fila["mas"] += c["mas"]
        fila["menos"] += c["menos"]
        fila["tuyo"] = fila["tuyo"] or c["tuyo"]
    recientes = sum(1 for c in commits if desde_ventana and c["fecha"] >= desde_ventana)
    primero, ultimo = commits[-1], commits[0]
    return {
        "total": len(commits), "truncado": truncado,
        "autores": sorted(autores.values(), key=lambda a: (-a["commits"], a["nombre"].lower())),
        "mas": sum(c["mas"] for c in commits), "menos": sum(c["menos"] for c in commits),
        "primero": {"cuando": primero["cuando"], "fechaLarga": primero["fechaLarga"], "autor": primero["autor"],
                    "tuyo": primero["tuyo"], "creacion": not truncado},
        "ultimo": {"cuando": ultimo["cuando"], "fechaLarga": ultimo["fechaLarga"], "autor": ultimo["autor"],
                   "tuyo": ultimo["tuyo"]},
        "recientes": recientes, "dias": ventana_dias,
        "tendencia": tendencia(len(commits), recientes, total_repo, en_ventana_repo) if not truncado else 0,
    }


def _fechas_repo(repo: Path) -> list[int]:
    """Las fechas de los commits del repositorio, de menor a mayor: UNA llamada por commit de
    HEAD y repositorio (con tres llamadas por archivo, abrir la historia costaba 0,4 s más)."""
    clave = (str(repo), G.commit_actual(repo))
    if clave not in _FECHAS:
        texto = _texto(G._git(repo, "log", f"-n{_FECHAS_MAX}", "--format=%ct", "HEAD", timeout=_TIMEOUT))
        _FECHAS[clave] = sorted(int(t) for t in texto.split() if t.isdigit())
    return _FECHAS[clave]


def ventana(fechas: list[int], commits: list[dict]) -> tuple[int, int, int, int]:
    """(commits del repo desde que nació el archivo, de ellos en la ventana, días, inicio de la
    ventana): la misma cuenta que la tendencia ▲/▼ de ANÁLISIS, pero de este archivo."""
    if len(commits) < 2 or not fechas:
        return 0, 0, 0, 0
    nacio, fin = commits[-1]["fecha"], fechas[-1]
    if len(fechas) >= _FECHAS_MAX and fechas[0] > nacio:
        return 0, 0, 0, 0                   # el repo es más largo que lo leído: no se sabe
    dias = round(min(VENTANA_MAX_DIAS, max(VENTANA_MIN_DIAS, (fin - nacio) / 86400 * VENTANA_PARTE)))
    desde = fin - dias * 86400
    return (len(fechas) - bisect.bisect_left(fechas, nacio), len(fechas) - bisect.bisect_left(fechas, desde),
            dias, desde)


def historial(ruta: str | Path, limite: int = LIMITE) -> dict:
    """{estado, repo, rel, head, commits, resumen} — `estado`: ok · sin_git · sin_seguimiento · error."""
    sitio = ubicar_repo(ruta)
    if sitio is None:
        return {"estado": "sin_git", "commits": [], "resumen": {"total": 0}}
    repo, rel = sitio
    head = G.commit_actual(repo)
    r = G._git(repo, "log", "--follow", "-M", f"-n{limite}", f"--format={_FORMATO}", "--numstat", "-z",
               "--", rel, timeout=_TIMEOUT)
    base = {"repo": str(repo), "rel": rel, "head": head}
    if r is None or r.returncode != 0:
        # Un repositorio sin ningún commit también sale por aquí: no hay nada que contar.
        return {**base, "estado": "sin_seguimiento", "commits": [], "resumen": {"total": 0}}
    commits = leer_log(r.stdout.decode("utf-8", errors="replace"), rel, _yo(repo))
    if not commits:
        return {**base, "estado": "sin_seguimiento", "commits": [], "resumen": {"total": 0}}
    total, en_ventana, dias, desde = ventana(_fechas_repo(repo), commits)
    return {**base, "estado": "ok", "commits": commits,
            "resumen": resumen(commits, total, en_ventana, dias, desde, truncado=len(commits) >= limite)}


_LINEA_L = re.compile(r"^@@ -\d+(?:,\d+)? \+\d+(?:,\d+)? @@")


def leer_log_de_lineas(salida: str, rel: str, yo: tuple[str, str] = ("", ""),
                       ahora: float | None = None) -> list[dict]:
    """Los commits de `git log -L` con `_FORMATO`: sin `--numstat` (no se puede), las cuentas salen
    del parche, que ya viene recortado al tramo: +/- son las líneas de ESA función."""
    ahora = time.time() if ahora is None else ahora
    commits: list[dict] = []
    for trozo in salida.split("\x1e")[1:]:
        cabeza, _, parche = trozo.partition("\x1d")
        c = _commit(cabeza.split("\x1f"), yo, ahora)
        dentro = False
        for linea in parche.split("\n"):
            if linea.startswith("--- "):
                c["rutaAntes"] = "" if linea[4:] == "/dev/null" else linea[4:].removeprefix("a/")
            elif linea.startswith("+++ "):
                c["ruta"] = linea[4:].removeprefix("b/")
            elif _LINEA_L.match(linea):
                dentro = True
            elif dentro and linea.startswith("+"):
                c["mas"] += 1
            elif dentro and linea.startswith("-"):
                c["menos"] += 1
        c["ruta"] = c["ruta"] or rel
        c["rutaAntes"] = c["rutaAntes"] if c["rutaAntes"] or not c["padre"] else c["ruta"]
        c["renombrado"] = bool(c["rutaAntes"]) and c["rutaAntes"] != c["ruta"]
        commits.append(c)
    return commits


def historial_de_lineas(ruta: str | Path, desde: int, hasta: int, limite: int = LIMITE) -> dict:
    """Como `historial`, pero sólo los commits que tocaron las líneas `desde..hasta` DE HEAD."""
    sitio = ubicar_repo(ruta)
    if sitio is None:
        return {"estado": "sin_git", "commits": [], "resumen": {"total": 0}}
    repo, rel = sitio
    base = {"repo": str(repo), "rel": rel, "head": G.commit_actual(repo)}
    if desde < 1 or hasta < desde:
        return {**base, "estado": "sin_seguimiento", "commits": [], "resumen": {"total": 0}}
    r = G._git(repo, "log", f"-n{limite}", f"--format={_FORMATO}", f"-L{desde},{hasta}:{rel}", timeout=_TIMEOUT)
    commits = leer_log_de_lineas(_texto(r), rel, _yo(repo)) if r is not None and r.returncode == 0 else []
    if not commits:
        return {**base, "estado": "sin_seguimiento", "commits": [], "resumen": {"total": 0}}
    total, en_ventana, dias, inicio = ventana(_fechas_repo(repo), commits)
    return {**base, "estado": "ok", "commits": commits,
            "resumen": resumen(commits, total, en_ventana, dias, inicio, truncado=len(commits) >= limite)}


def linea_en_head(linea: int, marcas: list) -> int:
    """La línea de HEAD que es hoy la línea `linea` del editor, o 0 si está sin confirmar.

    `marcas` son las de `git_lineas.comparar` (editor frente a HEAD), que el editor ya tiene
    calculadas para su margen: cruzarlas cuesta nada y no hace falta volver a leer el texto."""
    desfase = 0
    for m in sorted(marcas or [], key=lambda m: int(m.get("line", 0))):
        inicio, cuantas, viejas = int(m.get("line", 0)), int(m.get("count", 0)), int(m.get("oldCount", 0))
        if m.get("kind") == "deleted":
            if m.get("atEnd"):
                continue                     # se borró lo de después de la última línea: no mueve nada
            if inicio > linea:
                break
            desfase += viejas
            continue
        if linea < inicio:
            break
        if linea < inicio + cuantas:
            return 0
        desfase += viejas - cuantas
    return linea + desfase


# ── autoría (git blame) ─────────────────────────────────────────────────────
def leer_blame(salida: str, yo: tuple[str, str] = ("", ""), ahora: float | None = None) -> dict:
    """{commits, lineas, origenes} de `--porcelain`: de cada línea de HEAD, el índice de su commit
    y en qué línea estaba DENTRO de ese commit (para abrir sus diferencias justo ahí).

    Cada commit trae su padre y el nombre que tenía el archivo (`previous`), para abrir sus
    diferencias sin tener que buscarlo antes en la lista."""
    ahora = time.time() if ahora is None else ahora
    commits: list[dict] = []
    indice: dict[str, int] = {}
    lineas: list[int] = []
    origenes: list[int] = []
    datos: dict[str, dict] = {}
    actual, origen = None, 0
    for linea in salida.split("\n"):
        if linea.startswith("\t"):
            if actual is not None:
                lineas.append(indice[actual])
                origenes.append(origen)
            continue
        campos = linea.split(" ")
        if len(campos) >= 3 and len(campos[0]) == 40 and all(ch in "0123456789abcdef" for ch in campos[0]):
            actual = campos[0]
            origen = int(campos[1]) if campos[1].isdigit() else 0
            if actual not in indice:
                indice[actual] = len(commits)
                datos[actual] = {}
                commits.append({"hash": actual})
            continue
        if actual is None or not linea:
            continue
        clave, _, valor = linea.partition(" ")
        datos[actual][clave] = valor
    for c in commits:
        d = datos[c["hash"]]
        ts = int(d.get("author-time", "0") or 0)
        previo = d.get("previous", "").split(" ", 1)
        mail = d.get("author-mail", "").strip("<>")
        c.update({
            "corto": c["hash"][:7], "autor": d.get("author", ""), "correo": mail,
            "tuyo": _es_mio(yo, mail, d.get("author", "")), "fecha": ts, "cuando": cuando(ts, ahora),
            "fechaLarga": fecha_larga(ts) if ts else "", "asunto": d.get("summary", ""),
            "ruta": d.get("filename", ""), "padre": previo[0] if len(previo) == 2 else "",
            "rutaAntes": previo[1] if len(previo) == 2 else "", "fusion": False,
            "mas": 0, "menos": 0, "cuerpo": "",
        })
        c["renombrado"] = bool(c["rutaAntes"]) and c["rutaAntes"] != c["ruta"]
    return {"commits": commits, "lineas": lineas, "origenes": origenes}


def autoria(ruta: str | Path) -> dict:
    """Quién escribió cada línea de HEAD: {estado, head, commits, lineas}."""
    sitio = ubicar_repo(ruta)
    if sitio is None:
        return {"estado": "sin_git", "commits": [], "lineas": []}
    repo, rel = sitio
    head = G.commit_actual(repo)
    r = G._git(repo, "blame", "--porcelain", "HEAD", "--", rel, timeout=_TIMEOUT)
    if r is None or r.returncode != 0:
        return {"estado": "sin_seguimiento", "head": head, "commits": [], "lineas": []}
    return {"estado": "ok", "head": head,
            **leer_blame(r.stdout.decode("utf-8", errors="replace"), _yo(repo))}


# ── diferencias ─────────────────────────────────────────────────────────────
def _lineas(texto: str | None) -> list[str]:
    """Las líneas de un texto; el salto del final no es una línea más (ni en un lado ni en el otro)."""
    if not texto:
        return []
    lineas = texto.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if lineas and lineas[-1] == "":
        lineas.pop()
    return lineas


def _u16(texto: str) -> int:
    """El largo como lo cuenta QML (UTF-16): un emoji son dos. Casi todo es ASCII: recorrer cada
    letra de cada fila costaba 0,15 s en un commit de 9.600 filas."""
    return len(texto) if texto.isascii() else len(texto.encode("utf-16-le")) // 2


def _regiones_git(a: list[str], b: list[str]) -> list[tuple[str, int, int, int, int]] | None:
    """Las regiones que cambian según `git diff --no-index --histogram -U0` entre dos temporales."""
    with tempfile.TemporaryDirectory(prefix="chimera_dif_") as carpeta:
        rutas = []
        for nombre, lineas in (("a", a), ("b", b)):
            p = Path(carpeta) / nombre
            p.write_text("\n".join(lineas) + ("\n" if lineas else ""), encoding="utf-8", newline="")
            rutas.append(str(p))
        r = G._git(Path(carpeta), "diff", "--no-index", "--no-color", "--no-ext-diff", "--no-renames",
                   "--text", "--histogram", "-U0", "--", *rutas, timeout=_TIMEOUT)
    if r is None or r.returncode not in (0, 1):
        return None
    out = []
    for linea in r.stdout.decode("utf-8", errors="replace").split("\n"):
        m = re.match(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", linea)
        if not m:
            continue
        ia, na = int(m.group(1)), int(m.group(2) if m.group(2) is not None else 1)
        ib, nb = int(m.group(3)), int(m.group(4) if m.group(4) is not None else 1)
        # Con 0 líneas, el número es la línea DESPUÉS de la cual va el cambio.
        i1 = ia if na == 0 else ia - 1
        j1 = ib if nb == 0 else ib - 1
        tipo = "replace" if na and nb else "delete" if na else "insert"
        out.append((tipo, i1, i1 + na, j1, j1 + nb))
    return out


def regiones(a: list[str], b: list[str]) -> list[tuple[str, int, int, int, int]]:
    """Sólo lo que cambia, como los `opcodes` de difflib: (tipo, i1, i2, j1, j2).

    Lo igual al principio y al final se salta sin comparar; si lo que queda en medio es corto
    se compara aquí, y si es largo lo hace git (1,2 s contra 0,12 s en un .cpp de 15.000 líneas)."""
    ini = 0
    while ini < len(a) and ini < len(b) and a[ini] == b[ini]:
        ini += 1
    fin = 0
    while fin < len(a) - ini and fin < len(b) - ini and a[-1 - fin] == b[-1 - fin]:
        fin += 1
    medio_a, medio_b = a[ini:len(a) - fin], b[ini:len(b) - fin]
    if not medio_a and not medio_b:
        return []
    if max(len(medio_a), len(medio_b)) > DIFFLIB_MAX:
        hechas = _regiones_git(a, b)
        if hechas is not None:
            return hechas
    sm = difflib.SequenceMatcher(None, medio_a, medio_b, autojunk=False)
    return [(t, i1 + ini, i2 + ini, j1 + ini, j2 + ini)
            for t, i1, i2, j1, j2 in sm.get_opcodes() if t != "equal"]


def _grupos(cambios: list[tuple], largo_a: int, largo_b: int, contexto: int | None) -> list[list[tuple]]:
    """Los cambios agrupados en trozos con `contexto` líneas iguales alrededor (todo el archivo
    en un trozo si `contexto` es None), con las iguales de en medio como ('equal', …)."""
    if not cambios:
        return []
    # Lo igual cuadra a los dos lados: antes del primer cambio hay las mismas líneas en `a` y en
    # `b`, y entre dos cambios también; por eso basta contar en `a`.
    n = max(largo_a, largo_b) if contexto is None else contexto
    grupos: list[list[tuple]] = []
    grupo: list[tuple] = []
    fin_a = fin_b = 0
    for k, (t, i1, i2, j1, j2) in enumerate(cambios):
        if k == 0:
            c = min(n, i1)
            grupo = [("equal", i1 - c, i1, j1 - c, j1)] if c else []
        else:
            hueco = i1 - fin_a
            if hueco <= 2 * n:
                if hueco:
                    grupo.append(("equal", fin_a, i1, fin_b, j1))
            else:
                if n:
                    grupo.append(("equal", fin_a, fin_a + n, fin_b, fin_b + n))
                grupos.append(grupo)
                grupo = [("equal", i1 - n, i1, j1 - n, j1)] if n else []
        grupo.append((t, i1, i2, j1, j2))
        fin_a, fin_b = i2, j2
    c = min(n, largo_a - fin_a)
    if c > 0:
        grupo.append(("equal", fin_a, fin_a + c, fin_b, fin_b + c))
    grupos.append(grupo)
    return grupos


def _parejas(viejas: list[str], nuevas: list[str]) -> list[tuple[int, int, difflib.SequenceMatcher]]:
    """Cada línea quitada con la puesta que más se le parece, en orden. Por posición no vale:
    si el commit mete un comentario encima, la 1.ª quitada se compararía con el comentario.
    Sólo en bloques cortos y mirando 8 hacia delante: en una reescritura de cien líneas marcar
    palabras no dice más que el fondo, y compararlas todas con todas costaba medio segundo."""
    if len(viejas) > PALABRAS_MAX or len(nuevas) > PALABRAS_MAX:
        return []
    out, desde = [], 0
    for i, x in enumerate(viejas):
        if len(x) > 400:
            continue
        tx = _TOKEN.findall(x)
        mejor = None
        for j in range(desde, min(len(nuevas), desde + 8)):
            if len(nuevas[j]) > 400:
                continue
            sm = difflib.SequenceMatcher(None, tx, _TOKEN.findall(nuevas[j]), autojunk=False)
            if sm.real_quick_ratio() < 0.4 or sm.quick_ratio() < 0.4:
                continue
            r = sm.ratio()
            if r >= 0.4 and (mejor is None or r > mejor[0]):
                mejor = (r, j, sm)
        if mejor is not None:
            out.append((i, mejor[1], mejor[2]))
            desde = mejor[1] + 1
    return out


def _marcas_de_palabras(viejas: list[str], nuevas: list[str]) -> list[tuple[int, int, int, int]]:
    """Dentro de un bloque cambiado, QUÉ palabras cambiaron: (lado 0/1, índice de línea, desde,
    largo) en UTF-16.  Sólo entre líneas que se parecen: entre dos distintas del todo, marcarlo
    todo no dice nada más que el fondo."""
    out = []
    for i, j, sm in _parejas(viejas, nuevas):
        tx, ty = sm.a, sm.b
        pos_x = [0]
        for t in tx:
            pos_x.append(pos_x[-1] + _u16(t))
        pos_y = [0]
        for t in ty:
            pos_y.append(pos_y[-1] + _u16(t))
        for tipo, i1, i2, j1, j2 in sm.get_opcodes():
            if tipo == "equal":
                continue
            if i2 > i1 and "".join(tx[i1:i2]).strip():
                out.append((0, i, pos_x[i1], pos_x[i2] - pos_x[i1]))
            if j2 > j1 and "".join(ty[j1:j2]).strip():
                out.append((1, j, pos_y[j1], pos_y[j2] - pos_y[j1]))
    return out


def _titulo(simbolos: list, linea: int) -> str:
    """La declaración que contiene la línea (la última que empieza antes), como `git diff` pone
    la función en la cabecera de cada trozo."""
    mejor = None
    for s in simbolos:
        if s.line <= linea and (mejor is None or s.line >= mejor.line):
            mejor = s
    if mejor is None:
        return ""
    return (mejor.sig or mejor.name).strip()[:90]


def diferencias(antes: str | None, despues: str | None, contexto: int | None = CONTEXTO,
                ext: str = "") -> dict:
    """Lo que hay que pintar para comparar `antes` con `despues`.

    `texto`: una fila por renglón (la cabecera de cada trozo es una línea vacía, que tapa su
    banda); `tipos`: un carácter por fila (' ' igual, '-' sólo antes, '+' sólo después, '@'
    cabecera); `numA`/`numB`: el número de línea de cada lado (0 si no tiene); `tramos`: las
    bandas de color; `palabras`: lo que cambió dentro de la línea (posición en el texto);
    `bloques`: cada cambio con lo de antes y lo de después, para devolverlo al editor."""
    a, b = _lineas(antes), _lineas(despues)
    cambios = regiones(a, b)
    grupos = _grupos(cambios, len(a), len(b), contexto)
    if contexto is None and not cambios and a:
        grupos = [[("equal", 0, len(a), 0, len(b))]]      # «archivo completo» sin nada distinto: el archivo
    simbolos = []
    if ext and cambios:
        try:
            from ..core.scan.scanner import symbols_of_text
            simbolos = symbols_of_text("\n".join(b), ext)
        except Exception:  # noqa: BLE001 — un título que no sale no impide comparar
            simbolos = []
    filas: list[str] = []
    tipos: list[str] = []
    num_a: list[int] = []
    num_b: list[int] = []
    inicios: list[int] = []
    bloques: list[dict] = []
    cabeceras: list[dict] = []
    palabras: list[dict] = []
    offset = 0

    def fila(texto: str, tipo: str, na: int, nb: int) -> None:
        nonlocal offset
        filas.append(texto)
        tipos.append(tipo)
        num_a.append(na)
        num_b.append(nb)
        inicios.append(offset)
        offset += _u16(texto) + 1

    for grupo in grupos:
        if contexto is not None:
            primero = next(op for op in grupo if op[0] != "equal")
            cabeceras.append({"fila": len(filas), "linea": primero[3] + 1,
                              "titulo": _titulo(simbolos, primero[3] + 1)})
            fila("", "@", 0, 0)
        for tipo, i1, i2, j1, j2 in grupo:
            if tipo == "equal":
                for d in range(i2 - i1):
                    fila(a[i1 + d], " ", i1 + d + 1, j1 + d + 1)
                continue
            desde = len(filas)
            for d in range(i2 - i1):
                fila(a[i1 + d], "-", i1 + d + 1, 0)
            medio = len(filas)
            for d in range(j2 - j1):
                fila(b[j1 + d], "+", 0, j1 + d + 1)
            for lado, k, col, largo in _marcas_de_palabras(a[i1:i2], b[j1:j2]):
                f = (desde if lado == 0 else medio) + k
                palabras.append({"fila": f, "pos": inicios[f] + col, "largo": largo, "t": "-+"[lado]})
            bloques.append({
                "k": len(bloques), "fila": desde, "filas": len(filas) - desde,
                "a0": i1 + 1, "na": i2 - i1, "b0": j1 + 1, "nb": j2 - j1,
                "antes": "\n".join(a[i1:i2]), "despues": "\n".join(b[j1:j2]),
                "ctxA": "\n".join(b[max(0, j1 - CONTEXTO):j1]), "ctxD": "\n".join(b[j2:j2 + CONTEXTO]),
                "titulo": _titulo(simbolos, j1 + 1),
            })
    tramos: list[dict] = []
    for i, t in enumerate(tipos):
        if t in "+-":
            if tramos and tramos[-1]["t"] == t and tramos[-1]["fila"] + tramos[-1]["filas"] == i:
                tramos[-1]["filas"] += 1
            else:
                tramos.append({"fila": i, "filas": 1, "t": t})
    palabras.sort(key=lambda p: (p["fila"], p["pos"]))     # la vista corta por fila al dibujar
    # El salto del final no es una línea (así cuentan también las cifras de git), pero restaurar
    # tiene que dejarlo igual: se lleva aparte.
    salto_a, salto_b = _con_salto(antes), _con_salto(despues)
    solo_salto = not cambios and bool(a) and antes is not None and despues is not None and salto_a != salto_b
    return {
        "texto": "\n".join(filas), "tipos": "".join(tipos), "numA": num_a, "numB": num_b,
        "tramos": tramos, "palabras": palabras, "bloques": bloques, "cabeceras": cabeceras,
        # En columnas (un tabulador, 10): la vista fija así su ancho sin `implicitWidth`, que
        # obligaba a maquetar el texto entero (4,8 s en un commit de 9.600 filas).
        "anchoMax": max((len(f) + f.count("\t") * 9 for f in filas), default=0),
        # Para cargar el texto por tramos (`texto_de_filas`) y situar las palabras en el tramo.
        "_filas": filas, "_inicios": inicios,
        "mas": sum(j2 - j1 for _t, _i1, _i2, j1, j2 in cambios),
        "menos": sum(i2 - i1 for _t, i1, i2, _j1, _j2 in cambios),
        "lineasA": len(a), "lineasB": len(b), "iguales": not cambios and not solo_salto,
        "soloSalto": solo_salto, "saltoA": salto_a, "saltoB": salto_b,
    }


def _con_salto(texto: str | None) -> bool:
    return bool(texto) and texto.endswith(("\n", "\r"))


def ubicar(bloque: dict, actual: str) -> dict:
    """Dónde está HOY lo que dejó un commit (el lado `despues` del bloque), para deshacerlo:
    {ok, linea, cuantas, texto} con `texto` = lo de antes de ese commit.

    Se busca el trozo tal cual; si aparece varias veces gana el que conserva alrededor las
    mismas líneas que entonces y, a igualdad, el más cercano a donde estaba.  Un bloque que
    sólo borró se ubica por lo que tenía encima y debajo."""
    lineas = _lineas(actual)
    nuevas = str(bloque.get("despues", "")).split("\n") if int(bloque.get("nb", 0)) else []
    viejas = str(bloque.get("antes", "")).split("\n") if int(bloque.get("na", 0)) else []
    encima = str(bloque.get("ctxA", "")).split("\n") if bloque.get("ctxA") else []
    debajo = str(bloque.get("ctxD", "")).split("\n") if bloque.get("ctxD") else []
    esperado = int(bloque.get("b0", 1)) - 1

    def contexto(i: int, n: int) -> int:
        arriba = sum(1 for d in range(1, len(encima) + 1)
                     if i - d >= 0 and lineas[i - d] == encima[-d])
        abajo = sum(1 for d in range(len(debajo)) if i + n + d < len(lineas) and lineas[i + n + d] == debajo[d])
        return arriba + abajo

    candidatos: list[int] = []
    if nuevas:
        n = len(nuevas)
        candidatos = [i for i in range(len(lineas) - n + 1)
                      if lineas[i] == nuevas[0] and lineas[i:i + n] == nuevas]
    else:
        n = 0
        necesario = len(encima) + len(debajo)
        candidatos = [i for i in range(len(lineas) + 1) if contexto(i, 0) == necesario] if necesario else \
            ([0] if not lineas else [])
    if not candidatos:
        return {"ok": False}
    mejor = min(candidatos, key=lambda i: (-contexto(i, n), abs(i - esperado)))
    return {"ok": True, "linea": mejor + 1, "cuantas": n, "texto": "\n".join(viejas), "nuevas": len(viejas)}


#: Lo que pesa de una comparación: se queda en Python y la vista lo pide por trozos (`ventana_de`).
_GRANDES = ("texto", "tipos", "numA", "numB", "tramos", "palabras", "bloques", "cabeceras")


def resumen_diferencias(dif: dict) -> dict:
    """Lo pequeño de una comparación, para QML: cifras, estado y dónde empieza cada bloque."""
    r = {k: v for k, v in dif.items() if k not in _GRANDES and not k.startswith("_")}
    if "tipos" in dif:
        r["filas"] = len(dif["tipos"])
        r["bloquesFila"] = [b["fila"] for b in dif["bloques"]]
        r["bloquesFilas"] = [b["filas"] for b in dif["bloques"]]
    return r


def _filas_de(dif: dict, clave: str) -> list[int]:
    """La fila de cada elemento de `dif[clave]` (ya van en orden), guardada para cortar con bisect."""
    indice = "_filas_" + clave
    if indice not in dif:
        dif[indice] = [x["fila"] for x in dif[clave]]
    return dif[indice]


def ventana_de(dif: dict, desde: int, hasta: int) -> dict:
    """Las filas `desde..hasta` y lo que se dibuja encima de ellas: lo único que la vista tiene
    que tener en QML (unas 60 filas, pida el archivo las que pida)."""
    total = len(dif.get("tipos", ""))
    desde, hasta = max(0, desde), max(0, min(total, hasta))
    out = {"desde": desde, "t": dif["tipos"][desde:hasta], "a": dif["numA"][desde:hasta],
           "b": dif["numB"][desde:hasta]}
    for clave, con_alto in (("tramos", True), ("bloques", True), ("palabras", False), ("cabeceras", False)):
        filas = _filas_de(dif, clave)
        # Un tramo que empieza antes de `desde` puede seguir dentro: se mira desde el anterior.
        i = max(0, bisect.bisect_right(filas, desde) - 1) if con_alto else bisect.bisect_left(filas, desde)
        j = bisect.bisect_left(filas, hasta)
        lista = dif[clave][i:j]
        if con_alto:
            lista = [x for x in lista if x["fila"] + x["filas"] > desde]
        if clave == "bloques":                      # sin lo de antes y después: se pide al aplicarlo
            lista = [{"k": x["k"], "fila": x["fila"], "filas": x["filas"]} for x in lista]
        out[clave] = lista
    return out


def traer(bloque: dict) -> dict:
    """El cambio que deja el bloque de `despues` como estaba en `antes` («traer este bloque»)."""
    return {"linea": bloque["b0"], "cuantas": bloque["nb"], "texto": bloque["antes"], "nuevas": bloque["na"]}


def restaurar(dif: dict) -> list[dict]:
    """Los cambios que dejan el texto de `despues` como el de `antes` (todos los bloques de una
    comparación «frente a ahora»), listos para `EditorTools.reemplazarLineas`; con el salto del
    final igualado, o «Revertir todo» tras escribir en la última línea lo perdía."""
    cambios = [traer(b) for b in dif.get("bloques", [])]
    if dif.get("lineasA") and dif.get("saltoA") != dif.get("saltoB"):
        cambios.append({"salto": bool(dif.get("saltoA"))})
    return cambios


# ── el objeto de QML ────────────────────────────────────────────────────────
@QmlElement
class HistoriaArchivo(QObject):
    """La historia del archivo activo para el panel HISTORIA, las diferencias para el editor y
    quién escribió cada línea.  Todo lo que llama a git va en un hilo y vuelve por señal."""

    cambio = Signal()
    #: (pedido, resumen): la respuesta a `pedirDiferencias`. Sólo lo pequeño (`resumen_diferencias`):
    #: lo demás se queda aquí y la vista lo pide por trozos (`ventana`, `bloque`, `texto`).
    diferenciasListas = Signal(int, "QVariantMap")
    #: La autoría de `ruta` ya está: quien la pidió vuelve a preguntar.
    autoriaLista = Signal(str)
    _hecho = Signal(int, "QVariantMap")
    #: Del hilo sólo viaja el número: los datos se dejan en `_llegadas` (un dict, con el GIL basta)
    #: y no se convierten a QVariantMap y vuelta, que en un commit de 9.600 filas pesaba.
    _difHecho = Signal(int)
    _autHecha = Signal(str, str)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        # A métodos del objeto, nunca a una lambda: así PySide entrega en el hilo de la ventana
        # lo que se emite desde el hilo de git (con una lambda, QML correría en el hilo de git).
        self._hecho.connect(self._al_cargar)
        self._difHecho.connect(self._al_comparar)
        self._autHecha.connect(self._al_tener_autoria)
        self._ruta = ""
        self._estado = ""
        self._datos: dict = {}
        self._alcance: dict = {"tipo": "archivo"}
        self._tramo: tuple = ()
        self._pedido = 0
        self._pedidos_dif = 0
        self._cache: OrderedDict[tuple, dict] = OrderedDict()
        self._autorias: dict[str, dict] = {}
        self._pidiendo: set[str] = set()
        self._llegadas: dict = {}
        #: Las comparaciones hechas (pedido → todo). En una propiedad `var` de QML se COPIABAN
        #: enteras en cada reasignación: 1,5 s por acción en un commit de 9.600 filas.
        self._difs: OrderedDict[int, dict] = OrderedDict()

    # ── lo que ve QML ───────────────────────────────────────────────────────
    ruta = Property(str, lambda self: self._ruta, notify=cambio)
    estado = Property(str, lambda self: self._estado, notify=cambio)
    commits = Property("QVariantList", lambda self: self._datos.get("commits", []), notify=cambio)
    resumen = Property("QVariantMap", lambda self: self._datos.get("resumen", {}), notify=cambio)
    alcance = Property("QVariantMap", lambda self: self._alcance, notify=cambio)
    head = Property(str, lambda self: self._datos.get("head", ""), notify=cambio)

    def _lanzar(self, clave: tuple, trabajo) -> None:
        self._pedido += 1
        pedido = self._pedido
        guardado = self._cache.get(clave)
        if guardado is not None:
            self._cache.move_to_end(clave)
            self._datos, self._estado = guardado, guardado.get("estado", "ok")
            self.cambio.emit()
            return
        self._estado = "cargando"
        self.cambio.emit()

        def hilo() -> None:
            try:
                datos = trabajo()
            except Exception as error:  # noqa: BLE001 — git roto no tumba el editor
                datos = {"estado": "error", "mensaje": str(error), "commits": [], "resumen": {"total": 0}}
            datos["_clave"] = list(clave)
            try:
                self._hecho.emit(pedido, datos)
            except RuntimeError:
                pass
        threading.Thread(target=hilo, name="historia", daemon=True).start()

    @Slot(int, "QVariantMap")
    def _al_cargar(self, pedido: int, datos: dict) -> None:
        clave = tuple(datos.pop("_clave", ()))
        if datos.get("estado") in ("ok", "sin_seguimiento", "sin_git") and clave:
            self._cache[clave] = datos
            while len(self._cache) > 24:
                self._cache.popitem(last=False)
        if pedido != self._pedido:
            return                                     # llegó tarde: ya se pidió otra cosa
        self._datos, self._estado = datos, datos.get("estado", "error")
        self.cambio.emit()

    @Slot(str, bool)
    def cargar(self, ruta: str, forzar: bool) -> None:
        """La historia entera del archivo (se guarda por commit de HEAD: volver es instantáneo)."""
        self._ruta, self._alcance = ruta, {"tipo": "archivo"}
        if not ruta:
            self._datos, self._estado = {}, ""
            self.cambio.emit()
            return
        sitio = ubicar_repo(ruta)
        head = G.commit_actual(sitio[0]) if sitio else ""
        clave = ("archivo", os.path.normcase(ruta), head)
        if forzar:
            self._cache.pop(clave, None)
        self._lanzar(clave, lambda: historial(ruta))

    @Slot()
    def refrescar(self) -> None:
        """Tras un cambio en git (un commit desde la terminal): si HEAD se movió, se vuelve a leer
        LO MISMO que se enseña. Guardar también cambia el estado de git, y volver entonces a
        «todo el archivo» sacaría de la función que se estaba mirando."""
        if not self._ruta or self._estado == "cargando":
            return
        sitio = ubicar_repo(self._ruta)
        if sitio is None or G.commit_actual(sitio[0]) == self._datos.get("head", ""):
            return
        if self._alcance.get("tipo") == "tramo" and self._tramo:
            self.cargarTramo(*self._tramo)
        else:
            self.cargar(self._ruta, False)

    @Slot(str, int, int, str, str)
    def cargarTramo(self, ruta: str, desde: int, hasta: int, nombre: str, texto: str) -> None:
        """Sólo los commits que tocaron `desde..hasta` del EDITOR (se pasan a líneas de HEAD
        primero: lo escrito sin confirmar no tiene historia)."""
        self._ruta = ruta
        self._tramo = (ruta, desde, hasta, nombre, texto)
        self._alcance = {"tipo": "tramo", "nombre": nombre, "desde": desde, "hasta": hasta}
        sitio = ubicar_repo(ruta)
        head = G.commit_actual(sitio[0]) if sitio else ""

        def trabajo() -> dict:
            marcas = G.marcas(ruta, texto)
            a, z = linea_en_head(desde, marcas), linea_en_head(hasta, marcas)
            # Los extremos pueden ser nuevos: se estira hacia dentro hasta una línea que exista.
            paso = desde
            while not a and paso < hasta:
                paso += 1
                a = linea_en_head(paso, marcas)
            paso = hasta
            while not z and paso > desde:
                paso -= 1
                z = linea_en_head(paso, marcas)
            return historial_de_lineas(ruta, a, z)
        self._lanzar(("tramo", os.path.normcase(ruta), head, desde, hasta, texto.__hash__()), trabajo)

    @Slot(str, "QVariantMap", str, str, bool, result=int)
    def pedirDiferencias(self, ruta: str, commit, modo: str, texto: str, completo: bool) -> int:
        """`modo`: «commit» (lo que cambió ese commit), «ahora» (esa versión frente al editor)
        o «local» (HEAD frente al editor: lo sin confirmar).  Responde `diferenciasListas`."""
        self._pedidos_dif += 1
        pedido = self._pedidos_dif
        commit = dict(commit or {})
        ext = Path(ruta).suffix.lower()

        def hilo() -> None:
            try:
                sitio = ubicar_repo(ruta)
                if sitio is None:
                    raise RuntimeError("El archivo no está en un repositorio de git.")
                repo, rel = sitio
                if modo == "local":
                    antes, despues = G.contenido_en_head(ruta), texto
                elif modo == "ahora":
                    antes, despues = version(repo, commit.get("hash", ""), commit.get("ruta") or rel), texto
                else:
                    padre = commit.get("padre", "")
                    antes = version(repo, padre, commit.get("rutaAntes") or commit.get("ruta") or rel) if padre else None
                    despues = version(repo, commit.get("hash", ""), commit.get("ruta") or rel)
                datos = diferencias(antes, despues, None if completo else CONTEXTO, ext)
                datos.update({"estado": "ok", "modo": modo, "hash": commit.get("hash", ""),
                              "creado": antes is None and modo == "commit",
                              "borrado": despues is None and modo == "commit",
                              "completo": completo})
            except Exception as error:  # noqa: BLE001
                datos = {"estado": "error", "mensaje": str(error), "modo": modo}
            self._llegadas[("dif", pedido)] = datos
            try:
                self._difHecho.emit(pedido)
            except RuntimeError:
                pass
        threading.Thread(target=hilo, name="historia-dif", daemon=True).start()
        return pedido

    @Slot(int)
    def _al_comparar(self, pedido: int) -> None:
        datos = self._llegadas.pop(("dif", pedido), None)
        if datos is None:
            return
        if datos.get("estado") == "ok":
            self._difs[pedido] = datos
            while len(self._difs) > 6:
                self._difs.popitem(last=False)
        self.diferenciasListas.emit(pedido, resumen_diferencias(datos))

    # ── lo que la vista pide de una comparación, por trozos ─────────────────
    @Slot(int, int, int, result="QVariantMap")
    def ventana(self, pedido: int, desde: int, hasta: int) -> dict:
        dif = self._difs.get(pedido)
        return ventana_de(dif, desde, hasta) if dif is not None else {}

    @Slot(int, result=str)
    def texto(self, pedido: int) -> str:
        dif = self._difs.get(pedido)
        return dif["texto"] if dif is not None else ""

    @Slot(int, int, int, result=str)
    def textoDeFilas(self, pedido: int, desde: int, hasta: int) -> str:
        """Las filas `desde..hasta` como texto: con decenas de miles, la vista carga sólo un
        tramo alrededor de lo que se ve (un `TextEdit` con todo tardaba 2–4 s en aparecer)."""
        dif = self._difs.get(pedido)
        return "\n".join(dif["_filas"][max(0, desde):hasta]) if dif is not None else ""

    @Slot(int, int, result=int)
    def inicioDeFila(self, pedido: int, fila: int) -> int:
        """Dónde empieza la fila en el texto entero (UTF-16): las palabras se sitúan desde aquí."""
        dif = self._difs.get(pedido)
        if dif is None or not dif["_inicios"]:
            return 0
        return dif["_inicios"][max(0, min(fila, len(dif["_inicios"]) - 1))]

    @Slot(int, int, result="QVariantMap")
    def bloque(self, pedido: int, k: int) -> dict:
        dif = self._difs.get(pedido)
        return dif["bloques"][k] if dif is not None and 0 <= k < len(dif["bloques"]) else {}

    @Slot(int, int, result=int)
    def filaDeLinea(self, pedido: int, linea: int) -> int:
        """La fila donde se ve la línea `linea` del lado derecho (-1 si no sale)."""
        dif = self._difs.get(pedido)
        if dif is None or linea < 1:
            return -1
        try:
            return dif["numB"].index(linea)
        except ValueError:
            return -1

    @Slot(int, int, result=int)
    def lineaDeFila(self, pedido: int, fila: int) -> int:
        """La línea del lado derecho que se ve en la fila `fila` (0 si es de sólo antes)."""
        dif = self._difs.get(pedido)
        return dif["numB"][fila] if dif is not None and 0 <= fila < len(dif["numB"]) else 0

    @Slot(str, int, "QVariantList", result="QVariantMap")
    def autoriaDe(self, ruta: str, linea: int, marcas) -> dict:
        """Quién escribió la línea `linea` del editor; {} mientras se calcula (avisa `autoriaLista`)."""
        if not ruta:
            return {}
        sitio = ubicar_repo(ruta)
        if sitio is None:
            return {}
        head = G.commit_actual(sitio[0])
        clave = os.path.normcase(ruta)
        datos = self._autorias.get(clave)
        if datos is None or datos.get("head") != head:
            if clave not in self._pidiendo:
                self._pidiendo.add(clave)

                def hilo() -> None:
                    try:
                        hecha = autoria(ruta)
                    except Exception:  # noqa: BLE001
                        hecha = {"estado": "error", "head": head, "commits": [], "lineas": []}
                    self._llegadas[("autoria", clave)] = hecha
                    try:
                        self._autHecha.emit(ruta, clave)
                    except RuntimeError:
                        pass
                threading.Thread(target=hilo, name="historia-autoria", daemon=True).start()
            return {}
        if datos.get("estado") != "ok":
            return {"estado": datos.get("estado", "error")}
        en_head = linea_en_head(linea, list(marcas or []))
        if en_head == 0:
            return {"estado": "ok", "sinConfirmar": True}
        lineas = datos["lineas"]
        if en_head > len(lineas):
            return {"estado": "ok", "sinConfirmar": True}
        return {"estado": "ok", "sinConfirmar": False, "lineaOrigen": datos["origenes"][en_head - 1],
                **datos["commits"][lineas[en_head - 1]]}

    @Slot(str, str)
    def _al_tener_autoria(self, ruta: str, clave: str) -> None:
        self._pidiendo.discard(clave)
        datos = self._llegadas.pop(("autoria", clave), None)
        if datos is not None:
            self._autorias[clave] = datos
            self.autoriaLista.emit(ruta)

    @Slot(int, int, str, result="QVariantMap")
    def ubicarCambio(self, pedido: int, k: int, texto: str) -> dict:
        """Dónde está hoy el bloque `k` de la comparación `pedido` (ver `ubicar`)."""
        bloque = self.bloque(pedido, k)
        return ubicar(bloque, texto) if bloque else {"ok": False}

    @Slot(int, result="QVariantList")
    def cambiosParaRestaurar(self, pedido: int) -> list:
        dif = self._difs.get(pedido)
        return restaurar(dif) if dif is not None else []

    @Slot(str)
    def copiar(self, texto: str) -> None:
        QGuiApplication.clipboard().setText(texto)

    @Slot()
    def olvidar(self) -> None:
        """Tras un commit hecho desde la terminal: lo guardado por HEAD ya no sirve."""
        self._cache.clear()
        self._autorias.clear()
