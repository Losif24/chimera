"""
r_runtime.py — el R que va dentro de Chimera (Chimera R).

Nadie tiene que instalar R: va en el instalador, en `{app}\\r`. Esto lo prepara
una vez por versión: baja el instalador oficial de CRAN (SHA-256 fijada), lo
instala en silencio en una carpeta de trabajo, se queda con una copia y lo
desinstala —en este equipo no queda ni rastro de R—. La copia se recorta, lleva
los paquetes de serie (binarios de CRAN, sin controladores aparte) y queda en
`build/r_runtime/R`, que es lo que copia `installer/chimera.iss`.

    python packaging/r_runtime.py            prepara el runtime (o reutiliza el que hay)
    python packaging/r_runtime.py --rehacer  lo rehace desde el instalador

Sólo biblioteca estándar: lo importa `commands/publicar.py`.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TRABAJO = ROOT / "build" / "r_runtime"
DESTINO = TRABAJO / "R"
DESCARGAS = TRABAJO / "descargas"

R_VERSION = "4.6.1"
#: Sube si cambian los paquetes de serie o el recorte sin cambiar R: el actualizador
#: sólo baja el instalador ligero (sin R) si el runtime instalado es este mismo.
REVISION = 1
ID = f"{R_VERSION}-{REVISION}"
INSTALADOR = f"R-{R_VERSION}-win.exe"
#: `old/` no caduca al salir la siguiente versión; la otra, por si acaso.
URLS = (f"https://cran.r-project.org/bin/windows/base/old/{R_VERSION}/{INSTALADOR}",
        f"https://cran.r-project.org/bin/windows/base/{INSTALADOR}")
#: Calculada sobre la descarga cuyo md5 coincidía con el publicado por CRAN.
SHA256 = "c5424c40cd70ef85765a55d2ff96bb602b5f30ed536938ff004f14db5db3c2df"
TAMANO = 91_749_976
#: El código fuente de esta versión exacta (lo pide la GPL; va en AVISO.txt).
FUENTE = f"https://cran.r-project.org/src/base/R-4/R-{R_VERSION}.tar.gz"
REPOSITORIO = "https://cloud.r-project.org"
#: jsonlite lo usa la sesión de Chimera; DBI y los tres motores, para abrir las mismas
#: bases que Chimera DB (los binarios de CRAN llevan dentro sus librerías de cliente).
PAQUETES = ("jsonlite", "DBI", "RSQLite", "RPostgres", "RMariaDB")
MARCA = "chimera-runtime.json"

#: Lo que Chimera no usa: manuales (la ayuda de cada función sí se queda), Tcl/Tk y pruebas.
RECORTE = ("doc/manual", "Tcl", "tests", "library/tcltk/tcl", "unins000.exe", "unins000.dat",
           "unins000.msg")
#: Idiomas de los mensajes de R que se quedan (el inglés va dentro del propio R).
IDIOMAS = ("es",)

#: Lo que Chimera fija en su R: CRAN sin preguntar espejo y sólo paquetes ya compilados
#: (sin Rtools); sin ventanas de Tk para elegir.
PERFIL_SITIO = f"""# Chimera R: repositorio y paquetes compilados, sin preguntas.
local({{
    repos <- getOption("repos")
    repos["CRAN"] <- "{REPOSITORIO}"
    options(repos = repos)
}})
options(pkgType = "binary", install.packages.compile.from.source = "never",
        menu.graphics = FALSE)
"""


def _huella(ruta: Path) -> str:
    digest = hashlib.sha256()
    with ruta.open("rb") as fh:
        for trozo in iter(lambda: fh.read(1 << 20), b""):
            digest.update(trozo)
    return digest.hexdigest()


def marca(carpeta: Path = DESTINO) -> dict | None:
    """Lo que dice el runtime de sí mismo, o `None` si no hay uno completo."""
    try:
        datos = json.loads((carpeta / MARCA).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return datos if isinstance(datos, dict) and datos.get("id") else None


def listo(carpeta: Path = DESTINO) -> bool:
    datos = marca(carpeta)
    return bool(datos) and datos["id"] == ID and (carpeta / "bin" / "x64" / "Rterm.exe").is_file()


def descargar() -> Path:
    destino = DESCARGAS / INSTALADOR
    if destino.is_file() and destino.stat().st_size == TAMANO and _huella(destino) == SHA256:
        return destino
    DESCARGAS.mkdir(parents=True, exist_ok=True)
    parte = destino.with_suffix(".parte")
    ultimo = None
    for url in URLS:
        try:
            print(f"  bajando {url}")
            with urllib.request.urlopen(url, timeout=60) as r, parte.open("wb") as fh:
                shutil.copyfileobj(r, fh, 1 << 20)
            if parte.stat().st_size == TAMANO and _huella(parte) == SHA256:
                os.replace(parte, destino)
                return destino
            ultimo = "la descarga no coincide con la huella fijada"
        except OSError as error:
            ultimo = str(error)
        parte.unlink(missing_ok=True)
    raise SystemExit(f"No se pudo bajar {INSTALADOR}: {ultimo}")


def _instalar_y_copiar(instalador: Path) -> None:
    """Instala en silencio en una carpeta de trabajo (sin accesos, sin asociar archivos, sin
    apuntar la versión en el registro), copia y desinstala: el desinstalador quita la única
    huella que deja, su entrada en «Programas instalados»."""
    temporal = TRABAJO / "instalacion"
    shutil.rmtree(temporal, ignore_errors=True)
    registro = TRABAJO / "instalacion.log"
    r = subprocess.run([str(instalador), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CURRENTUSER",
                        "/NOICONS", "/TASKS=", f"/DIR={temporal}", f"/LOG={registro}"], timeout=900)
    if r.returncode or not (temporal / "bin" / "x64" / "Rterm.exe").is_file():
        raise SystemExit(f"El instalador de R falló (código {r.returncode}); ver {registro}")
    shutil.rmtree(DESTINO, ignore_errors=True)
    shutil.copytree(temporal, DESTINO)
    desinstalador = temporal / "unins000.exe"
    if desinstalador.is_file():
        subprocess.run([str(desinstalador), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], timeout=600)
        # El desinstalador se copia a %TEMP% y vuelve: se espera a que suelte la carpeta.
        for _ in range(60):
            if not (temporal / "unins000.exe").exists():
                break
            time.sleep(0.5)
    shutil.rmtree(temporal, ignore_errors=True)


def _recortar() -> None:
    for relativo in RECORTE:
        ruta = DESTINO / relativo
        if ruta.is_dir():
            shutil.rmtree(ruta)
        elif ruta.exists():
            ruta.unlink()
    # Las viñetas y demos de los paquetes base (la ayuda de funciones va en `help/`).
    for paquete in (DESTINO / "library").iterdir():
        for sobra in ("doc", "demo"):
            shutil.rmtree(paquete / sobra, ignore_errors=True)
    traducciones = DESTINO / "library" / "translations"
    if traducciones.is_dir():
        for idioma in traducciones.iterdir():
            if idioma.is_dir() and idioma.name.split("_")[0].split("@")[0] not in IDIOMAS:
                shutil.rmtree(idioma)


def _perfil_y_aviso() -> None:
    sitio = DESTINO / "etc" / "Rprofile.site"
    previo = sitio.read_text(encoding="utf-8", errors="replace") if sitio.is_file() else ""
    sitio.write_text(previo.rstrip() + "\n\n" + PERFIL_SITIO, encoding="utf-8", newline="\n")
    # La GPL: el COPYING de R se queda donde está, y aquí dónde está su código fuente.
    (DESTINO / "AVISO.txt").write_text(
        f"Este runtime es R {R_VERSION}, sin modificar: GPL-2 | GPL-3 (ver COPYING y doc/COPYRIGHTS).\n"
        f"Copyright (C) The R Foundation for Statistical Computing.\n"
        f"Código fuente de esta versión: {FUENTE}\n", encoding="utf-8", newline="\n")


def _rscript(codigo: str) -> subprocess.CompletedProcess:
    entorno = {k: v for k, v in os.environ.items() if not k.startswith("R_")}
    entorno["R_LIBS_USER"] = "NULL"          # que no mire la biblioteca de nadie
    return subprocess.run([str(DESTINO / "bin" / "x64" / "Rscript.exe"), "--vanilla", "-e", codigo],
                          env=entorno, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=1800)


def _paquetes() -> dict:
    biblioteca = (DESTINO / "library").as_posix()
    lista = ", ".join(f'"{p}"' for p in PAQUETES)
    r = _rscript(f'install.packages(c({lista}), lib = "{biblioteca}", repos = "{REPOSITORIO}", '
                 f'type = "binary", dependencies = c("Depends", "Imports", "LinkingTo"), quiet = TRUE)')
    comprobar = ("for (p in c(" + lista + ")) suppressPackageStartupMessages(library(p, character.only = TRUE)); "
                 "ip <- installed.packages(lib.loc = .Library, priority = NA_character_)[, c(\"Package\", \"Version\")]; "
                 "cat(paste(ip[, 1], ip[, 2], sep = \"=\"), sep = \"\\n\")")
    c = _rscript(comprobar)
    if c.returncode:
        raise SystemExit("Los paquetes de serie no cargan:\n" + (r.stderr or "")[-2000:] + (c.stderr or "")[-2000:])
    return dict(linea.split("=", 1) for linea in c.stdout.splitlines() if "=" in linea)


def _tamano(carpeta: Path) -> int:
    return sum(p.stat().st_size for p in carpeta.rglob("*") if p.is_file())


def _ini() -> None:
    """El id para el instalador: la actualización ligera lo lleva en su nombre (ver chimera.iss)."""
    (TRABAJO / "runtime.ini").write_text(f"[runtime]\nid={ID}\n", encoding="ascii")


def preparar(rehacer: bool = False) -> Path:
    """El runtime listo en `DESTINO`; si ya estaba con este mismo `ID`, no se toca."""
    if listo() and not rehacer:
        _ini()
        print(f"  ✓ R {ID} ya preparado en {DESTINO}")
        return DESTINO
    if sys.platform != "win32":
        raise SystemExit("El runtime de R se prepara en Windows.")
    instalador = descargar()
    print(f"  ✓ {INSTALADOR} (huella verificada)")
    _instalar_y_copiar(instalador)
    _recortar()
    _perfil_y_aviso()
    paquetes = _paquetes()
    (DESTINO / MARCA).write_text(json.dumps({"id": ID, "r": R_VERSION, "fuente": FUENTE, "paquetes": paquetes},
                                            ensure_ascii=False, indent=1), encoding="utf-8")
    _ini()
    print(f"  ✓ R {ID} en {DESTINO}  ({_tamano(DESTINO) / 1_048_576:.0f} MB, {len(paquetes)} paquetes añadidos)")
    return DESTINO


if __name__ == "__main__":
    if sys.platform == "win32":
        sys.stdout.reconfigure(encoding="utf-8")
    preparar("--rehacer" in sys.argv[1:])
