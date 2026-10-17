"""
terminal_revisar.py — los errores de lo que se está escribiendo en la terminal,
ANTES de pulsar Intro.

La línea se lee como la leería la shell (comillas, escapes, variables, cada
comando de una tubería, redirecciones) y se avisa de:

    comillas, paréntesis, llaves o corchetes sin cerrar, o que sobran
    un operador colgando (`|` al final, `&&` sin nada detrás, `| |`), o `>` sin archivo
    `&&` y `||` en Windows PowerShell 5, `<` en PowerShell
    un comando que no existe, con «¿querías decir…?»
    `cd` a una carpeta que no existe; `python x.py` o `node x.js` sin ese archivo
    el código de `python -c "…"` que no compila
    `npm run x` sin ese script; `git sttaus`
    lo de otra shell: `rm -rf` o `export` en PowerShell, `ls` en cmd, `C:\\ruta` en bash…
    `git commit -m` sin mensaje, o con uno de varias palabras sin comillas

Cada problema trae dónde está (`a`..`b` sobre la línea), si es «error» o «aviso»,
qué pasa en palabras llanas y, si se puede, la línea entera ya arreglada. Además
salen los trozos por tipo (comando, opción, texto, variable…) para pintar la línea
como el editor. Sin Qt: se prueba con carpetas temporales.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from . import terminal_comandos as tcmd
from . import terminal_complete as tc

_OPS = {
    "pwsh": ("&&", "||", "2>&1", "*>&1", "2>>", "*>>", "2>", "*>", ">>", ">", "<", "|", ";", "&"),
    "cmd": ("&&", "||", "2>&1", "2>>", "2>", ">>", ">", "<", "|", "&"),
    "bash": ("&&", "||", "2>&1", "&>>", "&>", "2>>", "2>", ">>", ">", "<", "|", ";", "&"),
}
_CONTROL = frozenset({"&&", "||", "|", ";", "&"})
_SIN_DESTINO = frozenset({"2>&1", "*>&1"})
_PARES = {"pwsh": {"(": ")", "{": "}", "[": "]"}, "bash": {"(": ")"}, "cmd": {}}
_ESCAPE = {"pwsh": "`", "bash": "\\", "cmd": "^"}
_EJECUTAN = {"python": (".py", ".pyw"), "python3": (".py", ".pyw"), "py": (".py", ".pyw"),
             "pythonw": (".py", ".pyw"), "node": (".js", ".mjs", ".cjs", ".ts"), "deno": (".ts", ".js", ".mjs"),
             "bun": (".ts", ".js", ".mjs"), "tsx": (".ts", ".tsx"), "ruby": (".rb",), "php": (".php",)}
_GIT = frozenset("""add am annotate apply archive bisect blame branch bundle cat-file check-ignore checkout cherry
cherry-pick citool clean clone commit commit-tree config count-objects describe diff diff-tree difftool fetch
filter-branch format-patch fsck gc grep gui hash-object help init instaweb log ls-files ls-remote ls-tree
maintenance merge merge-base mergetool mv notes prune pull push range-diff read-tree rebase reflog remote repack
replace request-pull rerere reset restore rev-list rev-parse revert rm send-email shortlog show show-branch
show-ref sparse-checkout stash status submodule switch symbolic-ref tag update-index update-ref var
verify-commit verify-pack version whatchanged write-tree""".split())

#: Lo de otra shell que aquí no existe: (lo de aquí, por qué).
_DE_OTRA = {
    "cmd": {"ls": ("dir", "en cmd se lista con «dir»"), "clear": ("cls", "en cmd se limpia con «cls»"),
            "cat": ("type", "en cmd un archivo se ve con «type»"), "rm": ("del", "en cmd se borra con «del»"),
            "cp": ("copy", "en cmd se copia con «copy»"), "mv": ("move", "en cmd se mueve con «move»"),
            "pwd": ("cd", "en cmd «cd» a secas dice dónde estás"), "touch": ("type nul >", "en cmd se crea vacío con «type nul > archivo»"),
            "which": ("where", "en cmd se busca con «where»"), "grep": ("findstr", "en cmd se busca texto con «findstr»"),
            "export": ("set", "en cmd las variables se ponen con «set»"), "man": ("help", "en cmd la ayuda es «help»"),
            "ps": ("tasklist", "en cmd los procesos se ven con «tasklist»")},
    "pwsh": {"which": ("Get-Command", "en PowerShell se busca con «Get-Command»"),
             "touch": ("New-Item", "en PowerShell se crea con «New-Item»"),
             "grep": ("Select-String", "en PowerShell se busca texto con «Select-String»"),
             "open": ("Invoke-Item", "en PowerShell se abre con «Invoke-Item» (ii)"),
             "unzip": ("Expand-Archive", "en PowerShell se descomprime con «Expand-Archive»")},
    "bash": {"cls": ("clear", "en bash se limpia con «clear»"), "cd..": ("cd ..", "en bash va con espacio: «cd ..»"),
             "del": ("rm", "en bash se borra con «rm»"), "copy": ("cp", "en bash se copia con «cp»"),
             "move": ("mv", "en bash se mueve con «mv»"), "type": ("cat", "en bash un archivo se ve con «cat»")},
}


def _p(a, b, nivel, mensaje, arreglo="", etiqueta="", atras=0) -> dict:
    return {"a": a, "b": max(b, a + 1), "nivel": nivel, "mensaje": mensaje, "arreglo": arreglo,
            "etiqueta": etiqueta, "atras": atras}


# ── leer la línea como la shell ─────────────────────────────────────────────
class Trozo:
    __slots__ = ("tipo", "a", "b", "texto", "valor", "citado", "expande", "abierta", "partes")

    def __init__(self, tipo, a, b, texto, valor="", citado=False, expande=False, abierta=-1, partes=None):
        self.tipo, self.a, self.b, self.texto, self.valor = tipo, a, b, texto, valor
        self.citado, self.expande, self.abierta, self.partes = citado, expande, abierta, partes or []


def _variable(linea: str, i: int, estilo: str, pila: list) -> int:
    """Dónde acaba la variable o la subexpresión que empieza en `$` (exclusivo)."""
    n = len(linea)
    if linea.startswith("$(", i):
        nivel, j, comilla = 0, i + 1, None
        while j < n:
            c = linea[j]
            if comilla:
                if c == comilla:
                    comilla = None
            elif c in "\"'":
                comilla = c
            elif c == "(":
                nivel += 1
            elif c == ")":
                nivel -= 1
                if nivel == 0:
                    return j + 1
            j += 1
        pila.append((i + 1, "("))           # sin cerrar: lo cuenta el repaso de paréntesis
        return n
    if linea.startswith("${", i):
        j = linea.find("}", i + 2)
        if j < 0:
            if "{" in _PARES[estilo]:
                pila.append((i + 1, "{"))
            return n
        return j + 1
    patron = (r"\$(?:[A-Za-z_][\w]*(?::[\w.]+)?|[?^$_])" if estilo == "pwsh"
              else r"\$(?:[A-Za-z_]\w*|[?@#$!*\-0-9])")
    m = re.compile(patron).match(linea, i)
    return m.end() if m else i + 1


def leer(linea: str, estilo: str) -> tuple[list[Trozo], list, list]:
    """Los trozos de la línea, y los paréntesis que quedan abiertos y los que sobran."""
    n, i = len(linea), 0
    trozos: list[Trozo] = []
    pila, sobran = [], []
    comillas = '"' if estilo == "cmd" else "\"'"
    escape, ops, pares = _ESCAPE[estilo], _OPS[estilo], _PARES[estilo]
    cierres = {v: k for k, v in pares.items()}

    def operador(j: int, al_empezar: bool) -> str | None:
        for op in ops:
            if linea.startswith(op, j) and (al_empezar or op[0] not in "2*"):
                return op
        return None

    while i < n:
        c = linea[i]
        if c.isspace():
            i += 1
            continue
        if c == "#" and estilo != "cmd":
            trozos.append(Trozo("comentario", i, n, linea[i:]))
            break
        if estilo == "cmd" and not trozos and (linea.startswith("::", i) or re.match(r"(?i)@?rem(\s|$)", linea[i:])):
            trozos.append(Trozo("comentario", i, n, linea[i:]))
            break
        op = operador(i, True)
        if op:
            trozos.append(Trozo("op", i, i + len(op), op))
            i += len(op)
            continue
        if estilo == "pwsh" and c == "@" and linea[i + 1:i + 2] in ("(", "{"):
            pila.append((i + 1, linea[i + 1]))
            trozos.append(Trozo("grupo", i, i + 2, linea[i:i + 2]))
            i += 2
            continue
        if c in pares:
            pila.append((i, c))
            trozos.append(Trozo("grupo", i, i + 1, c))
            i += 1
            continue
        if c in cierres:
            if pila and pila[-1][1] == cierres[c]:
                pila.pop()
            else:
                sobran.append((i, c))
            trozos.append(Trozo("grupo", i, i + 1, c))
            i += 1
            continue
        inicio, valor, partes = i, [], []
        citado = expande = False
        abierta = -1
        while i < n:
            c = linea[i]
            if c.isspace() or c in pares or c in cierres or (i > inicio and operador(i, False)):
                break
            if c in comillas:
                j, buf, cerrada = i + 1, [], False
                while j < n:
                    d = linea[j]
                    if c == '"' and estilo != "cmd" and d == escape and j + 1 < n:
                        buf.append(linea[j + 1])
                        j += 2
                        continue
                    if c == "'" and estilo == "pwsh" and d == "'" and linea[j + 1:j + 2] == "'":
                        buf.append("'")
                        j += 2
                        continue
                    if d == c:
                        cerrada = True
                        break
                    if (c == '"' and estilo != "cmd" and d == "$") or (estilo == "cmd" and d == "%"):
                        expande = True
                    buf.append(d)
                    j += 1
                partes.append([i, j + 1 if cerrada else n, "cadena"])
                valor.extend(buf)
                citado = True
                if not cerrada:
                    abierta, i = i, n
                    break
                i = j + 1
                continue
            if c == escape:
                if i + 1 < n:
                    valor.append(linea[i + 1])
                i += 2
                continue
            if c == "$" and estilo != "cmd" and i + 1 < n:
                fin = _variable(linea, i, estilo, pila)
                if fin > i + 1:
                    partes.append([i, fin, "variable"])
                    valor.append(linea[i:fin])
                    expande = True
                    i = fin
                    continue
            if c == "%" and estilo == "cmd":
                j = linea.find("%", i + 1)
                if j > i + 1 and not any(ch.isspace() for ch in linea[i + 1:j]):
                    partes.append([i, j + 1, "variable"])
                    valor.append(linea[i:j + 1])
                    expande = True
                    i = j + 1
                    continue
            valor.append(c)
            i += 1
        trozos.append(Trozo("palabra", inicio, i, linea[inicio:i], "".join(valor), citado, expande, abierta, partes))
    return trozos, pila, sobran


class Segmento:
    """Un comando de la línea: lo que hay entre dos `|`, `&&`, `;`…"""
    __slots__ = ("palabras", "antes", "despues", "redirs", "expresion", "llamada")

    def __init__(self, antes=None):
        self.palabras: list[Trozo] = []
        self.antes, self.despues = antes, None
        self.redirs: list[tuple[Trozo, Trozo | None]] = []
        self.expresion = False      # empieza por ( { @( …: no es un comando por su nombre
        self.llamada = False        # `& "ruta"` o `. script` en PowerShell

    @property
    def a(self) -> int:
        return self.palabras[0].a if self.palabras else (self.antes.b if self.antes else 0)

    @property
    def b(self) -> int:
        fin = [t.b for t in self.palabras] + [(d or r).b for r, d in self.redirs]
        return max(fin) if fin else self.a


def segmentos(trozos: list[Trozo], estilo: str) -> list[Segmento]:
    salida, actual, redir = [], Segmento(), None
    for t in trozos:
        if t.tipo == "op":
            if t.texto in _CONTROL and not (estilo == "pwsh" and t.texto == "&" and not actual.palabras
                                            and not actual.expresion):
                if redir is not None:
                    actual.redirs.append((redir, None))
                    redir = None
                actual.despues = t
                salida.append(actual)
                actual = Segmento(t)
            elif t.texto == "&":                  # el operador de llamada de PowerShell
                actual.llamada = True
            elif t.texto in _SIN_DESTINO:
                actual.redirs.append((t, t))
            else:
                if redir is not None:
                    actual.redirs.append((redir, None))
                redir = t
            continue
        if t.tipo == "grupo":
            if not actual.palabras:
                actual.expresion = True
            continue
        if t.tipo != "palabra":
            continue
        if redir is not None:
            actual.redirs.append((redir, t))
            redir = None
            continue
        if estilo == "pwsh" and not actual.palabras and t.texto == "." and not actual.llamada:
            actual.llamada = True                  # `. .\script.ps1`
            continue
        actual.palabras.append(t)
    if redir is not None:
        actual.redirs.append((redir, None))
    salida.append(actual)
    return salida


def _es_opcion(t: Trozo, estilo: str) -> bool:
    if t.citado:
        return False
    if estilo == "cmd":
        return t.texto.startswith("/") and len(t.texto) <= 12 or t.texto.startswith("-")
    return t.texto.startswith("-") and len(t.texto) > 1


def _comando(seg: Segmento, estilo: str) -> tuple[Trozo | None, int]:
    """La palabra del comando y su posición en `palabras` (saltando `A=b` en bash)."""
    if seg.expresion:
        return None, -1
    for k, t in enumerate(seg.palabras):
        if estilo == "bash" and not t.citado and re.match(r"^[A-Za-z_]\w*=", t.texto):
            continue
        return t, k
    return None, -1


# ── los colores ─────────────────────────────────────────────────────────────
def pintura(trozos: list[Trozo], segs: list[Segmento], estilo: str) -> list[list]:
    comandos = {id(_comando(s, estilo)[0]) for s in segs if _comando(s, estilo)[0] is not None}
    palabras = set(tcmd._PWSH_PALABRAS if estilo == "pwsh" else tcmd._BASH_PALABRAS if estilo == "bash" else ())
    salida = []
    for t in trozos:
        if t.tipo == "comentario":
            salida.append([t.a, t.b, "comentario"])
        elif t.tipo in ("op", "grupo"):
            salida.append([t.a, t.b, "operador"])
        elif id(t) in comandos and not t.partes:
            salida.append([t.a, t.b, "palabra" if t.valor.lower() in palabras else "comando"])
        elif not t.partes and _es_opcion(t, estilo):
            salida.append([t.a, t.b, "parametro"])
        elif not t.partes and re.match(r"^\d+(\.\d+)?$", t.texto):
            salida.append([t.a, t.b, "numero"])
        else:
            salida.extend(list(p) for p in t.partes)
    return salida


# ── los repasos ─────────────────────────────────────────────────────────────
def _sintaxis(linea: str, trozos, pila, sobran, segs, estilo: str, sid: str) -> list[dict]:
    salida = []
    for t in trozos:
        if t.abierta >= 0:
            q = linea[t.abierta]
            nivel = "aviso" if estilo == "cmd" else "error"
            salida.append(_p(t.abierta, len(linea), nivel, "Estas comillas no se cierran: la shell seguiría "
                             "esperando el resto", linea + q, f"Cerrar con {q}"))
            break
    for pos, c in sobran:
        salida.append(_p(pos, pos + 1, "error", f"Sobra este «{c}»: no hay ninguno abierto que cierre",
                         linea[:pos] + linea[pos + 1:], f"Quitar «{c}»"))
    if pila and not any(p["nivel"] == "error" and p["a"] < pila[-1][0] for p in salida):
        cierre = "".join(_PARES[estilo].get(c, ")") for _, c in reversed(pila))
        pos, c = pila[0]
        salida.append(_p(pos, pos + 1, "error", f"Falta cerrar este «{c}»", linea.rstrip() + cierre,
                         f"Añadir «{cierre}»"))
    for k, s in enumerate(segs):
        vacio = not s.palabras and not s.expresion and not s.llamada and not s.redirs
        if vacio and s.despues is not None and (k > 0 or s.despues.texto in ("|", "&&", "||")):
            op = s.despues
            if not (op.texto == ";" or (op.texto == "&" and estilo != "cmd")):
                resto = linea[op.b:].lstrip()
                salida.append(_p(op.a, op.b, "error", f"Falta un comando antes de «{op.texto}»",
                                 (linea[:op.a].rstrip() + (" " if linea[:op.a].strip() else "") + resto).strip(),
                                 f"Quitar «{op.texto}»"))
        if vacio and s.despues is None and s.antes is not None and s.antes.texto in ("|", "&&", "||"):
            salida.append(_p(s.antes.a, s.antes.b, "error", f"Falta el comando de después de «{s.antes.texto}»"))
        for r, destino in s.redirs:
            if destino is None:
                salida.append(_p(r.a, r.b, "error", f"Falta el archivo después de «{r.texto}»"))
            elif r.texto == "<" and estilo == "pwsh":
                cmd = linea[s.a:r.a].strip()
                arreglo = linea[:s.a] + f"Get-Content {destino.texto} | {cmd}" + linea[destino.b:] if cmd else ""
                salida.append(_p(r.a, r.b, "error", "PowerShell no lee archivos con «<»: se le pasa con "
                                 "Get-Content … |", arreglo, "Usar Get-Content"))
        if sid == "powershell" and s.despues is not None and s.despues.texto in ("&&", "||"):
            op = s.despues
            arreglo = linea[:op.a].rstrip() + "; " + linea[op.b:].lstrip() if op.texto == "&&" else ""
            salida.append(_p(op.a, op.b, "error", f"Windows PowerShell 5 no entiende «{op.texto}» (PowerShell 7 sí)"
                             + ("; con «;» sigue aunque falle lo de antes" if arreglo else ""), arreglo,
                             "Cambiar por «;»" if arreglo else ""))
    return salida


def _reemplazar(linea: str, t: Trozo, nuevo: str) -> str:
    return linea[:t.a] + nuevo + linea[t.b:]


def _ruta(texto: str, cwd: Path, estilo: str) -> Path:
    if estilo == "bash":
        m = re.match(r"^/([a-zA-Z])(/|$)(.*)$", texto)
        if m:
            texto = f"{m.group(1).upper()}:\\{m.group(3)}"
    if texto.startswith("~"):
        texto = str(Path.home()) + texto[1:]
    ruta = Path(texto)
    return ruta if ruta.is_absolute() else cwd / ruta


def _hermanos(ruta: Path, carpetas: bool, extensiones=None) -> list[str]:
    try:
        return [e.name for e in os.scandir(ruta.parent)
                if (e.is_dir() if carpetas else (e.is_file() and (not extensiones or e.name.lower().endswith(extensiones))))]
    except OSError:
        return []


def _cerca(nombre: str, opciones: list[str]) -> str:
    """El nombre de `opciones` más parecido: una errata, o el único que empieza igual."""
    errata = tcmd.parecidos(nombre, opciones, 1)
    if errata:
        return errata[0]
    empiezan = [o for o in opciones if o.lower().startswith(nombre.lower())] if len(nombre) >= 2 else []
    return empiezan[0] if len(empiezan) == 1 else ""


def _cd(linea: str, seg: Segmento, k: int, cwd: Path, estilo: str) -> list[dict]:
    args = [t for t in seg.palabras[k + 1:] if not _es_opcion(t, estilo) or (estilo != "cmd" and t.texto == "-")]
    con_d = any(t.texto.lower() == "/d" for t in seg.palabras[k + 1:])
    salida = []
    if estilo == "pwsh" and con_d:
        t = next(t for t in seg.palabras[k + 1:] if t.texto.lower() == "/d")
        salida.append(_p(t.a, t.b, "aviso", "PowerShell cambia de unidad sin «/d»",
                         (linea[:t.a] + linea[t.b:].lstrip()).rstrip(), "Quitar «/d»"))
    if not args or any(t.expande for t in args) or args[0].texto in ("-", "~", "..", "\\", "/"):
        return salida
    if len(args) > 1 and estilo != "cmd":
        junta = " ".join(t.valor for t in args)
        if _ruta(junta, cwd, estilo).is_dir():
            citada = f'"{junta}"' if estilo != "bash" or "\\" not in junta else f'"{junta.replace(chr(92), "/")}"'
            salida.append(_p(args[0].a, args[-1].b, "error", "La ruta tiene espacios: va entre comillas",
                             linea[:args[0].a] + citada + linea[args[-1].b:], "Poner comillas"))
        return salida
    t = args[0]
    destino = _ruta(t.valor, cwd, estilo)
    if destino.is_dir():
        if estilo == "cmd" and not con_d and destino.drive and cwd.drive and destino.drive.lower() != cwd.drive.lower():
            salida.append(_p(t.a, t.b, "aviso", "Para cambiar de unidad, cmd necesita «/d»",
                             linea[:t.a] + "/d " + linea[t.a:], "Añadir «/d»"))
        return salida
    if destino.is_file():
        salida.append(_p(t.a, t.b, "error", f"«{t.valor}» es un archivo, no una carpeta"))
        return salida
    if not destino.parent.is_dir():
        salida.append(_p(t.a, t.b, "error", f"No existe la carpeta «{t.valor}»"))
        return salida
    otro = _cerca(destino.name, _hermanos(destino, True))
    arreglo = ""
    if otro:
        nuevo = t.texto[: len(t.texto) - len(destino.name)] + otro if t.texto.endswith(destino.name) else ""
        arreglo = _reemplazar(linea, t, tc._citar(nuevo, estilo)) if nuevo else ""
    salida.append(_p(t.a, t.b, "error", f"No existe la carpeta «{t.valor}»" + (f": ¿querías decir «{otro}»?" if otro else ""),
                     arreglo, f"Cambiar a «{otro}»" if arreglo else ""))
    return salida


def _archivo(linea: str, seg: Segmento, k: int, comando: str, cwd: Path, estilo: str) -> list[dict]:
    """`python x.py`, `node x.js`: que el archivo exista; `python -c` que compile."""
    palabras = seg.palabras[k + 1:]
    for j, t in enumerate(palabras):
        texto = t.texto.lower()
        if comando.startswith("py") and texto in ("-m",):
            return []
        if comando.startswith("py") and texto == "-c":
            if j + 1 < len(palabras) and not palabras[j + 1].expande:
                return _python_c(palabras[j + 1])
            return []
        if _es_opcion(t, estilo) or t.expande:
            if comando == "py" and re.match(r"^-\d", texto):
                continue
            if texto in ("-x", "-w", "-w:", "--require", "-r", "--import") and j + 1 < len(palabras):
                return []          # opciones con valor: no se adivina cuál es el archivo
            continue
        ruta = _ruta(t.valor, cwd, estilo)
        if ruta.exists():
            return []
        exts = _EJECUTAN[comando]
        if not ruta.suffix:
            for ext in exts:
                if ruta.with_suffix(ext).is_file():
                    nuevo = t.texto + ext
                    return [_p(t.a, t.b, "error", f"No existe «{t.valor}»; sí «{t.valor + ext}»",
                               _reemplazar(linea, t, nuevo), f"Cambiar a «{nuevo}»")]
            if comando.startswith("py"):
                return []          # puede ser `python manage` con un paquete, o un error raro: no se insiste
        if not ruta.parent.is_dir():
            return [_p(t.a, t.b, "error", f"No existe «{t.valor}»")]
        otro = _cerca(ruta.name, _hermanos(ruta, False, exts))
        nuevo = t.texto[: len(t.texto) - len(ruta.name)] + otro if otro and t.texto.endswith(ruta.name) else ""
        return [_p(t.a, t.b, "error", f"No existe «{t.valor}»" + (f": ¿querías decir «{otro}»?" if otro else ""),
                   _reemplazar(linea, t, tc._citar(nuevo, estilo)) if nuevo else "",
                   f"Cambiar a «{otro}»" if nuevo else "")]
    return []


def _python_c(t: Trozo) -> list[dict]:
    try:
        compile(t.valor, "<-c>", "exec")
    except SyntaxError as e:
        from .terminal_errores import explicar_python
        # La columna del error, si la palabra es UNA cadena entre comillas (si no, al principio).
        pos = t.a
        if t.texto[:1] in "\"'" and (e.lineno or 1) == 1 and e.offset:
            pos = max(t.a, min(t.b - 1, t.a + e.offset))
        explicacion = explicar_python(type(e).__name__, e.msg or "")
        return [_p(pos, pos + 1, "error", "El código de -c no es Python válido: " + (explicacion or e.msg or ""))]
    except (ValueError, OverflowError):
        return []
    return []


def _paquete(cwd: Path) -> tuple[dict, bool]:
    for carpeta in [cwd, *cwd.parents]:
        archivo = carpeta / "package.json"
        if archivo.is_file():
            try:
                datos = json.loads(archivo.read_text(encoding="utf-8"))
                return (datos if isinstance(datos, dict) else {}), True
            except (OSError, ValueError):
                return {}, True
    return {}, False


def _npm(linea: str, seg: Segmento, k: int, comando: str, cwd: Path) -> list[dict]:
    resto = [t for t in seg.palabras[k + 1:] if not t.texto.startswith("-")]
    if not resto:
        return []
    sub = resto[0].texto.lower()
    if comando == "yarn" and sub != "run":
        return []
    if sub in ("run", "run-script"):
        if len(resto) < 2:
            return []
        script = resto[1]
    elif sub == "test" and comando in ("npm", "pnpm"):
        script = resto[0]
    else:
        return []
    paquete, hay = _paquete(cwd)
    if not hay:
        return [_p(script.a, script.b, "aviso", "No hay ningún package.json en esta carpeta ni en las de encima")]
    scripts = paquete.get("scripts") if isinstance(paquete.get("scripts"), dict) else {}
    if script.expande or script.valor in scripts:
        return []
    otro = _cerca(script.valor, list(scripts))
    lista = ", ".join(list(scripts)[:6])
    mensaje = f"package.json no tiene el script «{script.valor}»" + (
        f": ¿querías decir «{otro}»?" if otro else (f" (tiene: {lista})" if lista else ""))
    return [_p(script.a, script.b, "error", mensaje, _reemplazar(linea, script, otro) if otro else "",
               f"Cambiar a «{otro}»" if otro else "")]


def _alias_git(cwd: Path) -> set[str]:
    salida = set()
    configs = [Path.home() / ".gitconfig", Path.home() / ".config" / "git" / "config"]
    repo = tc._repo(cwd)
    if repo:
        configs.append(repo / ".git" / "config")
    for archivo in configs:
        try:
            texto = archivo.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        seccion = ""
        for fila in texto.splitlines():
            fila = fila.strip()
            if fila.startswith("["):
                seccion = fila.strip("[]").strip().lower()
            elif seccion == "alias" and "=" in fila:
                salida.add(fila.split("=", 1)[0].strip().lower())
    return salida


def _git(linea: str, seg: Segmento, k: int, cwd: Path, shell: str, estilo: str) -> list[dict]:
    palabras = seg.palabras[k + 1:]
    j = 0
    while j < len(palabras) and palabras[j].texto.startswith("-"):
        j += 2 if palabras[j].texto in ("-C", "-c") else 1
    if j >= len(palabras):
        return []
    sub = palabras[j]
    nombre = sub.valor.lower()
    if sub.expande or nombre in _GIT:
        return _git_commit(linea, palabras[j + 1:], estilo) if nombre == "commit" else []
    externos = {c[4:] for c in tcmd.catalogo(shell) if c.startswith("git-")}
    if nombre in externos or nombre in _alias_git(cwd):
        return []
    otro = _cerca(nombre, sorted(_GIT))
    return [_p(sub.a, sub.b, "error", f"git no tiene «{sub.valor}»" + (f": ¿querías decir «{otro}»?" if otro else ""),
               _reemplazar(linea, sub, otro) if otro else "", f"Cambiar a «{otro}»" if otro else "")]


def _git_commit(linea: str, palabras: list[Trozo], estilo: str) -> list[dict]:
    for j, t in enumerate(palabras):
        if t.texto not in ("-m", "-am", "--message"):
            continue
        sueltas = []
        for siguiente in palabras[j + 1:]:
            if siguiente.texto.startswith("-") and not siguiente.citado:
                break
            sueltas.append(siguiente)
        if not sueltas:
            return [_p(t.a, t.b, "error", f"Falta el mensaje después de «{t.texto}»",
                       linea.rstrip() + ' ""', "Añadir el mensaje", 1)]
        if len(sueltas) > 1 and not sueltas[0].citado:
            texto = " ".join(s.valor for s in sueltas)
            return [_p(sueltas[0].a, sueltas[-1].b, "error", "El mensaje lleva espacios: va entre comillas",
                       linea[:sueltas[0].a] + f'"{texto}"' + linea[sueltas[-1].b:], "Poner comillas")]
        return []
    return []


def _trampas(linea: str, seg: Segmento, k: int, nombre: str, estilo: str) -> list[dict]:
    """Lo que se escribe por costumbre de otra shell y aquí hace otra cosa (o nada)."""
    args = seg.palabras[k + 1:]
    t0 = seg.palabras[k]
    if estilo == "pwsh":
        if nombre in ("rm", "del", "rmdir", "rd", "ri", "remove-item", "erase"):
            for t in args:
                if re.match(r"^-[rRfF]{2,}$", t.texto):
                    return [_p(t.a, t.b, "error", f"PowerShell no entiende «{t.texto}»: es «-Recurse -Force»",
                               _reemplazar(linea, t, "-Recurse -Force"), "Usar -Recurse -Force")]
        if nombre in ("ls", "dir", "gci", "get-childitem"):
            for t in args:
                if re.match(r"^-(l|[lahtrRS]{2,})$", t.texto):
                    return [_p(t.a, t.b, "error", f"PowerShell no entiende «{t.texto}»: con «-Force» salen también "
                               "los ocultos", _reemplazar(linea, t, "-Force"), "Usar -Force")]
                if re.match(r"(?i)^/[sbaw]$", t.texto):
                    nuevo = {"/s": "-Recurse", "/b": "-Name", "/a": "-Force", "/w": ""}[t.texto.lower()]
                    return [_p(t.a, t.b, "error", f"En PowerShell las opciones van con «-»: «{t.texto}» es "
                               f"«{nuevo or 'nada'}»", (_reemplazar(linea, t, nuevo)).replace("  ", " ").rstrip(),
                               f"Usar {nuevo}" if nuevo else f"Quitar {t.texto}")]
        if nombre in ("export", "set") and args and re.match(r"^[A-Za-z_]\w*=", args[0].texto):
            var, valor = args[0].texto.split("=", 1)
            valor = " ".join([valor] + [a.texto for a in args[1:]]).strip().strip("\"'")
            return [_p(t0.a, args[-1].b, "error", f"En PowerShell una variable de entorno se pone con "
                       f"«$env:{var} = …»", linea[:t0.a] + f'$env:{var} = "{valor}"' + linea[args[-1].b:],
                       f"Usar $env:{var}")]
    elif estilo == "cmd":
        for t in args:
            m = re.match(r"^\$env:(\w+)$", t.texto, re.I)
            if m:
                return [_p(t.a, t.b, "aviso", f"En cmd las variables se escriben %{m.group(1)}%",
                           _reemplazar(linea, t, f"%{m.group(1)}%"), f"Usar %{m.group(1)}%")]
        texto = linea[seg.a:seg.b]
        m = re.search(r"'[^'\s]*\s[^']*'", texto)
        if m:
            a, b = seg.a + m.start(), seg.a + m.end()
            return [_p(a, b, "aviso", "cmd no agrupa con comillas simples: van dobles",
                       linea[:a] + '"' + linea[a + 1:b - 1] + '"' + linea[b:], "Usar comillas dobles")]
    else:
        if nombre == "set" and args and re.match(r"^[A-Za-z_]\w*=", args[0].texto):
            return [_p(t0.a, t0.b, "aviso", "En bash una variable de entorno se pone con «export»",
                       _reemplazar(linea, t0, "export"), "Usar export")]
        for t in args:
            if not t.citado and "\\" in t.texto and re.search(r"(^[A-Za-z]:\\|\\[\w.])", t.texto):
                nuevo = t.texto.replace("\\", "/")
                return [_p(t.a, t.b, "aviso", "En bash «\\» no separa carpetas (quita la letra de detrás): usa «/»",
                           _reemplazar(linea, t, nuevo), "Cambiar \\ por /")]
            m = re.match(r"^%(\w+)%$", t.texto)
            if m:
                return [_p(t.a, t.b, "aviso", f"En bash las variables se escriben ${m.group(1)}",
                           _reemplazar(linea, t, "$" + m.group(1)), f"Usar ${m.group(1)}")]
    return []


def _de_otra_shell(linea: str, seg: Segmento, k: int, nombre: str, estilo: str) -> dict | None:
    hallado = _DE_OTRA.get(estilo, {}).get(nombre)
    if not hallado:
        return None
    nuevo, porque = hallado
    t0 = seg.palabras[k]
    args = seg.palabras[k + 1:]
    fin = t0.b
    if estilo == "cmd" and nombre in ("rm", "ls", "cp"):
        # Las opciones de bash, a las de cmd.
        banderas = [a for a in args if re.match(r"^-[a-zA-Z]+$", a.texto)]
        letras = "".join(a.texto[1:] for a in banderas).lower()
        if nombre == "rm" and "r" in letras:
            nuevo = "rmdir /s /q"
        elif nombre == "ls" and "a" in letras:
            nuevo = "dir /a"
        elif nombre == "cp" and "r" in letras:
            nuevo = "xcopy /e /i"
        resto = [a.texto for a in args if a not in banderas]
        arreglo = linea[:t0.a] + " ".join([nuevo] + resto) + linea[seg.b:]
    elif estilo == "cmd" and nombre == "touch" and args:
        arreglo = linea[:t0.a] + f"type nul > {args[0].texto}" + linea[seg.b:]
    elif estilo == "cmd" and nombre == "export" and args:
        arreglo = linea[:t0.a] + "set " + " ".join(a.texto for a in args) + linea[seg.b:]
    else:
        arreglo = linea[:t0.a] + nuevo + linea[fin:]
    return _p(t0.a, t0.b, "error", f"«{t0.valor}» no existe aquí: {porque}", arreglo, f"Usar «{nuevo}»")


def _nombre(linea: str, seg: Segmento, k: int, cwd: Path, shell: str, estilo: str, usados: dict,
            sid: str) -> list[dict]:
    """¿Existe el comando? Si no, ¿a qué se parece?"""
    t = seg.palabras[k]
    if t.expande or (t.citado and not seg.llamada) or not t.valor:
        return []
    valor = t.valor[1:] if estilo == "cmd" and t.valor.startswith("@") else t.valor
    if re.match(r"^[\d.$@(\[{'\"-]", valor) or valor in (".", ".."):
        return []
    nombre = valor.lower()
    if re.search(r"[\\/]", valor) or re.match(r"^[A-Za-z]:", valor) or valor.startswith("~"):
        ruta = _ruta(valor, cwd, estilo)
        exts = tcmd._extensiones("pwsh" if estilo == "pwsh" else estilo)
        if ruta.exists() or (not ruta.suffix and any(ruta.with_name(ruta.name + e).is_file() for e in exts)):
            return []
        if not ruta.parent.is_dir():
            return [_p(t.a, t.b, "error", f"No existe «{valor}»")]
        otro = _cerca(ruta.name, _hermanos(ruta, False))
        nuevo = t.texto[: len(t.texto) - len(ruta.name)] + otro if otro and t.texto.endswith(ruta.name) else ""
        return [_p(t.a, t.b, "error", f"No existe «{valor}»" + (f": ¿querías decir «{otro}»?" if otro else ""),
                   _reemplazar(linea, t, nuevo) if nuevo else "", f"Cambiar a «{otro}»" if nuevo else "")]
    catalogo = tcmd.catalogo(shell)
    if nombre in catalogo or nombre.removesuffix(".exe") in catalogo or nombre in usados:
        return []
    # Lo que hay en la carpeta se ejecuta por su nombre (ver `_PWSH_DESDE_AQUI`); en bash, con ./ delante.
    exts = tcmd._extensiones("pwsh" if estilo == "pwsh" else "cmd")
    aqui = [cwd / valor] + [cwd / (valor + e) for e in exts]
    if any(r.is_file() for r in aqui):
        if estilo == "bash":
            return [_p(t.a, t.b, "aviso", "En bash lo de la carpeta se ejecuta con «./» delante",
                       _reemplazar(linea, t, "./" + t.texto), "Añadir ./")]
        return []
    trampa = _de_otra_shell(linea, seg, k, nombre, estilo)
    if trampa:
        return [trampa]
    fiable = tcmd.fiable(shell)
    if not fiable and (len(nombre) <= 2 or (estilo == "pwsh" and "-" in nombre and not nombre.startswith("-"))):
        return []
    candidatos = {datos[0] for clave, datos in catalogo.items() if datos[1] != "programa" or "." not in clave}
    candidatos |= {nombre_ for nombre_ in usados}
    otros = tcmd.parecidos(valor, candidatos, 3)
    if not otros and not fiable:
        return []
    if otros:
        mensaje = f"«{valor}» no es un comando: ¿querías decir «{otros[0]}»?"
        if len(otros) > 1:
            mensaje += " (o " + ", ".join(f"«{o}»" for o in otros[1:]) + ")"
        return [_p(t.a, t.b, "error" if fiable else "aviso", mensaje, _reemplazar(linea, t, otros[0]),
                   f"Cambiar a «{otros[0]}»")]
    return [_p(t.a, t.b, "error", f"No hay ningún comando, programa ni script «{valor}»")]


# ── la entrada ──────────────────────────────────────────────────────────────
def revisar(linea: str, shell: str = "pwsh", cwd: str = "", raiz: str = "") -> dict:
    """Los problemas de la línea (errores primero) y sus trozos para pintarla."""
    if not linea or not linea.strip() or len(linea) > 4000:
        return {"problemas": [], "tokens": []}
    sid = tcmd.id_shell(shell)
    estilo = "pwsh" if sid in ("pwsh", "powershell") else sid
    trozos, pila, sobran = leer(linea, estilo)
    segs = segmentos(trozos, estilo)
    problemas = _sintaxis(linea, trozos, pila, sobran, segs, estilo, sid)
    carpeta = Path(cwd) if cwd and Path(cwd).is_dir() else None
    if carpeta is not None and not any(p["nivel"] == "error" for p in problemas):
        try:
            from .terminal_suggest import first_words
            usados = first_words(raiz or cwd)
        except (OSError, ValueError, ImportError):
            usados = {}
        movido = False                      # tras un `cd`, la carpeta ya no es la que se sabe
        for seg in segs:
            t, k = _comando(seg, estilo)
            if t is None:
                continue
            nombre = (t.valor[1:] if estilo == "cmd" and t.valor.startswith("@") else t.valor).lower()
            nombre = nombre.removesuffix(".exe")
            hallados = [] if movido else _trampas(linea, seg, k, nombre, estilo)
            if not hallados and not movido:
                hallados = _nombre(linea, seg, k, carpeta, shell, estilo, usados, sid)
            if not hallados and not movido:
                if nombre in tc._CD:
                    hallados = _cd(linea, seg, k, carpeta, estilo)
                elif nombre in _EJECUTAN:
                    hallados = _archivo(linea, seg, k, nombre, carpeta, estilo)
                elif nombre in ("npm", "pnpm", "yarn"):
                    hallados = _npm(linea, seg, k, nombre, carpeta)
                elif nombre == "git":
                    hallados = _git(linea, seg, k, carpeta, shell, estilo)
            problemas += hallados
            if nombre in tc._CD or nombre in ("pushd", "popd"):
                movido = True
    problemas.sort(key=lambda p: (p["nivel"] != "error", p["a"]))
    return {"problemas": problemas[:3], "tokens": pintura(trozos, segs, estilo)}
