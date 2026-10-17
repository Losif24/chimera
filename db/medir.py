"""
medir.py — lo que costó una sentencia: tiempo, CPU, memoria y, si la base lo cuenta, su trabajo.

Se mide en el hilo del motor alrededor de `ejecutar`: `antes()` justo antes y
`despues(resultado)` justo después. Nada de esto puede fallar la consulta: si una
medida no se puede tomar, simplemente no aparece.
"""
from __future__ import annotations

import ctypes
import os
import sys
import time

# ── memoria del proceso (Windows; en otros sistemas, lo que dé `resource`) ───
if sys.platform == "win32":
    from ctypes import wintypes

    class _Contadores(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
                    ("PrivateUsage", ctypes.c_size_t)]

    try:
        _psapi = ctypes.WinDLL("psapi")
        _psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(_Contadores), wintypes.DWORD]
        _psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        _kernel = ctypes.WinDLL("kernel32")
        _kernel.GetCurrentProcess.restype = wintypes.HANDLE
    except OSError:
        _psapi = None


def memoria_proceso() -> dict:
    """{trabajo, pico, privada} en bytes; vacío si no se puede saber."""
    if sys.platform == "win32" and _psapi is not None:
        c = _Contadores()
        c.cb = ctypes.sizeof(c)
        if _psapi.GetProcessMemoryInfo(_kernel.GetCurrentProcess(), ctypes.byref(c), c.cb):
            return {"trabajo": c.WorkingSetSize, "pico": c.PeakWorkingSetSize, "privada": c.PrivateUsage}
        return {}
    try:
        import resource
        pico = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        pico *= 1 if sys.platform == "darwin" else 1024     # Linux lo da en KB
        with open("/proc/self/statm") as f:
            trabajo = int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE")
        return {"trabajo": trabajo, "pico": pico}
    except Exception:
        return {}


# ── memoria de la propia biblioteca SQLite ──────────────────────────────────
_libsqlite = None


def _sqlite():
    """La sqlite3 que ya cargó Python (la misma, para que cuente lo mismo)."""
    global _libsqlite
    if _libsqlite is None:
        _libsqlite = False
        try:
            import _sqlite3
            carpeta = os.path.dirname(_sqlite3.__file__)
            nombres = ["sqlite3.dll"] if sys.platform == "win32" else []
            for nombre in nombres:
                ruta = os.path.join(carpeta, nombre)
                if os.path.exists(ruta):
                    lib = ctypes.CDLL(ruta)
                    break
            else:
                lib = ctypes.CDLL(_sqlite3.__file__)         # enlazada dentro del módulo
            lib.sqlite3_memory_used.restype = ctypes.c_int64
            lib.sqlite3_memory_highwater.restype = ctypes.c_int64
            lib.sqlite3_memory_highwater.argtypes = [ctypes.c_int]
            _libsqlite = lib
        except Exception:
            _libsqlite = False
    return _libsqlite or None


# ── contadores de sesión de MySQL ───────────────────────────────────────────
_MYSQL = ("Handler_read_first", "Handler_read_key", "Handler_read_next", "Handler_read_rnd_next",
          "Handler_write", "Created_tmp_tables", "Created_tmp_disk_tables", "Sort_rows",
          "Sort_merge_passes", "Select_full_join", "Select_scan")

_MYSQL_TEXTO = {
    "Handler_read_first": "Lecturas desde el principio de un índice",
    "Handler_read_key": "Filas leídas por índice",
    "Handler_read_next": "Filas leídas en orden de índice",
    "Handler_read_rnd_next": "Filas leídas recorriendo la tabla entera",
    "Handler_write": "Filas escritas (incluidas tablas temporales)",
    "Created_tmp_tables": "Tablas temporales en memoria",
    "Created_tmp_disk_tables": "Tablas temporales en disco",
    "Sort_rows": "Filas ordenadas",
    "Sort_merge_passes": "Pasadas de ordenación en disco",
    "Select_full_join": "Uniones sin índice",
    "Select_scan": "Recorridos completos de la primera tabla",
}


def _mysql_estado(motor) -> dict:
    lista = ", ".join(f"'{n}'" for n in _MYSQL)
    filas = motor._consulta(f"SHOW SESSION STATUS WHERE Variable_name IN ({lista})")
    return {str(n): int(v) for n, v in filas if str(v).lstrip("-").isdigit()}


def _libre(motor) -> bool:
    """Sin cursores abiertos: otra consulta en la misma conexión no los estropea."""
    return not getattr(motor, "_cursores", None)


def _bytes(valor) -> int:
    if valor is None:
        return 0
    if isinstance(valor, (bytes, bytearray, memoryview)):
        return len(valor)
    if isinstance(valor, str):
        return len(valor.encode("utf-8", "replace"))
    return 8


class Medidor:
    """Uno por sentencia: `antes()`, ejecutar, `despues(resultado)` → dict para la vista."""

    def __init__(self, motor):
        self.motor = motor
        self._reloj = self._cpu = 0.0
        self._memoria: dict = {}
        self._sqlite0 = None
        self._mysql0: dict = {}

    def antes(self) -> None:
        nombre = getattr(self.motor, "nombre", "")
        if nombre == "sqlite":
            lib = _sqlite()
            if lib is not None:
                try:
                    lib.sqlite3_memory_highwater(1)          # el pico empieza aquí
                    self._sqlite0 = lib.sqlite3_memory_used()
                except Exception:
                    self._sqlite0 = None
        elif nombre == "mysql" and _libre(self.motor):
            try:
                self._mysql0 = _mysql_estado(self.motor)
            except Exception:
                self._mysql0 = {}
        self._memoria = memoria_proceso()
        self._cpu = time.thread_time()
        self._reloj = time.perf_counter()

    def despues(self, resultado=None) -> dict:
        reloj = time.perf_counter() - self._reloj
        cpu = time.thread_time() - self._cpu
        memoria = memoria_proceso()
        medida: dict = {"total_ms": round(reloj * 1000, 3), "cpu_ms": round(cpu * 1000, 3),
                        "espera_ms": round(max(reloj - cpu, 0.0) * 1000, 3)}
        if memoria and self._memoria:
            medida["memoria"] = {
                "antes": self._memoria.get("trabajo", 0), "despues": memoria.get("trabajo", 0),
                "cambio": memoria.get("trabajo", 0) - self._memoria.get("trabajo", 0),
                "pico": memoria.get("pico", 0),
                "privada": memoria.get("privada", 0),
            }
        if resultado is not None:
            filas = resultado.filas or []
            muestra = filas[:200]
            tam = sum(_bytes(v) for f in muestra for v in f)
            medida["filas"] = len(filas)
            medida["columnas"] = len(resultado.columnas or [])
            medida["bytes_resultado"] = int(tam * len(filas) / len(muestra)) if muestra else 0
            if resultado.afectadas is not None:
                medida["afectadas"] = resultado.afectadas
            if filas and reloj > 0:
                medida["filas_por_s"] = round(len(filas) / reloj)
        nombre = getattr(self.motor, "nombre", "")
        if nombre == "sqlite" and self._sqlite0 is not None:
            lib = _sqlite()
            try:
                usada = lib.sqlite3_memory_used()
                medida["motor"] = [
                    {"nombre": "Memoria de SQLite ahora", "valor": usada, "unidad": "bytes"},
                    {"nombre": "Cambio por la sentencia", "valor": usada - self._sqlite0, "unidad": "bytes"},
                    {"nombre": "Pico de SQLite durante la sentencia", "valor": lib.sqlite3_memory_highwater(0),
                     "unidad": "bytes"},
                ]
            except Exception:
                pass
        elif nombre == "mysql" and self._mysql0 and _libre(self.motor):
            try:
                ahora = _mysql_estado(self.motor)
                medida["motor"] = [
                    {"nombre": _MYSQL_TEXTO[n], "valor": ahora[n] - self._mysql0.get(n, 0), "unidad": ""}
                    for n in _MYSQL if n in ahora and ahora[n] - self._mysql0.get(n, 0)]
            except Exception:
                pass
        elif nombre == "postgres":
            medida["pista"] = ("PostgreSQL no dice cuánta memoria usó una sentencia suelta: "
                               "«Plan» la ejecuta con EXPLAIN ANALYZE y muestra búferes, "
                               "memoria de ordenación y de hash por paso.")
        return medida
