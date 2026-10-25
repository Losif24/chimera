"""
tareas.py — compilar y ejecutar un proyecto cualquiera desde CODE.

F5 sólo sabía ejecutar Python.  Esto guarda, POR PROYECTO, un comando para compilar y otro
para ejecutar (en las preferencias de Chimera, no en el repositorio), propone los que se
deducen del propio proyecto —sus scripts de compilación, MSBuild, CMake, npm, cargo…— y lee
los errores de la salida para poder saltar a ellos.

Los comandos se ejecutan como en `cmd`: se escriben tal cual en un `.cmd` temporal y la
terminal lanza ese archivo.  Pasarlos como argumentos al proceso rompía las comillas de
cualquier ruta con espacios (`"C:\\Program Files\\…\\MSBuild.exe" …`).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from ..core.store import registry

#: Carpetas donde un proyecto suele guardar sus scripts de compilar y ejecutar.
CARPETAS_DE_SCRIPTS = ("", "Commands", "commands", "scripts", "Scripts", "tools", "build-scripts")
_SCRIPT = (".bat", ".cmd", ".ps1")


def _archivo() -> Path:
    return registry.HOME / "tareas.json"


def _clave(raiz: str | Path) -> str:
    return os.path.normcase(os.path.abspath(str(raiz))).replace("\\", "/")


def _todas() -> dict:
    try:
        datos = json.loads(_archivo().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return datos if isinstance(datos, dict) else {}


def leer(raiz: str | Path) -> dict:
    """Lo guardado para este proyecto: {compilar, ejecutar, carpeta, compilarAntes}; {} si nada."""
    guardado = _todas().get(_clave(raiz))
    return dict(guardado) if isinstance(guardado, dict) else {}


def guardar(raiz: str | Path, datos: dict) -> None:
    todas = _todas()
    limpio = {"compilar": str(datos.get("compilar", "")).strip(),
              "ejecutar": str(datos.get("ejecutar", "")).strip(),
              "carpeta": str(datos.get("carpeta", "")).strip(),
              "compilarAntes": bool(datos.get("compilarAntes", False))}
    if limpio["compilar"] or limpio["ejecutar"]:
        todas[_clave(raiz)] = limpio
    else:
        todas.pop(_clave(raiz), None)
    ruta = _archivo()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_suffix(".json.tmp")
    temporal.write_text(json.dumps(todas, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(temporal, ruta)


# ── lo que se deduce del proyecto ───────────────────────────────────────────
def _scripts(raiz: Path, prefijo: str) -> list[Path]:
    """Los scripts `build*`/`run*` del proyecto; primero los de Release (los de usar a diario)."""
    hallados = []
    for carpeta in CARPETAS_DE_SCRIPTS:
        base = raiz / carpeta if carpeta else raiz
        if not base.is_dir():
            continue
        for p in sorted(base.iterdir()):
            nombre = p.name.lower()
            if p.is_file() and p.suffix.lower() in _SCRIPT and nombre.startswith(prefijo):
                hallados.append(p)
    return sorted(hallados, key=lambda p: ("release" not in p.name.lower(), "debug" in p.name.lower(),
                                           len(p.name), p.name.lower()))


def _llamar(script: Path, raiz: Path) -> str:
    """Relativo a la raíz (donde corren por omisión): más corto, y aguanta mover la carpeta."""
    ruta = _relativa(script, raiz)
    if script.suffix.lower() == ".ps1":
        # RemoteSigned y no Bypass: Defender cuenta «-ExecutionPolicy Bypass» como de troyano.
        return f'powershell -NoProfile -ExecutionPolicy RemoteSigned -File "{ruta}"'
    return f'call "{ruta}"'


def _relativa(ruta: Path, raiz: Path) -> str:
    try:
        return str(ruta.relative_to(raiz))
    except ValueError:
        return str(ruta)


def _msbuild() -> str:
    """MSBuild.exe del Visual Studio instalado (vswhere), o `msbuild` si no se encuentra."""
    vswhere = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) \
        / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
    if vswhere.exists():
        try:
            salida = subprocess.run([str(vswhere), "-latest", "-prerelease", "-requires",
                                     "Microsoft.Component.MSBuild", "-find", r"MSBuild\**\Bin\MSBuild.exe"],
                                    capture_output=True, text=True, timeout=8,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            primera = next((l.strip() for l in salida.stdout.splitlines() if l.strip()), "")
            if primera:
                return f'"{primera}"'
        except (OSError, subprocess.TimeoutExpired):
            pass
    return "msbuild"


def sugerir(raiz: str | Path) -> dict:
    """Los comandos que se deducen del proyecto, con de dónde salen (`motivo`)."""
    raiz = Path(raiz)
    if not raiz.is_dir():
        return {"compilar": "", "ejecutar": "", "motivo": ""}
    compilar, ejecutar, motivo = "", "", ""
    build = _scripts(raiz, "build")
    run = _scripts(raiz, "run")
    if build:
        compilar, motivo = _llamar(build[0], raiz), build[0].relative_to(raiz).as_posix()
    if run:
        ejecutar = _llamar(run[0], raiz)
    proyectos = sorted(raiz.glob("*.sln")) + sorted(raiz.glob("*.slnx")) + sorted(raiz.glob("*.vcxproj")) \
        + sorted(raiz.glob("*/*.vcxproj"))
    if not compilar and proyectos:
        objetivo = next((p for p in proyectos if p.suffix == ".vcxproj"), proyectos[0])
        compilar = (f'{_msbuild()} "{_relativa(objetivo, raiz)}" /m /p:Configuration=Release /p:Platform=x64'
                    ' /nologo /v:minimal')
        motivo = f"{objetivo.relative_to(raiz).as_posix()} (MSBuild)"
    if not ejecutar and proyectos:
        vcx = next((p for p in proyectos if p.suffix == ".vcxproj"), None)
        if vcx is not None:
            exe = vcx.parent / "x64" / "Release" / f"{vcx.stem}.exe"
            ejecutar = f'"{_relativa(exe, raiz)}"'
    if not compilar and (raiz / "CMakeLists.txt").is_file():
        compilar = "cmake -S . -B build && cmake --build build --config Release"
        motivo = "CMakeLists.txt"
    if not compilar and (raiz / "package.json").is_file():
        try:
            scripts = json.loads((raiz / "package.json").read_text(encoding="utf-8")).get("scripts", {})
        except (OSError, ValueError):
            scripts = {}
        if "build" in scripts:
            compilar = "npm run build"
        if not ejecutar:
            ejecutar = "npm start" if "start" in scripts else "npm run dev" if "dev" in scripts else ""
        motivo = motivo or "package.json"
    if not compilar and (raiz / "Cargo.toml").is_file():
        compilar, ejecutar, motivo = "cargo build", ejecutar or "cargo run", "Cargo.toml"
    if not compilar and (raiz / "go.mod").is_file():
        compilar, ejecutar, motivo = "go build ./...", ejecutar or "go run .", "go.mod"
    if not compilar and (raiz / "gradlew.bat").is_file():
        compilar, motivo = r".\gradlew.bat build", "gradlew"
    if not compilar and (raiz / "pom.xml").is_file():
        compilar, motivo = "mvn -q package", "pom.xml"
    if not compilar and (raiz / "Makefile").is_file() and shutil.which("make"):
        compilar, motivo = "make", "Makefile"
    return {"compilar": compilar, "ejecutar": ejecutar, "motivo": motivo}


# ── lanzar ──────────────────────────────────────────────────────────────────
def preparar(raiz: str | Path, accion: str) -> dict:
    """El `.cmd` de una acción («compilar» o «ejecutar») listo para la terminal:
    {argv, cwd, comando} o {error}.  Ejecutar compila antes si se pidió."""
    datos = leer(raiz)
    comando = datos.get(accion, "")
    if not comando:
        return {"error": "sin configurar"}
    carpeta = datos.get("carpeta") or str(raiz)
    if not Path(carpeta).is_absolute():
        carpeta = str(Path(raiz) / carpeta)
    # Las rutas sugeridas son relativas a la carpeta: el `.cmd` entra en ella por su cuenta.
    # Con NoDefaultCurrentDirectoryInExePath puesta (hay herramientas que la ponen), cmd no busca en
    # la carpeta y `build.bat` a secas «no se reconoce»: dentro del `.cmd`, como en una consola normal.
    lineas = ["@echo off", "chcp 65001 >nul", 'set "NoDefaultCurrentDirectoryInExePath="', f'cd /d "{carpeta}"']
    if accion == "ejecutar" and datos.get("compilarAntes") and datos.get("compilar"):
        lineas += [datos["compilar"], "if errorlevel 1 exit /b %errorlevel%"]
    lineas += [comando, "exit /b %errorlevel%"]
    destino = registry.HOME / "tareas" / f"{re.sub(r'[^A-Za-z0-9_-]+', '_', Path(raiz).name)}-{accion}.cmd"
    destino.parent.mkdir(parents=True, exist_ok=True)
    # En bytes: `write_text` en Windows volvía cada "\r\n" un "\r\r\n".
    destino.write_bytes(("\r\n".join(lineas) + "\r\n").encode("utf-8"))
    return {"argv": [os.environ.get("ComSpec", "cmd.exe"), "/d", "/c", str(destino)],
            "cwd": carpeta, "comando": comando}


# ── los errores de la salida ────────────────────────────────────────────────
#: MSVC, MSBuild, tsc, C#: `ruta(línea[,col]): error C2065: mensaje [proyecto.vcxproj]`.
_MSVC = re.compile(r"^\s*(?:\d+>)?(?P<ruta>(?:[A-Za-z]:)?[^:(\r\n]+?)\((?P<linea>\d+)(?:,(?P<col>\d+))?(?:[,\d]*)\)"
                   r"\s*:\s*(?P<tipo>fatal error|error|warning)\s*(?P<codigo>[A-Za-z]+\d+)?\s*:\s*(?P<msg>.*)$")
#: GCC, Clang, Go, Python (mypy): `ruta:línea:col: error: mensaje`.
_GCC = re.compile(r"^\s*(?P<ruta>(?:[A-Za-z]:)?[^:\r\n]+?):(?P<linea>\d+):(?:(?P<col>\d+):)?\s*"
                  r"(?P<tipo>fatal error|error|warning)\s*:\s*(?P<msg>.*)$")
#: El enlazador de MSVC no dice línea: `archivo.obj : error LNK2019: …`.
_LNK = re.compile(r"^\s*(?:\d+>)?(?P<ruta>[^:\r\n]+?)\s*:\s*(?P<tipo>fatal error|error|warning)\s*"
                  r"(?P<codigo>LNK\d+)\s*:\s*(?P<msg>.*)$")
#: Rust: la gravedad en una línea y `--> ruta:línea:col` en la siguiente.
_RUST_TIPO = re.compile(r"^(?P<tipo>error|warning)(?:\[(?P<codigo>E\d+)\])?:\s*(?P<msg>.*)$")
_RUST_SITIO = re.compile(r"^\s*-->\s*(?P<ruta>[^:\r\n]+):(?P<linea>\d+):(?P<col>\d+)")
_PROYECTO_AL_FINAL = re.compile(r"\s*\[[^\]]+\.(?:vcxproj|csproj|vbproj|proj|sln)\]\s*$")


def errores(texto: str, carpeta: str | Path) -> list[dict]:
    """Cada error o aviso de compilación de la salida: {path, rel, line, col, tipo, codigo, mensaje}
    (errores primero, sin repetir: MSBuild los vuelve a listar en el resumen del final).
    Las rutas relativas se resuelven contra `carpeta`; las del enlazador van sin ruta."""
    base = Path(carpeta)
    vistos, salida, rust = set(), [], None
    for cruda in texto.splitlines():
        linea = cruda.rstrip()
        m = _MSVC.match(linea) or _GCC.match(linea)
        codigo = ""
        if m is None and rust is not None:
            sitio = _RUST_SITIO.match(linea)
            if sitio:
                m, codigo = sitio, rust["codigo"]
        if m is None:
            enlace = _LNK.match(linea)
            if enlace:
                clave = ("", 0, enlace["msg"])
                if clave not in vistos:
                    vistos.add(clave)
                    salida.append({"path": "", "rel": "", "line": 0, "col": 0, "tipo": _tipo(enlace["tipo"]),
                                   "codigo": enlace["codigo"], "mensaje": f"{enlace['ruta'].strip()}: {enlace['msg']}"})
                continue
            tipo_rust = _RUST_TIPO.match(linea)
            rust = {"tipo": tipo_rust["tipo"], "codigo": tipo_rust["codigo"] or "", "msg": tipo_rust["msg"]} \
                if tipo_rust else None
            continue
        ruta = m["ruta"].strip()
        if not ruta or ruta.lower().startswith(("http", "note")):
            continue
        # Normalizada: un script en `Commands\` escribe `Commands\..\src\x.cpp`, y así no casaba
        # con la pestaña ya abierta de `src\x.cpp`.
        absoluta = Path(os.path.normpath(Path(ruta) if Path(ruta).is_absolute() else base / ruta))
        mensaje = _PROYECTO_AL_FINAL.sub("", m["msg"] if "msg" in m.groupdict() else rust["msg"]).strip()
        tipo = _tipo(m["tipo"] if "tipo" in m.groupdict() else rust["tipo"])
        codigo = codigo or (m["codigo"] if "codigo" in m.groupdict() and m["codigo"] else "")
        clave = (os.path.normcase(str(absoluta)), int(m["linea"]), mensaje)
        rust = None
        if clave in vistos:
            continue
        vistos.add(clave)
        # `rel`, como en la búsqueda: el grupo dice «src», no la ruta entera desde la unidad.
        try:
            rel = absoluta.relative_to(Path(os.path.normpath(base))).as_posix()
        except ValueError:
            rel = absoluta.as_posix()
        salida.append({"path": absoluta.as_posix(), "rel": rel, "line": int(m["linea"]), "col": int(m["col"] or 0),
                       "tipo": tipo, "codigo": codigo, "mensaje": mensaje})
    salida.sort(key=lambda e: e["tipo"] != "error")
    return salida


def _tipo(texto: str) -> str:
    return "aviso" if texto.strip().lower() == "warning" else "error"
