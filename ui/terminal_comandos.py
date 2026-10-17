"""
terminal_comandos.py — qué comandos existen en cada shell: para completar la
primera palabra, las opciones (`-r`, `--amend`…) y avisar de un nombre mal escrito.

Tres fuentes, de la más barata a la más cara:

    los internos     cd, dir, Get-ChildItem, export…, con lo que hacen en español
    el PATH          los programas de sus carpetas (con PATHEXT), releídos sólo
                     si alguna carpeta cambió
    el perfil        alias, funciones y módulos que añade el del usuario: se le
                     pregunta UNA vez a la shell, en segundo plano y sin ventana,
                     y se guarda en disco hasta que cambie el perfil o pase un día

Sin lo del perfil no se sabe todo lo que existe: entonces sólo se avisa de lo que
se parece mucho a algo conocido (una errata), nunca de «no existe». Sin Qt.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import time
from collections import Counter
from pathlib import Path

from ..core.store import registry

#: Las pruebas lo apagan (y `CHIMERA_SIN_SONDEO=1`): preguntar al perfil abre una shell.
SONDEAR = os.environ.get("CHIMERA_SIN_SONDEO", "") != "1"
_SONDEO_FILE = registry.HOME / "terminal_comandos.json"
_SONDEO_VIGENCIA = 86400.0

# ── lo que trae cada shell ──────────────────────────────────────────────────
_PWSH_CMDLETS = {
    "Get-ChildItem": "listar archivos y carpetas", "Set-Location": "cambiar de carpeta",
    "Get-Location": "carpeta actual", "Push-Location": "entrar guardando la carpeta",
    "Pop-Location": "volver a la carpeta guardada", "Get-Content": "ver un archivo",
    "Set-Content": "escribir un archivo", "Add-Content": "añadir a un archivo",
    "New-Item": "crear archivo o carpeta", "Remove-Item": "borrar", "Copy-Item": "copiar",
    "Move-Item": "mover", "Rename-Item": "renombrar", "Test-Path": "¿existe la ruta?",
    "Resolve-Path": "ruta completa", "Get-Item": "datos de un archivo", "Invoke-Item": "abrir con su programa",
    "Select-String": "buscar texto (como grep)", "Select-Object": "elegir columnas o las primeras",
    "Where-Object": "filtrar", "ForEach-Object": "para cada elemento", "Sort-Object": "ordenar",
    "Measure-Object": "contar y sumar", "Group-Object": "agrupar", "Format-Table": "en tabla",
    "Format-List": "en lista", "Out-File": "guardar la salida", "Out-Null": "descartar la salida",
    "Write-Host": "escribir en pantalla", "Write-Output": "devolver un valor", "Clear-Host": "limpiar la pantalla",
    "Get-Process": "procesos", "Stop-Process": "terminar un proceso", "Start-Process": "lanzar un programa",
    "Get-Service": "servicios", "Get-Command": "dónde está un comando", "Get-Help": "ayuda de un comando",
    "Get-History": "historial", "Invoke-History": "repetir del historial", "Get-Date": "fecha y hora",
    "Start-Sleep": "esperar", "Invoke-WebRequest": "descargar o llamar a una URL",
    "Invoke-RestMethod": "llamar a una API", "ConvertTo-Json": "a JSON", "ConvertFrom-Json": "desde JSON",
    "Expand-Archive": "descomprimir .zip", "Compress-Archive": "comprimir en .zip", "Test-Connection": "ping",
    "Import-Module": "cargar un módulo", "Get-Module": "módulos", "Install-Module": "instalar un módulo",
    "Set-ExecutionPolicy": "permitir scripts", "Get-ExecutionPolicy": "qué scripts se permiten",
    "Get-Variable": "variables", "Set-Variable": "dar valor a una variable", "Get-Member": "qué tiene un objeto",
    "Get-Alias": "alias", "Set-Alias": "crear un alias", "Tee-Object": "guardar y seguir",
    "Get-FileHash": "hash de un archivo", "Get-Clipboard": "leer el portapapeles", "Set-Clipboard": "copiar al portapapeles",
    "Get-PSReadLineOption": "opciones de la línea", "Set-PSReadLineOption": "cambiar opciones de la línea",
}
_PWSH_ALIAS = {
    "ls": "Get-ChildItem", "dir": "Get-ChildItem", "gci": "Get-ChildItem", "cd": "Set-Location",
    "sl": "Set-Location", "chdir": "Set-Location", "pwd": "Get-Location", "gl": "Get-Location",
    "pushd": "Push-Location", "popd": "Pop-Location", "cat": "Get-Content", "type": "Get-Content",
    "gc": "Get-Content", "ni": "New-Item", "md": "mkdir", "rm": "Remove-Item", "del": "Remove-Item",
    "erase": "Remove-Item", "rd": "Remove-Item", "rmdir": "Remove-Item", "ri": "Remove-Item",
    "cp": "Copy-Item", "copy": "Copy-Item", "cpi": "Copy-Item", "mv": "Move-Item", "move": "Move-Item",
    "mi": "Move-Item", "ren": "Rename-Item", "rni": "Rename-Item", "ii": "Invoke-Item", "sls": "Select-String",
    "select": "Select-Object", "where": "Where-Object", "?": "Where-Object", "foreach": "ForEach-Object",
    "%": "ForEach-Object", "sort": "Sort-Object", "measure": "Measure-Object", "ft": "Format-Table",
    "fl": "Format-List", "echo": "Write-Output", "write": "Write-Output", "cls": "Clear-Host",
    "clear": "Clear-Host", "ps": "Get-Process", "gps": "Get-Process", "kill": "Stop-Process", "spps": "Stop-Process",
    "start": "Start-Process", "saps": "Start-Process", "gcm": "Get-Command", "man": "Get-Help", "help": "Get-Help",
    "h": "Get-History", "history": "Get-History", "r": "Invoke-History", "sleep": "Start-Sleep",
    "iwr": "Invoke-WebRequest", "irm": "Invoke-RestMethod", "curl": "Invoke-WebRequest",
    "wget": "Invoke-WebRequest", "gm": "Get-Member", "gal": "Get-Alias", "tee": "Tee-Object",
    "ipmo": "Import-Module", "gv": "Get-Variable", "sv": "Set-Variable", "set": "Set-Variable", "gi": "Get-Item",
    "rvpa": "Resolve-Path", "iex": "Invoke-Expression", "exit": "", "mkdir": "",
}
_PWSH_PALABRAS = ("if", "else", "elseif", "foreach", "for", "while", "do", "until", "switch", "function",
                  "filter", "param", "return", "try", "catch", "finally", "throw", "break", "continue", "exit",
                  "begin", "process", "end", "class", "enum", "using", "trap", "in", "data", "dynamicparam")
_CMD_INTERNOS = {
    "cd": "cambiar de carpeta", "chdir": "cambiar de carpeta", "cls": "limpiar la pantalla",
    "dir": "listar archivos", "echo": "escribir un texto", "set": "variables de entorno",
    "type": "ver un archivo", "copy": "copiar", "move": "mover", "del": "borrar archivos",
    "erase": "borrar archivos", "ren": "renombrar", "rename": "renombrar", "md": "crear carpeta",
    "mkdir": "crear carpeta", "rd": "borrar carpeta", "rmdir": "borrar carpeta", "pushd": "entrar guardando la carpeta",
    "popd": "volver a la carpeta guardada", "exit": "cerrar", "start": "abrir en otra ventana",
    "call": "llamar a otro .bat", "if": "condición", "for": "repetir", "goto": "saltar a una etiqueta",
    "title": "título de la ventana", "ver": "versión de Windows", "vol": "datos del disco", "path": "ver o cambiar el PATH",
    "prompt": "cambiar el prompt", "pause": "esperar una tecla", "color": "colores", "mklink": "crear un enlace",
    "assoc": "asociaciones de archivos", "ftype": "tipos de archivo", "setlocal": "variables locales",
    "endlocal": "fin de las variables locales", "shift": "mover los parámetros", "rem": "comentario",
    "break": "Ctrl+C", "verify": "verificar escrituras", "date": "fecha", "time": "hora",
}
_BASH_INTERNOS = {
    "cd": "cambiar de carpeta", "echo": "escribir un texto", "export": "variable de entorno",
    "source": "ejecutar en esta shell", ".": "ejecutar en esta shell", "alias": "crear un alias",
    "unalias": "quitar un alias", "pwd": "carpeta actual", "exit": "cerrar", "history": "historial",
    "type": "qué es un comando", "printf": "escribir con formato", "read": "leer una línea", "set": "opciones",
    "unset": "borrar una variable", "test": "comprobar", "[": "comprobar", "[[": "comprobar", "true": "verdadero",
    "false": "falso", "eval": "evaluar", "exec": "sustituir la shell", "jobs": "trabajos", "fg": "traer al frente",
    "bg": "seguir detrás", "kill": "terminar un proceso", "wait": "esperar", "trap": "al recibir una señal",
    "ulimit": "límites", "umask": "permisos por defecto", "declare": "declarar", "local": "variable local",
    "return": "volver", "shift": "mover los parámetros", "help": "ayuda", "hash": "caché de rutas",
    "pushd": "entrar guardando la carpeta", "popd": "volver a la carpeta guardada", "dirs": "carpetas guardadas",
    "command": "sin alias ni funciones", "builtin": "el interno", "let": "aritmética", "times": "tiempos",
}
_BASH_PALABRAS = ("if", "then", "else", "elif", "fi", "case", "esac", "for", "while", "until", "do", "done",
                  "function", "select", "time", "in", "!", "{", "}")

#: Opciones con su explicación: «comando» o «comando subcomando» (en minúsculas).
OPCIONES: dict[str, tuple[tuple[str, str], ...]] = {
    "git status": (("-s", "resumido"), ("-b", "con la rama"), ("--short", "resumido"), ("--ignored", "con lo ignorado")),
    "git add": (("-A", "todo, también lo borrado"), (".", "todo lo de esta carpeta"), ("-p", "trozo a trozo"),
                ("-u", "sólo lo que ya seguía git"), ("-n", "probar sin hacerlo")),
    "git commit": (("-m", "con este mensaje"), ("-a", "con todos los cambios"), ("--amend", "rehacer el último"),
                   ("--no-edit", "sin cambiar el mensaje"), ("-v", "viendo los cambios")),
    "git push": (("-u", "y seguir esa rama"), ("--force-with-lease", "forzar sin pisar lo ajeno"),
                 ("--tags", "con las etiquetas"), ("--set-upstream", "y seguir esa rama"), ("origin", "al remoto origin")),
    "git pull": (("--rebase", "poniendo lo tuyo encima"), ("--ff-only", "sólo si avanza sin fusionar")),
    "git fetch": (("--all", "de todos los remotos"), ("--prune", "olvidar ramas borradas"), ("--tags", "con etiquetas")),
    "git log": (("--oneline", "una línea por commit"), ("--graph", "con el árbol"), ("--all", "todas las ramas"),
                ("-n", "sólo los últimos N"), ("--stat", "archivos tocados"), ("-p", "con los cambios")),
    "git diff": (("--staged", "lo preparado"), ("--stat", "resumen"), ("--name-only", "sólo nombres"),
                 ("--word-diff", "por palabras")),
    "git checkout": (("-b", "crear la rama y cambiar"), ("--", "restaurar archivos"), ("-", "la rama anterior")),
    "git switch": (("-c", "crear la rama y cambiar"), ("-", "la rama anterior")),
    "git branch": (("-a", "también las remotas"), ("-d", "borrar (si está fusionada)"), ("-D", "borrar a la fuerza"),
                   ("-m", "renombrar"), ("-v", "con el último commit")),
    "git reset": (("--soft", "deshacer el commit, conservar todo preparado"), ("--mixed", "deshacer y despreparar"),
                  ("--hard", "deshacer y PERDER los cambios"), ("HEAD~1", "el último commit")),
    "git merge": (("--no-ff", "siempre con commit de fusión"), ("--squash", "en un solo commit"),
                  ("--abort", "cancelar la fusión")),
    "git rebase": (("-i", "interactivo"), ("--continue", "seguir"), ("--abort", "cancelar"), ("--skip", "saltar este")),
    "git restore": (("--staged", "despreparar"), ("--source", "desde un commit"), (".", "todo")),
    "git clone": (("--depth", "sólo los últimos commits"), ("--branch", "esa rama")),
    "git tag": (("-a", "anotada"), ("-d", "borrar"), ("-l", "listar")),
    "git stash": (("push", "guardar"), ("pop", "recuperar y quitar"), ("list", "listar"), ("apply", "recuperar"),
                  ("drop", "tirar"), ("show", "ver"), ("clear", "tirar todo"), ("-u", "también lo nuevo")),
    "git remote": (("-v", "con sus direcciones"), ("add", "añadir"), ("remove", "quitar"), ("rename", "renombrar"),
                   ("set-url", "cambiar la dirección")),
    "pip": (("install", "instalar"), ("uninstall", "desinstalar"), ("list", "lo instalado"), ("show", "datos de un paquete"),
            ("freeze", "lista para requirements.txt"), ("--version", "versión")),
    "pip install": (("-r", "desde requirements.txt"), ("-U", "actualizar"), ("--upgrade", "actualizar"),
                    ("-e", "editable (en desarrollo)"), ("--user", "sólo para ti")),
    "python": (("-m", "ejecutar un módulo"), ("-c", "ejecutar este código"), ("-V", "versión"),
               ("-i", "y quedarse en la consola"), ("-u", "sin búfer"), ("-X", "opción de CPython")),
    "py": (("-3", "Python 3"), ("-m", "ejecutar un módulo"), ("-0", "versiones instaladas"), ("-c", "este código")),
    "npm install": (("-D", "de desarrollo"), ("-g", "global"), ("--save-exact", "versión exacta")),
    "pytest": (("-k", "las que encajan con"), ("-x", "parar al primer fallo"), ("-q", "menos texto"),
               ("-v", "más texto"), ("-s", "ver los print"), ("--lf", "sólo las que fallaron")),
    "get-childitem": (("-Recurse", "también subcarpetas"), ("-Force", "también ocultos"), ("-Filter", "por patrón"),
                      ("-Name", "sólo nombres"), ("-File", "sólo archivos"), ("-Directory", "sólo carpetas")),
    "remove-item": (("-Recurse", "con lo que hay dentro"), ("-Force", "también ocultos y de sólo lectura"),
                    ("-WhatIf", "decir qué borraría")),
    "copy-item": (("-Recurse", "con lo que hay dentro"), ("-Force", "sobrescribir"), ("-Destination", "adónde")),
    "move-item": (("-Destination", "adónde"), ("-Force", "sobrescribir")),
    "select-string": (("-Pattern", "qué buscar"), ("-Path", "dónde"), ("-SimpleMatch", "texto literal"),
                      ("-CaseSensitive", "distinguir mayúsculas"), ("-Context", "líneas alrededor")),
    "get-content": (("-Tail", "las últimas N líneas"), ("-Wait", "seguir lo que se añade"),
                    ("-TotalCount", "las primeras N"), ("-Encoding", "codificación")),
    "new-item": (("-ItemType", "File o Directory"), ("-Force", "crear lo que falte"), ("-Name", "nombre")),
    "start-process": (("-FilePath", "programa"), ("-ArgumentList", "argumentos"), ("-Wait", "esperar"),
                      ("-Verb", "RunAs: como administrador")),
    "invoke-webrequest": (("-Uri", "dirección"), ("-OutFile", "guardar en"), ("-Method", "GET, POST…")),
    "stop-process": (("-Name", "por nombre"), ("-Id", "por número"), ("-Force", "sin preguntar")),
    "dir": (("/s", "también subcarpetas"), ("/b", "sólo nombres"), ("/a", "también ocultos"), ("/o", "ordenado"),
            ("/w", "a lo ancho"), ("/p", "por páginas")),
    "del": (("/s", "también en subcarpetas"), ("/q", "sin preguntar"), ("/f", "también de sólo lectura")),
    "rmdir": (("/s", "con lo que hay dentro"), ("/q", "sin preguntar")),
    "copy": (("/y", "sobrescribir sin preguntar"),),
    "xcopy": (("/e", "con subcarpetas (vacías también)"), ("/i", "destino es carpeta"), ("/y", "sin preguntar")),
    "robocopy": (("/e", "con subcarpetas"), ("/mir", "espejo: borra lo que sobra"), ("/z", "reanudable")),
    "ls": (("-l", "en detalle"), ("-a", "también ocultos"), ("-la", "detalle y ocultos"), ("-h", "tamaños legibles"),
           ("-R", "también subcarpetas"), ("-t", "por fecha")),
    "rm": (("-r", "con lo que hay dentro"), ("-f", "sin preguntar"), ("-rf", "todo, sin preguntar"), ("-i", "preguntando")),
    "cp": (("-r", "con lo que hay dentro"), ("-i", "preguntando")),
    "mkdir": (("-p", "crear lo que falte"),),
    "grep": (("-r", "en carpetas"), ("-i", "sin distinguir mayúsculas"), ("-n", "con número de línea"),
             ("-v", "lo que NO encaja"), ("-E", "expresión extendida"), ("-l", "sólo archivos")),
    "tail": (("-f", "seguir lo que se añade"), ("-n", "las últimas N")),
}
#: Las opciones de los internos de cmd van con «/»; el resto de comandos con «-».
_RD = {"rd": "rmdir", "erase": "del"}
for _a, _b in _RD.items():
    OPCIONES[_a] = OPCIONES[_b]
for _alias, _cmdlet in _PWSH_ALIAS.items():
    if _cmdlet and _cmdlet.lower() in OPCIONES and _alias not in OPCIONES:
        OPCIONES["pwsh:" + _alias] = OPCIONES[_cmdlet.lower()]


# ── el PATH ─────────────────────────────────────────────────────────────────
def raiz_git() -> Path | None:
    """La carpeta de Git para Windows (la que tiene usr\\bin), si está."""
    for candidato in (shutil.which("git.exe"), shutil.which("bash.exe"),
                      r"C:\Program Files\Git\cmd\git.exe", r"C:\Program Files (x86)\Git\cmd\git.exe"):
        if not candidato or "system32" in candidato.lower():
            continue
        for carpeta in Path(candidato).resolve().parents:
            if (carpeta / "usr" / "bin").is_dir():
                return carpeta
    return None


def _carpetas(estilo: str) -> list[str]:
    rutas = [p.strip().strip('"') for p in os.environ.get("PATH", "").split(os.pathsep) if p.strip()]
    if estilo == "bash" and (git := raiz_git()):
        rutas = [str(git / "usr" / "bin"), str(git / "mingw64" / "bin")] + rutas
    vistas, salida = set(), []
    for ruta in rutas:
        clave = os.path.normcase(ruta)
        if clave not in vistas:
            vistas.add(clave)
            salida.append(ruta)
    return salida


def _extensiones(estilo: str) -> tuple[str, ...]:
    exts = [e.lower() for e in os.environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD").split(";") if e.strip()]
    if estilo == "pwsh":
        exts.append(".ps1")
    return tuple(exts)


_PATH_CACHE: dict[str, tuple[float, tuple, dict]] = {}


def programas(estilo: str) -> dict[str, tuple[str, str]]:
    """Clave en minúsculas → (nombre, carpeta) de lo que se ejecuta desde el PATH. El primero
    gana, como al ejecutar. Se relee sólo si cambió alguna carpeta (o el PATH)."""
    carpetas = _carpetas(estilo)
    clave = estilo + "|" + os.pathsep.join(carpetas)
    ahora = time.monotonic()
    guardado = _PATH_CACHE.get(clave)
    if guardado and ahora - guardado[0] < 10:
        return guardado[2]
    marcas = tuple(_mtime(c) for c in carpetas)
    if guardado and guardado[1] == marcas:
        _PATH_CACHE[clave] = (ahora, marcas, guardado[2])
        return guardado[2]
    exts = _extensiones(estilo)
    salida: dict[str, tuple[str, str]] = {}
    for carpeta in carpetas:
        try:
            entradas = list(os.scandir(carpeta))
        except OSError:
            continue
        for e in entradas:
            nombre = e.name
            bajo = nombre.lower()
            base, ext = os.path.splitext(bajo)
            if estilo == "bash":
                # bash ejecuta los .exe sin la extensión y los guiones sin ninguna.
                if ext == ".exe":
                    salida.setdefault(base, (nombre[:-4], carpeta))
                elif not ext or ext == ".sh":
                    if e.is_file():
                        salida.setdefault(bajo, (nombre, carpeta))
                continue
            if ext in exts:
                salida.setdefault(base, (nombre[: len(base)], carpeta))
                salida.setdefault(bajo, (nombre, carpeta))
    _PATH_CACHE[clave] = (ahora, marcas, salida)
    return salida


def _mtime(ruta: str) -> float:
    try:
        return os.stat(ruta).st_mtime
    except OSError:
        return 0.0


# ── lo que añade el perfil (en segundo plano) ───────────────────────────────
_SONDEOS: dict[str, dict] = {}
_EN_MARCHA: set[str] = set()
_CERROJO = threading.Lock()
_INICIO, _FIN = "CHIMERA-COMANDOS-INICIO", "CHIMERA-COMANDOS-FIN"
_PWSH_SONDA = (f"$ErrorActionPreference='SilentlyContinue'; [Console]::OutputEncoding=[Text.Encoding]::UTF8; "
               f"'{_INICIO}'; Get-Command -CommandType Alias,Function,Filter,Cmdlet | ForEach-Object {{ "
               f"$_.CommandType.ToString().Substring(0,1) + '|' + $_.Name + '|' + "
               f"$(if ($_.CommandType -eq 'Alias') {{ $_.Definition }} else {{ $_.Source }}) }}; '{_FIN}'")
_BASH_SONDA = (f"echo {_INICIO}; compgen -a | sed 's/^/A|/'; compgen -A function | sed 's/^/F|/'; echo {_FIN}")


def _perfiles(shell_id: str) -> list[Path]:
    documentos = [Path.home() / "Documents"]
    if os.environ.get("OneDrive"):
        documentos.append(Path(os.environ["OneDrive"]) / "Documents")
    if shell_id == "bash":
        return [Path.home() / n for n in (".bashrc", ".bash_profile", ".profile", ".bash_aliases")]
    carpeta = "PowerShell" if shell_id == "pwsh" else "WindowsPowerShell"
    return [d / carpeta / n for d in documentos for n in ("Microsoft.PowerShell_profile.ps1", "profile.ps1")]


def _firma(shell_id: str, exe: str) -> str:
    return exe.lower() + "|" + "|".join(f"{int(_mtime(str(p)))}" for p in _perfiles(shell_id))


def _exe(shell_id: str) -> str:
    if shell_id == "bash":
        git = raiz_git()
        return str(git / "bin" / "bash.exe") if git and (git / "bin" / "bash.exe").is_file() else ""
    return shutil.which("pwsh.exe" if shell_id == "pwsh" else "powershell.exe") or ""


def _leer_disco() -> dict:
    try:
        datos = json.loads(_SONDEO_FILE.read_text(encoding="utf-8"))
        return datos if isinstance(datos, dict) else {}
    except (OSError, ValueError):
        return {}


def _sondear(shell_id: str, exe: str, firma: str) -> None:
    try:
        argv = ([exe, "-lic", _BASH_SONDA] if shell_id == "bash"
                else [exe, "-NoLogo", "-NonInteractive", "-Command", _PWSH_SONDA])
        env = dict(os.environ, NO_COLOR="1", TERM="dumb")
        hecho = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=30, stdin=subprocess.DEVNULL, env=env,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        texto = hecho.stdout
        if _INICIO not in texto or _FIN not in texto:
            return
        cuerpo = texto.split(_INICIO, 1)[1].split(_FIN, 1)[0]
        nombres: dict[str, list[str]] = {}
        for linea in cuerpo.splitlines():
            partes = linea.strip().split("|", 2)
            if len(partes) >= 2 and partes[1]:
                tipo = {"A": "alias", "F": "función", "C": "cmdlet"}.get(partes[0], "función")
                nombres.setdefault(partes[1].lower(), [partes[1], tipo, partes[2] if len(partes) > 2 else ""])
        if not nombres:
            return
        entrada = {"firma": firma, "cuando": time.time(), "nombres": nombres}
        with _CERROJO:
            _SONDEOS[shell_id] = entrada
            datos = _leer_disco()
            datos[shell_id] = entrada
            try:
                _SONDEO_FILE.parent.mkdir(parents=True, exist_ok=True)
                temporal = _SONDEO_FILE.with_suffix(".json.tmp")
                temporal.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
                os.replace(temporal, _SONDEO_FILE)
            except OSError:
                pass
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    finally:
        with _CERROJO:
            _EN_MARCHA.discard(shell_id)


def sondeados(shell_id: str) -> dict[str, list[str]] | None:
    """Lo que añade el perfil ({clave: [nombre, tipo, detalle]}), o `None` mientras no se
    sepa. Lo guardado vale aunque esté viejo; si lo está, se vuelve a preguntar detrás."""
    if shell_id not in ("pwsh", "powershell", "bash"):
        return None
    with _CERROJO:
        entrada = _SONDEOS.get(shell_id)
    if entrada is None:
        entrada = _leer_disco().get(shell_id)
        if isinstance(entrada, dict) and isinstance(entrada.get("nombres"), dict):
            with _CERROJO:
                _SONDEOS[shell_id] = entrada
        else:
            entrada = None
    if SONDEAR:
        exe = _exe(shell_id)
        firma = _firma(shell_id, exe) if exe else ""
        viejo = entrada is None or entrada.get("firma") != firma \
            or time.time() - float(entrada.get("cuando", 0)) > _SONDEO_VIGENCIA
        if exe and viejo:
            with _CERROJO:
                lanzar = shell_id not in _EN_MARCHA
                _EN_MARCHA.add(shell_id)
            if lanzar:
                threading.Thread(target=_sondear, args=(shell_id, exe, firma), daemon=True,
                                 name=f"chimera-sondeo-{shell_id}").start()
    return entrada["nombres"] if entrada else None


# ── consultas ───────────────────────────────────────────────────────────────
def id_shell(shell: str) -> str:
    """«pwsh», «powershell» (la 5.1), «cmd» o «bash», venga el id o el nombre visible."""
    s = (shell or "").lower()
    if "bash" in s:
        return "bash"
    if s == "cmd" or "símbolo" in s or "simbolo" in s:
        return "cmd"
    if s == "powershell" or "windows powershell" in s:
        return "powershell"
    return "pwsh"


_CATALOGOS: dict[str, tuple[object, object, dict]] = {}


def catalogo(shell: str) -> dict[str, tuple[str, str, str]]:
    """Clave en minúsculas → (nombre, tipo, detalle) de todo lo que se sabe que existe.
    Se rehace sólo si cambió el PATH o lo del perfil: se consulta en cada tecla."""
    sid = id_shell(shell)
    estilo = "pwsh" if sid in ("pwsh", "powershell") else sid
    del_path, del_perfil = programas(estilo), sondeados(sid)
    hecho = _CATALOGOS.get(sid)
    if hecho and hecho[0] is del_path and hecho[1] is del_perfil:
        return hecho[2]
    salida: dict[str, tuple[str, str, str]] = {}
    for clave, (nombre, carpeta) in del_path.items():
        salida[clave] = (nombre, "programa", carpeta)
    if estilo == "pwsh":
        for nombre, detalle in _PWSH_CMDLETS.items():
            salida[nombre.lower()] = (nombre, "cmdlet", detalle)
        for alias, destino in _PWSH_ALIAS.items():
            detalle = _PWSH_CMDLETS.get(destino, "") if destino else ""
            salida[alias] = (alias, "alias", (f"{destino} · {detalle}" if detalle else destino) or "interno")
        for palabra in _PWSH_PALABRAS:
            salida.setdefault(palabra, (palabra, "palabra", "del lenguaje"))
    elif estilo == "cmd":
        for nombre, detalle in _CMD_INTERNOS.items():
            salida[nombre] = (nombre, "interno", detalle)
    else:
        for nombre, detalle in _BASH_INTERNOS.items():
            salida[nombre] = (nombre, "interno", detalle)
        for palabra in _BASH_PALABRAS:
            salida.setdefault(palabra, (palabra, "palabra", "del lenguaje"))
    for clave, datos in (del_perfil or {}).items():
        nombre, tipo, detalle = (list(datos) + ["", "", ""])[:3]
        if clave in salida and (salida[clave][1] != "programa" or tipo == "cmdlet"):
            continue
        salida[clave] = (nombre, tipo, (f"alias de {detalle}" if tipo == "alias" and detalle else detalle))
    _CATALOGOS[sid] = (del_path, del_perfil, salida)
    return salida


def fiable(shell: str) -> bool:
    """¿Se sabe TODO lo que existe? cmd sí (internos + PATH); las otras sólo con lo del perfil."""
    sid = id_shell(shell)
    return sid == "cmd" or sondeados(sid) is not None


def distancia(a: str, b: str, tope: int = 3) -> int:
    """Erratas: letras cambiadas, de más, de menos o dos traspuestas (Damerau-Levenshtein)."""
    a, b = a.lower(), b.lower()
    if abs(len(a) - len(b)) > tope:
        return tope + 1
    previa, actual = None, list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        antes, previa, actual = previa, actual, [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            coste = 0 if a[i - 1] == b[j - 1] else 1
            actual[j] = min(previa[j] + 1, actual[j - 1] + 1, previa[j - 1] + coste)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1] and antes is not None:
                actual[j] = min(actual[j], antes[j - 2] + 1)
        if min(actual) > tope:
            return tope + 1
    return actual[-1]


def parecidos(nombre: str, candidatos, maximo: int = 3) -> list[str]:
    """Los nombres a una errata de `nombre` (dos si es largo), los más cercanos primero."""
    tope = 1 if len(nombre) <= 4 else 2
    hallados = []
    for candidato in candidatos:
        if candidato.lower() == nombre.lower() or len(candidato) < 2:
            continue
        d = distancia(nombre, candidato, tope)
        if d <= tope:
            # A igual distancia, el que empieza igual (la primera letra casi nunca es la errata), el
            # que tiene las mismas letras (`gti` → `git`, dos cambiadas de sitio, antes que `gci`)
            # y el del mismo largo.
            a, b = Counter(nombre.lower()), Counter(candidato.lower())
            hallados.append((d, candidato[:1].lower() != nombre[:1].lower(), sum(((a - b) + (b - a)).values()),
                             abs(len(candidato) - len(nombre)), len(candidato), candidato))
    hallados.sort()
    return [h[-1] for h in hallados[:maximo]]


def opciones(comando: str, sub: str, shell: str) -> tuple[tuple[str, str], ...]:
    """Las opciones conocidas de `comando` (y su subcomando)."""
    c = comando.lower()
    if sub and f"{c} {sub.lower()}" in OPCIONES:
        return OPCIONES[f"{c} {sub.lower()}"]
    sid = id_shell(shell)
    if sid in ("pwsh", "powershell") and "pwsh:" + c in OPCIONES:
        return OPCIONES["pwsh:" + c]
    if c in ("ls", "rm", "cp", "mkdir", "grep", "tail") and sid != "bash":
        return ()        # en PowerShell y cmd esos nombres son otra cosa
    if c in ("dir", "del", "rmdir", "rd", "erase", "copy") and sid != "cmd":
        return ()
    return OPCIONES.get(c, ())
