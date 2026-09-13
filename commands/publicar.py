"""
publicar.py — sacar una versión de Chimera de principio a fin.

    python commands\\publicar.py 3.2.0 -m "Terminal más rápida y launcher nuevo"
    python commands\\publicar.py                 (sube el último número: 3.1.0 → 3.1.1)
    python commands\\publicar.py --solo-instalador

Pasos: versión en __init__.py → pruebas → PyInstaller (los tres .exe) →
arranque de prueba de cada .exe → instalador (Inno Setup) → commit y tag en el
repositorio privado → release con el instalador en el público
(`Losif24/chimera-releases`), que es lo que el launcher consulta para
actualizarse. El commit sale con tu usuario de git y tu mensaje, tal cual.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RELEASES_REPO = "Losif24/chimera-releases"
EXES = ("Chimera.exe", "ChimeraCode.exe", "ChimeraAnalisis.exe")
ISCC_CANDIDATES = (
    Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe",
    Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
    Path(r"C:\Program Files\Inno Setup 6\ISCC.exe"),
)
VERSION_RE = re.compile(r'__version__\s*=\s*"([^"]+)"')


def paso(texto: str) -> None:
    print(f"\n\033[1;36m▶ {texto}\033[0m", flush=True)


def falla(texto: str) -> None:
    print(f"\n\033[1;31m✗ {texto}\033[0m", flush=True)
    sys.exit(1)


def correr(args: list[str], *, cwd: Path = ROOT, env: dict | None = None, capturar: bool = False,
           timeout: int | None = None) -> subprocess.CompletedProcess:
    resultado = subprocess.run(args, cwd=cwd, env=env, text=True, encoding="utf-8", errors="replace",
                               capture_output=capturar, timeout=timeout)
    return resultado


def version_actual() -> str:
    return VERSION_RE.search((ROOT / "__init__.py").read_text(encoding="utf-8")).group(1)


def escribir_version(version: str) -> None:
    archivo = ROOT / "__init__.py"
    texto = archivo.read_text(encoding="utf-8")
    archivo.write_text(VERSION_RE.sub(f'__version__ = "{version}"', texto, count=1), encoding="utf-8", newline="\n")


def siguiente(version: str) -> str:
    partes = [int(n) for n in re.findall(r"\d+", version)[:3]] + [0, 0, 0]
    return f"{partes[0]}.{partes[1]}.{partes[2] + 1}"


def iscc() -> Path:
    for candidato in ISCC_CANDIDATES:
        if candidato.is_file():
            return candidato
    encontrado = shutil.which("ISCC")
    if encontrado:
        return Path(encontrado)
    falla("No encuentro Inno Setup 6 (ISCC.exe). Instálalo desde https://jrsoftware.org/isdl.php")


# ── pasos ───────────────────────────────────────────────────────────────────
def pruebas() -> None:
    paso("Pruebas")
    r = correr([sys.executable, "-m", "unittest", "discover", "-s", f"{ROOT.name}/pruebas", "-t", "."],
               cwd=ROOT.parent)
    if r.returncode:
        falla("Las pruebas fallan: no se publica nada.")


def empaquetar() -> None:
    paso("Empaquetando los tres .exe (PyInstaller)")
    r = correr([sys.executable, "-m", "PyInstaller", "packaging/chimera.spec", "--noconfirm",
                "--distpath", "dist", "--workpath", "build"])
    if r.returncode:
        falla("PyInstaller falló.")
    for exe in EXES:
        if not (ROOT / "dist" / "Chimera" / exe).is_file():
            falla(f"Falta dist\\Chimera\\{exe}")


def probar_exes() -> None:
    """Cada .exe abre su ventana sin pantalla, espera y sale: código 0 y un
    registro sin errores de QML ni excepciones."""
    paso("Arrancando cada .exe de prueba")
    malas = ("TypeError", "ReferenceError", "is not a type", "excepción", "No se ha podido cargar",
             "module \"", "Cannot assign")
    for exe, rol in zip(EXES, ("launcher", "code", "analysis")):
        home = Path(tempfile.mkdtemp(prefix="rq_publicar_"))
        env = {**os.environ, "CHIMERA_HOME": str(home), "QT_QPA_PLATFORM": "offscreen",
               "CHIMERA_SMOKE_MS": "4000"}
        # «gui» explícito: desde una consola y sin argumentos, Chimera.exe
        # enseña la ayuda y sale con 0 sin abrir nada (prueba en falso).
        args = [str(ROOT / "dist" / "Chimera" / exe)] + (["gui"] if rol == "launcher" else [])
        try:
            r = correr(args, env=env, capturar=True, timeout=120)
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


def instalador(version: str) -> Path:
    paso("Instalador (Inno Setup)")
    r = correr([str(iscc()), f"/DMyAppVersion={version}", "/Qp", str(ROOT / "installer" / "chimera.iss")])
    salida = ROOT / "dist" / "installer" / f"ChimeraSetup-{version}.exe"
    if r.returncode or not salida.is_file():
        falla("Inno Setup no generó el instalador.")
    print(f"  ✓ {salida}  ({salida.stat().st_size / 1_048_576:.1f} MB)")
    return salida


def git(*args: str, capturar: bool = True) -> subprocess.CompletedProcess:
    return correr(["git", *args], capturar=capturar)


def commit_y_tag(version: str, mensaje: str) -> None:
    paso("Commit y etiqueta en el repositorio del código")
    git("add", "-A", capturar=False)
    if git("diff", "--cached", "--quiet").returncode != 0:
        r = git("commit", "-m", mensaje, capturar=False)
        if r.returncode:
            falla("git commit falló.")
    else:
        print("  (nada nuevo que commitear)")
    etiqueta = f"v{version}"
    if not git("tag", "--list", etiqueta).stdout.strip():
        git("tag", "-a", etiqueta, "-m", f"Chimera {version}")
    if git("push", "origin", "HEAD", capturar=False).returncode:
        falla("git push falló (¿hay archivos de más de 100 MB en el historial?).")
    git("push", "origin", etiqueta, capturar=False)


def notas_por_defecto(version: str, mensaje: str) -> str:
    anteriores = [t for t in git("tag", "--list", "v*", "--sort=-v:refname").stdout.split() if t != f"v{version}"]
    rango = f"{anteriores[0]}..HEAD" if anteriores else "HEAD~10..HEAD"
    cambios = git("log", rango, "--pretty=- %s").stdout.strip()
    return f"## Chimera {version}\n\n{mensaje}\n\n### Cambios\n{cambios or '- ' + mensaje}\n"


def release(version: str, setup: Path, notas: str, borrador: bool) -> None:
    paso(f"Release pública en {RELEASES_REPO}")
    if correr(["gh", "auth", "status"], capturar=True).returncode:
        falla("gh no tiene sesión: ejecuta `gh auth login`.")
    if correr(["gh", "repo", "view", RELEASES_REPO], capturar=True).returncode:
        r = correr(["gh", "repo", "create", RELEASES_REPO, "--public", "--add-readme",
                    "--description", "Instaladores de Chimera (launcher, CODE y ANÁLISIS)"], capturar=True)
        if r.returncode:
            falla("No se pudo crear el repositorio de releases:\n" + r.stderr)
        print(f"  ✓ creado {RELEASES_REPO}")
    etiqueta = f"v{version}"
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as fh:
        fh.write(notas)
        archivo_notas = fh.name
    if correr(["gh", "release", "view", etiqueta, "--repo", RELEASES_REPO], capturar=True).returncode == 0:
        r = correr(["gh", "release", "upload", etiqueta, str(setup), "--clobber", "--repo", RELEASES_REPO])
    else:
        args = ["gh", "release", "create", etiqueta, str(setup), "--repo", RELEASES_REPO,
                "--title", f"Chimera {version}", "--notes-file", archivo_notas]
        args += ["--draft"] if borrador else ["--latest"]
        r = correr(args)
    os.unlink(archivo_notas)
    if r.returncode:
        falla("gh release falló.")
    if borrador:
        return
    info = correr(["gh", "api", f"repos/{RELEASES_REPO}/releases/latest"], capturar=True)
    datos = json.loads(info.stdout or "{}")
    nombres = [a.get("name") for a in datos.get("assets", [])]
    if datos.get("tag_name") != etiqueta or setup.name not in nombres:
        falla(f"La API no enseña {etiqueta} con {setup.name} como última versión.")
    print(f"  ✓ https://github.com/{RELEASES_REPO}/releases/tag/{etiqueta}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Publica una versión de Chimera.")
    parser.add_argument("version", nargs="?", help="x.y.z (por defecto, la actual +1 en el último número)")
    parser.add_argument("-m", "--mensaje", help="mensaje del commit (y resumen de la release)")
    parser.add_argument("--notas", help="notas de la release en Markdown (por defecto, los commits)")
    parser.add_argument("--notas-archivo", help="archivo .md con las notas de la release")
    parser.add_argument("--sin-pruebas", action="store_true", help="no correr las pruebas")
    parser.add_argument("--solo-instalador", action="store_true", help="construir sin subir nada a GitHub")
    parser.add_argument("--borrador", action="store_true", help="la release queda como borrador")
    opciones = parser.parse_args()

    actual = version_actual()
    if opciones.version:
        version = opciones.version.lstrip("vV")
    elif opciones.solo_instalador:
        version = actual
    else:
        version = siguiente(actual)
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        falla(f"Versión no válida: {version} (usa x.y.z)")
    mensaje = opciones.mensaje or f"Chimera {version}"
    print(f"Chimera {actual} → {version}")

    if version != actual:
        escribir_version(version)
    if not opciones.sin_pruebas:
        pruebas()
    empaquetar()
    probar_exes()
    setup = instalador(version)
    if opciones.solo_instalador:
        print(f"\nListo (sin subir): {setup}")
        return
    if opciones.notas_archivo:
        notas = Path(opciones.notas_archivo).read_text(encoding="utf-8")
    else:
        notas = opciones.notas or notas_por_defecto(version, mensaje)
    commit_y_tag(version, mensaje)
    release(version, setup, notas, opciones.borrador)
    print(f"\n\033[1;32m✓ Chimera {version} publicada.\033[0m")


if __name__ == "__main__":
    if sys.platform == "win32":
        os.system("")  # colores ANSI en la consola clásica
        sys.stdout.reconfigure(encoding="utf-8")
    main()
