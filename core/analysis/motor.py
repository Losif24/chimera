"""
motor.py — el proceso aparte de CODE: BUSCAR, el esquema de los archivos sin índice y los
nombres del autocompletado, con su propia memoria y su propio GIL. Leer una carpeta enorme aquí
no traba la ventana ni un fotograma (en un hilo, cada regex larga la frenaba hasta 90 ms).

Habla por una tubería de `multiprocessing`: llegan pedidos y salen respuestas, todo dicts. Sin Qt.
Lo arranca `ui/explorar.py`; muere solo si la ventana se va (la tubería se cierra).
"""
from __future__ import annotations

import os
import queue
import sys
import threading
import time
from collections import OrderedDict
from pathlib import Path

from . import explorar as ex

CATALOGOS_MAX = 4
#: Antes de responder se vuelve a mirar el disco si pasó esto (35 ms en 500 archivos).
REVISAR_CADA = 1.5
#: Sin pedidos durante esto, se guarda en disco lo que cambió.
GUARDAR_TRAS = 2.0
CACHES_MAX = 12
#: Se atienden aunque se esté leyendo una carpeta: el usuario está escribiendo y esperando.
URGENTES = frozenset({"completar", "simbolos", "tocar", "marcas", "simbolosTexto", "terminal", "ficha"})
#: Uno por archivo (o por terminal): de cada uno sólo cuenta el último.
_POR_RUTA = frozenset({"tocar", "simbolos", "marcas", "simbolosTexto", "terminal"})


def _marcas_git(ruta: str, texto: str) -> list:
    """Las marcas del margen (líneas cambiadas desde el último commit): difflib es Python puro
    y en un archivo grande se comía cientos de ms de la ventana en cada pausa al escribir."""
    from ...ui import git_lineas
    return git_lineas.marcas(ruta, texto)


def _simbolos_del_texto(ruta: str, texto: str) -> list:
    """Las declaraciones del texto DE AHORA (para las lentes «usado en N archivos»)."""
    from ..scan.scanner import symbols_of_text
    lineas = texto.split("\n")
    salida = []
    for s in symbols_of_text(texto, Path(ruta).suffix):
        if 0 < s.line <= len(lineas):
            linea = lineas[s.line - 1].rstrip()
            tabs = len(linea) - len(linea.lstrip("\t"))
            salida.append({"name": s.name, "line": s.line, "col": max(0, linea.find(s.name)),
                           "tabs": tabs, "chars": len(linea) - tabs})
    return salida


def _completar_terminal(m: dict) -> list:
    from ...ui import terminal_complete
    return terminal_complete.completar(m["linea"], m.get("cwd", ""), m.get("raizTerminal", ""),
                                       m.get("shell", ""), m.get("carpetaEditor", ""))


def _revisar_terminal(m: dict) -> dict:
    """Los errores de la línea antes de Intro (el panel los enseña si se para de escribir)."""
    from ...ui import terminal_revisar
    try:
        return terminal_revisar.revisar(m["linea"], m.get("shell", ""), m.get("cwd", ""), m.get("raizTerminal", ""))
    except Exception:            # un caso raro del revisor no puede dejar sin sugerencias
        return {"problemas": [], "tokens": []}


def _bajar_prioridad() -> None:
    """Por debajo de la ventana: aunque lea a tope, el ratón y el teclado van primero."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)
        except Exception:  # noqa: BLE001
            pass
    else:
        try:
            os.nice(5)
        except OSError:
            pass


def _archivo_cache(carpeta: Path, raiz: str) -> Path:
    import hashlib
    clave = hashlib.sha1(os.path.normcase(os.path.normpath(raiz)).encode("utf-8")).hexdigest()[:12]
    nombre = "".join(c for c in Path(raiz).name if c.isalnum() or c in "-_")[:40] or "carpeta"
    return carpeta / f"{nombre}-{clave}.cat"


class Motor:
    def __init__(self, enviar, entrada: queue.Queue, carpeta_cache: str, version: str):
        self._enviar = enviar
        self._entrada = entrada
        self._pendientes: list[dict] = []
        self._cache = Path(carpeta_cache)
        self._version = version
        self._catalogos: OrderedDict[str, ex.Catalogo] = OrderedDict()
        self._por_guardar: set[str] = set()
        self._cargando = ""

    # ── la cola ─────────────────────────────────────────────────────────────
    def _recoger(self) -> bool:
        """Lo que haya llegado, sin esperar. False si la ventana se fue."""
        while True:
            try:
                m = self._entrada.get_nowait()
            except queue.Empty:
                return True
            if m is None:
                return False
            self._pendientes.append(m)

    @staticmethod
    def _clave_pedido(m: dict) -> tuple:
        extra = m.get("ruta", "") if m["tipo"] in _POR_RUTA else ""
        return (m.get("cliente"), m["tipo"], extra)

    def _lote(self, solo_urgentes: bool = False) -> list[dict]:
        """Lo pendiente, sólo lo último de cada ventana y clase, lo urgente primero."""
        elegidos, quedan = {}, []
        for m in self._pendientes:
            if solo_urgentes and m["tipo"] not in URGENTES:
                quedan.append(m)
                continue
            elegidos[self._clave_pedido(m)] = m
        self._pendientes = quedan
        lote = list(elegidos.values())
        lote.sort(key=lambda m: m["tipo"] not in URGENTES)
        return lote

    def bucle(self) -> None:
        while True:
            if not self._pendientes:
                try:
                    m = self._entrada.get(timeout=GUARDAR_TRAS)
                except queue.Empty:
                    self._guardar()
                    continue
                if m is None:
                    return
                self._pendientes.append(m)
            if not self._recoger():
                return
            for m in self._lote():
                self._atender(m)

    # ── catálogos ───────────────────────────────────────────────────────────
    def _catalogo(self, raiz: str, cliente=None, actualizar: bool = True) -> ex.Catalogo:
        clave = os.path.normcase(os.path.normpath(raiz))
        cat = self._catalogos.get(clave)
        if cat is None:
            cat = ex.cargar(raiz, _archivo_cache(self._cache, raiz), self._version) or ex.Catalogo(raiz)
            self._catalogos[clave] = cat
            while len(self._catalogos) > CATALOGOS_MAX:
                self._catalogos.popitem(last=False)
        self._catalogos.move_to_end(clave)
        if actualizar and not self._cargando and time.monotonic() - cat.mirado > REVISAR_CADA:
            self._cargando = clave
            try:
                def avance(hechos: int, total: int) -> None:
                    if cliente is not None and total > 20:
                        self._enviar({"tipo": "avance", "cliente": cliente, "hechos": hechos, "total": total})

                if cat.actualizar(avance, lambda: self._entre_archivos(raiz)):
                    self._por_guardar.add(clave)
            finally:
                self._cargando = ""
        return cat

    def _entre_archivos(self, raiz: str) -> bool:
        """Entre archivo y archivo de una lectura larga: se contesta lo urgente (escribir no espera
        a que acabe) y se corta si ya se pide otra carpeta."""
        if not self._recoger():
            os._exit(0)
        for m in self._lote(solo_urgentes=True):
            self._atender(m)
        normal = os.path.normcase(os.path.normpath(raiz))
        return any(os.path.normcase(os.path.normpath(m.get("raiz", ""))) != normal
                   for m in self._pendientes if m.get("raiz"))

    def _guardar(self) -> None:
        while self._por_guardar:
            clave = self._por_guardar.pop()
            cat = self._catalogos.get(clave)
            if cat is not None and cat.archivos:
                try:
                    ex.guardar(cat, _archivo_cache(self._cache, str(cat.raiz)), self._version)
                except OSError:
                    pass
        try:
            guardados = sorted(self._cache.glob("*.cat"), key=lambda p: p.stat().st_mtime, reverse=True)
            for viejo in guardados[CACHES_MAX:]:
                viejo.unlink(missing_ok=True)
        except OSError:
            pass

    # ── pedidos ─────────────────────────────────────────────────────────────
    def _responder(self, m: dict, datos) -> None:
        if m.get("cliente") is None:
            return
        self._enviar({"tipo": m["tipo"], "cliente": m.get("cliente"), "numero": m.get("numero", 0), "datos": datos})

    def _atender(self, m: dict) -> None:
        tipo = m["tipo"]
        try:
            if tipo == "tocar":
                for clave, cat in self._catalogos.items():
                    if cat.tocar(m["ruta"]):
                        self._por_guardar.add(clave)
                return
            if tipo == "marcas":
                self._responder(m, {"ruta": m["ruta"], "lista": _marcas_git(m["ruta"], m["texto"])})
                return
            if tipo == "simbolosTexto":
                self._responder(m, {"ruta": m["ruta"], "lista": _simbolos_del_texto(m["ruta"], m["texto"])})
                return
            if tipo == "terminal":
                self._responder(m, {"ruta": m["ruta"], "linea": m["linea"], "lista": _completar_terminal(m),
                                    "revision": _revisar_terminal(m)})
                return
            if tipo in ("completar", "simbolos", "ficha"):
                # Se contesta YA con lo que haya (aunque la carpeta esté a medio leer) y, si está
                # vieja, se pone a leer detrás: escribir nunca espera a una lectura entera.
                cat = self._catalogo(m["raiz"], actualizar=False) if m.get("raiz") else None
                if cat is not None and not self._cargando and time.monotonic() - cat.mirado > REVISAR_CADA \
                        and not any(p["tipo"] == "preparar" and p.get("raiz") == m["raiz"] for p in self._pendientes):
                    self._pendientes.append({"tipo": "preparar", "raiz": m["raiz"], "cliente": None})
                if tipo == "completar":
                    self._responder(m, {"prefijo": m["prefijo"], "lista": ex.completar(cat, m["prefijo"], m.get("ruta", ""))
                                        if cat is not None else []})
                elif tipo == "ficha":
                    self._responder(m, ex.ficha(cat, m["nombre"], m.get("ruta", ""), m.get("linea", 0))
                                    if cat is not None else {"nombre": m["nombre"], "defs": 0})
                else:
                    self._responder(m, {"ruta": m["ruta"], "lista": ex.simbolos_de(cat, m["ruta"])})
                return
            cat = self._catalogo(m["raiz"], m.get("cliente"))
            if tipo == "preparar":
                self._responder(m, {"preparado": True, "filas": [], **cat.cifras()})
            elif tipo == "buscar":
                self._responder(m, ex.buscar(cat, m["consulta"], m["modo"], m.get("opciones") or {}))
            elif tipo == "relacionado":
                datos = ex.relacionado(cat, m["nombre"], m.get("ruta", ""), m.get("linea", 0))
                datos.update(cat.cifras())
                self._responder(m, datos)
        except Exception as error:  # noqa: BLE001 — un archivo raro nunca tumba el motor
            self._responder(m, {"error": f"No se pudo: {error}", "filas": [], "lista": [], "ruta": m.get("ruta", "")})


def servir(conn, carpeta_cache: str, version: str) -> None:
    """La entrada del proceso: lee la tubería en un hilo (para poder mirar qué hay pendiente
    mientras se trabaja) y atiende en éste."""
    _bajar_prioridad()
    entrada: queue.Queue = queue.Queue()
    candado = threading.Lock()

    def leer() -> None:
        while True:
            try:
                entrada.put(conn.recv())
            except (EOFError, OSError):
                entrada.put(None)
                return

    def enviar(mensaje: dict) -> None:
        with candado:
            try:
                conn.send(mensaje)
            except (OSError, ValueError):
                os._exit(0)

    threading.Thread(target=leer, name="motor-lector", daemon=True).start()
    try:
        Motor(enviar, entrada, carpeta_cache, version).bucle()
    finally:
        os._exit(0)
