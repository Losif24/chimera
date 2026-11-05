"""
db_empresa.py — lo que ve la pestaña ADMINISTRAR (`DbAdministrar.qml`): copias,
bitácora, usuarios y permisos, monitor del servidor y comparar esquemas.

Nada de esto corre en la conexión de las consultas: el monitor y los usuarios van
por una conexión de administración aparte (una consulta colgada se ve y se corta
desde aquí), y las copias abren su propia conexión, sin el límite por sentencia.
Todo llega a QML por `listo(ruta, qué, datos)`; si falló, `datos` trae «error».
"""
from __future__ import annotations

import os
import threading
import time
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal, Slot

from ..db import administrar, auditoria, comparar, conexiones, copias, credenciales
from ..db import sql as dbsql
from ..db.archivo import tamano_legible
from ..db.esquema import Esquema
from ..db.motores.base import ErrorDeBase
from ..db.motores.sqlite import Sqlite
from .db_trabajo import Conexion, Tareas

#: Cada cuánto se mira si a alguna base le toca su copia programada.
REVISAR_MS = 60_000


def _clave(ruta: str) -> str:
    """Como en `db_bridge`: un archivo, por su ruta normalizada; un servidor, tal cual."""
    return ruta if "://" in ruta else os.path.normcase(os.path.abspath(ruta))


def _limpio(valor):
    """Lo que cruza a QML: Decimal, fechas y binarios, como texto."""
    if isinstance(valor, dict):
        return {str(k): _limpio(v) for k, v in valor.items()}
    if isinstance(valor, (list, tuple)):
        return [_limpio(v) for v in valor]
    if valor is None or isinstance(valor, (bool, int, float, str)):
        return valor
    if isinstance(valor, Decimal):
        return float(valor)
    if isinstance(valor, (bytes, bytearray, memoryview)):
        return bytes(valor).decode("utf-8", "replace")
    return str(valor)


def _cuando(hora: float) -> str:
    return datetime.fromtimestamp(hora).strftime("%d/%m/%Y %H:%M") if hora else ""


def _clonar(motor, base: str | None = None):
    """Otra conexión al mismo sitio, sin límite por sentencia (una copia grande tarda)."""
    if motor.nombre == "sqlite":
        return Sqlite(motor.ruta)
    perfil = dict(motor.perfil, limite=0)
    if base is not None:
        perfil.update(base=base, produccion=False)
    return type(motor)(perfil, motor._clave)


class EmpresaPuente(QObject):
    #: (ruta de la base, qué: usuarios · permisos · procesos · bloqueos · lentas · estado ·
    #: hecho · copias · copia · prueba · vista · restaurada, datos o {"error"}).
    listo = Signal(str, str, "QVariantMap")
    #: Una copia o una restauración va diciendo por dónde va: (ruta, texto, hechas, total).
    avance = Signal(str, str, int, int)

    def __init__(self, puente, parent: QObject | None = None):
        super().__init__(parent)
        self._puente = puente
        self._admin: dict[str, Conexion] = {}
        self._tareas = Tareas(self)
        #: Ruta → qué está haciendo (una copia o restauración a la vez por base).
        self._ocupadas: dict[str, str] = {}
        self._cancelar: dict[str, threading.Event] = {}
        self._reloj = QTimer(self)
        self._reloj.setInterval(REVISAR_MS)
        self._reloj.timeout.connect(self._programadas)
        self._reloj.start()

    # ── de dónde ────────────────────────────────────────────────────────────
    def _motor(self, ruta: str):
        conexion = self._puente._conexiones.get(_clave(ruta))
        return conexion.motor if conexion is not None else None

    def _conexion_admin(self, ruta: str) -> Conexion | None:
        clave = _clave(ruta)
        if clave not in self._admin:
            motor = self._motor(ruta)
            if motor is None or motor.nombre == "sqlite":
                return None
            self._admin[clave] = Conexion(_clonar(motor), self)
        return self._admin[clave]

    def soltar(self, ruta: str) -> None:
        """Al cerrar la base (lo llama `DbBridge.cerrarBase`)."""
        conexion = self._admin.pop(_clave(ruta), None)
        if conexion is not None:
            conexion.cerrar()
            conexion.deleteLater()

    def cerrar_todo(self) -> None:
        self._reloj.stop()
        for evento in self._cancelar.values():
            evento.set()
        for ruta in list(self._admin):
            self.soltar(ruta)

    def _admin_pedir(self, ruta: str, que: str, trabajo) -> None:
        conexion = self._conexion_admin(ruta)
        if conexion is None:
            self.listo.emit(ruta, que, {"error": "Esto es de los servidores (MySQL, MariaDB, PostgreSQL)."})
            return

        def hecho(resultado, error):
            self.listo.emit(ruta, que, {"error": error.mensaje} if error is not None else _limpio(resultado))

        conexion.pedir(trabajo, hecho)

    # ── usuarios y monitor ──────────────────────────────────────────────────
    @Slot(str)
    def usuarios(self, ruta: str) -> None:
        self._admin_pedir(ruta, "usuarios", administrar.usuarios)

    @Slot(str, str, str)
    def permisos(self, ruta: str, nombre: str, host: str) -> None:
        self._admin_pedir(ruta, "permisos", lambda m: {"nombre": nombre, "host": host,
                                                        "permisos": administrar.permisos(m, nombre, host),
                                                        "posibles": list(administrar.PERMISOS.get(m.nombre, ()))})

    @Slot(str)
    def procesos(self, ruta: str) -> None:
        self._admin_pedir(ruta, "procesos", administrar.procesos)

    @Slot(str)
    def bloqueos(self, ruta: str) -> None:
        self._admin_pedir(ruta, "bloqueos", administrar.bloqueos)

    @Slot(str)
    def lentas(self, ruta: str) -> None:
        self._admin_pedir(ruta, "lentas", administrar.lentas)

    @Slot(str)
    def estado(self, ruta: str) -> None:
        self._admin_pedir(ruta, "estado", administrar.estado)

    @Slot(str, str, "QVariantMap", result="QVariantMap")
    def sqlAdmin(self, ruta: str, accion: str, d: dict) -> dict:
        """El SQL de una acción, para enseñarlo antes de ejecutarlo: {sql, riesgo} o {error}."""
        motor = self._motor(ruta)
        if motor is None:
            return {"error": "La base no está abierta."}
        n, nombre, host = motor.nombre, str(d.get("nombre") or ""), str(d.get("host") or "")
        try:
            if accion == "crear":
                sql = administrar.sql_crear(n, nombre, host, str(d.get("clave") or ""), bool(d.get("rol")))
            elif accion == "clave":
                sql = administrar.sql_clave(n, nombre, host, str(d.get("clave") or ""))
            elif accion == "bloquear":
                sql = administrar.sql_bloquear(n, nombre, host, bool(d.get("bloquear")))
            elif accion == "borrar":
                sql = administrar.sql_borrar(n, nombre, host)
            elif accion == "permisos":
                sql = administrar.sql_permisos(n, nombre, host, list(d.get("permisos") or []),
                                               str(d.get("base") or ""), str(d.get("tabla") or ""),
                                               bool(d.get("dar", True)), bool(d.get("reparte")))
            elif accion == "rol":
                sql = administrar.sql_rol(n, str(d.get("rol") or ""), nombre, host, bool(d.get("dar", True)))
            elif accion == "cortar":
                sql = administrar.sql_cortar(n, int(d.get("id") or 0), bool(d.get("conexion")))
            else:
                return {"error": f"No sé hacer «{accion}»."}
        except (ErrorDeBase, ValueError) as e:
            return {"error": getattr(e, "mensaje", str(e))}
        return {"sql": sql, "ver": dbsql.ocultar_claves(sql), "riesgo": dbsql.riesgo(sql) or {}}

    @Slot(str, str, str)
    def adminEjecutar(self, ruta: str, sql: str, que: str) -> None:
        """Ejecuta en la conexión de administración y lo apunta en la bitácora (sin claves)."""
        reloj = time.perf_counter()

        def trabajo(m):
            r = m.ejecutar(sql, 1)
            if r.cursor:
                m.soltar(r.cursor)
            return {"ok": True, "que": que, "afectadas": r.afectadas}

        conexion = self._conexion_admin(ruta)
        if conexion is None:
            self.listo.emit(ruta, "hecho", {"error": "Esto es de los servidores.", "que": que})
            return
        if conexion.motor.solo_lectura:
            self.listo.emit(ruta, "hecho", {"error": "Es una conexión de producción: aquí sólo se mira.", "que": que})
            return

        def hecho(resultado, error):
            ms = int((time.perf_counter() - reloj) * 1000)
            auditoria.anotar(ruta, sql, None if error else (resultado or {}).get("afectadas"), ms,
                             error=error.mensaje if error else "", origen="administrar",
                             clase=dbsql.ESTRUCTURA)
            self.listo.emit(ruta, "hecho", {"error": error.mensaje, "que": que} if error else resultado)

        conexion.pedir(trabajo, hecho)

    # ── copias ──────────────────────────────────────────────────────────────
    @staticmethod
    def _raiz(ruta: str) -> str:
        return str(copias.programas().get(ruta, {}).get("carpeta") or "")

    @Slot(str, result="QVariantMap")
    def copias(self, ruta: str) -> dict:
        """Las copias de la base (la más nueva primero) y su programa."""
        lista = []
        for p in copias.listar(ruta, self._raiz(ruta)):
            f = copias.ficha(p)
            tablas = f.get("tablas") or {}
            prueba = f.get("prueba") or {}
            lista.append({"ruta": str(p), "nombre": p.name, "hora": f.get("hora", 0),
                          "cuando": _cuando(f.get("hora", 0)), "tamano": tamano_legible(f.get("tamano", 0)),
                          "tablas": len(tablas), "filas": sum(int(v or 0) for v in tablas.values()),
                          "vistas": len(f.get("vistas") or []),
                          "rutinas": len(f.get("rutinas") or []) + len(f.get("disparadores") or []),
                          "origen": f.get("origen", ""), "probada": bool(prueba), "bien": bool(prueba.get("ok")),
                          "prueba": prueba.get("mensaje", ""), "probadaCuando": _cuando(prueba.get("hora", 0))})
        programa = copias.programas().get(ruta)
        if programa:
            programa = dict(programa, ultimaCuando=_cuando(programa.get("ultima", 0)))
        return {"copias": lista, "programa": programa or {}, "carpeta": str(copias.carpeta(ruta, self._raiz(ruta))),
                "cada": list(copias.CADA), "ocupada": self._ocupadas.get(ruta, "")}

    def _ocupar(self, ruta: str, que: str) -> threading.Event | None:
        if ruta in self._ocupadas:
            self.listo.emit(ruta, que, {"error": f"Espera: ya se está haciendo «{self._ocupadas[ruta]}»."})
            return None
        self._ocupadas[ruta] = que
        evento = self._cancelar[ruta] = threading.Event()
        return evento

    def _soltar_ocupada(self, ruta: str) -> None:
        self._ocupadas.pop(ruta, None)
        self._cancelar.pop(ruta, None)

    @Slot(str)
    def cancelar(self, ruta: str) -> None:
        evento = self._cancelar.get(ruta)
        if evento is not None:
            evento.set()

    def _avisar(self, ruta: str):
        ultimo = [0.0]

        def avance(hechas=0, total=0, texto="", *_):
            ahora = time.monotonic()
            if ahora - ultimo[0] >= 0.15:            # la ventana no se ahoga con mil avisos
                ultimo[0] = ahora
                self.avance.emit(ruta, str(texto), int(hechas or 0), int(total or 0))
        return avance

    def _hacer_copia(self, ruta: str, motor, origen: str, dejar: int, raiz: str, probar: bool,
                     al_terminar) -> None:
        """La copia (y su prueba, si se pide), en un hilo con su propia conexión."""
        evento = self._ocupar(ruta, "copia")
        if evento is None:
            return
        avance = self._avisar(ruta)

        def trabajo():
            destino = copias.nueva(ruta, raiz=raiz, dejar=10 ** 6)      # se poda cuando salga bien
            otro = _clonar(motor)
            otro.conectar()
            try:
                datos = copias.volcar(otro, destino, avance=avance, cancelado=evento.is_set, origen=origen)
            finally:
                otro.cerrar()
            copias.podar(ruta, dejar=dejar, raiz=raiz)
            prueba = self._probar(motor, destino, avance) if probar else None
            return {"copia": str(destino), "tablas": len(datos.get("tablas", {})),
                    "filas": sum(datos.get("tablas", {}).values()), "segundos": datos.get("segundos", 0),
                    "tamano": tamano_legible(datos.get("tamano", 0)), "prueba": prueba or {}}

        def hecho(resultado, error):
            self._soltar_ocupada(ruta)
            al_terminar(resultado, error)

        self._tareas.lanzar(trabajo, hecho)

    @staticmethod
    def _probar(motor, copia: Path, avance=None) -> dict:
        if motor.nombre == "sqlite":
            prueba = copias.probar_sqlite(copia)
        else:
            admin = _clonar(motor, base=motor.perfil.get("base") or "")
            admin.conectar()
            try:
                prueba = copias.probar_servidor(admin, copia, lambda base: _clonar(motor, base=base), avance)
            finally:
                admin.cerrar()
        copias.anotar_prueba(copia, prueba)
        return prueba

    @Slot(str)
    def hacerCopia(self, ruta: str) -> None:
        motor = self._motor(ruta)
        if motor is None:
            self.listo.emit(ruta, "copia", {"error": "La base no está abierta."})
            return
        programa = copias.programas().get(ruta, {})

        def hecho(resultado, error):
            self.listo.emit(ruta, "copia", {"error": _mensaje(error)} if error else _limpio(resultado))

        self._hacer_copia(ruta, motor, "manual", int(programa.get("guardar") or copias.GUARDADAS),
                          self._raiz(ruta), bool(programa.get("probar", False)), hecho)

    @Slot(str, str)
    def probarCopia(self, ruta: str, copia: str) -> None:
        motor = self._motor(ruta)
        if motor is None:
            self.listo.emit(ruta, "prueba", {"error": "La base no está abierta."})
            return
        evento = self._ocupar(ruta, "prueba")
        if evento is None:
            return

        def hecho(resultado, error):
            self._soltar_ocupada(ruta)
            self.listo.emit(ruta, "prueba", {"error": _mensaje(error)} if error else _limpio(resultado))

        self._tareas.lanzar(lambda: self._probar(motor, Path(copia), self._avisar(ruta)), hecho)

    @Slot(str, str)
    def vistaRestaurar(self, ruta: str, copia: str) -> None:
        """Antes de restaurar: lo que trae la copia junto a lo que hay ahora, tabla a tabla."""
        motor = self._motor(ruta)
        if motor is None:
            self.listo.emit(ruta, "vista", {"error": "La base no está abierta."})
            return

        def trabajo():
            f = copias.ficha(copia)
            otro = _clonar(motor)
            otro.conectar()
            try:
                ahora = {t.nombre.lower(): t for t in otro.esquema().tablas if t.tipo == "tabla"}
                filas = []
                for nombre, en_copia in sorted((f.get("tablas") or {}).items(), key=lambda x: x[0].lower()):
                    t = ahora.pop(nombre.lower(), None)
                    filas.append({"tabla": nombre, "copia": int(en_copia or 0),
                                  "ahora": otro.contar(t.nombre) if t is not None else -1})
                sobran = sorted(t.nombre for t in ahora.values())
            finally:
                otro.cerrar()
            return {"copia": copia, "nombre": Path(copia).name, "cuando": _cuando(f.get("hora", 0)),
                    "tablas": filas, "sobran": sobran, "vistas": f.get("vistas") or [],
                    "rutinas": (f.get("rutinas") or []) + (f.get("disparadores") or []),
                    "probada": bool(f.get("prueba")), "bien": bool((f.get("prueba") or {}).get("ok")),
                    "solo_lectura": bool(motor.solo_lectura), "motor": motor.nombre}

        self._tareas.lanzar(trabajo, lambda r, e: self.listo.emit(
            ruta, "vista", {"error": _mensaje(e)} if e else _limpio(r)))

    @Slot(str, str)
    def restaurar(self, ruta: str, copia: str) -> None:
        """Copia lo de ahora («antes de restaurar») y luego pone la copia elegida."""
        conexion = self._puente._conexiones.get(_clave(ruta))
        if conexion is None:
            self.listo.emit(ruta, "restaurada", {"error": "La base no está abierta."})
            return
        motor = conexion.motor
        if motor.solo_lectura:
            self.listo.emit(ruta, "restaurada", {"error": "Es una conexión de producción (sólo lectura): "
                                                          "no se restaura sobre ella."})
            return
        evento = self._ocupar(ruta, "restaurar")
        if evento is None:
            return
        avance = self._avisar(ruta)
        raiz = self._raiz(ruta)
        reloj = time.perf_counter()

        def antes():
            destino = copias.nueva(ruta, raiz=raiz, dejar=10 ** 6)
            otro = _clonar(motor)
            otro.conectar()
            try:
                copias.volcar(otro, destino, avance=avance, cancelado=evento.is_set, origen="antes de restaurar")
            finally:
                otro.cerrar()
            return str(destino)

        def terminar(resultado, error, previa):
            self._soltar_ocupada(ruta)
            ms = int((time.perf_counter() - reloj) * 1000)
            auditoria.anotar(ruta, f"-- RESTAURAR desde la copia «{Path(copia).name}»", None, ms,
                             error=_mensaje(error) if error else "", origen="copias", clase=dbsql.ESTRUCTURA)
            if error is None:
                self._puente.recargarEsquema(ruta)
            datos = {"error": _mensaje(error)} if error else {"ok": True, **_limpio(resultado or {})}
            datos["previa"] = previa
            self.listo.emit(ruta, "restaurada", datos)

        def poner(previa, error):
            if error is not None:
                terminar(None, error, "")
                return
            if motor.nombre == "sqlite":
                # SQLite: en el hilo de la base, que es quien tiene el archivo abierto.
                conexion.pedir(lambda m: copias.restaurar(m, copia), lambda r, e: terminar(r, e, previa))
            else:
                def trabajo():
                    otro = _clonar(motor)
                    otro.conectar()
                    try:
                        return copias.restaurar(otro, copia, avance, evento.is_set)
                    finally:
                        otro.cerrar()
                self._tareas.lanzar(trabajo, lambda r, e: terminar(r, e, previa))

        self._tareas.lanzar(antes, poner)

    @Slot(str, "QVariantMap", result="QVariantMap")
    def programar(self, ruta: str, datos: dict) -> dict:
        motor = self._motor(ruta)
        datos = dict(datos)
        if motor is not None and motor.nombre != "sqlite":
            datos.setdefault("id", str(motor.perfil.get("id") or ""))
        return _limpio(copias.programar(ruta, datos))

    @Slot(str)
    def desprogramar(self, ruta: str) -> None:
        copias.desprogramar(ruta)

    @Slot()
    def _programadas(self) -> None:
        """Las copias programadas que tocan: de las bases abiertas, de los archivos SQLite que
        existen y de los servidores con la contraseña guardada (o que no la piden)."""
        for ruta in copias.tocan():
            if ruta in self._ocupadas:
                continue
            programa = copias.programas().get(ruta, {})
            motor = self._motor(ruta)
            if motor is None:
                motor = self._motor_guardado(ruta, programa)
            if motor is None:
                continue

            def hecho(resultado, error, ruta=ruta):
                if error is not None:
                    copias.anotar_programa(ruta, False, _mensaje(error))
                else:
                    prueba = resultado.get("prueba") or {}
                    ok = not prueba or bool(prueba.get("ok"))
                    copias.anotar_programa(ruta, ok, prueba.get("mensaje") or
                                           f"Copia hecha: {resultado['tablas']} tablas, {resultado['filas']} filas.")
                self.listo.emit(ruta, "copia", {"error": _mensaje(error), "programada": True} if error
                                else dict(_limpio(resultado), programada=True))

            self._hacer_copia(ruta, motor, "programada", int(programa.get("guardar") or 7),
                              str(programa.get("carpeta") or ""), bool(programa.get("probar", True)), hecho)

    @staticmethod
    def _motor_guardado(ruta: str, programa: dict):
        if "://" not in ruta:
            return Sqlite(ruta) if Path(ruta).is_file() else None
        perfil = conexiones.perfil(str(programa.get("id") or ""))
        if perfil is None:
            return None
        clave = "" if perfil.get("sin_clave") else credenciales.leer(perfil["id"])
        if clave is None:
            return None
        from .db_bridge import _motor_de_servidor
        return _motor_de_servidor(perfil, clave)

    # ── bitácora ────────────────────────────────────────────────────────────
    @Slot("QVariantMap", result="QVariantList")
    def bitacora(self, filtro: dict) -> list:
        dias = int(filtro.get("dias") or 0)
        salida = []
        for e in auditoria.buscar(str(filtro.get("texto") or ""), str(filtro.get("base") or ""),
                                  str(filtro.get("clase") or ""), time.time() - dias * 86400 if dias else 0, 0,
                                  bool(filtro.get("errores")), int(filtro.get("limite") or 500)):
            e = _limpio(e)
            e["cuando"] = datetime.fromtimestamp(e.get("hora", 0)).strftime("%d/%m/%Y %H:%M:%S")
            e["filas"] = "" if e.get("filas") is None else e["filas"]
            salida.append(e)
        return salida

    @Slot(result="QVariantList")
    def bitacoraBases(self) -> list:
        return auditoria.bases()

    @Slot(result="QVariantMap")
    def verificarBitacora(self) -> dict:
        return auditoria.verificar()

    @Slot(str, "QVariantMap", result="QVariantMap")
    def exportarBitacora(self, url: str, filtro: dict) -> dict:
        from .bridge import _local_path
        destino = _local_path(url)
        if not destino:
            return {"error": "Elige dónde guardarla."}
        filtro = dict(filtro, limite=0)
        try:
            dias = int(filtro.get("dias") or 0)
            entradas = auditoria.buscar(str(filtro.get("texto") or ""), str(filtro.get("base") or ""),
                                        str(filtro.get("clase") or ""), time.time() - dias * 86400 if dias else 0,
                                        0, bool(filtro.get("errores")), 0)
            return {"ok": True, "cuantas": auditoria.exportar(destino, entradas), "ruta": destino}
        except OSError as e:
            return {"error": f"No se pudo guardar: {e}"}

    # ── comparar esquemas ───────────────────────────────────────────────────
    @Slot(str, str, result="QVariantMap")
    def comparar(self, origen: str, destino: str) -> dict:
        """Lo que hay que cambiar en `destino` para que tenga la estructura de `origen`."""
        a = self._puente._esquemas.get(_clave(origen))
        b = self._puente._esquemas.get(_clave(destino))
        if a is None or b is None:
            return {"error": "Abre las dos bases (y espera a que carguen) para compararlas."}
        if _clave(origen) == _clave(destino):
            return {"error": "Elige dos bases distintas."}
        motor_b = self._motor(destino)
        cambios = comparar.comparar(Esquema.desde_dict(a), Esquema.desde_dict(b),
                                    motor_b.nombre if motor_b is not None else str(b.get("motor") or ""))
        nombre_a, nombre_b = copias._nombre(origen), copias._nombre(destino)
        return {"cambios": comparar.para_qml(cambios), "script": comparar.script(cambios, nombre_a, nombre_b),
                "peligro": sum(c.peligro for c in cambios), "origen": nombre_a, "destino": nombre_b,
                "motores": [a.get("motor", ""), b.get("motor", "")]}


def _mensaje(error) -> str:
    if error is None:
        return ""
    return getattr(error, "mensaje", None) or f"{type(error).__name__}: {error}"
