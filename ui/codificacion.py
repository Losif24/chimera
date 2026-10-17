"""
codificacion.py — con qué codificación viene un archivo de texto y cómo devolvérsela al guardar.

Sin Qt. CODE trabaja con texto Unicode y escribe con lo que el archivo traía: abrirlo y
guardarlo no cambia ni un byte que no se haya tocado. Antes sólo abría UTF-8 y rechazaba
el resto (los archivos «ANSI» con tildes de proyectos viejos, el «Unicode» del Bloc de notas).
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Codificacion:
    nombre: str       # el que se enseña en el pie
    codec: str        # el de Python
    bom: bytes        # lo que va delante del archivo (vacío si no lleva)
    detalle: str      # una frase llana para el menú


UTF8 = "UTF-8"

LISTA: tuple[Codificacion, ...] = (
    Codificacion("UTF-8", "utf-8", b"", "La de siempre; sirve para todo"),
    Codificacion("UTF-8 con BOM", "utf-8", b"\xef\xbb\xbf", "UTF-8 con una marca al principio (Bloc de notas, SQL Server)"),
    Codificacion("UTF-16 LE", "utf-16-le", b"\xff\xfe", "El «Unicode» del Bloc de notas y de PowerShell"),
    Codificacion("UTF-16 BE", "utf-16-be", b"\xfe\xff", "Unicode con los bytes al revés (poco común)"),
    Codificacion("UTF-32 LE", "utf-32-le", b"\xff\xfe\x00\x00", "Unicode de 4 bytes por letra (muy raro)"),
    Codificacion("UTF-32 BE", "utf-32-be", b"\x00\x00\xfe\xff", "Unicode de 4 bytes al revés (muy raro)"),
    Codificacion("Windows 1252", "cp1252", b"", "El ANSI de Windows: tildes y eñes de archivos viejos"),
    Codificacion("Latin-1", "latin-1", b"", "Parecida a Windows 1252, sin «€» ni comillas curvas"),
    Codificacion("DOS 850", "cp850", b"", "Consola vieja de Windows (.bat y .txt antiguos)"),
)
_POR_NOMBRE = {c.nombre.lower(): c for c in LISTA}

#: Las marcas, de la más larga a la más corta (la de UTF-32 LE empieza como la de UTF-16 LE).
_CON_BOM = tuple(sorted((c for c in LISTA if c.bom), key=lambda c: -len(c.bom)))
_MUESTRA = 8192


class NoCabe(ValueError):
    """El texto lleva un carácter que la codificación del archivo no puede guardar."""

    def __init__(self, caracter: str, nombre: str):
        super().__init__(f"«{caracter}» no se puede guardar en {nombre}")
        self.caracter = caracter
        self.nombre = nombre


def por_nombre(nombre: str) -> Codificacion:
    try:
        return _POR_NOMBRE[nombre.strip().lower()]
    except KeyError:
        raise ValueError(f"Codificación desconocida: {nombre}") from None


def opciones() -> list[dict]:
    """Para el menú del pie: nombre y una frase por codificación."""
    return [{"nombre": c.nombre, "detalle": c.detalle} for c in LISTA]


def _utf16_sin_marca(crudo: bytes) -> Codificacion | None:
    """UTF-16 sin BOM: texto con letras de un byte tiene un 0 en cada segundo byte."""
    n = min(len(crudo), _MUESTRA) // 2 * 2
    if n < 8:
        return None
    pares, impares = crudo[0:n:2].count(0), crudo[1:n:2].count(0)
    mitad = n // 2
    if impares >= mitad * 0.5 and pares == 0:
        elegida = _POR_NOMBRE["utf-16 le"]
    elif pares >= mitad * 0.5 and impares == 0:
        elegida = _POR_NOMBRE["utf-16 be"]
    else:
        return None
    try:
        texto = crudo.decode(elegida.codec)
    except UnicodeDecodeError:
        return None
    return None if "\0" in texto else elegida


def leer(crudo: bytes) -> tuple[str, str] | None:
    """(texto, nombre de la codificación) de un archivo de texto, o None si es binario."""
    for c in _CON_BOM:
        if crudo.startswith(c.bom):
            try:
                return crudo[len(c.bom):].decode(c.codec), c.nombre
            except UnicodeDecodeError:
                break
    con_ceros = b"\0" in crudo[:_MUESTRA]
    if con_ceros:                      # el ASCII en UTF-16 también es UTF-8 válido: se mira antes
        sin_marca = _utf16_sin_marca(crudo)
        if sin_marca is not None:
            return crudo.decode(sin_marca.codec), sin_marca.nombre
    try:
        return crudo.decode("utf-8"), UTF8
    except UnicodeDecodeError:
        pass
    if b"\0" in crudo:                 # un ANSI de verdad no lleva ceros: es binario, aunque vengan tarde
        return None
    try:
        return crudo.decode("cp1252"), "Windows 1252"
    except UnicodeDecodeError:        # cp1252 deja cinco bytes sin definir; Latin-1 no deja ninguno
        return crudo.decode("latin-1"), "Latin-1"


def leer_como(crudo: bytes, nombre: str) -> str:
    """Los bytes con la codificación que se pide (para «Reabrir con codificación»).
    Lanza `UnicodeDecodeError` si no cuadran."""
    c = por_nombre(nombre)
    if c.bom and crudo.startswith(c.bom):
        crudo = crudo[len(c.bom):]
    return crudo.decode(c.codec)


def codificar(texto: str, nombre: str) -> bytes:
    """El texto como bytes, con la marca si la codificación la lleva. Lanza `NoCabe`."""
    c = por_nombre(nombre)
    try:
        return c.bom + texto.encode(c.codec)
    except UnicodeEncodeError as error:
        raise NoCabe(texto[error.start], c.nombre) from None
