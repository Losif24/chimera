"""
credenciales.py — las contraseñas de las conexiones, en el Administrador de
credenciales de Windows (el mismo sitio donde Windows guarda las suyas).

Nunca en un archivo de Chimera, ni en el historial, ni en los registros: el perfil
de la conexión (`conexiones.py`) no lleva la contraseña, sólo si hay una guardada.
Se usa la API de Windows por ctypes (CredWriteW/CredReadW/CredDeleteW), sin
librerías que empaquetar. Fuera de Windows (o en las pruebas) queda en memoria.
"""
from __future__ import annotations

import sys

PREFIJO = "Chimera DB/"


class _EnMemoria:
    def __init__(self):
        self._datos: dict[str, str] = {}

    def guardar(self, nombre: str, usuario: str, secreto: str) -> None:
        self._datos[nombre] = secreto

    def leer(self, nombre: str) -> str | None:
        return self._datos.get(nombre)

    def borrar(self, nombre: str) -> None:
        self._datos.pop(nombre, None)


class _Windows:
    """El Administrador de credenciales (credenciales «genéricas», sólo de este usuario)."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes
        self._c = ctypes

        class FILETIME(ctypes.Structure):
            _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]

        class CREDENTIAL(ctypes.Structure):
            _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
                        ("Comment", wintypes.LPWSTR), ("LastWritten", FILETIME),
                        ("CredentialBlobSize", wintypes.DWORD), ("CredentialBlob", ctypes.POINTER(ctypes.c_char)),
                        ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD),
                        ("Attributes", ctypes.c_void_p), ("TargetAlias", wintypes.LPWSTR),
                        ("UserName", wintypes.LPWSTR)]

        self._CREDENTIAL = CREDENTIAL
        api = ctypes.WinDLL("advapi32", use_last_error=True)
        api.CredWriteW.argtypes = [ctypes.POINTER(CREDENTIAL), wintypes.DWORD]
        api.CredWriteW.restype = wintypes.BOOL
        api.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                  ctypes.POINTER(ctypes.POINTER(CREDENTIAL))]
        api.CredReadW.restype = wintypes.BOOL
        api.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
        api.CredDeleteW.restype = wintypes.BOOL
        api.CredFree.argtypes = [ctypes.c_void_p]
        self._api = api

    _GENERICA, _DEL_EQUIPO = 1, 2       # CRED_TYPE_GENERIC · CRED_PERSIST_LOCAL_MACHINE

    def guardar(self, nombre: str, usuario: str, secreto: str) -> None:
        c = self._c
        datos = secreto.encode("utf-16-le")
        buffer = c.create_string_buffer(datos, len(datos))
        cred = self._CREDENTIAL()
        cred.Type = self._GENERICA
        cred.TargetName = nombre
        cred.Comment = "Chimera DB: contraseña de una conexión"
        cred.CredentialBlobSize = len(datos)
        cred.CredentialBlob = c.cast(buffer, c.POINTER(c.c_char))
        cred.Persist = self._DEL_EQUIPO
        cred.UserName = usuario or ""
        if not self._api.CredWriteW(c.byref(cred), 0):
            raise OSError(c.get_last_error(), "No se pudo guardar la contraseña en Windows.")

    def leer(self, nombre: str) -> str | None:
        c = self._c
        puntero = c.POINTER(self._CREDENTIAL)()
        if not self._api.CredReadW(nombre, self._GENERICA, 0, c.byref(puntero)):
            return None
        try:
            cred = puntero.contents
            return c.string_at(cred.CredentialBlob, cred.CredentialBlobSize).decode("utf-16-le")
        finally:
            self._api.CredFree(puntero)

    def borrar(self, nombre: str) -> None:
        self._api.CredDeleteW(nombre, self._GENERICA, 0)


_ALMACEN = _Windows() if sys.platform == "win32" else _EnMemoria()


def usar_memoria() -> None:
    """Para las pruebas: nada sale del proceso ni toca el Administrador de credenciales."""
    global _ALMACEN
    _ALMACEN = _EnMemoria()


def guardar(conexion: str, usuario: str, secreto: str) -> None:
    _ALMACEN.guardar(PREFIJO + conexion, usuario, secreto)


def leer(conexion: str) -> str | None:
    return _ALMACEN.leer(PREFIJO + conexion)


def borrar(conexion: str) -> None:
    _ALMACEN.borrar(PREFIJO + conexion)
