"""
escaparate.py — lo que se ve de Chimera en GitHub.

    python commands\\escaparate.py              sube banner, capturas y README a chimera-releases
    python commands\\escaparate.py --capturas   rehace antes las capturas (packaging\\escaparate\\capturas.py)
    python commands\\escaparate.py --notas      rehace también las notas de todas las releases
    python commands\\escaparate.py --simular    deja el README en una carpeta temporal y no sube nada

El repositorio público sólo tiene instaladores y esto: `escaparate/` con las
imágenes y un README con insignias, iconos de los lenguajes y capturas. Las
notas de cada release (las mismas que escribe `publicar.py`) usan esas imágenes
y los cambios guardados en `packaging/escaparate/cambios.json`; rehacerlas no
toca los instaladores.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

AQUI = Path(__file__).resolve().parent
ROOT = AQUI.parent
ORIGEN = ROOT / "packaging" / "escaparate"
_spec = importlib.util.spec_from_file_location("publicar", AQUI / "publicar.py")
publicar = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(publicar)
REPO = publicar.RELEASES_REPO
IMAGENES = ("banner.png", *(f"{nombre}.png" for nombre, _ in publicar.CAPTURAS))

#: (icono de skillicons, nombre) de lo que entiende el indexador (`core/langs`).
LENGUAJES = (("cpp", "C/C++"), ("py", "Python"), ("cs", "C#"), ("js", "JavaScript"), ("ts", "TypeScript"),
             ("java", "Java"), ("kotlin", "Kotlin"), ("go", "Go"), ("rust", "Rust"), ("swift", "Swift"),
             ("dart", "Dart"), ("php", "PHP"), ("ruby", "Ruby"), ("qt", "QML"))


def readme() -> str:
    iconos = ",".join(i for i, _ in LENGUAJES)
    insignias_repo = "\n  ".join([
        f'<a href="https://github.com/{REPO}/releases/latest"><img src="https://img.shields.io/github/v/release/{REPO}?style=for-the-badge&label=versi%C3%B3n&color=C9A45C" alt="última versión"></a>',
        f'<a href="https://github.com/{REPO}/releases"><img src="https://img.shields.io/github/downloads/{REPO}/total?style=for-the-badge&label=descargas&color=D4703F" alt="descargas"></a>',
    ])
    return "\n".join([
        '<p align="center"><img src="escaparate/banner.png" alt="Chimera" width="100%"></p>',
        "",
        '<p align="center">', f"  {insignias_repo}", "</p>",
        publicar.insignias(),
        "",
        '<h3 align="center">',
        f'  <a href="https://github.com/{REPO}/releases/latest">⬇️ Descargar para Windows</a>',
        "</h3>",
        "",
        "Chimera es un entorno de escritorio para entender y mantener proyectos de software. Indexa el código, "
        "muestra cómo se relacionan sus archivos y te permite editarlo con esa información siempre a mano, "
        "para saber qué afecta a qué antes de tocar nada.",
        "",
        "## Aplicaciones",
        "",
        "| Aplicación | Descripción |",
        "|---|---|",
        "| **Launcher** | El punto de partida. Desde aquí abres las demás aplicaciones, gestionas tus proyectos y sus archivos, y recibes las actualizaciones. |",
        "| **CODE** | Editor de código con los colores de un IDE: git en el margen, plegado de bloques, varios cursores, "
        "búsqueda y reemplazo en todo el proyecto, terminal integrada y un depurador de Python que explica cada error. |",
        "| **ANÁLISIS** | Grafo interactivo de dependencias. Muestra las capas del proyecto, los ciclos, el impacto de cada cambio y el riesgo de cada archivo. |",
        "",
        "## Visualización",
        "",
        publicar.galeria("escaparate"),
        "",
        "## Características",
        "",
        "- **Apertura inmediata.** Con el launcher abierto, CODE se mantiene listo en segundo plano y los archivos se abren en menos de un segundo.",
        "- **Integración con Windows.** Comandos `ch`, `ch-code` y `ch-an` disponibles en <kbd>Win</kbd> + <kbd>R</kbd> y en la terminal, "
        "además de accesos directos en el menú contextual del Explorador.",
        "- **Gestión de proyectos.** Navega por los archivos de cada proyecto y renómbralos, cópialos o elimínalos sin salir del launcher.",
        "- **Ejecutar y depurar Python.** <kbd>F5</kbd> ejecuta el archivo con el Python que ya tienes instalado e instala "
        "las librerías que falten. Si hay un error, se pausa en la línea y explica en español qué pasó; puntos de parada, "
        "paso a paso y variables a la vista.",
        "- **Git y cambios grandes sin miedo.** Las líneas nuevas y cambiadas se marcan en el margen y se revierten con un clic; "
        "reemplazar en todo el proyecto enseña cada coincidencia antes de tocar nada y se puede deshacer.",
        "- **Editor pensado para el día a día.** Plegado de bloques, varios cursores, visor de imágenes, sangría automática, cierre de paréntesis y comillas, guías de sangría, atajos configurables "
        "y guardado automático. La terminal se abre con <kbd>Ctrl</kbd> + <kbd>Mayús</kbd> + <kbd>Ñ</kbd>.",
        "- **Informes exportables.** Resumen del proyecto, análisis de impacto, flujo de dependencias y un `MAPA.md` listo para incluir en el repositorio.",
        "- **Actualizaciones verificadas.** Cada instalador se comprueba con su huella SHA-256 y siempre es posible volver a una versión anterior.",
        "",
        "## Lenguajes compatibles",
        "",
        f'<p align="center"><img src="https://skillicons.dev/icons?i={iconos}&perline={len(LENGUAJES)}" alt="lenguajes"></p>',
        '<p align="center"><sub>' + " · ".join(n for _, n in LENGUAJES) + "</sub></p>",
        "",
        "## Tecnologías",
        "",
        '<p align="center"><img src="https://skillicons.dev/icons?i=py,qt,windows" alt="Python, Qt y Windows"></p>',
        '<p align="center"><sub>Python 3.13 · QML / Qt Quick (PySide6) · Inno Setup</sub></p>',
        "",
        "## Instalación",
        "",
        f"1. Descarga la última versión de `ChimeraSetup-x.y.z.exe` desde [Releases](https://github.com/{REPO}/releases/latest).",
        "2. Ejecuta el instalador. Chimera se instala para tu usuario en `%LOCALAPPDATA%\\Programs\\Chimera` y no requiere permisos de administrador.",
        "3. A partir de ese momento, el launcher te avisará de cada nueva versión y se encargará de instalarla.",
        "",
        "**Requisitos:** Windows 10 u 11 de 64 bits.",
        "",
        "## Comandos",
        "",
        "| Comando | Acción |",
        "|---|---|",
        "| `ch` | Abre el launcher |",
        "| `ch-code .` · `ch-code archivo.py` | Abre CODE con la carpeta actual o solo con ese archivo |",
        "| `ch-an .` · `ch-an MiProyecto` | Abre ANÁLISIS con ese proyecto |",
        "",
        "---",
        "",
        '<p align="center"><sub>Las ilustraciones proceden de grabados de dominio público: «Belerofonte mata a la Quimera», '
        "de Theodoor van Thulden según Rubens (1641, Rijksmuseum), y «Belerofonte en Pegaso» (1878).<br>"
        "Desarrollado por Losif24.</sub></p>",
        "",
    ])


def correr(args, **kw) -> subprocess.CompletedProcess:
    return subprocess.run(args, text=True, encoding="utf-8", errors="replace", capture_output=True, **kw)


def subir_escaparate(simular: bool) -> None:
    faltan = [n for n in IMAGENES if not (ORIGEN / n).is_file()]
    if faltan:
        raise SystemExit(f"Faltan imágenes ({', '.join(faltan)}): ejecuta con --capturas")
    trabajo = Path(tempfile.mkdtemp(prefix="chimera_escaparate_repo_"))
    try:
        r = correr(["gh", "repo", "clone", REPO, str(trabajo / "repo"), "--", "--depth", "1"])
        if r.returncode:
            raise SystemExit("No se pudo clonar el repositorio público:\n" + r.stderr)
        repo = trabajo / "repo"
        (repo / "escaparate").mkdir(exist_ok=True)
        for nombre in IMAGENES:
            shutil.copy2(ORIGEN / nombre, repo / "escaparate" / nombre)
        (repo / "README.md").write_text(readme(), encoding="utf-8", newline="\n")
        if simular:
            print(f"  (simulación) README e imágenes en {repo}")
            return
        correr(["git", "add", "-A"], cwd=repo)
        if correr(["git", "diff", "--cached", "--quiet"], cwd=repo).returncode == 0:
            print("  ✓ el escaparate ya estaba al día")
            return
        if correr(["git", "commit", "-q", "-m", "Actualiza el escaparate: banner, capturas y README"], cwd=repo).returncode:
            raise SystemExit("git commit falló en el repositorio público.")
        r = correr(["git", "push", "-q", "origin", "HEAD"], cwd=repo)
        if r.returncode:
            raise SystemExit("git push falló:\n" + r.stderr)
        print(f"  ✓ https://github.com/{REPO}")
    finally:
        if not simular:
            shutil.rmtree(trabajo, ignore_errors=True)


def rehacer_notas(simular: bool) -> None:
    cambios = json.loads((ORIGEN / "cambios.json").read_text(encoding="utf-8"))
    r = correr(["gh", "api", f"repos/{REPO}/releases?per_page=50"])
    for release in json.loads(r.stdout or "[]"):
        version = release["tag_name"].lstrip("vV")
        asset = next((a for a in release.get("assets", []) if a["name"].endswith(".exe")), None)
        sha = (asset or {}).get("digest", "").removeprefix("sha256:") or None
        notas = publicar.notas_release(version, publicar.normalizar_cambios(cambios.get(version, [])),
                                       instalador=asset["name"] if asset else None,
                                       sha256=sha)
        if simular:
            print(f"  (simulación) v{version}: {len(notas)} caracteres")
            continue
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as fh:
            fh.write(notas)
        try:
            r = correr(["gh", "release", "edit", release["tag_name"], "--repo", REPO, "--notes-file", fh.name])
        finally:
            os.unlink(fh.name)
        print(f"  {'✓' if r.returncode == 0 else '✗'} notas de v{version}" + ("" if r.returncode == 0 else f": {r.stderr}"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Sube el escaparate de Chimera a GitHub.")
    parser.add_argument("--capturas", action="store_true", help="rehace el banner y las capturas antes")
    parser.add_argument("--notas", action="store_true", help="rehace las notas de todas las releases")
    parser.add_argument("--simular", action="store_true", help="no sube nada")
    opciones = parser.parse_args()
    if opciones.capturas:
        print("▶ Capturas")
        if subprocess.run([sys.executable, str(ORIGEN / "capturas.py")]).returncode:
            return 1
    print("▶ Escaparate en " + REPO)
    subir_escaparate(opciones.simular)
    if opciones.notas:
        print("▶ Notas de las releases")
        rehacer_notas(opciones.simular)
    return 0


if __name__ == "__main__":
    if sys.platform == "win32":
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
