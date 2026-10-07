"""La ventana.  Todo lo que importa Qt vive de esta puerta hacia dentro.

`run` se carga al pedirlo: así los módulos sin Qt de aquí (git_lineas, terminal_complete…) se
pueden importar desde el proceso aparte de CODE sin arrastrar la ventana entera.
"""


def __getattr__(nombre: str):
    if nombre == "run":
        from .app import run
        return run
    raise AttributeError(nombre)


__all__ = ["run"]
