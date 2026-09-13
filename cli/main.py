"""
main.py — la puerta de la línea de órdenes.

Sólo despacha.  El catálogo de comandos se llena solo al importar `commands`,
así que este archivo no se toca al añadir uno — que es justo lo que se pretendía
al separarlos.
"""
from __future__ import annotations

import sys

from .. import __version__
from ..core.store import registry
from . import commands as _commands  # noqa: F401  (registra los comandos)
from . import console
from .command import REGISTRY, Context, resolve_project

HELP_FLAGS = frozenset({"-h", "--help", "help", "ayuda", "/?"})


def usage() -> str:
    lines = [
        console.heading(f"Chimera {__version__}"),
        "El mapa que un proyecto se dibuja a sí mismo.",
        "",
        console.heading("USO"),
        "  python chimera.py <comando> [argumentos]  [-p <proyecto>]",
        "",
        console.heading("COMANDOS"),
    ]
    width = max(len(c.usage) for c in REGISTRY)
    for command in REGISTRY:
        lines.append(f"  {command.usage:<{width}}   {command.summary}")
    lines += [
        "",
        console.heading("NOTAS"),
        "  Cualquier comando acepta -p <proyecto> para trabajar sobre otro sin",
        "  cambiar el activo.  Sin eso se usa el último que se indexó.",
        "",
        "  Los nombres de comando se pueden abreviar mientras no haya dos que",
        "  empiecen igual: «estruc» vale por «estructura».",
        "",
        "  Los archivos se buscan por un trozo del nombre: «chartwidget» basta,",
        "  no hace falta la ruta entera.",
        "",
        "  Sin dependencias fuera de PySide6, y ésa sólo para la ventana y para",
        "  exportar imágenes: todo lo de texto funciona en un Python pelado.",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    # Antes que nada: los proyectos y preferencias guardados junto al programa
    # pasan (una vez) a `%APPDATA%\Chimera` — ver `registry._data_home`.
    registry.migrate_legacy_home()
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in HELP_FLAGS:
        console.out(usage())
        return 0
    if argv[0] in ("-v", "--version", "version"):
        console.out(f"Chimera {__version__}")
        return 0

    # El `-p <proyecto>` se quita ANTES de mirar cuál es el comando.  Escribirlo
    # delante —`chimera -p ChessLab resumen`— es lo natural, y antes contestaba
    # «no conozco el comando -p», que manda a leer la ayuda por nada.
    project, argv = resolve_project(argv)
    if not argv:
        console.out(usage())
        return 0

    name, args = argv[0], argv[1:]
    command = REGISTRY.get(name)
    if command is None:
        suggestion = REGISTRY.suggest(name)
        hint = f"  ¿Querías decir «{suggestion}»?" if suggestion else ""
        console.fail(f"No conozco el comando «{name}».{hint}\n"
                     f"  python chimera.py --help  para ver los que hay.")

    context = Context(args=args, project=project)
    try:
        result = command.run(context)
    except KeyboardInterrupt:
        console.warn("\nInterrumpido.")
        return 130
    finally:
        context.close()
    return int(result or 0)
