"""
terminal_errores.py — el error que acaba de escribir un comando, leído de su salida.

Cuando un comando falla, el panel le pasa lo que escribió y aquí se busca el
error de verdad: dónde (archivo, línea y columna, para abrirlo en el editor) y
qué significa, en palabras llanas. Entiende:

    Python      el traceback entero o el SyntaxError (con su «^»), explicado
                como lo explica el depurador
    compiladores  MSVC y tsc «archivo(línea,col): error …»; gcc, clang, rustc,
                eslint… «archivo:línea:col: error: …»
    Node        «TypeError: …» con la primera línea de la pila que es tuya
    PowerShell  «no se reconoce como nombre de un cmdlet…», «At archivo:línea»
    cmd         «no se reconoce como un comando interno o externo»

Sin Qt: se prueba con textos.
"""
from __future__ import annotations

import builtins
import importlib.util
import os
import re
from pathlib import Path

_DEPURADOR = Path(__file__).resolve().parents[1] / "resources" / "depurador" / "chimera_depurar.py"
_explicar = None


def explicar_python(tipo: str, mensaje: str) -> str:
    """Lo que dice el depurador de CODE de ese error (la misma explicación, sin ejecutar nada)."""
    global _explicar
    if _explicar is None:
        try:
            spec = importlib.util.spec_from_file_location("chimera_depurar_explicar", _DEPURADOR)
            modulo = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(modulo)
            _explicar = modulo.explicar
        except (OSError, ImportError, AttributeError, SyntaxError):
            _explicar = False
    clase = getattr(builtins, tipo, None)
    if not _explicar or not (isinstance(clase, type) and issubclass(clase, BaseException)):
        return ""
    try:
        error = clase(mensaje)
        if isinstance(error, SyntaxError):
            error.msg = mensaje
        return _explicar(error)
    except Exception:          # un constructor raro (UnicodeDecodeError…): sin explicación
        return ""


def _ruta(texto: str, cwd: str) -> str:
    texto = texto.strip().strip('"')
    if not texto or texto.startswith("<"):
        return ""
    ruta = Path(texto)
    if not ruta.is_absolute() and cwd:
        ruta = Path(cwd) / ruta
    return str(ruta) if ruta.is_file() else ""


def _python(lineas: list[str], cwd: str) -> dict | None:
    final = None
    for k in range(len(lineas) - 1, -1, -1):
        m = re.match(r"^([A-Za-z_][\w.]*(?:Error|Exception|Warning|Exit|Interrupt|Iteration))(?::\s?(.*))?$",
                     lineas[k].strip())
        if m:
            final = (k, m.group(1), m.group(2) or "")
            break
    if final is None:
        return None
    k, tipo, mensaje = final
    ruta, linea, columna = "", 0, 0
    # El último «File "…", line N» que es un archivo de verdad (y mejor si no es de la librería).
    candidatos = []
    for j in range(k):
        m = re.search(r'File "([^"]+)", line (\d+)', lineas[j])
        if m and (r := _ruta(m.group(1), cwd)):
            candidatos.append((r, int(m.group(2)), j))
    if candidatos:
        propios = [c for c in candidatos if "site-packages" not in c[0] and "\\Lib\\" not in c[0]]
        ruta, linea, donde = (propios or candidatos)[-1]
        # El «^» de debajo del código: su columna. Python enseña la línea sin su sangría
        # (y con la suya propia), así que se cuenta desde el texto y se suma la del archivo.
        for j in range(donde + 2, min(k, donde + 5)):
            m = re.match(r"^(\s*)[\^~]+", lineas[j])
            if m:
                mostrada = lineas[j - 1]
                desplazada = len(mostrada) - len(mostrada.lstrip())
                try:
                    fuente = Path(ruta).read_text(encoding="utf-8", errors="replace").splitlines()[linea - 1]
                    propia = len(fuente) - len(fuente.lstrip())
                except (OSError, IndexError):
                    propia = 0
                columna = max(1, len(m.group(1)) - desplazada + propia + 1)
                break
    # Sin traceback ni «File …» no es Python: un «Error: …» cualquiera de otro programa.
    if not candidatos and not any("Traceback (most recent call last)" in l for l in lineas[:k]):
        return None
    corto = tipo.split(".")[-1]
    return {"herramienta": "Python", "tipo": corto, "mensaje": mensaje, "ruta": ruta, "linea": linea,
            "columna": columna, "explicacion": explicar_python(corto, mensaje)}


_COMPILADOR = [
    # MSVC, tsc, C#: archivo(línea[,col]): error CÓDIGO: mensaje
    re.compile(r"^\s*(?P<ruta>(?:[A-Za-z]:)?[^:()<>|?*\"]+?)\((?P<linea>\d+)(?:,(?P<col>\d+))?\)\s*:\s*"
               r"(?:fatal\s+)?error\s*(?P<codigo>[A-Z]+\d+)?\s*:\s*(?P<msg>.+)$", re.I),
    # gcc, clang, rustc (tras «-->»), go, eslint unix, mypy: archivo:línea[:col]: error: mensaje
    re.compile(r"^\s*(?:-->\s*)?(?P<ruta>(?:[A-Za-z]:)?[^:<>|?*\"]+?):(?P<linea>\d+)(?::(?P<col>\d+))?:?\s*"
               r"(?:fatal\s+)?error(?:\[(?P<codigo>\w+)\])?\s*:?\s*(?P<msg>.*)$", re.I),
]


def _compilador(lineas: list[str], cwd: str) -> dict | None:
    explicacion = "El compilador se para aquí. Arregla este primero: los siguientes suelen ser consecuencia de él."
    for k, linea in enumerate(lineas):
        # rustc: «error[E0425]: mensaje» y, debajo, « --> src/main.rs:2:5».
        r = re.match(r"^error(?:\[(\w+)\])?: (.+)$", linea.strip())
        if r:
            for siguiente in lineas[k + 1:k + 4]:
                p = re.match(r"^\s*-->\s*(.+?):(\d+):(\d+)$", siguiente)
                if p and (ruta := _ruta(p.group(1), cwd)):
                    return {"herramienta": "compilador", "tipo": r.group(1) or "error", "mensaje": r.group(2),
                            "ruta": ruta, "linea": int(p.group(2)), "columna": int(p.group(3)),
                            "explicacion": explicacion}
        for patron in _COMPILADOR:
            m = patron.match(linea)
            if m and (ruta := _ruta(m.group("ruta"), cwd)):
                mensaje = re.sub(r"\s*\[[^\]]+\.(?:vcx|cs|fs)proj\]$", "", m.group("msg").strip())   # el de MSBuild
                return {"herramienta": "compilador", "tipo": m.group("codigo") or "error", "mensaje": mensaje,
                        "ruta": ruta, "linea": int(m.group("linea")), "columna": int(m.group("col") or 0),
                        "explicacion": explicacion}
    return None


def _node(lineas: list[str], cwd: str) -> dict | None:
    for k, texto in enumerate(lineas):
        m = re.match(r"^(?:Uncaught\s+)?(\w*Error)(?: \[\w+\])?: (.+)$", texto.strip())
        if not m:
            continue
        ruta = linea = columna = 0
        for siguiente in lineas[k + 1:k + 12]:
            p = re.search(r"\(?((?:[A-Za-z]:)?[^():]+\.(?:m?js|cjs|ts|tsx|jsx)):(\d+):(\d+)\)?", siguiente)
            if p and "node_modules" not in p.group(1) and not p.group(1).startswith("node:") \
                    and (r := _ruta(p.group(1), cwd)):
                ruta, linea, columna = r, int(p.group(2)), int(p.group(3))
                break
        # SyntaxError de Node: «archivo:línea» va ANTES, con el código y el «^» debajo.
        if not ruta and m.group(1) == "SyntaxError":
            for anterior in lineas[max(0, k - 6):k]:
                p = re.match(r"^((?:[A-Za-z]:)?[^:]+\.(?:m?js|cjs|ts)):(\d+)$", anterior.strip())
                if p and (r := _ruta(p.group(1), cwd)):
                    ruta, linea = r, int(p.group(2))
        if not ruta:
            continue
        return {"herramienta": "Node", "tipo": m.group(1), "mensaje": m.group(2), "ruta": ruta, "linea": linea,
                "columna": columna, "explicacion": _NODE.get(m.group(1), "")}
    return None


_NODE = {
    "TypeError": "Se usa un valor como si fuera otra cosa: llamar a algo que no es una función, o leer "
                 "una propiedad de undefined o null.",
    "ReferenceError": "Se usa un nombre que no existe aquí: una variable sin declarar o mal escrita.",
    "SyntaxError": "JavaScript no entiende cómo está escrita esta línea: revisa paréntesis, llaves, comas y comillas.",
    "RangeError": "Un número fuera de lo permitido (o una función que se llama a sí misma sin parar).",
}

_NO_RECONOCE = [
    re.compile(r"^(?P<nombre>\S+?)\s*:\s*The term '(?P<n2>[^']+)' is not recognized"),
    re.compile(r"The term '(?P<nombre>[^']+)' is not recognized as (?:the )?name of a cmdlet"),
    re.compile(r"El término ['\"](?P<nombre>[^'\"]+)['\"] no se reconoce como nombre de un cmdlet"),
    # cmd: el de Windows 11 en español cita con comillas dobles; los anteriores, con simples.
    re.compile(r"^['\"](?P<nombre>[^'\"]+)['\"] is not recognized as an internal or external command"),
    re.compile(r"^['\"](?P<nombre>[^'\"]+)['\"] no se reconoce como un comando interno o externo"),
    re.compile(r"^(?:bash: )?(?P<nombre>[^:\s]+): command not found"),
]


def _no_reconocido(lineas: list[str]) -> dict | None:
    for texto in lineas[:12]:
        for patron in _NO_RECONOCE:
            m = patron.search(texto.strip())
            if m:
                nombre = m.groupdict().get("n2") or m.group("nombre")
                return {"herramienta": "shell", "tipo": "comando desconocido", "mensaje": nombre, "ruta": "",
                        "linea": 0, "columna": 0, "nombre": nombre,
                        "explicacion": "No hay ningún programa, script ni comando con ese nombre aquí."}
    return None


def _powershell(lineas: list[str], cwd: str) -> dict | None:
    for k, texto in enumerate(lineas):
        m = re.search(r"(?:At|En)\s+((?:[A-Za-z]:)?[^:]+\.ps[dm]?1):(\d+)\s+(?:char|carácter):(\d+)", texto)
        if not m:
            m = re.search(r"^((?:[A-Za-z]:)[^:]+\.ps[dm]?1):(\d+)$", texto.strip())
        if m and (ruta := _ruta(m.group(1), cwd)):
            mensaje = next((l.strip() for l in lineas[k + 1:k + 6] if l.strip() and not l.strip().startswith(
                ("+", "|", "~", "Line", "Línea"))), "")
            return {"herramienta": "PowerShell", "tipo": "error", "mensaje": mensaje, "ruta": ruta,
                    "linea": int(m.group(2)), "columna": int(m.group(3)) if m.lastindex >= 3 else 0,
                    "explicacion": ""}
    return None


def analizar(texto: str, cwd: str = "", comando: str = "") -> dict | None:
    """El error de esta salida, o `None` si no se reconoce ninguno."""
    if not texto:
        return None
    lineas = [l.rstrip() for l in texto.replace("\r\n", "\n").replace("\r", "\n").split("\n")][-400:]
    for buscar in (_python, _compilador, _node, _powershell):
        hallado = buscar(lineas, cwd)
        if hallado:
            hallado["comando"] = comando
            return hallado
    hallado = _no_reconocido(lineas)
    if hallado:
        hallado["comando"] = comando
    return hallado


def ruta_visible(ruta: str, cwd: str) -> str:
    """`servicios\\pedidos.py` si está dentro de la carpeta; si no, la ruta entera."""
    try:
        relativa = os.path.relpath(ruta, cwd) if cwd else ruta
    except ValueError:
        return ruta
    return ruta if relativa.startswith("..") else relativa
