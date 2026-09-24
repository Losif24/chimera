"""
resolve.py — a qué archivo del proyecto apunta un import.

Esto era, hasta ahora, el agujero por el que se caía el programa entero fuera de
C y C++.  Un include de C trae el nombre del archivo puesto —`#include
"UI/Theme.hpp"`— así que casarlo era comparar el final de la ruta y ya estaba.
Todos los demás lenguajes escriben el nombre del MÓDULO, no el del archivo:
`from .model import Edge`, `import chimera.core.model`, `use crate::model`,
`import './utils'`.  Comparando eso contra `model.py` no casaba nada, y el
resultado era que un proyecto Python entero salía sin una sola dependencia
interna: capas al 100 % de salud, cero ciclos, cero impacto.  Un mapa en blanco
no es un mapa optimista, es un mapa roto.

Lo que se hace aquí NO es resolver módulos como lo haría el intérprete: eso
obligaría a emular siete sistemas de importación, con sus rutas de búsqueda, sus
alias y sus paquetes instalados.  Se hace lo único que este mapa necesita, que
es más barato y no depende del lenguaje:

1. **Todo se pasa a rutas con barras.**  El separador lo dice la ficha del
   lenguaje (`.` en Python, `::` en Rust, `/` en el resto), así que este archivo
   no sabe en qué lenguaje está escrito nada.
2. **Lo relativo se resuelve contra quien importa.**  `from ..langs import x`
   desde `core/scan/scanner.py` sale de `core/`, que es lo mismo que hace el
   intérprete y no cuesta nada.
3. **Lo absoluto se casa por el final.**  `chimera.core.model` encaja con
   `chimera/core/model.py` aunque el proyecto viva dentro de otra carpeta.
4. **Una carpeta importada es su archivo índice**, si lo tiene, o los archivos
   que hay dentro si el lenguaje no usa índice (Go, C#).
5. **Un punto de partida con nombre** —`crate::`, `super::`, `self::`— se
   cuenta como se cuentan los puntos de Python, y lo dice la ficha del
   lenguaje, no una rama de código dedicada a Rust.

Y un filtro que vale por todo lo demás: **con una sola palabra en común no se
resuelve nada**.  `import numpy.testing` no puede acabar apuntando al
`testing.py` del proyecto porque comparten la última palabra; para casar una
ruta de varias partes hay que acertar al menos dos.  Sin ese freno, resolver más
imports habría significado inventar más dependencias, que es peor que no tener
ninguna.
"""
from __future__ import annotations

from posixpath import dirname, normpath

from .langs import of as language_of
from .model import FileFacts

#: Un `using MyApp.Views` de C# o un `import "myapp/store"` de Go nombran una
#: carpeta entera, y lo correcto es enlazar con todo lo que hay dentro.  Pero un
#: espacio de nombres con cien archivos convierte un import en cien flechas que
#: dicen lo mismo, así que a partir de aquí se deja sin resolver: el grafo se
#: lee para entender el proyecto, y una carpeta gigante importada entera no se
#: entiende mejor por dibujarla.
MAX_PACKAGE_FILES = 25


class ImportResolver:
    """El índice de rutas del proyecto, y la respuesta a «¿qué archivo es esto?».

    Se construye una vez con todos los hechos delante —que es el único momento
    en que se ve el proyecto entero— y luego contesta por búsqueda directa.  Es
    a propósito que no guarde nada del escáner ni de la base: recibe hechos y
    devuelve rutas.
    """

    def __init__(self, facts: list[FileFacts]):
        self._route_of: dict[str, str] = {}          # ruta sin extensión
        self._by_name: dict[str, list[str]] = {}     # "model.py"
        self._by_route: dict[str, list[str]] = {}    # "chimera/core/model"
        self._by_stem: dict[str, list[str]] = {}     # "model"
        self._in_dir: dict[str, list[str]] = {}      # "chimera/core" → los suyos
        self._package: dict[str, str] = {}           # "chimera/core" → __init__.py
        self._dirs_by_last: dict[str, list[str]] = {}
        self._spec_of: dict[str, object] = {f.path: language_of(f.ext) for f in facts}
        #: Las extensiones que EXISTEN en este proyecto.  Sirven para saber si
        #: lo escrito es un nombre de archivo o una ruta de módulo, sin ninguna
        #: tabla de extensiones conocidas: si el proyecto no tiene ni un `.py`,
        #: `algo.py` no es un archivo de aquí.
        self._exts = {f.ext for f in facts if f.ext}

        seen_dirs: set[str] = set()
        for f in facts:
            low = f.path.lower()
            route = low[:-len(f.ext)] if f.ext and low.endswith(f.ext) else low
            name = low.rsplit("/", 1)[-1]
            folder = dirname(low)
            self._route_of[f.path] = route
            self._by_name.setdefault(name, []).append(f.path)
            self._by_route.setdefault(route, []).append(f.path)
            self._by_stem.setdefault(f.stem.lower(), []).append(f.path)
            self._in_dir.setdefault(folder, []).append(f.path)
            spec = language_of(f.ext)
            if spec is not None and name in spec.package_files:
                self._package[folder] = f.path
            while folder and folder not in seen_dirs:
                seen_dirs.add(folder)
                last = folder.rsplit("/", 1)[-1]
                self._dirs_by_last.setdefault(last, []).append(folder)
                folder = dirname(folder)
        #: Los archivos que REPRESENTAN a una carpeta: `__init__.py`, `mod.rs`,
        #: `index.ts`.  Importarlos casi nunca es el destino de verdad.
        self._indices = frozenset(self._package.values())

    def es_puerta(self, path: str) -> bool:
        """Si este archivo es la puerta de una carpeta y no un destino."""
        return path in self._indices

    # ── la pregunta ─────────────────────────────────────────────────────────
    def resolve(self, raw: str, src: str, ext: str) -> list[str]:
        """Los archivos del proyecto a los que apunta este import.

        Devuelve una lista porque una carpeta importada son varios archivos.
        Vacía significa «esto es de fuera», que también es información: es lo
        que separa las dependencias propias de las bibliotecas.
        """
        raw = raw.strip().replace("\\", "/")
        if not raw:
            return []
        spec = language_of(ext)
        sep = spec.module_sep if spec is not None else "/"

        # 1 · un nombre de archivo con su extensión: el caso de C y C++.
        hit = self._as_filename(raw, src)
        if hit:
            return hit

        # En C y C++ lo escrito es un archivo: si no casó con su nombre, es de fuera.
        if spec is not None and spec.includes_files:
            return []

        # 2 · una ruta relativa escrita como ruta: `./utils`, `../lib/x`.
        if raw.startswith(("./", "../")):
            return self._at(normpath(f"{dirname(src.lower())}/{raw.lower()}"))

        # 3 · una ruta relativa escrita con puntos: `from ..langs import x`.
        if sep == "." and raw.startswith("."):
            return self._at(self._relative_route(raw, src), package_first=True)

        # 4 · un punto de partida con nombre: `use crate::model`, `super::x`.
        route = raw.strip("/")
        if sep != "/":
            route = route.replace(sep, "/")
        segments = [s for s in route.lower().strip("/").split("/") if s]
        roots = spec.module_roots if spec is not None else {}
        if segments and segments[0] in roots:
            return self._from_root(segments, roots, src)

        # 5 · una ruta de módulo absoluta, casada por el final.
        return self._mismo_lenguaje(self._by_suffix("/".join(segments), src, spec), spec)

    def _mismo_lenguaje(self, rutas: list[str], spec) -> list[str]:
        """Sólo lo del lenguaje de quien importa: en CPython, los cientos de `import sys` iban al
        `Modules/_testlimitedcapi/sys.c` (el `sys` de verdad no es un archivo) y era «el más usado»."""
        if spec is None:
            return rutas
        return [r for r in rutas if self._spec_of.get(r) is spec]

    def _from_root(self, segments: list[str], roots: dict[str, int],
                   src: str) -> list[str]:
        """`crate::a::b` y `super::super::x`: contar el punto de partida.

        Se consumen todos los segmentos iniciales que nombran un sitio, no sólo
        el primero: `super::super::foo` sube dos, que es lo que dice.
        """
        climb = 0
        from_root = False
        while segments and segments[0] in roots:
            step = roots[segments.pop(0)]
            if step < 0:
                from_root = True
            else:
                climb += step
        if from_root:
            return self._by_suffix("/".join(segments), src) if segments else []
        base = dirname(src.lower())
        for _ in range(climb):
            base = dirname(base)
        route = "/".join([base] + segments).strip("/") if segments else base
        return self._at(route, package_first=True)

    # ── las cinco vías ─────────────────────────────────────────────────────
    def _as_filename(self, raw: str, src: str) -> list[str]:
        """`#include "UI/Theme.hpp"` → el archivo que se llama así.

        Se exige que lo que va tras el punto sea una extensión que este proyecto
        USA: sin eso, `from .db import x` se leería como «un archivo de
        extensión .db» y `System.Text` como «un archivo .text».
        """
        last = raw.rsplit("/", 1)[-1].lower()
        stem, dot, suffix = last.rpartition(".")
        if not dot or not stem or f".{suffix}" not in self._exts:
            return []
        candidates = self._by_name.get(last, ())
        if not candidates:
            return []
        if len(candidates) == 1:
            return list(candidates)
        # Varios archivos se llaman igual: gana el que comparta más cola de ruta
        # con lo escrito, y a igualdad el que esté más cerca de quien lo pide.
        #
        # Se compara la ruta ENTERA, con extensión: aquí lo escrito trae el
        # nombre del archivo puesto, así que quitarle la extensión a un lado y
        # no al otro deja el último segmento sin casar nunca —y entonces
        # `../Core/Theme.hpp` empataba a cero y se lo llevaba el vecino.
        wanted = raw.lower().replace("../", "").split("/")
        here = dirname(src.lower())
        best = max(candidates, key=lambda c: (
            _tail_overlap(c.lower().split("/"), wanted),
            dirname(c.lower()) == here))
        return [best]

    def _relative_route(self, raw: str, src: str) -> str:
        """`..langs.spec` desde `core/scan/x.py` → `core/langs/spec`.

        Un punto es la carpeta de quien importa; cada punto de más sube uno,
        que es la regla del lenguaje y no una aproximación.
        """
        dots = len(raw) - len(raw.lstrip("."))
        rest = raw[dots:].replace(".", "/").strip("/")
        base = dirname(src.lower())
        for _ in range(dots - 1):
            base = dirname(base)
        return f"{base}/{rest}".strip("/") if rest else base

    def _at(self, route: str, *, package_first: bool = False) -> list[str]:
        """Lo que hay exactamente en esa ruta: un archivo, o una carpeta.

        `package_first` es para los imports relativos, y arregla un empate que
        se da en cuanto un proyecto tiene un lanzador junto a su paquete:
        `chimera.py` y `chimera/` compiten por la misma ruta, y un `from .. import
        x` escrito DENTRO del paquete no puede estar hablando del lanzador de
        fuera.  Los puntos de un import relativo se cuentan sobre el árbol de
        paquetes, no sobre el del disco.
        """
        package = self._package.get(route)
        if package_first and package:
            return [package]
        exact = self._by_route.get(route)
        if exact:
            return list(exact)
        if package:
            return [package]
        inside = self._in_dir.get(route, ())
        if inside and len(inside) <= MAX_PACKAGE_FILES:
            return list(inside)
        return []

    def _by_suffix(self, route: str, src: str, spec=None) -> list[str]:
        """`chimera.core.model` → el archivo cuya ruta acaba así.

        Primero se prueba contra archivos y luego contra carpetas, en ese orden:
        `import store` en un proyecto que tiene `store.py` y `store/` se refiere
        al archivo, igual que el intérprete.
        """
        segments = route.split("/")
        here = dirname(src.lower())
        candidatos = self._by_stem.get(segments[-1], ())
        if spec is not None:
            candidatos = [c for c in candidatos if self._spec_of.get(c) is spec]
        winner, por_archivo = self._best(candidatos, segments, here,
                                         lambda p: self._route_of[p].split("/"))
        folder, por_carpeta = self._best(self._dirs_by_last.get(segments[-1], ()), segments,
                                         here, lambda d: d.split("/"))
        if winner and folder and self._at(folder):
            # Un archivo y un paquete con ese nombre en sitios distintos: gana el que cuelga de
            # más arriba. En Flask, `import flask` iba al `flask.py` de cuatro líneas de una
            # prueba (tests/…/inner2/) y no a `src/flask/`: 47 dependencias falsas.
            raiz_archivo = len(self._route_of[winner].split("/")) - por_archivo
            raiz_carpeta = len(folder.split("/")) - por_carpeta
            if (por_carpeta, -raiz_carpeta) > (por_archivo, -raiz_archivo):
                return self._at(folder)
        if winner:
            return [winner]
        return self._at(folder) if folder else []

    def _best(self, candidates, segments: list[str], here: str,
              parts_of) -> tuple[str, int]:
        """El candidato que más cola de ruta comparte, si es que hay uno claro.

        Con una sola palabra en común no basta cuando lo escrito tiene varias:
        ahí es donde `numpy.testing` se convertía en el `testing.py` de casa.
        Y si empatan dos, se elige el de la carpeta de quien importa o no se
        elige ninguno — inventar una dependencia es peor que perderla.
        """
        scored = [(_tail_overlap(parts_of(c), segments), c) for c in candidates]
        scored = [(score, c) for score, c in scored if score]
        if not scored:
            return "", 0
        top = max(score for score, _ in scored)
        if top < 2 and len(segments) > 1:
            return "", 0
        winners = [c for score, c in scored if score == top]
        if len(winners) == 1:
            return winners[0], top
        mine = [c for c in winners if dirname(c.lower()) == here or c.lower() == here]
        return (mine[0], top) if len(mine) == 1 else ("", 0)


def _tail_overlap(a: list[str], b: list[str]) -> int:
    """Cuántos segmentos comparten dos rutas contando desde el final."""
    count = 0
    for x, y in zip(reversed(a), reversed(b)):
        if x != y:
            break
        count += 1
    return count
