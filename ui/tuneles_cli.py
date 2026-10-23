"""
tuneles_cli.py — hablar con `devtunnel`, la CLI de Microsoft Dev Tunnels (sin Qt).

Es el servicio que usa VS Code en «Puertos»: un puerto de este equipo sale a una dirección
`https://….devtunnels.ms`. Aquí sólo está lo que se prueba sin red: los argumentos de cada
orden y cómo leer lo que imprime. `tuneles.py` lanza los procesos.

Lo que imprime la CLI se lee con tolerancia (varias formas, sin suponer el orden): un cambio
de texto en una versión nueva no debe dejar el panel mudo. Por eso el estado de un túnel lo
decide el código de salida del proceso, no una frase.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

URL_DESCARGA = "https://aka.ms/TunnelsCliDownload/win-x64"
#: Quién puede entrar (como en VS Code): sólo yo · quien tenga acceso al repositorio · cualquiera.
VISIBILIDADES = ("privado", "repo", "publico")
#: Etiqueta de cada túnel que crea Chimera: así se reconocen al limpiar.
ETIQUETA = "chimera"

_ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")


def sin_color(texto: str) -> str:
    return _ANSI.sub("", texto)


# ── el repositorio de GitHub del proyecto ───────────────────────────────────
_REMOTO = re.compile(r"(?:^|[/@])(?:www\.)?github\.com[:/]([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", re.IGNORECASE)


def repo_github(direccion: str) -> str | None:
    """`dueño/repositorio` de la dirección de un remoto de GitHub (https, ssh o git@), o None."""
    m = _REMOTO.search(direccion.strip())
    return f"{m.group(1)}/{m.group(2)}" if m else None


def remotos_de(config: str) -> dict[str, str]:
    """{nombre: dirección} de los `[remote "x"]` del texto de un `.git/config`."""
    remotos: dict[str, str] = {}
    actual = None
    for linea in config.splitlines():
        t = linea.strip()
        if t.startswith("["):
            m = re.match(r'\[remote\s+"([^"]+)"\s*\]', t)
            actual = m.group(1) if m else None
        elif actual and "=" in t:
            clave, _, valor = t.partition("=")
            if clave.strip().lower() == "url" and actual not in remotos:
                remotos[actual] = valor.strip()
    return remotos


def _config_git(carpeta: Path) -> Path | None:
    """El `.git/config` del proyecto, subiendo por las carpetas; si `.git` es un enlace, el del repositorio común."""
    for base in [carpeta, *carpeta.parents][:10]:
        punto = base / ".git"
        if punto.is_dir():
            return punto / "config"
        if punto.is_file():
            try:
                linea = punto.read_text(encoding="utf-8").strip()
            except OSError:
                return None
            if not linea.startswith("gitdir:"):
                return None
            git = Path(linea[7:].strip())
            git = git if git.is_absolute() else (base / git)
            try:
                comun = (git / "commondir").read_text(encoding="utf-8").strip()
                git = (git / comun).resolve()
            except OSError:
                pass
            return git / "config"
    return None


def repo_de_carpeta(carpeta: str) -> str:
    """El `dueño/repositorio` de GitHub de un proyecto ('' si no tiene remoto de GitHub).
    Lee `.git/config`, sin lanzar git; prefiere `origin`."""
    if not carpeta:
        return ""
    config = _config_git(Path(carpeta))
    if config is None:
        return ""
    try:
        remotos = remotos_de(config.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return ""
    for nombre in ["origin", *remotos]:
        repo = repo_github(remotos.get(nombre, ""))
        if repo:
            return repo
    return ""


# ── órdenes ─────────────────────────────────────────────────────────────────
def argumentos_login() -> list[str]:
    """Entrar con GitHub con código de dispositivo: sirve aunque el navegador no devuelva el control."""
    return ["user", "login", "-g", "-d"]


def argumentos_sesion() -> list[str]:
    return ["user", "show", "-j"]


def argumentos_salir() -> list[str]:
    return ["user", "logout"]


def argumentos_borrar(id_tunel: str) -> list[str]:
    return ["delete", id_tunel, "-f"]


def argumentos_host(puerto: int, visibilidad: str = "privado", repo: str = "", descripcion: str = "") -> list[str]:
    """`devtunnel host` para compartir `puerto`. Sin id, la CLI crea un túnel temporal que se borra al salir."""
    if not 0 < int(puerto) < 65536:
        raise ValueError(f"puerto fuera de rango: {puerto}")
    if visibilidad not in VISIBILIDADES:
        raise ValueError(f"visibilidad desconocida: {visibilidad}")
    args = ["host", "-p", str(int(puerto)), "-l", ETIQUETA]
    if visibilidad == "publico":
        args.append("--allow-anonymous")
    elif visibilidad == "repo":
        if not repo:
            raise ValueError("falta el repositorio de GitHub")
        args += ["--repo", repo]
    if descripcion:
        args += ["-d", descripcion]
    return args


# ── lo que imprime ──────────────────────────────────────────────────────────
def sesion_de(salida: str) -> dict:
    """Quién tiene la sesión abierta, según `user show -j`: {abierta, usuario, proveedor}."""
    texto = sin_color(salida).strip()
    datos = None
    for intento in (texto, texto[texto.find("{"):] if "{" in texto else ""):
        try:
            datos = json.loads(intento)
            break
        except ValueError:
            continue
    if isinstance(datos, dict):
        estado = str(datos.get("status") or datos.get("state") or "")
        claves = {k.lower(): v for k, v in datos.items()}
        usuario = next((str(claves[k]) for k in ("username", "user", "login", "name", "account", "email")
                        if claves.get(k) and not isinstance(claves[k], (dict, list))), "")
        proveedor = str(claves.get("provider") or claves.get("loginprovider") or "")
        if estado:
            abierta = "not logged" not in estado.lower() and "logged out" not in estado.lower()
        else:
            abierta = bool(usuario)
        return {"abierta": abierta, "usuario": usuario if abierta else "", "proveedor": proveedor if abierta else ""}
    if "not logged in" in texto.lower():
        return {"abierta": False, "usuario": "", "proveedor": ""}
    m = re.search(r"logged in as\s+(\S+)(?:\s+using\s+(\w+))?", texto, re.IGNORECASE)
    return {"abierta": bool(m), "usuario": m.group(1).strip(".") if m else "",
            "proveedor": (m.group(2) or "") if m else ""}


_CODIGO = re.compile(r"\b([A-Z0-9]{4}-[A-Z0-9]{4})\b")
_CODIGO_LIBRE = re.compile(r"\bcode[:\s]+([A-Z0-9-]{6,12})\b")


def datos_de_login(linea: str) -> dict:
    """La dirección y el código que pide el inicio de sesión: {url, codigo} (lo que traiga la línea)."""
    t = sin_color(linea)
    datos = {}
    u = re.search(r"https?://[^\s,;]+", t)
    if u:
        datos["url"] = u.group().rstrip(".,;)")
    c = _CODIGO.search(t) or _CODIGO_LIBRE.search(t)
    if c:
        datos["codigo"] = c.group(1)
    return datos


_DEVTUNNELS = re.compile(r"https://[\w.-]+\.devtunnels\.ms(?::\d+)?(?:/[^\s,]*)?", re.IGNORECASE)
_LISTO = re.compile(r"ready to accept connections for tunnel:\s*([\w.-]+)", re.IGNORECASE)
_AVISO_ERROR = re.compile(r"\b(error|failed|unable|denied|unauthori[sz]ed|forbidden|exceeded|limit|login)\b", re.IGNORECASE)


def datos_de_host(linea: str) -> dict:
    """Lo que dice una línea de `devtunnel host`: {url, inspeccion, id, listo, error} (lo que traiga)."""
    t = sin_color(linea).strip()
    r: dict = {}
    urls = [u.rstrip(".,;") for u in _DEVTUNNELS.findall(t)]
    inspeccion = [u for u in urls if "inspect" in u.lower()]
    publicas = [u for u in urls if u not in inspeccion]
    if inspeccion:
        r["inspeccion"] = inspeccion[0]
    if publicas:
        # La de `<id>-<puerto>.<región>` es la limpia (sin :puerto): la que se comparte.
        limpias = [u for u in publicas if re.search(r"-\d+\.[\w-]+\.devtunnels\.ms/?$", u, re.IGNORECASE)]
        r["url"] = (limpias or publicas)[0]
    m = _LISTO.search(t)
    if m:
        r["listo"] = True
        r["id"] = m.group(1).rstrip(".")
    elif t and _AVISO_ERROR.search(t) and not urls:
        r["error"] = t
    return r


def url_publica(id_tunel: str, puerto: int) -> str:
    """La dirección pública de un puerto de un túnel: `https://<nombre>-<puerto>.<región>.devtunnels.ms`."""
    nombre, _, region = id_tunel.partition(".")
    return f"https://{nombre}-{puerto}.{region}.devtunnels.ms" if nombre and region else ""
