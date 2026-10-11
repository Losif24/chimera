"""
aprendizaje.py — lo que Chimera aprendió de proyectos reales para no dejar llamadas «Sin confirmar».

Dos preguntas, y ninguna se contesta por parecido:
  · `externa(nombre, origen)`: ¿esta llamada sale de una librería?  Sólo si el import, include o
    tipo del que sale su cabeza (`origen`) coincide con una regla aprendida.
  · `puente(lenguaje, linea)`: ¿esta línea es un puente de framework (connect, ipcMain, @app.get,
    fetch, setContextProperty, subprocess…)?  Sólo si una regla aprendida la reconoce entera.

Las reglas viven en `patrones_aprendidos.json`, junto a este archivo, y las escribe
`commands/entrenar.py`.  Cada una lleva el ejemplo real (proyecto/archivo:línea y la línea
literal) del que se aprendió: una regla sin ejemplo no se carga.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

__all__ = ["Regla", "Patrones", "cargar", "ARCHIVO", "LENGUAJES"]

ARCHIVO = Path(__file__).with_name("patrones_aprendidos.json")

#: Los nombres de lenguaje de Chimera (`core/langs`) y cómo se escriben a mano.
LENGUAJES = {"python": "Python", "py": "Python", "qml": "QML", "c/c++": "C/C++", "c++": "C/C++",
             "cpp": "C/C++", "c": "C/C++", "c#": "C#", "cs": "C#",
             "javascript/typescript": "JavaScript/TypeScript", "javascript": "JavaScript/TypeScript",
             "typescript": "JavaScript/TypeScript", "js": "JavaScript/TypeScript",
             "ts": "JavaScript/TypeScript", "java/kotlin": "Java/Kotlin", "kotlin": "Java/Kotlin",
             "java": "Java/Kotlin", "kt": "Java/Kotlin"}


#: Objetos globales donde el programa cuelga lo suyo: sólo cuenta `window.x()`, no `window.api.x()`.
_VENTANA = frozenset(("window", "globalThis", "self"))


def _lenguaje(texto: str) -> str:
    return LENGUAJES.get((texto or "").strip().lower(), (texto or "").strip())


@dataclass(frozen=True)
class Regla:
    """Una regla aprendida: qué reconoce, qué devuelve y la línea real que la demuestra."""
    id: str
    clase: str           # «externa», «global» o «puente»
    lenguaje: str
    libreria: str        # externa/global: la librería; puente: el tipo de puente
    ejemplo: str         # «proyecto/ruta/archivo.py:12»
    literal: str
    modulo: str = ""
    patron: str = ""
    nombre: str = ""
    regex: str = ""
    usos: int = 0


class Patrones:
    """Las reglas cargadas, listas para preguntar.  Sin reglas, todo devuelve None."""

    def __init__(self, datos: dict | None = None):
        datos = datos or {}
        self.version = int(datos.get("version", 0) or 0)
        self.proyectos: tuple[str, ...] = tuple(datos.get("proyectos", ()))
        self.reglas: list[Regla] = []
        self._modulos: list[tuple[str, Regla]] = []
        self._familias: list[tuple[re.Pattern, Regla]] = []
        self._globales: dict[str, list[Regla]] = {}
        self._puentes: dict[str, list[tuple[re.Pattern, Regla]]] = {}
        for clase, lista in (("externa", datos.get("externas", ())), ("global", datos.get("globales", ())),
                             ("puente", datos.get("puentes", ()))):
            for d in lista:
                self._añadir(clase, d)
        # El módulo más largo gana: «androidx.compose» antes que «androidx».
        self._modulos.sort(key=lambda x: -len(x[0]))

    def _añadir(self, clase: str, d: dict) -> None:
        # Sin ejemplo literal no hay regla: es lo que separa aprender de adivinar.
        if not d.get("ejemplo") or not d.get("literal"):
            return
        r = Regla(id=str(d.get("id", "")), clase=clase, lenguaje=_lenguaje(d.get("lenguaje", "")),
                  libreria=str(d.get("libreria") or d.get("tipo") or ""), ejemplo=str(d["ejemplo"]),
                  literal=str(d["literal"]), modulo=str(d.get("modulo", "")), patron=str(d.get("patron", "")),
                  nombre=str(d.get("nombre", "")), regex=str(d.get("regex", "")), usos=int(d.get("usos", 0) or 0))
        if not r.libreria:
            return
        try:
            if clase == "puente":
                if r.regex:
                    patron = re.compile(r.regex)
                    if "destino" in patron.groupindex:
                        self._puentes.setdefault(r.lenguaje, []).append((patron, r))
                        self.reglas.append(r)
                return
            if clase == "global" and r.nombre:
                self._globales.setdefault(r.nombre, []).append(r)
            elif r.patron:
                self._familias.append((re.compile(r.patron), r))
            elif r.modulo:
                self._modulos.append((r.modulo, r))
            else:
                return
        except re.error:
            return
        self.reglas.append(r)

    # ── ¿de qué librería es? ────────────────────────────────────────────────
    def regla_externa(self, nombre_llamado: str, origen: str, lenguaje: str = "") -> Regla | None:
        """La regla que demuestra que la llamada es externa, o None.

        Si dos reglas de lenguajes distintos dicen librerías distintas («http» es de Python y de
        Node) y no se dice el lenguaje, no se elige: None."""
        leng = _lenguaje(lenguaje)
        o = _origen(origen)
        if o is None:
            return None
        if not o:
            # Sin import: sólo los objetos globales del lenguaje (console, JSON, Math…).
            trozos = re.split(r"\?\.|\.|->|::|\(", (nombre_llamado or "").lstrip("?").strip())
            if trozos[0] in _VENTANA and len(trozos) > 2:
                return None          # `window.api.x()`: lo cuelga el propio programa (preload)
            return self._unica(self._globales.get(trozos[0], ()), leng)
        if o in self._globales:
            return self._unica(self._globales[o], leng)
        candidatas: list[Regla] = []
        largo = -1
        for modulo, r in self._modulos:
            if len(modulo) < largo:
                break
            if o == modulo or o.startswith(modulo) and o[len(modulo)] in "./:\\":
                if not leng or r.lenguaje == leng:
                    candidatas.append(r)
                    largo = len(modulo)
        if not candidatas:
            candidatas = [r for p, r in self._familias if p.fullmatch(o) and (not leng or r.lenguaje == leng)]
        return self._unica(candidatas, leng)

    def externa(self, nombre_llamado: str, origen: str, lenguaje: str = "") -> str | None:
        """La librería («stdlib», «Qt», «PySide6», «Electron», «Compose»…) si la llamada es externa."""
        r = self.regla_externa(nombre_llamado, origen, lenguaje)
        return r.libreria if r is not None else None

    @staticmethod
    def _unica(reglas, leng: str) -> Regla | None:
        reglas = [r for r in reglas if not leng or r.lenguaje == leng]
        if not reglas or len({r.libreria for r in reglas}) > 1:
            return None
        return reglas[0]

    # ── ¿es un puente de framework? ─────────────────────────────────────────
    def regla_puente(self, lenguaje: str, linea: str) -> tuple[Regla, str] | None:
        """La regla que reconoce la línea y el destino literal que saca de ella."""
        if not linea:
            return None
        for patron, r in self._puentes.get(_lenguaje(lenguaje), ()):
            m = patron.search(linea)
            if m and m.group("destino"):
                destino = m.group("destino").strip()
                metodo = m.groupdict().get("metodo")
                return r, (f"{metodo.upper()} {destino}" if metodo else destino)
        return None

    def puente(self, lenguaje: str, linea: str) -> tuple[str, str] | None:
        """(tipo, destino literal) si la línea es un puente aprendido: («ipc_cliente», "get-sessions")."""
        hallado = self.regla_puente(lenguaje, linea)
        return (hallado[0].libreria, hallado[1]) if hallado else None

    def __len__(self) -> int:
        return len(self.reglas)


def _origen(origen: str) -> str | None:
    """El origen sin comillas ni ángulos; None si es relativo (lo trae el propio proyecto)."""
    o = (origen or "").strip().strip("\"'`<>").strip()
    if o.startswith("node:"):
        o = o[5:]
    if o.startswith((".", "/", "~/", "@/")):
        return None
    return o


_CACHE: dict[str, tuple[float, Patrones]] = {}


def cargar(ruta: str | Path | None = None) -> Patrones:
    """Las reglas del JSON; se vuelven a leer sólo si el archivo cambió.

    `CHIMERA_SIN_APRENDIZAJE=1` devuelve un Patrones vacío: así el entrenador mide el «antes»."""
    if os.environ.get("CHIMERA_SIN_APRENDIZAJE"):
        return Patrones()
    p = Path(ruta) if ruta is not None else ARCHIVO
    try:
        marca = p.stat().st_mtime_ns
    except OSError:
        return Patrones()
    clave = str(p)
    guardado = _CACHE.get(clave)
    if guardado is not None and guardado[0] == marca:
        return guardado[1]
    try:
        datos = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        datos = {}
    patrones = Patrones(datos if isinstance(datos, dict) else {})
    _CACHE[clave] = (marca, patrones)
    return patrones
