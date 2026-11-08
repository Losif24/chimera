"""
publicar.py — publicar Chimera sin pensar en versiones.

    python commands\\publicar.py                    detecta los cambios, elige la versión y publica
    python commands\\publicar.py --simular          sólo enseña lo que haría
    python commands\\publicar.py -m "Mensaje"       con tu mensaje de commit
    python commands\\publicar.py -c "Un cambio" -c "Otro"   los cambios de la versión, sin preguntar
    python commands\\publicar.py --menor | --mayor  fuerza el tipo de salto
    python commands\\publicar.py 2.0.0              fuerza una versión concreta
    python commands\\publicar.py --pruebas-completas  también las pruebas lentas de extremo a extremo
    python commands\\publicar.py --solo-instalador  construir y probar, sin subir nada
    python commands\\publicar.py --sin-escaparate   no tocar capturas ni el README público

Cómo decide, contra la última versión publicada (la release de
`chimera-releases`, o la etiqueta vX.Y.Z más alta si no hay red):

- Sin cambios: no hace nada.
- Cambios sólo fuera del programa (README, pruebas, guiones): sube el código,
  sin instalador ni versión nueva.
- Cambios en el programa: parche (1.0.0 → 1.0.1); menor (1.1.0) si hay
  archivos .py/.qml nuevos o un commit que empieza por «nuevo», «añade» o
  «feat»; mayor sólo con --mayor. Si `__init__.py` ya dice una versión más
  alta que la publicada, usa ésa.

En una terminal pregunta qué cambia (una línea por cambio; Enter directo usa
los automáticos). Esos cambios van a las notas de la release —con el banner, las
capturas y los iconos de `packaging/escaparate/`— y a `cambios.json`, para que
`commands/escaparate.py` pueda rehacer las notas sin perderlos.

Después: pruebas → los tres .exe → arranque de prueba de cada uno → instalador
→ commit y etiqueta (con tu usuario de git) → release pública → comprobación de
que GitHub sirve el instalador con la misma huella. Si algo falla antes del
commit, `__init__.py` vuelve a la versión que tenía.

El escaparate va solo: si cambió algo que se ve (QML, tema, iconos) las capturas
se rehacen antes del commit, y con cada versión nueva —o si cambian las
imágenes, el README o las notas— se sube a chimera-releases
(`commands/escaparate.py`). Si eso falla, la versión ya publicada no se toca.
"""
from __future__ import annotations

import argparse
import codecs
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RELEASES_REPO = "Losif24/chimera-releases"
RAMA = "main"


def _registro_de_apps():
    """`apps.py` leído por su ruta: este script no importa el paquete."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("chimera_apps", ROOT / "apps.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


APPS = _registro_de_apps().APPS
EXES = tuple(app.exe + ".exe" for app in APPS)
ISCC_CANDIDATES = (
    Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe",
    Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
    Path(r"C:\Program Files\Inno Setup 6\ISCC.exe"),
)
VERSION_RE = re.compile(r'__version__\s*=\s*"([^"]+)"')
LIMITE_GITHUB = 95 * 1024 * 1024          # GitHub rechaza archivos de más de 100 MB
#: Banner y capturas, servidos desde el repositorio público (ver `commands/escaparate.py`).
ESCAPARATE = f"https://raw.githubusercontent.com/{RELEASES_REPO}/main/escaparate"
#: De dos en dos, cada fila con imágenes del mismo tamaño (CODE y ANÁLISIS 1600x975,
#: el launcher 1280x680). Los nombres viejos se quedan: las notas publicadas los usan.
CAPTURAS = (("code", "CODE · editor con git, plegado y esquema"),
            ("dividido", "CODE · dos archivos a la vez y selección en columna"),
            ("avisos", "CODE · avisa al escribir si rompes una regla del proyecto"),
            ("historia", "CODE · la historia de cada archivo y qué cambió en cada commit"),
            ("compilar", "CODE · compilar cualquier proyecto y saltar a cada error"),
            ("depurar", "CODE · ejecutar y depurar Python"),
            ("reemplazar", "CODE · buscar y reemplazar en todo el proyecto"),
            ("analisis", "ANÁLISIS · grafo de dependencias"),
            ("capas", "ANÁLISIS · capas del proyecto: en rojo, lo que va contra la arquitectura"),
            ("impacto", "ANÁLISIS · qué se rompe si tocas un archivo"),
            ("launcher", "Launcher"),
            ("novedades", "Launcher · actualizaciones verificadas y vuelta a una versión anterior"),
            ("biblioteca", "Launcher · biblioteca de proyectos"),
            ("proyecto", "Launcher · explorador de proyectos"))
CAMBIOS_JSON = ROOT / "packaging" / "escaparate" / "cambios.json"

#: Lo que va dentro del instalador: si cambia algo de aquí, hay versión nueva.
PROGRAMA = ("chimera.py", "__init__.py", "__main__.py", "entrega_rapida.py", "apps.py", "cli/", "core/", "db/",
            "r/", "render/", "report/", "ui/", "icon/", "resources/", "packaging/chimera.spec",
            "packaging/r_runtime.py", "installer/")

#: Lo que sale en las capturas: si cambia, se rehacen antes del commit.
VISUAL = ("ui/qml/", "render/", "icon/", "ui/highlighter.py", "ui/iconprovider.py",
          "packaging/escaparate/capturas.py", "packaging/identidad/")
#: Lo que cambia el README o las notas públicas (y, con ellas, todas las releases).
ESCAPARATE_TEXTO = ("commands/escaparate.py", "commands/publicar.py", "packaging/escaparate/cambios.json")

#: Para las notas y el mensaje: la primera coincidencia gana (lo concreto antes).
AREAS = (
    ("el launcher", ("ui/qml/LauncherApp.qml", "ui/launcher_bridge.py", "ui/updater.py",
                     "ui/archivos_proyecto.py")),
    ("CODE", ("ui/qml/CodeApp.qml", "ui/qml/components/CodeEditor.qml", "ui/qml/components/EditorPane.qml",
              "ui/qml/components/Terminal", "ui/terminal", "ui/highlighter.py",
              "ui/qml/components/Minimap.qml", "ui/qml/components/ReferencesPanel.qml",
              "ui/qml/components/AtajosDialog.qml", "ui/atajos.py")),
    ("DB", ("ui/qml/DbApp.qml", "ui/qml/components/Db", "ui/db_", "db/")),
    ("R", ("ui/qml/RApp.qml", "ui/qml/r/", "ui/r_", "r/", "packaging/r_runtime.py")),
    ("la comunicación entre apps", ("ui/app.py", "ui/ipc.py", "entrega_rapida.py", "apps.py", "ui/logs.py",
                                    "ui/pantallas.py", "ui/bridge.py",
                                    "ui/iconprovider.py", "ui/qml/shaders/")),
    ("ANÁLISIS", ("ui/qml/Main.qml", "ui/qml/components/", "ui/graphitem.py", "render/", "report/",
                  "core/analysis/")),
    ("el indexado de proyectos", ("core/",)),
    ("la línea de órdenes", ("cli/", "chimera.py", "__main__.py")),
    ("la identidad visual", ("icon/", "resources/", "packaging/identidad/")),
    ("el escaparate de GitHub", ("packaging/escaparate/",)),
    ("el instalador", ("installer/", "packaging/chimera.spec")),
    ("las pruebas", ("pruebas/",)),
    ("la publicación", ("commands/",)),
    ("la documentación", (".md",)),
)


# ── salida ──────────────────────────────────────────────────────────────────
def paso(texto: str) -> None:
    print(f"\n\033[1;36m▶ {texto}\033[0m", flush=True)


def aviso(texto: str) -> None:
    print(f"\033[33m  ! {texto}\033[0m", flush=True)


class Fallo(Exception):
    pass


def falla(texto: str) -> None:
    raise Fallo(texto)


def correr(args: list[str], *, cwd: Path = ROOT, env: dict | None = None, capturar: bool = False,
           timeout: int | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(args, cwd=cwd, env=env, text=True, encoding="utf-8", errors="replace",
                          capture_output=capturar, timeout=timeout)


def git(*args: str, capturar: bool = True) -> subprocess.CompletedProcess:
    return correr(["git", *args], capturar=capturar)


# ── versiones ───────────────────────────────────────────────────────────────
def numeros(version: str) -> tuple[int, int, int]:
    partes = [int(n) for n in re.findall(r"\d+", version or "")[:3]] + [0, 0, 0]
    return partes[0], partes[1], partes[2]


def siguiente(version: str, salto: str = "parche") -> str:
    mayor, menor, parche = numeros(version)
    if salto == "mayor":
        return f"{mayor + 1}.0.0"
    if salto == "menor":
        return f"{mayor}.{menor + 1}.0"
    return f"{mayor}.{menor}.{parche + 1}"


def version_actual() -> str:
    return VERSION_RE.search((ROOT / "__init__.py").read_text(encoding="utf-8")).group(1)


def escribir_version(version: str) -> None:
    archivo = ROOT / "__init__.py"
    texto = archivo.read_text(encoding="utf-8")
    archivo.write_text(VERSION_RE.sub(f'__version__ = "{version}"', texto, count=1), encoding="utf-8", newline="\n")


# ── qué ha cambiado ─────────────────────────────────────────────────────────
def es_programa(ruta: str) -> bool:
    return any(ruta == p or (p.endswith("/") and ruta.startswith(p)) for p in PROGRAMA)


def area_de(ruta: str) -> str:
    for nombre, patrones in AREAS:
        for patron in patrones:
            if ruta.startswith(patron) or (patron.startswith(".") and ruta.endswith(patron)):
                return nombre
    return "otros archivos"


def areas(rutas) -> list[str]:
    orden = [nombre for nombre, _ in AREAS] + ["otros archivos"]
    vistas = {area_de(r) for r in rutas if r != "__init__.py"}
    return [a for a in orden if a in vistas]


def decidir(publicada: str | None, local: str, archivos, nuevos, commits,
            forzada: str | None = None, salto: str | None = None) -> dict:
    """La decisión, sin tocar git ni la red (para poder probarla)."""
    programa = sorted(a for a in archivos if es_programa(a))
    if forzada:
        return {"accion": "publicar", "version": forzada, "motivo": "versión indicada a mano"}
    if publicada is None:
        return {"accion": "publicar", "version": local, "motivo": "no hay ninguna versión publicada todavía"}
    if numeros(local) > numeros(publicada):
        return {"accion": "publicar", "version": local,
                "motivo": f"__init__.py ya dice {local} y la última publicada es {publicada}"}
    if not archivos:
        return {"accion": "nada", "version": publicada, "motivo": f"nada ha cambiado desde {publicada}"}
    if not programa:
        return {"accion": "codigo", "version": publicada,
                "motivo": "los cambios no tocan el programa: se sube el código sin versión nueva"}
    if salto is None:
        codigo_nuevo = [n for n in nuevos if es_programa(n) and n.endswith((".py", ".qml"))]
        commit_nuevo = [c for c in commits if re.match(r"(?i)\s*(nuev|añad|agreg|feat)", c)]
        if codigo_nuevo or commit_nuevo:
            salto = "menor"
            razon = f"archivos nuevos del programa ({', '.join(codigo_nuevo[:3])})" if codigo_nuevo \
                else f"commit de función nueva («{commit_nuevo[0]}»)"
        else:
            salto = "parche"
            razon = f"{len(programa)} archivo(s) del programa modificados"
    else:
        razon = f"salto {salto} pedido a mano"
    return {"accion": "publicar", "version": siguiente(publicada, salto), "motivo": razon, "salto": salto}


def plan_escaparate(archivos, accion: str) -> dict:
    """Qué hacer con el escaparate de GitHub, sin tocar nada (para probarlo)."""
    visual = any(a.startswith(VISUAL) for a in archivos)
    texto = any(a in ESCAPARATE_TEXTO for a in archivos)
    imagenes = any(a.startswith("packaging/escaparate/") for a in archivos)
    return {"capturas": visual,
            "subir": accion == "publicar" or visual or texto or imagenes,
            "notas": texto}


def ultima_publicada() -> tuple[str | None, str]:
    r = correr(["gh", "api", f"repos/{RELEASES_REPO}/releases/latest", "--jq", ".tag_name"], capturar=True)
    if r.returncode == 0 and r.stdout.strip():
        return r.stdout.strip().lstrip("vV"), "release pública"
    etiquetas = git("tag", "--list", "v*", "--sort=-v:refname").stdout.split()
    if etiquetas:
        return etiquetas[0].lstrip("vV"), "etiqueta local (sin respuesta de GitHub)"
    return None, "nada publicado"


def cambios_desde(version: str | None) -> tuple[set[str], set[str], list[str]]:
    """Archivos cambiados, archivos nuevos y commits desde `vversion`,
    sumando lo que aún está sin commitear."""
    archivos: set[str] = set()
    nuevos: set[str] = set()
    commits: list[str] = []
    etiqueta = f"v{version}" if version else ""
    if etiqueta and git("rev-parse", "-q", "--verify", f"refs/tags/{etiqueta}").returncode == 0:
        for linea in git("diff", "--name-status", f"{etiqueta}..HEAD").stdout.splitlines():
            estado, _, ruta = linea.partition("\t")
            ruta = ruta.split("\t")[-1]
            archivos.add(ruta)
            if estado.startswith("A"):
                nuevos.add(ruta)
        commits = [c for c in git("log", f"{etiqueta}..HEAD", "--pretty=%s").stdout.splitlines() if c]
    elif not etiqueta:
        archivos |= set(git("ls-files").stdout.splitlines())
    salida = git("status", "--porcelain=v1", "-z", "-uall").stdout
    trozos = salida.split("\0")
    i = 0
    while i < len(trozos):
        entrada = trozos[i]
        i += 1
        if len(entrada) < 4:
            continue
        estado, ruta = entrada[:2], entrada[3:]
        if estado[0] in "RC":
            i += 1                                     # la ruta antigua del renombrado
        archivos.add(ruta)
        if "?" in estado or "A" in estado:
            nuevos.add(ruta)
    return archivos, nuevos, commits


def mensaje_automatico(plan: dict, archivos) -> str:
    # En una versión nombra sólo lo del programa; más de tres zonas, «y más».
    del_programa = [a for a in archivos if es_programa(a)]
    lista = areas(del_programa if plan["accion"] == "publicar" and del_programa else archivos)
    if len(lista) > 3:
        lista = lista[:3] + ["más"]
    texto = ", ".join(lista[:-1]) + (" y " if len(lista) > 1 else "") + lista[-1] if lista else "ajustes"
    if plan["accion"] == "codigo":
        return f"Actualiza {texto}"
    return f"Chimera {plan['version']}: cambios en {texto}"


#: Lo que no le interesa a quien descarga el instalador.
_INTERNAS = ("las pruebas", "la publicación", "la documentación", "el escaparate de GitHub")


def insignias(version: str | None = None) -> str:
    etiquetas = []
    if version:
        etiquetas.append(f'<img src="https://img.shields.io/badge/versi%C3%B3n-{version}-C9A45C?style=for-the-badge" '
                         f'alt="versión {version}">')
    etiquetas += [
        '<img src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D6?style=for-the-badge&logo=windows&logoColor=white" alt="Windows 10 y 11">',
        '<img src="https://img.shields.io/badge/Python-3.13-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python">',
        '<img src="https://img.shields.io/badge/QML-Qt%206-41CD52?style=for-the-badge&logo=qt&logoColor=white" alt="QML y Qt 6">',
    ]
    return '<p align="center">\n  ' + "\n  ".join(etiquetas) + "\n</p>"


def galeria(base: str = ESCAPARATE) -> str:
    filas = []
    for i in range(0, len(CAPTURAS), 2):
        celdas = "".join(
            f'\n    <td width="50%"><img src="{base}/{nombre}.png" alt="{titulo}">'
            f'<p align="center"><sub><b>{titulo}</b></sub></p></td>'
            for nombre, titulo in CAPTURAS[i:i + 2])
        filas.append(f"  <tr>{celdas}\n  </tr>")
    return "<table>\n" + "\n".join(filas) + "\n</table>"


def notas_release(version: str, cambios: list[str], archivos=(), commits=(),
                  instalador: str | None = None, sha256: str | None = None) -> str:
    """Las notas de la release: banner, insignias, cambios, capturas e instalación.
    Sin cambios escritos a mano se nombran las zonas tocadas del programa."""
    if not cambios:
        cambios = [f"Mejoras en {a}" for a in areas(archivos) if a not in _INTERNAS]
        cambios += [c for c in commits if not re.match(r"(Chimera \d|Actualiza )", c)]
    instalador = instalador or f"ChimeraSetup-{version}.exe"
    partes = [
        f'<p align="center"><img src="{ESCAPARATE}/banner.png" alt="Chimera" width="100%"></p>',
        "", insignias(version), "",
        "## Cambios", "", *[f"- {c}" for c in (cambios or ["Correcciones y mejoras menores"])], "",
        "## Visualización", "", galeria(), "",
        "## Instalación", "",
        f"1. Descarga **`{instalador}`** desde la sección *Assets*, al final de esta página.",
        "2. Ejecuta el instalador. Se instala para tu usuario y no requiere permisos de administrador. "
        "Trae todo lo necesario, R incluido: no hay que instalar nada más.",
        "3. Si ya tienes Chimera, no necesitas descargar nada: el launcher te avisará y se actualizará.", "",
        "El otro archivo (`ChimeraUpdate-…`) es la actualización ligera, sin R, que baja el launcher "
        "cuando R no ha cambiado.", "",
        "Una vez instalado, puedes abrirlo desde <kbd>Win</kbd> + <kbd>R</kbd> o desde cualquier terminal "
        "con `ch`, `ch-code .`, `ch-an .`, `ch-db`, `ch-r .` o `ch-t .`.", "",
    ]
    if sha256:
        partes += ["<details>", "<summary>Verificar la integridad del instalador (SHA-256)</summary>", "",
                   f"`{sha256}`", "</details>", ""]
    partes += ['<p align="center"><sub>Desarrollado con</sub><br>'
               '<img src="https://skillicons.dev/icons?i=py,qt,windows" alt="Python, Qt/QML y Windows"></p>']
    return "\n".join(partes)


def _hay_texto_pegado(espera: float = 0.12) -> bool:
    """Si queda texto esperando en la consola: lo que sigue de un pegado.

    Al pegar, todas las líneas llegan de golpe a la cola de teclado; una línea
    vacía escrita A MANO no deja nada detrás."""
    try:
        import msvcrt
    except ImportError:
        import select
        try:
            return bool(select.select([sys.stdin], [], [], espera)[0])
        except (OSError, ValueError):
            return False
    limite = time.monotonic() + espera
    while time.monotonic() < limite:
        if msvcrt.kbhit():
            return True
        time.sleep(0.01)
    return bool(msvcrt.kbhit())


_VIÑETA = re.compile(r"^\s*(?:[-•*·–—>]+|\d+[.)])\s*")


#: Al copiar texto con formato, un título y su párrafo llegan sin salto entre
#: medias: «…ya no salen.Bloques plegados», «Desfases corregidosLínea activa: …».
_PUNTO_PEGADO = re.compile(r"(\S*?[a-záéíóúñü0-9)»”\"'])([.!?…]+)(?=[A-ZÁÉÍÓÚÑ¿¡][a-záéíóúñü]*[\s:,;])")
_TITULO_PEGADO = re.compile(r"^([A-ZÁÉÍÓÚÑ¿¡][^\s.!?:]*(?:\s+[^\s.!?:]+){0,4}\s+[a-záéíóúñü]{4,})"
                            r"(?=[A-ZÁÉÍÓÚÑ][a-záéíóúñü]{2,}[\s:,])")


def separar_pegadas(texto: str) -> list[str]:
    """Las frases de `texto`, separadas donde el copiado se comió el salto.

    Un punto seguido de mayúscula sin espacio parte («salen.Bloques»), salvo en
    identificadores («QtQuick.Controls», «1.5.0»). Un título de dos a seis
    palabras pegado a la frase siguiente, sólo al principio de la línea."""
    trozos: list[str] = []
    titulo = _TITULO_PEGADO.match(texto)
    if titulo:
        trozos.append(titulo.group(1))
        texto = texto[titulo.end():]
    inicio = 0
    for m in _PUNTO_PEGADO.finditer(texto):
        palabra = re.sub(r"^\W+", "", m.group(1))
        if re.search(r"[A-ZÁÉÍÓÚÑ]", palabra[1:]):
            continue                                   # QtQuick.Controls: un nombre, no dos frases
        trozos.append(texto[inicio:m.end(2)])
        inicio = m.end(2)
    trozos.append(texto[inicio:])
    return [s.strip() for s in trozos if s.strip()]


def normalizar_cambios(cambios) -> list[str]:
    """Cada cambio en su renglón, con la primera letra en mayúscula."""
    salida = []
    for cambio in cambios:
        for frase in separar_pegadas(str(cambio).strip()):
            salida.append(frase[0].upper() + frase[1:])
    return salida


def pedir_cambios(leer=input, mostrar=print, hay_mas=None) -> list[str]:
    """Los cambios escritos o PEGADOS en la terminal, uno por línea.

    Se termina con Enter en una línea vacía. Las líneas vacías de un texto
    pegado (párrafos, listas separadas) no cortan: antes cortaban en la primera
    y el resto del texto se colaba en lo que viniera después."""
    hay_mas = hay_mas or _hay_texto_pegado
    mostrar("\n  \033[1mCambios de esta versión\033[0m: escríbelos o pégalos (uno por línea, puede ser mucho texto).")
    mostrar("  Enter en una línea vacía para terminar · Enter directo: se usan los cambios automáticos.")
    cambios: list[str] = []
    pegando = False
    while True:
        try:
            linea = leer("" if pegando else "  • ")
        except EOFError:
            break
        limpia = re.sub(r"\*\*|__|`", "", _VIÑETA.sub("", linea)).strip()     # sin viñetas ni negritas de Markdown
        pegando = hay_mas()
        if not limpia:
            if pegando:
                continue                       # un hueco dentro de lo pegado
            break
        cambios.extend(normalizar_cambios([limpia]))
    if cambios:
        mostrar(f"  ✓ {len(cambios)} cambio{'s' if len(cambios) != 1 else ''} anotado{'s' if len(cambios) != 1 else ''}:")
        for cambio in cambios:                         # a la vista: si algo se partió mal, Ctrl+C
            mostrar(f"    - {cambio}")
    return cambios


def mensaje_con_cambios(plan: dict, cambios: list[str]) -> str:
    primero = cambios[0].rstrip(".")
    resto = f" (y {len(cambios) - 1} cambio{'s' if len(cambios) > 2 else ''} más)" if len(cambios) > 1 else ""
    if plan["accion"] == "codigo":
        return primero + resto
    return f"Chimera {plan['version']}: {primero[0].lower() + primero[1:]}{resto}"


def guardar_cambios(version: str, cambios: list[str]) -> None:
    try:
        datos = json.loads(CAMBIOS_JSON.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        datos = {}
    datos[version] = cambios
    CAMBIOS_JSON.parent.mkdir(parents=True, exist_ok=True)
    CAMBIOS_JSON.write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


# ── comprobaciones previas ──────────────────────────────────────────────────
def iscc() -> Path:
    for candidato in ISCC_CANDIDATES:
        if candidato.is_file():
            return candidato
    encontrado = shutil.which("ISCC")
    if encontrado:
        return Path(encontrado)
    falla("No encuentro Inno Setup 6 (ISCC.exe). Instálalo desde https://jrsoftware.org/isdl.php")


def exes_abiertos() -> list[str]:
    """Los .exe de dist\\Chimera que están corriendo: PyInstaller no puede
    borrar la carpeta con ellos abiertos y el empaquetado se cae a medias."""
    if sys.platform != "win32":
        return []
    dist = str(ROOT / "dist" / "Chimera").lower()
    r = correr(["powershell", "-NoProfile", "-Command",
                "Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath } | "
                "ForEach-Object { $_.ExecutablePath }"], capturar=True, timeout=60)
    return sorted({Path(p).name for p in r.stdout.splitlines() if p.strip().lower().startswith(dist)})


def previas(subir: bool) -> None:
    paso("Comprobaciones previas")
    iscc()
    abiertos = exes_abiertos()
    if abiertos:
        falla(f"Cierra {', '.join(abiertos)} (de dist\\Chimera): con ellos abiertos no se puede empaquetar.")
    if not subir:
        return
    if git("rev-parse", "--is-inside-work-tree").returncode:
        falla("Esta carpeta no es un repositorio git.")
    if not git("remote", "get-url", "origin").stdout.strip():
        falla("El repositorio no tiene remoto «origin».")
    rama = git("branch", "--show-current").stdout.strip()
    if rama != RAMA:
        falla(f"Estás en la rama «{rama}»; se publica desde «{RAMA}».")
    if correr(["gh", "auth", "status"], capturar=True).returncode:
        falla("gh no tiene sesión: ejecuta `gh auth login`.")
    git("fetch", "-q", "origin", "--tags")
    detras = git("rev-list", "--count", f"HEAD..origin/{RAMA}").stdout.strip()
    if detras and detras != "0":
        falla(f"GitHub tiene {detras} commit(s) que aquí no están: haz `git pull` antes de publicar.")
    grandes = [p for p in ROOT.rglob("*") if p.is_file() and p.stat().st_size > LIMITE_GITHUB
               and git("check-ignore", "-q", str(p)).returncode != 0 and ".git" not in p.parts]
    if grandes:
        falla("Estos archivos pasan del límite de GitHub y no están ignorados:\n  "
              + "\n  ".join(str(p.relative_to(ROOT)) for p in grandes))
    print("  ✓ Inno Setup, rama, remoto, sesión de gh y tamaños en orden")


# ── pasos ───────────────────────────────────────────────────────────────────
#: «FAIL: test_x (chimera.pruebas.modulo.Clase.test_x)»: el nombre que acepta `unittest`.
_FALLIDA = re.compile(r"^(?:FAIL|ERROR): \S+ \(([\w.]+)\)", re.M)


def fallidas(salida: str) -> list[str]:
    return list(dict.fromkeys(_FALLIDA.findall(salida)))


def _correr_mostrando(args: list[str], cwd: Path, env: dict | None = None) -> tuple[int, str]:
    """Como `correr`, pero además de enseñar la salida al momento (los puntos también) la devuelve."""
    p = subprocess.Popen(args, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    leer = codecs.getincrementaldecoder("utf-8")(errors="replace")
    trozos = []
    while trozo := p.stdout.read1(4096):
        texto = leer.decode(trozo)
        trozos.append(texto)
        sys.stdout.write(texto)
        sys.stdout.flush()
    return p.wait(), "".join(trozos)


def pruebas(completas: bool = False) -> None:
    """Por defecto, las rápidas: sin las de extremo a extremo (R de verdad, launcher con
    reserva, GPU, PowerShell 7), que dependen de la RAM libre y de lo que corra en el equipo.
    Los .exe se arrancan igual después (`probar_exes`). `--pruebas-completas` las corre todas."""
    paso("Pruebas" if completas else "Pruebas (rápidas)")
    env = dict(os.environ) if completas else {**os.environ, "CHIMERA_PRUEBAS_RAPIDAS": "1"}
    codigo, salida = _correr_mostrando(
        [sys.executable, "-m", "unittest", "discover", "-s", f"{ROOT.name}/pruebas", "-t", "."], ROOT.parent, env)
    if not codigo:
        return
    # Las de ventanas miden tiempos: con el equipo cargado alguna se pasa. Se repite cada una sola,
    # una vez; si vuelve a fallar, es de verdad.
    nombres = fallidas(salida)
    if not nombres:
        falla("Las pruebas fallan: no se publica nada.")
    aviso(f"{len(nombres)} prueba(s) fallaron: se repite cada una sola, por si fue la carga del equipo.")
    for nombre in nombres:
        print(f"  · {nombre}", flush=True)
        if correr([sys.executable, "-m", "unittest", nombre], cwd=ROOT.parent, env=env).returncode:
            falla(f"«{nombre}» falla también sola: no se publica nada.")
    aviso("Solas pasan todas: era la carga del equipo. Se sigue.")


def empaquetar() -> None:
    paso("Montando el runtime de Chimera (lanzadores + Python oficial)")
    r = correr([sys.executable, "-m", "PyInstaller", "packaging/chimera.spec", "--noconfirm",
                "--distpath", "dist", "--workpath", "build"], capturar=True)
    if r.returncode:
        print(r.stdout[-3000:], r.stderr[-3000:])
        falla("El empaquetado falló.")
    for exe in EXES:
        if not (ROOT / "dist" / "Chimera" / exe).is_file():
            falla(f"Falta dist\\Chimera\\{exe}")
    if not (ROOT / "dist" / "Chimera" / "runtime" / "pythonw.exe").is_file():
        falla("Falta dist\\Chimera\\runtime\\pythonw.exe: el runtime de Python no se montó.")
    print("  ✓ dist\\Chimera")


def probar_exes() -> None:
    """Cada .exe abre su ventana sin pantalla, espera y sale: código 0 y un
    registro sin errores de QML ni excepciones."""
    paso("Arrancando cada .exe de prueba")
    malas = ("TypeError", "ReferenceError", "is not a type", "excepción", "No se ha podido cargar",
             "module \"", "Cannot assign")
    for exe, rol in ((app.exe + ".exe", app.rol) for app in APPS):
        home = Path(tempfile.mkdtemp(prefix="chimera_publicar_"))
        env = {**os.environ, "CHIMERA_HOME": str(home), "QT_QPA_PLATFORM": "offscreen",
               "CHIMERA_SMOKE_MS": "4000", "CHIMERA_SIN_RED": "1", "CHIMERA_SIN_RESERVA": "1",
               "CHIMERA_SIN_CONSOLA": "1",
               # dist\Chimera no lleva R (lo copia el instalador): ChimeraR.exe arranca con el de build.
               "CHIMERA_R": str(ROOT / "build" / "r_runtime" / "R"),
               "QT_QPA_FONTDIR": os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")}
        # «gui» explícito: desde una consola y sin argumentos, Chimera.exe
        # enseña la ayuda y sale con 0 sin abrir nada (prueba en falso).
        args = [str(ROOT / "dist" / "Chimera" / exe)] + (["gui"] if rol == "launcher" else [])
        try:
            # Sin consola que heredar: lo que cuente Qt va a su registro (que se
            # revisa abajo) y no ensucia esta salida.
            r = subprocess.run(args, cwd=ROOT, env=env, capture_output=True, timeout=120,
                               creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
        except subprocess.TimeoutExpired:
            falla(f"{exe} no terminó en 2 minutos.")
        registro = home / "logs" / f"{rol}.log"
        if not registro.is_file():
            falla(f"{exe} no llegó a abrir su ventana (no hay {registro.name}).")
        logs = registro.read_text(encoding="utf-8", errors="replace")
        errores = [linea for linea in logs.splitlines() if any(m in linea for m in malas)]
        if r.returncode != 0 or errores:
            falla(f"{exe} salió con {r.returncode}.\n" + "\n".join(errores[:15]))
        print(f"  ✓ {exe}")
        shutil.rmtree(home, ignore_errors=True)


def _r_runtime():
    """`packaging/r_runtime.py` leído por su ruta, como `apps.py`."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("chimera_r_runtime", ROOT / "packaging" / "r_runtime.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def runtime_r() -> None:
    """El R que va dentro (ver `packaging/r_runtime.py`): la primera vez lo baja de CRAN."""
    paso("R para Chimera R")
    _r_runtime().preparar()


def instalador(version: str) -> list[Path]:
    """El completo (con R) y la actualización ligera (sin R, para quien ya tiene ese R)."""
    paso("Instaladores (Inno Setup)")
    salidas = []
    for con_r, nombre in (("1", f"ChimeraSetup-{version}.exe"),
                          ("0", f"ChimeraUpdate-{version}_R-{_r_runtime().ID}.exe")):
        r = correr([str(iscc()), f"/DMyAppVersion={version}", f"/DConR={con_r}", "/Qp",
                    str(ROOT / "installer" / "chimera.iss")], capturar=True)
        salida = ROOT / "dist" / "installer" / nombre
        if r.returncode or not salida.is_file():
            print(r.stdout[-2000:], r.stderr[-2000:])
            falla(f"Inno Setup no generó {nombre}.")
        print(f"  ✓ {salida.name}  ({salida.stat().st_size / 1_048_576:.1f} MB)")
        salidas.append(salida)
    return salidas


def commit(mensaje: str, cuerpo: str = "") -> bool:
    git("add", "-A")
    if git("diff", "--cached", "--quiet").returncode == 0:
        return False
    if git("commit", "-q", "-m", mensaje, *(["-m", cuerpo] if cuerpo else [])).returncode:
        falla("git commit falló.")
    return True


def subir_codigo(version: str | None) -> None:
    if git("push", "-q", "origin", RAMA, capturar=False).returncode:
        falla("git push falló.")
    if version:
        etiqueta = f"v{version}"
        if not git("tag", "--list", etiqueta).stdout.strip():
            git("tag", "-a", etiqueta, "-m", f"Chimera {version}")
        if git("push", "-q", "origin", etiqueta, capturar=False).returncode:
            falla(f"No se pudo subir la etiqueta {etiqueta}.")


def huella(ruta: Path) -> str:
    digest = hashlib.sha256()
    with ruta.open("rb") as fh:
        for trozo in iter(lambda: fh.read(1 << 20), b""):
            digest.update(trozo)
    return digest.hexdigest()


def release(version: str, instaladores: list[Path], notas: str, borrador: bool) -> None:
    paso(f"Release pública en {RELEASES_REPO}")
    if correr(["gh", "repo", "view", RELEASES_REPO], capturar=True).returncode:
        r = correr(["gh", "repo", "create", RELEASES_REPO, "--public", "--add-readme",
                    "--description", "Instaladores de Chimera (launcher, CODE, ANÁLISIS, DB y R)"], capturar=True)
        if r.returncode:
            falla("No se pudo crear el repositorio de releases:\n" + r.stderr)
        print(f"  ✓ creado {RELEASES_REPO}")
    etiqueta = f"v{version}"
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as fh:
        fh.write(notas)
        archivo_notas = fh.name
    try:
        archivos = [str(i) for i in instaladores]
        if correr(["gh", "release", "view", etiqueta, "--repo", RELEASES_REPO], capturar=True).returncode == 0:
            r = correr(["gh", "release", "upload", etiqueta, *archivos, "--clobber", "--repo", RELEASES_REPO],
                       capturar=True)
        else:
            args = ["gh", "release", "create", etiqueta, *archivos, "--repo", RELEASES_REPO,
                    "--title", f"Chimera {version}", "--notes-file", archivo_notas]
            args += ["--draft"] if borrador else ["--latest"]
            r = correr(args, capturar=True)
    finally:
        os.unlink(archivo_notas)
    if r.returncode:
        falla("gh release falló:\n" + r.stderr)
    if borrador:
        print("  ✓ borrador creado (no lo verán los launchers hasta publicarlo)")
        return
    info = correr(["gh", "api", f"repos/{RELEASES_REPO}/releases/latest"], capturar=True)
    datos = json.loads(info.stdout or "{}")
    if datos.get("tag_name") != etiqueta:
        falla(f"La API no enseña {etiqueta} como última versión.")
    for instalador_ in instaladores:
        asset = next((a for a in datos.get("assets", []) if a.get("name") == instalador_.name), None)
        if asset is None:
            falla(f"La release {etiqueta} no enseña {instalador_.name}.")
        if asset.get("digest") and asset["digest"] != "sha256:" + huella(instalador_):
            falla(f"La huella que publica GitHub de {instalador_.name} no coincide con la local.")
    print(f"  ✓ https://github.com/{RELEASES_REPO}/releases/tag/{etiqueta}  (huellas verificadas)")


def generar_capturas() -> None:
    paso("Capturas del escaparate (sin pantalla, con proyectos de ejemplo)")
    r = correr([sys.executable, str(ROOT / "packaging" / "escaparate" / "capturas.py")], timeout=900)
    if r.returncode:
        aviso("Las capturas fallaron: se sigue con las que había.")


def actualizar_escaparate(notas: bool) -> None:
    paso(f"Escaparate de {RELEASES_REPO}")
    args = [sys.executable, str(ROOT / "commands" / "escaparate.py")] + (["--notas"] if notas else [])
    if correr(args, timeout=900).returncode:
        aviso("No se pudo actualizar el escaparate; se reintenta con: python commands/escaparate.py")


# ── el guion ────────────────────────────────────────────────────────────────
def construir(version: str, con_pruebas: bool, completas: bool = False) -> list[Path]:
    """Los dos instaladores: el completo primero (es el de las notas y el de instalar)."""
    if con_pruebas:
        pruebas(completas)
    runtime_r()
    empaquetar()
    probar_exes()
    return instalador(version)


def main() -> int:
    parser = argparse.ArgumentParser(description="Publica Chimera: detecta los cambios y elige la versión.")
    parser.add_argument("version", nargs="?", help="fuerza una versión x.y.z")
    parser.add_argument("-m", "--mensaje", help="mensaje del commit (por defecto se escribe solo)")
    parser.add_argument("--notas-archivo", help="archivo .md con las notas de la release")
    parser.add_argument("-c", "--cambio", action="append", default=[],
                        help="un cambio de esta versión (se puede repetir); así no pregunta")
    parser.add_argument("--sin-preguntar", action="store_true", help="no preguntar los cambios en la terminal")
    salto = parser.add_mutually_exclusive_group()
    salto.add_argument("--parche", dest="salto", action="store_const", const="parche", help="fuerza x.y.Z+1")
    salto.add_argument("--menor", dest="salto", action="store_const", const="menor", help="fuerza x.Y+1.0")
    salto.add_argument("--mayor", dest="salto", action="store_const", const="mayor", help="fuerza X+1.0.0")
    parser.add_argument("--simular", action="store_true", help="enseña lo que haría, sin tocar nada")
    parser.add_argument("--sin-pruebas", action="store_true", help="no correr las pruebas")
    parser.add_argument("--pruebas-completas", action="store_true",
                        help="también las de extremo a extremo (más lentas; por defecto, las rápidas)")
    parser.add_argument("--solo-instalador", action="store_true", help="construir y probar sin subir nada")
    parser.add_argument("--borrador", action="store_true", help="la release queda como borrador")
    parser.add_argument("--sin-escaparate", action="store_true",
                        help="no rehacer capturas ni subir el README y las imágenes públicas")
    opciones = parser.parse_args()

    local = version_actual()
    forzada = opciones.version.lstrip("vV") if opciones.version else None
    if forzada and not re.fullmatch(r"\d+\.\d+\.\d+", forzada):
        falla(f"Versión no válida: {forzada} (usa x.y.z)")

    if opciones.solo_instalador:
        version = forzada or local
        if not opciones.simular:
            previas(subir=False)
            respaldo = (ROOT / "__init__.py").read_text(encoding="utf-8")
            if version != local:
                escribir_version(version)
            try:
                instaladores = construir(version, not opciones.sin_pruebas, opciones.pruebas_completas)
            finally:
                (ROOT / "__init__.py").write_text(respaldo, encoding="utf-8", newline="\n")
            print("\nListo (sin subir): " + ", ".join(str(i) for i in instaladores))
        return 0

    # Las etiquetas de GitHub primero: sin la de la última versión no se
    # puede saber qué commits vinieron después.
    git("fetch", "-q", "origin", "--tags")
    publicada, fuente = ultima_publicada()
    archivos, nuevos, commits = cambios_desde(publicada)
    plan = decidir(publicada, local, archivos, nuevos, commits, forzada, opciones.salto)
    cambios = normalizar_cambios(c for c in opciones.cambio if c.strip())
    escaparate = plan_escaparate(archivos, plan["accion"])
    if opciones.sin_escaparate:
        escaparate = {"capturas": False, "subir": False, "notas": False}
    mensaje = opciones.mensaje or (mensaje_con_cambios(plan, cambios) if cambios else mensaje_automatico(plan, archivos))

    paso("Qué hay que publicar")
    print(f"  Publicada: {publicada or '—'} ({fuente})  ·  en __init__.py: {local}")
    print(f"  Cambios:   {len(archivos)} archivo(s), {len(commits)} commit(s) desde entonces")
    for area in areas(archivos):
        print(f"             · {area}")
    print(f"  Decisión:  {plan['motivo']}")
    if plan["accion"] != "nada" and escaparate["subir"]:
        print("  Escaparate: " + ("capturas nuevas, " if escaparate["capturas"] else "")
              + "README e imágenes" + (" y notas de todas las releases" if escaparate["notas"] else ""))
    if plan["accion"] == "nada":
        print("\n\033[1;32m✓ Todo está publicado. Nada que hacer.\033[0m")
        return 0
    if plan["accion"] == "codigo":
        print(f"  Commit:    {mensaje}")
    else:
        print(f"  Versión:   {publicada or '—'} → \033[1m{plan['version']}\033[0m")
        print(f"  Commit:    {mensaje}")
    if opciones.simular:
        print("\n(simulación: no se ha tocado nada)")
        return 0
    if (not cambios and not opciones.sin_preguntar and not opciones.notas_archivo
            and sys.stdin is not None and sys.stdin.isatty()):
        cambios = pedir_cambios()
        if cambios and not opciones.mensaje:
            mensaje = mensaje_con_cambios(plan, cambios)
            print(f"  Commit:    {mensaje}")
    cuerpo = "\n".join(f"- {c}" for c in cambios) if len(cambios) > 1 else ""

    if plan["accion"] == "codigo":
        if escaparate["capturas"]:
            generar_capturas()
        paso("Subiendo el código")
        if commit(mensaje, cuerpo):
            print(f"  ✓ commit: {mensaje}")
        subir_codigo(None)
        if escaparate["subir"]:
            actualizar_escaparate(escaparate["notas"])
        print(f"\n\033[1;32m✓ Código subido (sin versión nueva: sigue la {publicada}).\033[0m")
        return 0

    version = plan["version"]
    previas(subir=True)
    respaldo = (ROOT / "__init__.py").read_text(encoding="utf-8")
    escribir_version(version)
    try:
        instaladores = construir(version, not opciones.sin_pruebas, opciones.pruebas_completas)
    except BaseException:
        (ROOT / "__init__.py").write_text(respaldo, encoding="utf-8", newline="\n")
        aviso(f"__init__.py vuelve a {local}: no se ha subido nada.")
        raise

    if opciones.notas_archivo:
        notas = Path(opciones.notas_archivo).read_text(encoding="utf-8")
    else:
        notas = notas_release(version, cambios, archivos, commits, instaladores[0].name, huella(instaladores[0]))
    if cambios:
        guardar_cambios(version, cambios)
    if escaparate["capturas"]:
        generar_capturas()                             # antes del commit: las imágenes van con él
    paso("Commit, etiqueta y subida del código")
    if commit(mensaje, cuerpo):
        print(f"  ✓ commit: {mensaje}")
    subir_codigo(version)
    print(f"  ✓ {RAMA} y v{version} en GitHub")
    release(version, instaladores, notas, opciones.borrador)
    if escaparate["subir"] and not opciones.borrador:
        actualizar_escaparate(escaparate["notas"])
    print(f"\n\033[1;32m✓ Chimera {version} publicada.\033[0m")
    return 0


if __name__ == "__main__":
    if sys.platform == "win32":
        os.system("")  # colores ANSI en la consola clásica
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        sys.exit(main())
    except Fallo as error:
        print(f"\n\033[1;31m✗ {error}\033[0m", flush=True)
        sys.exit(1)
