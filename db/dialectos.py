"""
dialectos.py — cómo escribe cada motor lo mismo: nombres, parámetros y valores.

SQLite y PostgreSQL ponen los nombres entre comillas dobles; MySQL, entre
acentos graves. SQLite marca los parámetros con `?`; psycopg y PyMySQL con
`%s`, y entonces un `%` suelto en el texto de la sentencia hay que doblarlo.
MySQL, además, lee `\\` como escape dentro de una cadena.
"""
from __future__ import annotations

import datetime
import decimal
import uuid
from dataclasses import dataclass

from . import sql


@dataclass(frozen=True)
class Dialecto:
    nombre: str
    comilla: str = '"'
    marcador: str = "?"
    barra_escapa: bool = False      # MySQL: '\\' dentro de una cadena es una barra

    def comillas(self, nombre: str) -> str:
        c = self.comilla
        return c + nombre.replace(c, c * 2) + c

    def comillas_param(self, nombre: str) -> str:
        """El nombre dentro de una sentencia CON parámetros: con `%s`, un `%` es especial."""
        texto = self.comillas(nombre)
        return texto.replace("%", "%%") if self.marcador == "%s" else texto

    def cualificado(self, *partes: str) -> str:
        return ".".join(self.comillas(p) for p in partes if p)

    def literal(self, valor) -> str:
        """El valor escrito como lo leería este motor, para ENSEÑARLO (se ejecuta con parámetros)."""
        if isinstance(valor, decimal.Decimal):
            return str(valor)
        if isinstance(valor, (datetime.datetime, datetime.date, datetime.time, uuid.UUID, datetime.timedelta)):
            return sql.literal(str(valor))
        if isinstance(valor, str) and self.barra_escapa:
            return "'" + valor.replace("\\", "\\\\").replace("'", "''") + "'"
        return sql.literal(valor)


SQLITE = Dialecto("sqlite")
POSTGRES = Dialecto("postgres", marcador="%s")
MYSQL = Dialecto("mysql", comilla="`", marcador="%s", barra_escapa=True)

POR_MOTOR = {d.nombre: d for d in (SQLITE, POSTGRES, MYSQL)}
