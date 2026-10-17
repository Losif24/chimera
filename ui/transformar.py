"""
transformar.py — cambios de texto que se piden con una orden: ordenar líneas, quitar repetidas,
unir, mayúsculas, espacios del final, JSON y sangría.

Sin Qt. Cada función recibe el texto elegido (con `\\n`) y devuelve el nuevo y una frase para el
aviso; `EditorTools.transformar` lo pone en el documento como UN solo cambio, así que Ctrl+Z lo
deshace de golpe.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass

from . import sangria_archivo


class Imposible(ValueError):
    """La orden no se puede aplicar a este texto; el mensaje se enseña tal cual."""


@dataclass(frozen=True)
class Orden:
    ambito: str       # qué parte toca: «lineas», «unir», «palabra», «todo» o «seleccion_o_todo»
    texto: str        # cómo se llama en los menús y en la paleta
    menu: bool = True  # si sale en Editar → Transformar y en la paleta


#: Las que están en el menú Editar → Transformar y en la paleta, en el orden en que se enseñan.
ORDENES: dict[str, Orden] = {
    "ordenarAsc": Orden("lineas", "Ordenar líneas (A → Z)"),
    "ordenarDesc": Orden("lineas", "Ordenar líneas (Z → A)"),
    "quitarRepetidas": Orden("lineas", "Quitar líneas repetidas"),
    "unirLineas": Orden("unir", "Unir líneas"),
    "mayusculas": Orden("palabra", "Pasar a MAYÚSCULAS"),
    "minusculas": Orden("palabra", "Pasar a minúsculas"),
    "recortarEspacios": Orden("todo", "Quitar los espacios sobrantes al final de las líneas"),
    "jsonFormatear": Orden("seleccion_o_todo", "Dar formato al JSON"),
    "jsonCompactar": Orden("seleccion_o_todo", "Compactar el JSON"),
    "sangriaEspacios": Orden("todo", "Convertir la sangría a espacios"),
    "sangriaTabs": Orden("todo", "Convertir la sangría a tabulaciones"),
    # Las de las reglas de guardado (`.editorconfig`): no están en los menús.
    "saltoFinalPoner": Orden("todo", "Terminar el archivo con un salto de línea", False),
    "saltoFinalQuitar": Orden("todo", "Quitar el salto de línea del final", False),
}


def _plural(n: int, uno: str, varios: str) -> str:
    return f"{n} {uno if n == 1 else varios}"


def _lineas(texto: str) -> tuple[list[str], bool]:
    """Las líneas de `texto` y si acaba en salto (que no cuenta como una línea más, vacía)."""
    termina = texto.endswith("\n")
    return (texto[:-1] if termina else texto).split("\n"), termina


def _juntar(lineas: list[str], termina: bool) -> str:
    return "\n".join(lineas) + ("\n" if termina else "")


def _natural(linea: str) -> tuple:
    """Para ordenar «item2» antes que «item10»: los números por su valor, el resto sin mayúsculas.
    Los lugares impares de `re.split` son siempre los números, así que nunca se compara texto con número."""
    trozos = re.split(r"(\d+)", linea)
    return tuple(int(t) if k % 2 else t.casefold() for k, t in enumerate(trozos)), linea


# ── líneas ──────────────────────────────────────────────────────────────────
def ordenar(texto: str, descendente: bool = False) -> tuple[str, str]:
    lineas, termina = _lineas(texto)
    nuevas = sorted(lineas, key=_natural, reverse=descendente)
    if nuevas == lineas:
        return texto, "Ya estaban en orden"
    return _juntar(nuevas, termina), _plural(len(lineas), "línea ordenada", "líneas ordenadas")


def quitar_repetidas(texto: str) -> tuple[str, str]:
    """Deja la primera de cada línea repetida. Las vacías no cuentan: son la estructura."""
    lineas, termina = _lineas(texto)
    vistas: set[str] = set()
    nuevas = []
    for linea in lineas:
        if linea.strip() and linea in vistas:
            continue
        vistas.add(linea)
        nuevas.append(linea)
    quitadas = len(lineas) - len(nuevas)
    if not quitadas:
        return texto, "No hay líneas repetidas"
    return _juntar(nuevas, termina), "Se quitó " + _plural(quitadas, "línea repetida", "líneas repetidas")


def unir(texto: str) -> tuple[str, str]:
    """Las líneas pasan a una, separadas por un espacio; la sangría de la primera se queda."""
    lineas, termina = _lineas(texto)
    if len(lineas) < 2:
        raise Imposible("No hay otra línea debajo para unir")
    primera = lineas[0]
    sangria = primera[:len(primera) - len(primera.lstrip(" \t"))]
    cuerpo = " ".join(p for p in (l.strip() for l in lineas) if p)
    return sangria + cuerpo + ("\n" if termina else ""), _plural(len(lineas), "línea unida", "líneas unidas")


# ── letras ──────────────────────────────────────────────────────────────────
def mayusculas(texto: str) -> tuple[str, str]:
    nuevo = texto.upper()
    return nuevo, "Pasado a MAYÚSCULAS" if nuevo != texto else "Ya estaba en MAYÚSCULAS"


def minusculas(texto: str) -> tuple[str, str]:
    nuevo = texto.lower()
    return nuevo, "Pasado a minúsculas" if nuevo != texto else "Ya estaba en minúsculas"


# ── blancos ─────────────────────────────────────────────────────────────────
_ESPACIOS_FINALES = re.compile(r"[ \t]+(?=\n|\Z)")


def recortar_espacios(texto: str) -> tuple[str, str]:
    nuevo, cuantas = _ESPACIOS_FINALES.subn("", texto)
    if not cuantas:
        return texto, "No sobra ningún espacio al final de las líneas"
    return nuevo, "Quitados los espacios de " + _plural(cuantas, "línea", "líneas")


def salto_final_poner(texto: str) -> tuple[str, str]:
    if texto and not texto.endswith("\n"):
        return texto + "\n", "Añadido el salto de línea del final"
    return texto, "Ya terminaba con un salto de línea"


def salto_final_quitar(texto: str) -> tuple[str, str]:
    if texto.endswith("\n"):
        return texto[:-1], "Quitado el salto de línea del final"
    return texto, "Ya terminaba sin salto de línea"


# ── JSON ────────────────────────────────────────────────────────────────────
def _validar_json(texto: str) -> None:
    try:
        json.loads(texto)
    except json.JSONDecodeError as error:
        raise Imposible(f"No es JSON válido (línea {error.lineno}, columna {error.colno})") from None
    except RecursionError:
        raise Imposible("El JSON está demasiado anidado") from None


def _piezas_json(texto: str) -> list[str]:
    """Los trozos de un JSON ya validado: signos, cadenas y valores, tal cual (los números y
    el orden de las claves no se tocan, cosa que sí haría releerlo y volverlo a escribir)."""
    piezas, i, n = [], 0, len(texto)
    while i < n:
        c = texto[i]
        if c in " \t\r\n":
            i += 1
        elif c in "{}[],:":
            piezas.append(c)
            i += 1
        elif c == '"':
            j = i + 1
            while j < n and texto[j] != '"':
                j += 2 if texto[j] == "\\" else 1
            piezas.append(texto[i:j + 1])
            i = j + 1
        else:
            j = i
            while j < n and texto[j] not in ' \t\r\n{}[],:"':
                j += 1
            piezas.append(texto[i:j])
            i = j
    return piezas


def json_formatear(texto: str, ancho: int = 4, tabs: bool = False) -> tuple[str, str]:
    _validar_json(texto)
    unidad = "\t" if tabs else " " * max(1, ancho)
    piezas, salida, nivel = _piezas_json(texto), [], 0
    for k, pieza in enumerate(piezas):
        if pieza in ("{", "["):
            if piezas[k + 1] in ("}", "]"):                 # vacío: «{}» y «[]» en una sola mano
                salida.append(pieza)
            else:
                nivel += 1
                salida.append(pieza + "\n" + unidad * nivel)
        elif pieza in ("}", "]"):
            if piezas[k - 1] in ("{", "["):
                salida.append(pieza)
            else:
                nivel -= 1
                salida.append("\n" + unidad * nivel + pieza)
        elif pieza == ",":
            salida.append(",\n" + unidad * nivel)
        elif pieza == ":":
            salida.append(": ")
        else:
            salida.append(pieza)
    nuevo = "".join(salida) + ("\n" if texto.endswith("\n") else "")
    return nuevo, "JSON con formato" if nuevo != texto else "El JSON ya tenía ese formato"


def json_compactar(texto: str) -> tuple[str, str]:
    _validar_json(texto)
    nuevo = "".join(_piezas_json(texto)) + ("\n" if texto.endswith("\n") else "")
    return nuevo, "JSON compactado" if nuevo != texto else "El JSON ya estaba compacto"


# ── sangría ─────────────────────────────────────────────────────────────────
def sangria_a_espacios(texto: str, ancho: int = 4) -> tuple[str, str]:
    nuevo = sangria_archivo.a_espacios(texto, ancho)
    return nuevo, "Sangría pasada a espacios" if nuevo != texto else "La sangría ya era de espacios"


def sangria_a_tabulaciones(texto: str, ancho: int = 4) -> tuple[str, str]:
    nuevo = sangria_archivo.a_tabulaciones(texto, ancho)
    return nuevo, "Sangría pasada a tabulaciones" if nuevo != texto else "La sangría ya era de tabulaciones"


def aplicar(nombre: str, texto: str, ancho: int = 4, tabs: bool = False) -> tuple[str, str]:
    """(texto nuevo, frase para el aviso). Lanza `Imposible` si no se puede. `ancho` y `tabs` son
    la sangría del archivo: el JSON con formato y las conversiones la usan."""
    if nombre == "ordenarAsc":
        return ordenar(texto)
    if nombre == "ordenarDesc":
        return ordenar(texto, descendente=True)
    if nombre == "quitarRepetidas":
        return quitar_repetidas(texto)
    if nombre == "unirLineas":
        return unir(texto)
    if nombre == "mayusculas":
        return mayusculas(texto)
    if nombre == "minusculas":
        return minusculas(texto)
    if nombre == "recortarEspacios":
        return recortar_espacios(texto)
    if nombre == "jsonFormatear":
        return json_formatear(texto, ancho, tabs)
    if nombre == "jsonCompactar":
        return json_compactar(texto)
    if nombre == "sangriaEspacios":
        return sangria_a_espacios(texto, ancho)
    if nombre == "sangriaTabs":
        return sangria_a_tabulaciones(texto, ancho)
    if nombre == "saltoFinalPoner":
        return salto_final_poner(texto)
    if nombre == "saltoFinalQuitar":
        return salto_final_quitar(texto)
    raise KeyError(nombre)
