"""
pruebas.py — pruebas escritas en SQL que se ejecutan y se deshacen: la base queda como estaba.

    -- lo de antes de la primera prueba se ejecuta una vez y vale para todas
    CREATE TABLE cliente (id INTEGER PRIMARY KEY, nombre TEXT NOT NULL);

    -- @prueba no admite nombres vacíos
    -- @espera error NOT NULL
    INSERT INTO cliente (nombre) VALUES (NULL);

    -- @prueba cuenta bien
    INSERT INTO cliente (nombre) VALUES ('Ana'), ('Luis');
    -- @espera filas 2
    SELECT * FROM cliente;

Cada `@espera` se comprueba contra la ÚLTIMA sentencia de su prueba. Todo va en una
transacción, cada prueba en su SAVEPOINT, y al final ROLLBACK.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from .motores.base import ErrorDeBase
from .sql import ESTRUCTURA, TRANSACCION, clasificar, dividir

_PRUEBA = re.compile(r"^[ \t]*--[ \t]*@prueba\b[ \t]*(.*)$", re.M | re.I)
_ESPERA = re.compile(r"^[ \t]*--[ \t]*@espera\b[ \t]*(.*)$", re.M | re.I)
_TOPE = 100_000     # filas que se cuentan como mucho para «filas N»

AYUDA = ("-- @prueba nombre      empieza una prueba\n"
         "-- @espera ok           (lo normal) que no falle\n"
         "-- @espera error [texto]  que falle (y el mensaje lleve ese texto)\n"
         "-- @espera filas N      que devuelva N filas\n"
         "-- @espera vacio        que no devuelva ninguna\n"
         "-- @espera afectadas N  que cambie N filas\n"
         "-- @espera valor X      que la primera columna de la primera fila sea X\n")


@dataclass
class Prueba:
    nombre: str
    inicio: int                         # posición en el texto (para saltar a ella)
    linea: int
    sentencias: list = field(default_factory=list)
    esperas: list[str] = field(default_factory=list)


def leer(texto: str) -> tuple[list, list[Prueba]]:
    """(preparación, pruebas): las sentencias comunes y cada prueba con sus esperas."""
    marcas = list(_PRUEBA.finditer(texto))
    fin_prep = marcas[0].start() if marcas else len(texto)
    preparacion = [s for s in dividir(texto) if s.inicio < fin_prep]
    pruebas: list[Prueba] = []
    for i, m in enumerate(marcas):
        fin = marcas[i + 1].start() if i + 1 < len(marcas) else len(texto)
        nombre = m.group(1).strip() or f"Prueba {i + 1}"
        p = Prueba(nombre, m.start(), texto.count("\n", 0, m.start()) + 1)
        p.sentencias = [s for s in dividir(texto) if m.end() <= s.inicio < fin]
        p.esperas = [e.group(1).strip() for e in _ESPERA.finditer(texto, m.end(), fin)]
        pruebas.append(p)
    return preparacion, pruebas


def _comprobar(espera: str, resultado, error: ErrorDeBase | None) -> str | None:
    """None si se cumple; si no, por qué no."""
    partes = espera.split(None, 1)
    clave = partes[0].lower() if partes else "ok"
    resto = partes[1].strip() if len(partes) > 1 else ""
    if clave == "error":
        if error is None:
            return "Se esperaba un error y no lo hubo."
        if resto and resto.lower() not in str(error).lower():
            return f"Falló, pero el mensaje no lleva «{resto}»: {error}"
        return None
    if error is not None:
        return str(error)
    filas = len(resultado.filas) if resultado is not None else 0
    if clave == "ok":
        return None
    if clave in ("vacio", "vacío"):
        return None if filas == 0 else f"Se esperaba ninguna fila y salieron {filas}."
    if clave == "filas":
        try:
            n = int(resto)
        except ValueError:
            return f"«@espera filas» necesita un número, no «{resto}»."
        return None if filas == n else f"Se esperaban {n} filas y salieron {filas}."
    if clave == "afectadas":
        try:
            n = int(resto)
        except ValueError:
            return f"«@espera afectadas» necesita un número, no «{resto}»."
        hechas = resultado.afectadas if resultado is not None else None
        return None if hechas == n else f"Se esperaban {n} filas cambiadas y fueron {hechas}."
    if clave == "valor":
        if not resultado or not resultado.filas or not resultado.filas[0]:
            return f"Se esperaba el valor «{resto}» y no salió ninguna fila."
        valor = resultado.filas[0][0]
        texto = "NULL" if valor is None else str(valor)
        esperado = resto[1:-1] if len(resto) >= 2 and resto[0] == resto[-1] == "'" else resto
        return None if texto == esperado else f"Se esperaba «{esperado}» y salió «{texto}»."
    return f"No sé comprobar «@espera {espera}»."


def _correr(motor, sql: str):
    """Ejecuta y cuenta TODAS las filas (hasta el tope), soltando el cursor después."""
    resultado = motor.ejecutar(sql, _TOPE)
    if resultado.cursor:
        motor.soltar(resultado.cursor)
        resultado.cursor = 0
    return resultado


def ejecutar(motor, texto: str, avance=None) -> dict:
    """{pruebas: [{nombre, ok, mensaje, ms, linea, inicio}], bien, mal, ms, aviso}.
    `avance(hechas, total)` se llama tras cada prueba."""
    preparacion, pruebas = leer(texto)
    if not pruebas:
        raise ErrorDeBase("No hay pruebas: empieza cada una con una línea «-- @prueba nombre».\n\n" + AYUDA)
    if motor.en_transaccion:
        raise ErrorDeBase("Hay una transacción abierta en el editor: termínala (COMMIT o ROLLBACK) antes de probar.")
    todas = preparacion + [s for p in pruebas for s in p.sentencias]
    if any(clasificar(s.texto) == TRANSACCION for s in todas):
        raise ErrorDeBase("Las pruebas no pueden llevar BEGIN, COMMIT ni ROLLBACK: ya van en una transacción "
                          "que se deshace sola.")
    nombre = getattr(motor, "nombre", "")
    if nombre == "mysql":
        for s in todas:
            if clasificar(s.texto) == ESTRUCTURA and not re.match(r"\s*(CREATE|DROP)\s+TEMPORARY\b", s.texto, re.I):
                raise ErrorDeBase("En MySQL, CREATE, ALTER y DROP confirman la transacción por su cuenta y la "
                                  "prueba no se podría deshacer. Usa CREATE TEMPORARY TABLE.")

    salida = {"pruebas": [], "bien": 0, "mal": 0, "ms": 0.0, "aviso": ""}
    empieza = time.perf_counter()
    motor.ejecutar("START TRANSACTION" if nombre == "mysql" else "BEGIN", 1)
    try:
        for s in preparacion:
            try:
                _correr(motor, s.texto)
            except ErrorDeBase as e:
                if e.cancelada:
                    raise
                raise ErrorDeBase(f"Falló la preparación (antes de la primera prueba): {e}") from None
        for i, p in enumerate(pruebas):
            inicio = time.perf_counter()
            motor.ejecutar("SAVEPOINT chimera_prueba", 1)
            resultado, error, fallo = None, None, None
            try:
                for j, s in enumerate(p.sentencias):
                    try:
                        resultado = _correr(motor, s.texto)
                    except ErrorDeBase as e:
                        if e.cancelada:
                            raise
                        if j < len(p.sentencias) - 1:
                            fallo = f"Falló antes de llegar a la última sentencia: {e}"
                        error = e
                        break
                if fallo is None:
                    if not p.sentencias:
                        fallo = "La prueba no tiene ninguna sentencia."
                    else:
                        for espera in (p.esperas or ["ok"]):
                            fallo = _comprobar(espera, resultado, error)
                            if fallo:
                                break
            finally:
                motor.ejecutar("ROLLBACK TO SAVEPOINT chimera_prueba", 1)
            ms = round((time.perf_counter() - inicio) * 1000, 3)
            salida["pruebas"].append({"nombre": p.nombre, "ok": fallo is None, "mensaje": fallo or "",
                                      "ms": ms, "linea": p.linea, "inicio": p.inicio,
                                      "esperas": ", ".join(p.esperas) or "ok"})
            salida["bien" if fallo is None else "mal"] += 1
            if avance is not None:
                avance(i + 1, len(pruebas))
    finally:
        try:
            motor.ejecutar("ROLLBACK", 1)
        except ErrorDeBase:
            pass
    salida["ms"] = round((time.perf_counter() - empieza) * 1000, 3)
    return salida


def prueba_en(texto: str, posicion: int) -> str:
    """Sólo la prueba bajo el cursor (con la preparación común), para probar una suelta."""
    marcas = list(_PRUEBA.finditer(texto))
    if not marcas:
        return texto
    prep = texto[:marcas[0].start()]
    actual = None
    for i, m in enumerate(marcas):
        if m.start() <= posicion:
            actual = i
    if actual is None:
        return texto
    fin = marcas[actual + 1].start() if actual + 1 < len(marcas) else len(texto)
    return prep + texto[marcas[actual].start():fin]

