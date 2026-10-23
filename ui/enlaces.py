"""
enlaces.py — los enlaces web de la terminal y del editor (sin Qt).

Un enlace `http://` o `https://` se abre en el navegador del sistema. Los servidores
imprimen dónde escuchan (`0.0.0.0`, `[::]`) y eso no se puede visitar tal cual: se
cambia por la dirección de este mismo equipo. Sólo esos dos esquemas: lo que imprime
un programa no puede abrir otras cosas (`file:`, `ms-settings:`…).

También reconoce `localhost:3000` y `192.168.1.5:8080` sin esquema, como los imprimen
muchos servidores. `TerminalCore.js` repite estas reglas para subrayar el enlace.
"""
from __future__ import annotations

import ipaddress
import re
from urllib.parse import urlsplit, urlunsplit

_URL = re.compile(r"https?://[^\s\x00-\x1f<>\"'`\\^{}|]+", re.IGNORECASE)
_LOCAL = re.compile(r"(?<![\w./:@-])((?:localhost|\d{1,3}(?:\.\d{1,3}){3}):\d{2,5})(?!\w)"
                    r"(/[^\s\x00-\x1f<>\"'`\\^{}|]*)?", re.IGNORECASE)
_IPV4 = re.compile(r"\d{1,3}(?:\.\d{1,3}){3}")
#: Otro esquema (`file://`, `javascript:`, `C:\`); `localhost:3000` no lo es: tras los `:` van cifras.
_ESQUEMA = re.compile(r"[a-z][a-z0-9+.-]*(?::(?!\d)|://)", re.IGNORECASE)
_PAREJA = {")": "(", "]": "["}
#: Hasta dónde se mira a cada lado de la columna para saber si ahí hay un enlace.
_TRAMO = 2000
#: Lo que un servidor dice que escucha y no se puede visitar: su sitio en este equipo.
_VISITABLE = {"0.0.0.0": "127.0.0.1", "::": "::1", "*": "127.0.0.1"}


def limpiar(url: str) -> str:
    """Quita lo que una frase pega al final de un enlace: `.`, `,`, un `)` sin su `(`…"""
    while url:
        fin = url[-1]
        if fin in ".,;:!?":
            url = url[:-1]
        elif fin in _PAREJA and url.count(fin) > url.count(_PAREJA[fin]):
            url = url[:-1]
        else:
            break
    return url


def normalizar(url: str) -> str | None:
    """El enlace listo para el navegador, o None si no es http(s) o está roto."""
    url = limpiar(url.strip())
    if not url:
        return None
    if not re.match(r"https?://", url, re.IGNORECASE):
        if _ESQUEMA.match(url):
            return None
        url = "http://" + url
    try:
        partes = urlsplit(url)
        host, puerto = partes.hostname, partes.port
    except ValueError:
        return None
    if partes.scheme.lower() not in ("http", "https") or not host:
        return None
    host = _VISITABLE.get(host, host)
    if _IPV4.fullmatch(host):
        try:
            ipaddress.IPv4Address(host)
        except ValueError:
            return None                         # 999.1.1.1: no es una dirección
    nombre = f"[{host}]" if ":" in host else host
    claves = ""
    if partes.username:
        claves = partes.username + (":" + partes.password if partes.password else "") + "@"
    netloc = claves + nombre + (f":{puerto}" if puerto else "")
    return urlunsplit((partes.scheme.lower(), netloc, partes.path, partes.query, partes.fragment))


def encontrar(texto: str) -> list[tuple[int, int, str]]:
    """Los enlaces de una línea: (desde, hasta, enlace listo), por orden de aparición."""
    hallados: list[tuple[int, int, str]] = []
    for m in _URL.finditer(texto):
        url = limpiar(m.group())
        listo = normalizar(url)
        if listo:
            hallados.append((m.start(), m.start() + len(url), listo))
    ocupado = [(d, h) for d, h, _ in hallados]
    for m in _LOCAL.finditer(texto):
        if any(d < m.end() and m.start() < h for d, h in ocupado):
            continue                            # ya va dentro de un enlace con esquema
        url = limpiar(m.group())
        listo = normalizar(url)
        if listo:
            hallados.append((m.start(), m.start() + len(url), listo))
    hallados.sort()
    return hallados


def en_columna(texto: str, columna: int) -> tuple[int, int, str] | None:
    """El enlace que cubre la columna `columna` (desde 0) de la línea, si hay uno. Sólo mira el
    trozo sin espacios que la rodea (ningún enlace los lleva): una línea enorme no cuesta más."""
    if not 0 <= columna < len(texto) or texto[columna].isspace():
        return None
    inicio, fin = columna, columna + 1
    while inicio > 0 and columna - inicio < _TRAMO and not texto[inicio - 1].isspace():
        inicio -= 1
    while fin < len(texto) and fin - columna < _TRAMO and not texto[fin].isspace():
        fin += 1
    trozo = texto[inicio:fin]
    if ":" not in trozo:
        return None
    for desde, hasta, listo in encontrar(trozo):
        if desde <= columna - inicio < hasta:
            return inicio + desde, inicio + hasta, listo
    return None


def es_de_este_equipo(host: str) -> bool:
    """`localhost`, la propia máquina o una dirección de la red de casa (192.168…, 10…)."""
    host = host.lower().strip("[]")
    if host == "localhost" or host.endswith(".localhost") or host.endswith(".local"):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private or ip.is_unspecified or ip.is_link_local


def puerto_de(url: str) -> int:
    """El puerto de un enlace que apunta a este equipo (con el puerto escrito), o 0."""
    listo = normalizar(url)
    if not listo:
        return 0
    partes = urlsplit(listo)
    puerto = partes.port or 0
    return puerto if puerto and es_de_este_equipo(partes.hostname or "") else 0


def puertos_en(texto: str) -> list[tuple[int, str]]:
    """Los puertos que un texto dice que abre un servidor: [(puerto, enlace)], sin repetir."""
    vistos: dict[int, str] = {}
    for _d, _h, listo in encontrar(texto):
        puerto = puerto_de(listo)
        if puerto and puerto not in vistos:
            vistos[puerto] = listo
    return list(vistos.items())


#: Colores, posiciones del cursor, títulos: Vite pinta el puerto en negrita en mitad del enlace.
_ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[()][0-9A-Za-z]|\x1b[=>78DEHMc]")


def sin_ansi(texto: str) -> str:
    """El texto de la consola sin sus secuencias de escape."""
    return _ANSI.sub("", texto)


#: Lo mínimo que tiene un trozo con un enlace: se descarta el resto sin tocarlo.
_INDICIO = re.compile(r"://|localhost|\d\.\d{1,3}:", re.IGNORECASE)


class VigilaPuertos:
    """Lee lo que escribe una consola y dice qué puertos estrena un servidor
    (`Local: http://localhost:5173/`). Un enlace puede llegar partido entre dos trozos."""

    COLA = 256

    def __init__(self) -> None:
        self._cola = ""
        self._vistos: set[int] = set()

    def olvidar(self) -> None:
        self._cola = ""
        self._vistos.clear()

    def alimentar(self, trozo: str) -> list[tuple[int, str]]:
        """Los puertos que este trozo estrena, como [(puerto, enlace)]."""
        datos = self._cola + trozo
        self._cola = datos[-self.COLA:]
        if not _INDICIO.search(datos):
            return []
        limpio = _ANSI.sub("", datos)
        nuevos = []
        for _desde, hasta, listo in encontrar(limpio):
            if hasta >= len(limpio):
                continue                        # llega al final: puede seguir en el trozo siguiente
            puerto = puerto_de(listo)
            if puerto and puerto not in self._vistos:
                self._vistos.add(puerto)
                nuevos.append((puerto, listo))
        return nuevos
