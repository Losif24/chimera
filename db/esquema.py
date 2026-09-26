"""
esquema.py — lo que hay dentro de una base, igual para cualquier motor.

Cada motor (`db/motores/`) lo lee a su manera —SQLite con PRAGMA, PostgreSQL
y MySQL con `information_schema`— y lo entrega con esta forma; la ventana sólo
conoce ésta. `a_dict()` lo deja listo para QML (listas y dicts, nada más).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class Columna:
    nombre: str
    tipo: str = ""                  # el declarado, tal cual («VARCHAR(40)», «» si ninguno)
    nula: bool = True
    defecto: str | None = None      # la expresión, como texto
    pk: int = 0                     # posición en la clave primaria (0 = no es)
    generada: bool = False


@dataclass
class ClaveForanea:
    columnas: list[str]
    tabla: str
    a_columnas: list[str]
    al_borrar: str = ""
    al_cambiar: str = ""


@dataclass
class Indice:
    nombre: str
    columnas: list[str]
    unico: bool = False
    origen: str = ""                # «pk», «unique» (implícito) o «» (creado a mano)


@dataclass
class Tabla:
    #: Como se enseña: «clientes», o «ventas.pedidos» si no es del esquema por defecto.
    nombre: str
    tipo: str = "tabla"             # tabla · vista
    columnas: list[Columna] = field(default_factory=list)
    indices: list[Indice] = field(default_factory=list)
    claves_foraneas: list[ClaveForanea] = field(default_factory=list)
    disparadores: list[str] = field(default_factory=list)
    sql: str = ""                   # la definición (CREATE …)
    sin_rowid: bool = False         # SQLite: WITHOUT ROWID
    virtual: bool = False
    #: Cómo se señala una fila para cambiarla o borrarla: ["rowid"], las columnas
    #: de la clave primaria o [] si no se puede (vistas, tablas sin clave).
    clave: list[str] = field(default_factory=list)
    #: PostgreSQL: su esquema («public», «ventas»…); SQLite y MySQL, vacío.
    esquema: str = ""
    #: El nombre listo para una sentencia, con comillas y esquema, en el dialecto del motor.
    nombre_sql: str = ""
    #: La conexión es de sólo lectura (producción): nada se edita.
    solo_lectura: bool = False

    @property
    def editable(self) -> bool:
        return self.tipo == "tabla" and bool(self.clave) and not self.virtual and not self.solo_lectura

    def pk(self) -> list[str]:
        return [c.nombre for c in sorted((c for c in self.columnas if c.pk), key=lambda c: c.pk)]


@dataclass
class Esquema:
    tablas: list[Tabla] = field(default_factory=list)
    motor: str = "sqlite"
    solo_lectura: bool = False

    def tabla(self, nombre: str) -> Tabla | None:
        clave = nombre.lower()
        return next((t for t in self.tablas if t.nombre.lower() == clave), None)

    def a_dict(self) -> dict:
        return {"motor": self.motor, "soloLectura": self.solo_lectura,
                "tablas": [{**asdict(t), "editable": t.editable} for t in self.tablas]}

    @classmethod
    def desde_dict(cls, datos: dict) -> Esquema:
        """El camino de vuelta de `a_dict`: la ventana guarda el dict y el estudio de la
        base trabaja con las clases, sin volver a leer el catálogo."""
        tablas = []
        for t in datos.get("tablas", []):
            t = {k: v for k, v in t.items() if k != "editable"}
            t["columnas"] = [Columna(**c) for c in t.get("columnas", [])]
            t["indices"] = [Indice(**i) for i in t.get("indices", [])]
            t["claves_foraneas"] = [ClaveForanea(**f) for f in t.get("claves_foraneas", [])]
            tablas.append(Tabla(**t))
        return cls(tablas, datos.get("motor", "sqlite"), bool(datos.get("soloLectura")))
