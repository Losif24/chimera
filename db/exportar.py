"""
exportar.py — filas a CSV, JSON, INSERT o Markdown, y a portapapeles.

Las filas llegan de una en una (ver `recorrer_tabla` del motor): se escribe
mientras se leen y una tabla de un millón de filas no pasa entera por la
memoria. El CSV lleva BOM para que Excel lo abra con las tildes bien.
"""
from __future__ import annotations

import base64
import csv
import io
import json
from pathlib import Path

from .sql import comillas, literal

FORMATOS = {"csv": ".csv", "json": ".json", "insert": ".sql", "markdown": ".md"}


def _texto(valor) -> str:
    if valor is None:
        return ""
    if isinstance(valor, (bytes, bytearray, memoryview)):
        return "0x" + bytes(valor).hex().upper()
    if isinstance(valor, float) and valor.is_integer():
        return repr(valor)
    return str(valor)


def _para_json(valor):
    if isinstance(valor, (bytes, bytearray, memoryview)):
        return {"base64": base64.b64encode(bytes(valor)).decode("ascii")}
    return valor


def _markdown(valor) -> str:
    if valor is None:
        return ""
    return _texto(valor).replace("\\", "\\\\").replace("|", "\\|").replace("\r\n", "<br>").replace("\n", "<br>")


def escribir(formato: str, ruta: str, columnas: list[str], filas, tabla: str = "resultado") -> int:
    """Escribe todas las filas; devuelve cuántas."""
    if formato not in FORMATOS:
        raise ValueError(f"Formato desconocido: {formato}")
    Path(ruta).parent.mkdir(parents=True, exist_ok=True)
    n = 0
    if formato == "csv":
        with open(ruta, "w", encoding="utf-8-sig", newline="") as f:
            escritor = csv.writer(f)
            escritor.writerow(columnas)
            for fila in filas:
                escritor.writerow([_texto(v) for v in fila])
                n += 1
    elif formato == "json":
        with open(ruta, "w", encoding="utf-8", newline="\n") as f:
            f.write("[")
            for fila in filas:
                # Decimales, fechas y UUID de PostgreSQL y MySQL, como texto (exacto).
                f.write(("," if n else "") + "\n  " + json.dumps(
                    {c: _para_json(v) for c, v in zip(columnas, fila)}, ensure_ascii=False, default=str))
                n += 1
            f.write("\n]\n" if n else "]\n")
    elif formato == "insert":
        cabeza = f"INSERT INTO {comillas(tabla)} ({', '.join(comillas(c) for c in columnas)}) VALUES "
        with open(ruta, "w", encoding="utf-8", newline="\n") as f:
            for fila in filas:
                f.write(cabeza + "(" + ", ".join(literal(v) for v in fila) + ");\n")
                n += 1
    else:
        with open(ruta, "w", encoding="utf-8", newline="\n") as f:
            f.write("| " + " | ".join(_markdown(c) for c in columnas) + " |\n")
            f.write("|" + "|".join(" --- " for _ in columnas) + "|\n")
            for fila in filas:
                f.write("| " + " | ".join(_markdown(v) for v in fila) + " |\n")
                n += 1
    return n


def tsv(columnas: list[str] | None, filas: list[list]) -> str:
    """Para pegar en Excel o en una hoja de cálculo: tabuladores y saltos de
    línea; un valor con uno de ellos o con comillas va entre comillas."""
    salida = io.StringIO()
    escritor = csv.writer(salida, delimiter="\t", lineterminator="\n")
    if columnas:
        escritor.writerow(columnas)
    for fila in filas:
        escritor.writerow([_texto(v) for v in fila])
    return salida.getvalue().rstrip("\n")
