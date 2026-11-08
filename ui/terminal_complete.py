"""
terminal_complete.py — completar lo que va DETRÁS de un comando en la terminal.

`terminal_suggest.py` propone comandos enteros sacados del proyecto. Esto mira
la línea que se está escribiendo y la carpeta donde está la shell de verdad
(la avisa al cambiar, ver `terminal.py`) y completa el argumento:

    la 1.ª palabra    cmdlets, alias, internos de la shell y programas del PATH
                      (ver `terminal_comandos.py`), antes los ya usados aquí
    -…  /…            las opciones de ese comando (y subcomando), con qué hacen
    cd …              subcarpetas, .., ../.., la raíz del proyecto, la carpeta
                      del archivo abierto, las recientes y, con dos letras o
                      más, cualquier carpeta del proyecto que encaje
    git checkout …    ramas (y subcomandos, y archivos cambiados para git add);
                      git push origin main: remoto y rama; git stash pop
    lo demás          con algo escrito, carpetas y archivos de esa ruta
    a | b && c        siempre el último comando de la línea
    npm run …         scripts de package.json
    python -m …       paquetes y módulos del proyecto
    python / node …   archivos de ese tipo
    ch-code / ch-an   proyectos de la biblioteca, carpetas y archivos
    ch-db             bases de datos (.db, .sqlite…) y carpetas
    ch-r / Rscript    scripts de R (.R) y carpetas
    ch-t              proyectos de la biblioteca y carpetas

Cada sugerencia trae la línea ENTERA ya reescrita (el panel borra lo tecleado y
la escribe) y las posiciones que coinciden, para resaltarlas. Sin Qt: se prueba
con carpetas temporales.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
from pathlib import Path

from ..core.store import registry
from ..db.archivo import EXTENSIONES as EXTENSIONES_DB
from . import terminal_comandos as tcmd

#: Carpetas que no se proponen (salvo que se empiece a escribir con un punto).
IGNORADAS = frozenset({".git", "node_modules", "__pycache__", ".pytest_cache", ".mypy_cache", ".venv",
                       "venv", ".idea", ".vs", ".gradle", ".dart_tool", ".next", ".cache"})
_CD = frozenset({"cd", "chdir", "sl", "set-location", "pushd", "push-location"})
_ARCHIVOS = {
    "python": (".py", ".pyw"), "python3": (".py", ".pyw"), "py": (".py", ".pyw"), "pythonw": (".py", ".pyw"),
    "node": (".js", ".mjs", ".cjs"), "deno": (".ts", ".js", ".mjs"), "bun": (".ts", ".js", ".mjs"),
    "tsx": (".ts", ".tsx"), "php": (".php",), "ruby": (".rb",), "bash": (".sh",), "sh": (".sh",),
    "ch-db": EXTENSIONES_DB,
    "ch-r": (".r",), "rscript": (".r",),
}
_CUALQUIERA = frozenset({"ch-code", "code", "notepad", "type", "cat", "gc", "get-content", "more", "less",
                         "start", "explorer", "ii", "invoke-item", "rm", "del", "remove-item", "cp", "copy",
                         "mv", "move", "ren", "rename-item", "vim", "nano"})
_GIT_SUB = (("status", "estado del repositorio"), ("add", "preparar cambios"), ("commit", "confirmar cambios"),
            ("push", "subir commits"), ("pull", "traer cambios"), ("fetch", "descargar sin fusionar"),
            ("checkout", "cambiar de rama o restaurar"), ("switch", "cambiar de rama"),
            ("branch", "listar o crear ramas"), ("merge", "fusionar una rama"), ("rebase", "reorganizar commits"),
            ("log", "historial"), ("diff", "ver diferencias"), ("stash", "guardar cambios aparte"),
            ("restore", "descartar cambios"), ("reset", "deshacer commits"), ("tag", "etiquetas"),
            ("remote", "remotos"), ("show", "ver un commit"), ("clone", "clonar"), ("init", "crear repositorio"),
            ("cherry-pick", "copiar un commit aquí"), ("revert", "deshacer un commit con otro"),
            ("clean", "borrar lo no seguido"), ("blame", "quién cambió cada línea"), ("reflog", "dónde estuvo HEAD"),
            ("config", "ajustes"), ("submodule", "submódulos"),
            ("mv", "mover o renombrar"), ("rm", "quitar archivos"), ("grep", "buscar en el repo"),
            ("bisect", "buscar el commit que lo rompió"))
_GIT_HIJOS = {"stash": "git stash", "remote": "git remote"}
_GIT_REMOTOS = frozenset({"push", "pull", "fetch"})
_TIPOS = {"programa": ("program", "programa"), "cmdlet": ("cmdlet", "cmdlet"), "alias": ("alias", "alias"),
          "palabra": ("keyword", "palabra del lenguaje"), "interno": ("builtin", "de la shell"),
          "función": ("function", "función del perfil")}
_GIT_RAMAS = frozenset({"checkout", "switch", "merge", "rebase", "branch", "log", "diff", "cherry-pick"})
_GIT_ARCHIVOS = frozenset({"add", "restore", "rm", "diff", "checkout"})
_PY_M = (("unittest", "pruebas unitarias"), ("pytest", "pruebas con pytest"), ("pip", "gestor de paquetes"),
         ("venv", "entorno virtual"), ("http.server", "servidor web local"), ("json.tool", "formatear JSON"),
         ("cProfile", "perfilar"), ("timeit", "medir tiempos"), ("PyInstaller", "empaquetar"))
_CACHE: dict[str, tuple[float, object]] = {}
_DIRS_FILE = registry.HOME / "terminal_dirs.json"


# ── utilidades ──────────────────────────────────────────────────────────────
def estilo(shell: str) -> str:
    """«pwsh», «cmd» o «bash», venga el id de la shell o su nombre visible."""
    s = (shell or "").lower()
    if "bash" in s:
        return "bash"
    if s == "cmd" or "símbolo" in s or "simbolo" in s:
        return "cmd"
    return "pwsh"


def _cacheado(clave: str, segundos: float, calcular):
    ahora = time.monotonic()
    hallado = _CACHE.get(clave)
    if hallado and ahora - hallado[0] < segundos:
        return hallado[1]
    valor = calcular()
    _CACHE[clave] = (ahora, valor)
    return valor


def puntuar(consulta: str, nombre: str) -> tuple[int, list[list[int]]] | None:
    """Cuánto encaja `consulta` en `nombre` y dónde: empieza por > contiene >
    letras en orden (`srv` → `servicios`). `None` si no encaja."""
    if not consulta:
        return 0, []
    q, n = consulta.lower(), nombre.lower()
    if n.startswith(q):
        return 1000 - len(n), [[0, len(q)]]
    i = n.find(q)
    if i >= 0:
        return 700 - i - len(n), [[i, i + len(q)]]
    marcas: list[list[int]] = []
    j = 0
    for k, letra in enumerate(n):
        if j < len(q) and letra == q[j]:
            if marcas and marcas[-1][1] == k:
                marcas[-1][1] = k + 1
            else:
                marcas.append([k, k + 1])
            j += 1
    if j < len(q) or len(marcas) > max(3, len(q) // 2 + 1):
        return None
    return 400 - 20 * len(marcas) - len(n), marcas


def _tokens(linea: str) -> tuple[list[str], str, str]:
    """Las palabras ya terminadas, la que se está escribiendo (sin comillas) y
    el texto de la línea antes de ella."""
    palabras, actual, inicio, comillas = [], "", 0, None
    for i, c in enumerate(linea):
        if comillas:
            if c == comillas:
                comillas = None
            else:
                actual += c
        elif c in "\"'":
            if not actual:
                inicio = i
            comillas = c
        elif c.isspace():
            if actual:
                palabras.append(actual)
                actual = ""
            inicio = i + 1
        else:
            if not actual:
                inicio = i
            actual += c
    return palabras, actual, linea[:inicio]


def _citar(ruta: str, shell: str) -> str:
    if ruta and re.search(r"[\s&()\[\]{};,'`$^]", ruta):
        return f'"{ruta}"'
    return ruta


def _item(linea: str, etiqueta: str, detalle: str, tipo: str, marcas=None, seguir=False, peso=0) -> dict:
    return {"command": linea, "label": etiqueta, "detail": detalle, "kind": tipo,
            "marks": marcas or [], "follow": seguir, "_peso": peso}


def _listar(carpeta: Path) -> list[tuple[str, bool]]:
    def calcular():
        try:
            return sorted(((e.name, e.is_dir()) for e in os.scandir(carpeta)), key=lambda x: x[0].lower())
        except OSError:
            return []
    return _cacheado(f"ls|{carpeta}", 1.5, calcular)


def _partir(texto: str) -> tuple[str, str]:
    """`servicios\\ped` → («servicios\\», «ped»)."""
    corte = max(texto.rfind("/"), texto.rfind("\\"))
    return (texto[:corte + 1], texto[corte + 1:]) if corte >= 0 else ("", texto)


def _base(cwd: Path, directorio: str) -> Path:
    if not directorio:
        return cwd
    ruta = Path(directorio.replace("~", str(Path.home()), 1) if directorio.startswith("~") else directorio)
    return ruta if ruta.is_absolute() else cwd / ruta


# ── carpetas y archivos ─────────────────────────────────────────────────────
def _hijos(antes: str, actual: str, cwd: Path, shell: str, carpetas=True, archivos=False,
           extensiones=None, seguir=True) -> list[dict]:
    sep = "/" if shell == "bash" else "\\"
    directorio, fragmento = _partir(actual)
    base = _base(cwd, directorio)
    salida = []
    for nombre, es_carpeta in _listar(base):
        if es_carpeta and not carpetas:
            continue
        if not es_carpeta and (not archivos or (extensiones and not nombre.lower().endswith(extensiones))):
            continue
        if nombre.startswith(".") and not fragmento.startswith("."):
            continue
        if es_carpeta and nombre in IGNORADAS and not fragmento:
            continue
        encaje = puntuar(fragmento, nombre)
        if encaje is None:
            continue
        ruta = directorio.replace("/", sep).replace("\\", sep) + nombre + (sep if es_carpeta else "")
        salida.append(_item(antes + _citar(ruta, shell), ruta, "carpeta" if es_carpeta else "archivo",
                            "folder" if es_carpeta else "file",
                            [[a + len(ruta) - len(nombre) - (1 if es_carpeta else 0), b + len(ruta) - len(nombre)
                              - (1 if es_carpeta else 0)] for a, b in encaje[1]],
                            seguir and es_carpeta, encaje[0] + (50 if es_carpeta else 0)))
    return salida


def _indice_carpetas(raiz: Path) -> list[Path]:
    def calcular():
        salida, pendientes = [], [(raiz, 0)]
        while pendientes and len(salida) < 4000:
            carpeta, nivel = pendientes.pop()
            try:
                hijos = [e for e in os.scandir(carpeta) if e.is_dir() and e.name not in IGNORADAS
                         and not e.name.startswith(".")]
            except OSError:
                continue
            for hijo in hijos:
                salida.append(Path(hijo.path))
                if nivel < 8:
                    pendientes.append((Path(hijo.path), nivel + 1))
        return salida
    return _cacheado(f"indice|{raiz}", 30.0, calcular)


def _relativa(destino: Path, cwd: Path) -> str:
    try:
        return os.path.relpath(destino, cwd)
    except ValueError:                       # otra unidad
        return str(destino)


def _cd(comando: str, antes: str, actual: str, cwd: Path, raiz: Path | None, shell: str,
        carpeta_editor: str) -> list[dict]:
    sep = "/" if shell == "bash" else "\\"
    salida = _hijos(antes, actual, cwd, shell)
    directorio, fragmento = _partir(actual)

    def destino(ruta: Path, etiqueta: str, detalle: str, tipo: str, peso: int) -> None:
        if ruta == cwd:
            return
        texto = _relativa(ruta, cwd)
        if shell == "bash":
            texto = texto.replace("\\", "/")
        prefijo = "/d " if shell == "cmd" and Path(texto).is_absolute() and comando == "cd" else ""
        salida.append(_item(antes + prefijo + _citar(texto, shell), etiqueta, detalle, tipo, [], False, peso))

    if not directorio:
        def subir(ruta: Path, niveles: str) -> str:
            if ruta == raiz:
                return f"subir a la raíz del proyecto ({ruta.name})"
            return f"subir {niveles}a {ruta.name or ruta}"

        if cwd.parent != cwd and (not fragmento or "..".startswith(fragmento)):
            destino(cwd.parent, "..", subir(cwd.parent, ""), "parent", 2000)
            if cwd.parent.parent != cwd.parent:
                destino(cwd.parent.parent, f"..{sep}..", subir(cwd.parent.parent, "dos niveles, "), "parent", 1990)
        if raiz and raiz != cwd and (not fragmento or puntuar(fragmento, raiz.name) or puntuar(fragmento, "raiz")):
            destino(raiz, f"raíz del proyecto ({raiz.name})", _relativa(raiz, cwd), "root", 1500)
        if carpeta_editor:
            editor = Path(carpeta_editor)
            if editor.is_dir() and editor != cwd and (not fragmento or puntuar(fragmento, editor.name)):
                destino(editor, f"carpeta del archivo abierto ({editor.name})", _relativa(editor, cwd), "editor", 1400)
        for reciente in recientes(str(raiz or cwd))[:4]:
            ruta = Path(reciente)
            if ruta.is_dir() and ruta != cwd and (not fragmento or puntuar(fragmento, ruta.name)):
                destino(ruta, _relativa(ruta, cwd).replace("\\", sep), "reciente", "recent", 900)
        # Con dos letras o más, cualquier carpeta del proyecto que encaje por su nombre.
        if raiz and len(fragmento) >= 2:
            directas = {s["label"].rstrip(sep).lower() for s in salida}
            hallados = []
            for carpeta in _indice_carpetas(raiz):
                encaje = puntuar(fragmento, carpeta.name)
                if encaje and encaje[0] >= 400 and carpeta.parent != cwd:
                    hallados.append((encaje[0], carpeta))
            for peso, carpeta in sorted(hallados, key=lambda x: -x[0])[:5]:
                texto = _relativa(carpeta, cwd)
                if texto.lower() in directas:
                    continue
                destino(carpeta, texto.replace("\\", sep), "en el proyecto", "folder", peso - 300)
    return salida


# ── argumentos de comandos ──────────────────────────────────────────────────
def _repo(cwd: Path) -> Path | None:
    for carpeta in [cwd, *cwd.parents]:
        if (carpeta / ".git").exists():
            return carpeta
    return None


def ramas(repo: Path) -> list[tuple[str, str]]:
    """(nombre, «local»|«remota») leyendo .git, sin lanzar git."""
    git = repo / ".git"
    locales, remotas = set(), set()
    for carpeta, destino in ((git / "refs" / "heads", locales), (git / "refs" / "remotes", remotas)):
        if carpeta.is_dir():
            for ref in carpeta.rglob("*"):
                if ref.is_file() and ref.name != "HEAD":
                    destino.add(ref.relative_to(carpeta).as_posix())
    try:
        empaquetadas = (git / "packed-refs").read_text(encoding="utf-8", errors="replace")
    except OSError:
        empaquetadas = ""
    locales.update(re.findall(r"refs/heads/(\S+)", empaquetadas))
    remotas.update(r for r in re.findall(r"refs/remotes/(\S+)", empaquetadas) if not r.endswith("/HEAD"))
    return [(r, "local") for r in sorted(locales)] + [(r, "remota") for r in sorted(remotas)]


def remotos(repo: Path) -> list[str]:
    """Los remotos de .git/config («origin»…), sin lanzar git."""
    try:
        texto = (repo / ".git" / "config").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return re.findall(r'^\s*\[remote "([^"]+)"\]', texto, re.M)


def _rama_actual(repo: Path) -> str:
    try:
        cabeza = (repo / ".git" / "HEAD").read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    return cabeza.removeprefix("ref: refs/heads/")


def _cambiados(repo: Path) -> list[tuple[str, str]]:
    def calcular():
        try:
            r = subprocess.run(["git", "status", "--porcelain", "-uall"], cwd=repo, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=1.5,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.TimeoutExpired):
            return []
        estados = {"M": "modificado", "A": "añadido", "D": "borrado", "R": "renombrado", "?": "nuevo"}
        salida = []
        for linea in r.stdout.splitlines():
            if len(linea) > 3:
                codigo = (linea[:2].strip() or "M")[0]
                salida.append((linea[3:].split(" -> ")[-1].strip('"'), estados.get(codigo, "cambiado")))
        return salida
    return _cacheado(f"git|{repo}", 3.0, calcular)


def _git(palabras: list[str], antes: str, actual: str, cwd: Path, shell: str) -> list[dict]:
    repo = _repo(cwd)
    if len(palabras) == 1:
        return [_item(antes + sub, f"git {sub}", detalle, "git", [[a + 4, b + 4] for a, b in encaje[1]], True, encaje[0])
                for sub, detalle in _GIT_SUB if (encaje := puntuar(actual, sub))]
    sub = palabras[1].lower()
    if sub in _GIT_HIJOS and len(palabras) == 2 and not actual.startswith("-"):
        return [_item(antes + s, f"git {sub} {s}", d, "git", [[a + len(sub) + 5, b + len(sub) + 5] for a, b in e[1]],
                      s in ("add", "push", "show", "apply", "pop", "drop"), e[0])
                for s, d in tcmd.OPCIONES[_GIT_HIJOS[sub]] if not s.startswith("-") and (e := puntuar(actual, s))]
    if repo is None:
        return []
    salida = []
    # git push origin main: primero el remoto, luego la rama.
    sueltas = [p for p in palabras[2:] if not p.startswith("-")]
    if sub in _GIT_REMOTOS and not actual.startswith("-"):
        if not sueltas:
            for remoto in remotos(repo):
                if (e := puntuar(actual, remoto)):
                    salida.append(_item(antes + remoto, remoto, "remoto", "git", e[1], True, e[0] + 300))
        elif len(sueltas) == 1 and sub != "fetch":
            actual_rama = _rama_actual(repo)
            for nombre, tipo in ramas(repo):
                if tipo == "local" and (e := puntuar(actual, nombre)):
                    salida.append(_item(antes + nombre, nombre, "rama actual" if nombre == actual_rama else "rama local",
                                        "branch", e[1], False, e[0] + (200 if nombre == actual_rama else 0)))
        return salida
    if sub in _GIT_RAMAS and not actual.startswith("-"):
        actual_rama = _rama_actual(repo)
        for nombre, tipo in ramas(repo):
            encaje = puntuar(actual, nombre)
            if encaje:
                detalle = "rama actual" if nombre == actual_rama else f"rama {tipo}"
                salida.append(_item(antes + nombre, nombre, detalle, "branch", encaje[1], False,
                                    encaje[0] - (100 if tipo == "remota" else 0) - (200 if nombre == actual_rama else 0)))
    if sub in _GIT_ARCHIVOS:
        for ruta, estado in _cambiados(repo):
            texto = _relativa(repo / ruta, cwd)
            encaje = puntuar(actual, texto) or puntuar(actual, Path(ruta).name)
            if encaje:
                salida.append(_item(antes + _citar(texto, shell), texto, estado, "file", [], False, encaje[0] + 100))
    return salida


def _paquete_json(cwd: Path) -> dict:
    for carpeta in [cwd, *cwd.parents]:
        archivo = carpeta / "package.json"
        if archivo.is_file():
            try:
                return json.loads(archivo.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return {}
    return {}


def _npm(gestor: str, palabras: list[str], antes: str, actual: str, cwd: Path) -> list[dict]:
    necesita_run = gestor in ("npm", "pnpm")
    if necesita_run and len(palabras) == 1:
        subs = (("run", "ejecutar un script"), ("install", "instalar dependencias"), ("test", "pruebas"),
                ("start", "arrancar"), ("run build", "compilar"), ("ci", "instalación limpia"))
        return [_item(antes + s, f"{gestor} {s}", d, "script", [], s == "run", e[0])
                for s, d in subs if (e := puntuar(actual, s))]
    if necesita_run and palabras[1].lower() not in ("run", "run-script"):
        return []
    return [_item(antes + nombre, nombre, str(cuerpo)[:70], "script", e[1], False, e[0])
            for nombre, cuerpo in (_paquete_json(cwd).get("scripts") or {}).items() if (e := puntuar(actual, nombre))]


def _modulos(antes: str, actual: str, cwd: Path) -> list[dict]:
    paquete, _, fragmento = actual.rpartition(".")
    base = cwd / Path(*paquete.split(".")) if paquete else cwd
    salida = []
    for nombre, es_carpeta in _listar(base):
        if es_carpeta and (base / nombre / "__init__.py").is_file():
            modulo, detalle = nombre, "paquete del proyecto"
        elif not es_carpeta and nombre.endswith(".py") and nombre != "__init__.py":
            modulo, detalle = nombre[:-3], "módulo del proyecto"
        else:
            continue
        encaje = puntuar(fragmento, modulo)
        if encaje:
            completo = f"{paquete}.{modulo}" if paquete else modulo
            salida.append(_item(antes + completo, completo, detalle, "module",
                                [[a + len(completo) - len(modulo), b + len(completo) - len(modulo)] for a, b in encaje[1]],
                                False, encaje[0] + 100))
    if not paquete:
        salida += [_item(antes + m, m, d, "module", e[1], False, e[0])
                   for m, d in _PY_M if (e := puntuar(actual, m))]
    return salida


def _proyectos(antes: str, actual: str) -> list[dict]:
    try:
        todos = registry.all_projects()
    except (OSError, ValueError):
        return []
    return [_item(antes + _citar(p.name, "pwsh"), p.name, "proyecto de la biblioteca", "project", e[1], False, e[0] + 200)
            for p in todos if (e := puntuar(actual, p.name))]


def _comandos(antes: str, actual: str, shell: str, raiz: str, cwd: Path) -> list[dict]:
    """La primera palabra: cmdlets, alias, internos y programas del PATH, y antes que
    nada los que ya se usaron en este proyecto."""
    try:
        from .terminal_suggest import first_words
        usados = first_words(raiz or str(cwd))
    except (OSError, ValueError):
        usados = {}
    salida, catalogo = [], tcmd.catalogo(shell)
    for clave, (nombre, tipo, detalle) in catalogo.items():
        if tipo == "programa" and "." in clave and clave.rsplit(".", 1)[0] in catalogo:
            continue                        # «git.exe» ya sale como «git»
        e = puntuar(actual, nombre)
        # Con pocas letras, sólo lo que empieza así (o lo contiene, si no es un programa
        # del PATH: hay cientos, y «sel» no busca «baSELine»).
        if not e or e[0] < (700 if len(actual) < 3 or tipo == "programa" and len(actual) < 5 else 400) \
                or (tipo == "programa" and len(actual) < 5 and not e[1][0][0] == 0):
            continue
        icono, que = _TIPOS.get(tipo, ("program", tipo))
        if tipo == "programa":
            partes = Path(detalle).parts[-2:]
            detalle = "programa en " + "\\".join(partes) if partes else "programa"
        veces = usados.get(clave, 0)
        peso = e[0] + min(400, 80 * veces) + (40 if tipo in ("cmdlet", "interno", "alias") else 0)
        salida.append(_item(antes + nombre + " ", nombre, (f"usado {veces}× aquí · " if veces else "") + (detalle or que),
                            icono, e[1], True, peso))
    return salida


def _opciones(comando: str, palabras: list[str], antes: str, actual: str, shell: str) -> list[dict]:
    sub = palabras[1] if len(palabras) > 1 and not palabras[1].startswith(("-", "/")) else ""
    puestas = {p.lower() for p in palabras}
    salida = []
    for opcion, detalle in tcmd.opciones(comando, sub, shell):
        if opcion.lower() in puestas or not opcion.startswith(actual[:1]):
            continue
        e = puntuar(actual, opcion)
        if e:
            salida.append(_item(antes + opcion + " ", opcion, detalle, "flag", e[1], True, e[0]))
    return salida


def _segmento(linea: str, shell: str) -> int:
    """Dónde empieza el último comando de la línea (tras `|`, `&&`, `||`, `;` o `&`)."""
    comillas, corte, i = None, 0, 0
    while i < len(linea):
        c = linea[i]
        if comillas:
            if c == comillas:
                comillas = None
        elif c in ("\"'" if shell != "cmd" else '"'):
            comillas = c
        elif c in "|;&" and not (c == ";" and shell == "cmd") and not (c == "&" and linea[i - 1:i] in (">", "2")):
            # `2>&1` no corta; `&` solo (llamada) en PowerShell, al principio, tampoco
            if not (c == "&" and shell == "pwsh" and not linea[corte:i].strip()):
                corte = i + 1
                if linea[i + 1:i + 2] == c:
                    corte, i = i + 2, i + 1
        i += 1
    return corte


# ── la entrada ──────────────────────────────────────────────────────────────
def completar(linea: str, cwd: str, raiz: str = "", shell: str = "pwsh", carpeta_editor: str = "",
              limite: int = 8) -> list[dict]:
    """Las sugerencias para la línea tal cual está, mejores primero."""
    if not linea or not cwd or not Path(cwd).is_dir():
        return []
    shell_real, shell = shell, estilo(shell)
    # Tras `|`, `&&` o `;` se completa el último comando, con lo de antes tal cual.
    corte = _segmento(linea, shell)
    if corte:
        resto = linea[corte:]
        cabeza = linea[: len(linea) - len(resto.lstrip())]
        if not resto.strip():
            return []
        salida = completar(resto.lstrip(), cwd, raiz, shell_real, carpeta_editor, limite)
        for item in salida:
            item["command"] = cabeza + item["command"]
        return salida
    palabras, actual, antes = _tokens(linea)
    termina_en_espacio = linea[-1:].isspace()
    cwd_ruta, raiz_ruta = Path(cwd).resolve(), Path(raiz).resolve() if raiz and Path(raiz).is_dir() else None
    if not palabras:
        # Sólo el nombre de un comando: `cd` ya ofrece carpetas (con su espacio).
        if actual.lower() in _CD and not termina_en_espacio:
            return completar(linea + " ", cwd, raiz, shell_real, carpeta_editor, limite)
        if not actual or termina_en_espacio:
            return []
        if re.search(r"[\\/]", actual) or actual.startswith((".", "~")) or re.match(r"^[A-Za-z]:", actual):
            salida = _hijos(antes, actual, cwd_ruta, shell, archivos=True)
        else:
            salida = _comandos(antes, actual, shell_real, raiz, cwd_ruta)
        return _ordenar(salida, linea, limite)
    comando = palabras[0].lower().removeprefix(".\\").removesuffix(".exe")
    argumentos = [p.lower() for p in palabras[1:]]
    con_opcion = actual.startswith("-") or (actual.startswith("/") and shell == "cmd")
    if con_opcion and (opciones := _opciones(comando, palabras, antes, actual, shell_real)):
        return _ordenar(opciones, linea, limite)

    if comando in _CD:
        if comando == "cd" and argumentos == ["/d"]:
            antes = antes.rstrip() + " "
        salida = _cd(comando, antes, actual, cwd_ruta, raiz_ruta, shell, carpeta_editor)
    elif comando == "git":
        salida = _git(palabras, antes, actual, cwd_ruta, shell)
    elif comando in ("npm", "pnpm", "yarn"):
        salida = _npm(comando, palabras, antes, actual, cwd_ruta)
    elif comando in ("python", "python3", "py", "pythonw") and argumentos[-1:] == ["-m"]:
        salida = _modulos(antes, actual, cwd_ruta)
    elif comando == "pip" and argumentos[-1:] == ["-r"]:
        salida = _hijos(antes, actual, cwd_ruta, shell, archivos=True, extensiones=(".txt",))
    elif comando in _ARCHIVOS and not actual.startswith("-"):
        salida = _hijos(antes, actual, cwd_ruta, shell, archivos=True, extensiones=_ARCHIVOS[comando])
    elif comando in ("ch", "ch-an", "ch-t"):
        salida = _proyectos(antes, actual) + _hijos(antes, actual, cwd_ruta, shell)
    elif comando in _CUALQUIERA:
        salida = (_proyectos(antes, actual) if comando == "ch-code" else []) \
            + _hijos(antes, actual, cwd_ruta, shell, archivos=True)
    else:
        salida = []
    # Lo demás: si ya se empezó a escribir algo, carpetas y archivos de aquí (o de esa ruta).
    citada = linea[len(antes):len(antes) + 1] in ("\"", "'")
    propio = comando in _CD or comando in ("git", "npm", "pnpm", "yarn") or argumentos[-1:] == ["-m"]
    if not salida and actual and not con_opcion and not (citada and " " in actual) and not propio:
        salida = [dict(s, _peso=s["_peso"] - 200) for s in _hijos(antes, actual, cwd_ruta, shell, archivos=True)]
    return _ordenar(salida, linea, limite)


def _ordenar(salida: list[dict], linea: str, limite: int) -> list[dict]:
    vistas, unicas = set(), []
    for item in sorted(salida, key=lambda s: -s["_peso"]):
        if item["command"] in vistas or item["command"].strip() == linea.strip():
            continue
        vistas.add(item["command"])
        item.pop("_peso", None)
        unicas.append(item)
    return unicas[:limite]


# ── carpetas recientes ──────────────────────────────────────────────────────
def recientes(raiz: str) -> list[str]:
    try:
        datos = json.loads(_DIRS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    lista = datos.get(os.path.normcase(os.path.abspath(raiz)), []) if isinstance(datos, dict) else []
    return [c for c in lista if isinstance(c, str)]


def apuntar_carpeta(raiz: str, carpeta: str) -> None:
    """La shell entró en `carpeta`: la primera de las recientes de ese proyecto."""
    if not raiz or not carpeta or not Path(carpeta).is_dir():
        return
    try:
        datos = json.loads(_DIRS_FILE.read_text(encoding="utf-8"))
        if not isinstance(datos, dict):
            datos = {}
    except (OSError, ValueError):
        datos = {}
    clave = os.path.normcase(os.path.abspath(raiz))
    normal = os.path.abspath(carpeta)
    lista = [normal] + [c for c in datos.get(clave, []) if os.path.normcase(c) != os.path.normcase(normal)]
    datos[clave] = lista[:10]
    try:
        _DIRS_FILE.parent.mkdir(parents=True, exist_ok=True)
        temporal = _DIRS_FILE.with_suffix(".json.tmp")
        temporal.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
        os.replace(temporal, _DIRS_FILE)
    except OSError:
        pass
