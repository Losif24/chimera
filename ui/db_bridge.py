"""
db_bridge.py — lo que ve `DbApp.qml`.

Un puente propio y pequeño, no el de CODE y ANÁLISIS (`Bridge`): DB no abre el
índice de ningún proyecto, así que no carga nada de eso. La lógica vive en
`db/` (sin Qt); aquí se abre una `Conexion` (un hilo) por base, se piden las
cosas y se devuelven a QML por señales, sin esperar nunca en el hilo de la
ventana.
"""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
import sys
import time
from pathlib import Path

from PySide6.QtCore import QByteArray, QMimeData, QObject, QRectF, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QDesktopServices, QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

from ..core.store import registry
from ..db import (archivo, auditoria, conexiones, copias, credenciales, destinos, estudio, graficas, historial, recientes,
                  servidor_propio, servidores_locales, usos)
from ..db import completar as dbcompletar
from ..db import diagrama as dbdiagrama
from ..db import diagrama_er as dbdiagrama_er
from ..db import diagrama_svg as dbsvg
from ..db import formato as dbformato
from ..db import medir as dbmedir
from ..db import modelo as dbmodelo
from ..db import panorama as dbpanorama
from ..db import pizarra
from ..db import plan as dbplan
from ..db import pruebas as dbpruebas
from ..db import sql as dbsql
from ..db.esquema import Esquema
from ..db.motores.base import ErrorDeBase
from ..db.motores.sqlite import Sqlite
from ..render.theme import SINTAXIS_CODE, tema_code
from . import ipc
from .bridge import ESCALA_ARRANQUE, _local_path, _save_json_atomico, para_qml
from .db_modelo import PAGINA, ModeloDatos, texto_de, tipo_de
from .db_empresa import EmpresaPuente
from .db_servidor import ServidorPuente
from .db_trabajo import Conexion, Tareas


#: Tamaños de toda la interfaz de DB; Qt los aplica al abrir la ventana (ver `app.run`).
#: Por debajo del 100 %, Windows dibuja algunas letras con un trazo de menos: para ver más
#: filas, mejor la densidad compacta (nítida); la escala, para quien la quiera.
ESCALAS = ("0.8", "0.9", "1", "1.1", "1.25")
ESCALA_DE_FABRICA = "1"
#: Alto de las piezas de DB por densidad (los componentes leen `theme.db_…`). Compacta, de fábrica.
DENSIDADES = {
    "comoda": {"db_fila": 26, "db_cabecera": 38, "db_barra": 40, "db_pestana": 34, "db_arbol": 26,
               "db_arbol_base": 34, "db_vista": 26},
    "compacta": {"db_fila": 22, "db_cabecera": 32, "db_barra": 34, "db_pestana": 30, "db_arbol": 23,
                 "db_arbol_base": 30, "db_vista": 24},
}


def _prefs_archivo() -> Path:
    return registry.HOME / "db_prefs.json"


def _prefs() -> dict:
    try:
        datos = json.loads(_prefs_archivo().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return datos if isinstance(datos, dict) else {}


def escala_guardada() -> str:
    valor = str(_prefs().get("escala", ESCALA_DE_FABRICA))
    return valor if valor in ESCALAS else ESCALA_DE_FABRICA


def _clave(ruta: str) -> str:
    """Un archivo, por su ruta normalizada; una conexión a un servidor («postgres://…»), tal cual."""
    return ruta if "://" in ruta else os.path.normcase(os.path.abspath(ruta))


def _numero(valor) -> str:
    return ("%.4f" % float(valor)).rstrip("0").rstrip(".")


def _perfil_para_qml(datos: dict) -> dict:
    """Los valores, como se ven en la rejilla (Decimal, fechas, binarios… no cruzan a QML)."""
    for c in datos["columnas"]:
        for campo in ("minimo", "maximo"):
            c[campo] = "" if c[campo] is None else texto_de(c[campo])
        c["media"] = "" if c["media"] is None else _numero(c["media"])
        for r in c["repetidos"]:
            binario = isinstance(r["valor"], (bytes, bytearray, memoryview))
            r["tipo"] = tipo_de(r["valor"])
            r["valor"] = texto_de(r["valor"])
            if binario:
                r["filtro"] = ""        # un binario no se escribe bien como literal en todos los motores
    return datos


def _motor_de_servidor(perfil: dict, clave: str):
    """El motor de un perfil. Se importa aquí: psycopg y PyMySQL sólo se cargan si se usan."""
    if perfil.get("motor") == "postgres":
        from ..db.motores.postgres import Postgres
        return Postgres(perfil, clave)
    from ..db.motores.mysql import MySql
    return MySql(perfil, clave)


#: La imagen copiada o guardada: hasta 4 veces el tamaño del dibujo, sin pasar de 8.000 px de
#: lado ni de 40 megapíxeles (más no se pega en ningún sitio).
LADO_MAX, PIXELES_MAX, ESCALA_MAX = 8000, 40_000_000, 4.0


def _imagen_de_svg(texto: str) -> QImage:
    """El SVG dibujado a la mayor resolución que aguanta, con los ppp marcados para que Word o
    Docs lo peguen a su tamaño natural (y nítido al ampliar o imprimir)."""
    lector = QSvgRenderer(QByteArray(texto.encode("utf-8")))
    if not lector.isValid():
        raise ValueError("SVG no válido")
    tam = lector.defaultSize()
    w, h = max(1, tam.width()), max(1, tam.height())
    escala = max(1.0, min(ESCALA_MAX, LADO_MAX / max(w, h), (PIXELES_MAX / (w * h)) ** 0.5))
    imagen = QImage(round(w * escala), round(h * escala), QImage.Format.Format_ARGB32_Premultiplied)
    imagen.fill(QColor("white"))
    ppm = round(96 * escala / 0.0254)
    imagen.setDotsPerMeterX(ppm)
    imagen.setDotsPerMeterY(ppm)
    pintor = QPainter(imagen)
    pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
    pintor.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    pintor.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    lector.render(pintor, QRectF(0, 0, imagen.width(), imagen.height()))
    pintor.end()
    return imagen


class DbBridge(QObject):
    #: El esquema de una base (ver `Esquema.a_dict`), o su error.
    esquemaListo = Signal(str, "QVariantMap")
    esquemaFallo = Signal(str, str)
    #: Lo que devolvió cada sentencia de un «ejecutar»: [{tipo, sql, inicio, fin, ms, …}].
    ejecutado = Signal(int, "QVariantList")
    aviso = Signal(str)
    #: «Probar» del diálogo de conexión: (ok, «PostgreSQL 17.6» o el error).
    pruebaHecha = Signal(bool, str)
    #: La definición (CREATE …) de una tabla, pedida al abrir su estructura.
    definicionLista = Signal(str, str, str)
    #: No se pudo ni conectar (la base ya se soltó): (ruta, el error del servidor).
    conexionFallida = Signal(str, str)
    #: Estudiar la base (ver `db/estudio.py` y `db/diagrama.py`); si falla, el dict trae «error».
    perfilListo = Signal(str, str, "QVariantMap")
    saludLista = Signal(str, "QVariantMap")
    diagramaListo = Signal(str, "QVariantMap")
    #: Una gráfica: (petición, lo que se dibuja o {"error"}); ver `db/graficas.py`.
    graficaLista = Signal(int, "QVariantMap")
    #: Dónde se usa una tabla en el código: (petición, ver `db/usos.py:buscar` o {"error"}).
    usosListos = Signal(int, "QVariantMap")
    #: Su servidor local está apagado y es el de un XAMPP: (ruta, id, datos). Se ofrece abrir
    #: su base con el servidor de Chimera (una copia) o, si se prefiere, arrancar el de XAMPP.
    servidorApagado = Signal(str, str, "QVariantMap")
    #: Todas las tablas de un vistazo (ver `db/panorama.py`), o {"error"}.
    panoramaListo = Signal(str, "QVariantMap")
    #: «Guardar como» de la pizarra terminó: lo que devolvería `abrirBase` del archivo nuevo.
    baseCreada = Signal("QVariantMap")
    #: Un script largo va diciendo por dónde va: (petición, hechas, total).
    progreso = Signal(int, int, int)
    #: El plan de una sentencia (ver `db/plan.py`) o {"error"}.
    planListo = Signal(int, "QVariantMap")
    #: Lo que dieron las pruebas (ver `db/pruebas.py`) o {"error"}.
    pruebasListas = Signal(int, "QVariantMap")

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._conexiones: dict[str, Conexion] = {}
        self._esquemas: dict[str, dict] = {}
        #: Por qué no se pudo leer la estructura de una base (lo enseña la vista «Relacional»).
        self._fallos_esquema: dict[str, str] = {}
        #: Para completar: el catálogo se rehace sólo cuando llega un esquema nuevo.
        self._catalogos: dict[str, tuple[int, dbcompletar.Catalogo]] = {}
        #: Cuántas veces se eligió cada propuesta (`HOME/db_completar.json`); se lee al primer uso.
        self._usos_completar: dict[str, int] | None = None
        #: Las filas de cada tabla, contadas al pedir el diagrama: cambiar de notación no recuenta.
        self._filas_diagrama: dict[str, dict] = {}
        self._modelos: list[ModeloDatos] = []
        self._versiones: dict[str, str] = {}     # «PostgreSQL 16.2» por base, para la Salida
        self._pruebas: list[Conexion] = []
        self._peticion = 0
        self._tareas = Tareas(self)
        #: Petición → cierto si se canceló (una búsqueda nueva deja la anterior sin terminar).
        self._busquedas: dict[int, bool] = {}
        #: Conexiones a las que se les arranca el servidor la próxima vez (lo pidió la ventanita),
        #: y a las que ya se intentó: si vuelve a fallar, se dice por qué y no se pregunta otra vez.
        self._arrancar_una_vez: set[str] = set()
        self._arranque_intentado: set[str] = set()
        #: Conexiones recién abiertas: van a recientes cuando llega su esquema (si conectan).
        self._por_anotar: dict[str, dict] = {}
        #: El servidor propio de Chimera (ver `db/servidor_propio.py`); QML lo ve como `servidor`.
        self.servidor = ServidorPuente(self)
        #: Copias, bitácora, usuarios, monitor y comparar (ver `db_empresa.py`); QML lo ve como `empresa`.
        self.empresa = EmpresaPuente(self, self)

    # ── conexiones a servidores ─────────────────────────────────────────────
    @Slot(result="QVariantList")
    def conexiones(self) -> list:
        return conexiones.leer()

    @Slot("QVariantMap", str, bool, result="QVariantMap")
    def guardarConexion(self, datos: dict, clave: str, recordar: bool) -> dict:
        return conexiones.guardar(dict(datos), clave or None, recordar)

    @Slot(str, str)
    def recordarClave(self, id_: str, clave: str) -> None:
        """La contraseña escrita al conectar, al Administrador de credenciales de Windows.
        Vacía: se recuerda que el servidor no la pide (y no se vuelve a preguntar)."""
        perfil = conexiones.perfil(id_)
        if perfil is None:
            return
        if clave:
            credenciales.guardar(id_, perfil["usuario"], clave)
            if perfil.get("sin_clave"):
                conexiones.marcar_sin_clave(id_, False)
        else:
            conexiones.marcar_sin_clave(id_, True)

    @Slot(str)
    def borrarConexion(self, id_: str) -> None:
        perfil = conexiones.perfil(id_)
        if perfil is not None:
            self.cerrarBase(perfil["ruta"])
        conexiones.borrar(id_)

    @Slot("QVariantMap", str)
    def probarConexion(self, datos: dict, clave: str) -> None:
        """Conecta, pregunta la versión y cierra; la respuesta llega por `pruebaHecha`."""
        error = conexiones.validar(datos)
        if error:
            self.pruebaHecha.emit(False, error)
            return
        if datos.get("sin_clave"):
            clave = ""
        elif not clave and datos.get("id"):
            clave = credenciales.leer(datos["id"]) or ""
        prueba = Conexion(_motor_de_servidor(dict(datos), clave), self)
        self._pruebas.append(prueba)

        def hecho(version, fallo):
            self.pruebaHecha.emit(fallo is None, fallo.mensaje if fallo is not None else version)
            self._pruebas.remove(prueba)
            prueba.cerrar()
            prueba.deleteLater()

        prueba.pedir(lambda m: m.version(), hecho)

    @Slot(str, str, result="QVariantMap")
    def conectar(self, id_: str, clave: str) -> dict:
        """Abre una conexión guardada. Sin contraseña escrita usa la recordada; si no hay y
        el perfil no dice «sin contraseña», devuelve {pideClave}. No espera al servidor: el
        esquema (o el error) llega por las señales de siempre."""
        perfil = conexiones.perfil(id_)
        if perfil is None:
            return {"ok": False, "error": "Esa conexión ya no existe."}
        if perfil.get("propio"):
            return self._conectar(perfil, servidor_propio.clave())
        if not clave:
            clave = credenciales.leer(id_) or ""
        if not clave and not perfil.get("sin_clave"):
            return {"ok": False, "pideClave": True, "id": id_, "nombre": perfil["nombre"]}
        return self._conectar(perfil, clave)

    @Slot(str, str, result="QVariantMap")
    def conectarCon(self, id_: str, clave: str) -> dict:
        """Con la contraseña escrita en la ventanita, TAL CUAL: vacía es «sin contraseña»
        (un servidor local que no la pide), no «pregúntala otra vez»."""
        perfil = conexiones.perfil(id_)
        if perfil is None:
            return {"ok": False, "error": "Esa conexión ya no existe."}
        return self._conectar(perfil, clave)

    def _conectar(self, perfil: dict, clave: str) -> dict:
        id_ = perfil["id"]
        ruta = perfil["ruta"]
        if _clave(ruta) not in self._conexiones:
            antes = None
            if perfil.get("propio"):
                antes = servidor_propio.asegurar     # el servidor de Chimera se arranca solo, siempre
            elif perfil.get("arrancar_local") or id_ in self._arrancar_una_vez:
                # El MySQL de XAMPP apagado se arranca en el hilo de la conexión (no se congela nada).
                self._arrancar_una_vez.discard(id_)
                self._arranque_intentado.add(ruta)
                antes = lambda: servidores_locales.asegurar(perfil)     # noqa: E731
            self._conexiones[_clave(ruta)] = Conexion(_motor_de_servidor(perfil, clave), self, antes=antes)
            auditoria.conocer(ruta, perfil["nombre"], perfil.get("usuario", ""), perfil["motor"])
            self._por_anotar[_clave(ruta)] = perfil
            self.recargarEsquema(ruta)
        return {"ok": True, "ruta": ruta, "nombre": perfil["nombre"], "carpeta": "", "motor": perfil["motor"],
                "tamano": 0, "tamanoTexto": f"{perfil['host']}:{perfil['puerto']}", "servidor": True,
                "id": id_, "base": perfil["base"], "usuario": perfil["usuario"],
                "produccion": perfil["produccion"], "motorNombre": conexiones.nombre_motor(perfil),
                "propio": bool(perfil.get("propio"))}

    def _servidor_apagado(self, ruta: str) -> bool:
        """Tras no poder conectar: si es porque el servidor de ESTA máquina está apagado, lo
        dice claro (y, si hay un XAMPP que lo sirve, ofrece arrancarlo) en vez del error del
        controlador. False si es otra cosa (contraseña, un servidor remoto…)."""
        if ruta in self._arranque_intentado:
            self._arranque_intentado.discard(ruta)
            return False                # se intentó arrancar: el error de verdad es el del arranque
        perfil = next((p for p in conexiones.leer() if p["ruta"] == ruta), None)
        if perfil is None or perfil.get("propio"):
            return False                # el del servidor de Chimera ya dice por qué no arrancó
        texto = servidores_locales.apagado(perfil)
        if not texto:
            return False
        instalacion = servidores_locales.encontrar(perfil["motor"], int(perfil["puerto"]))
        if instalacion is not None:
            estado = servidor_propio.estado()
            copia = next((b for b in estado["bases"] if b["nombre"].lower() == (perfil["base"] or "").lower()), None)
            self.servidorApagado.emit(ruta, perfil["id"], {
                **instalacion, "origen": instalacion, "texto": texto, "nombre": perfil["nombre"],
                "base": perfil["base"] or "",
                "chimeraCreado": estado["creado"], "copia": copia["nombre"] if copia else "",
                "importada": estado["importadas"].get(copia["nombre"], {}).get("fecha", "") if copia else ""})
            return True
        if perfil["motor"] == "mysql":
            texto += " Arráncalo (el panel de XAMPP, o el servicio de MySQL) y vuelve a conectar."
        else:
            texto += " Arráncalo (su servicio en Windows) y vuelve a conectar."
        self.conexionFallida.emit(ruta, texto)
        return True

    @Slot(str, bool)
    def prepararArranque(self, id_: str, recordar: bool) -> None:
        """La ventanita de «no está en marcha»: la próxima conexión arranca el servidor antes;
        con `recordar`, todas (ya no se pregunta)."""
        self._arrancar_una_vez.add(id_)
        if recordar:
            conexiones.marcar_arranque(id_, True)

    @Slot(str, str)
    def definicion(self, ruta: str, tabla: str) -> None:
        conexion = self._conexiones.get(_clave(ruta))
        if conexion is None:
            return

        def lista(texto, error):
            self.definicionLista.emit(ruta, tabla, "" if error is not None else (texto or ""))

        conexion.pedir(lambda m: m.definicion(tabla), lista)

    # ── bases ───────────────────────────────────────────────────────────────
    @Slot(str, result="QVariantMap")
    def abrirBase(self, ruta: str) -> dict:
        """Mira qué es y, si es una base, la anota en recientes, la conecta y pide su esquema."""
        info = archivo.que_es(ruta)
        if not info["ok"]:
            return info
        recientes.anotar(info["ruta"], info["motor"])
        info["tamanoTexto"] = archivo.tamano_legible(info["tamano"])
        if _clave(info["ruta"]) not in self._conexiones:
            self._conexiones[_clave(info["ruta"])] = Conexion(Sqlite(info["ruta"]), self)
            auditoria.conocer(info["ruta"], Path(info["ruta"]).name, "", "sqlite")
            self.recargarEsquema(info["ruta"])
        return info

    # ── la pizarra: SQL sin crear antes ninguna base ────────────────────────
    @Slot(result="QVariantMap")
    def abrirPizarra(self) -> dict:
        """La base de la pizarra, creada la primera vez; no va a recientes."""
        try:
            ruta = pizarra.asegurar()
        except OSError as e:
            return {"ok": False, "error": f"No se pudo crear la pizarra: {e.strerror or e}"}
        info = archivo.que_es(ruta)
        if not info["ok"]:
            return info
        info["nombre"] = pizarra.NOMBRE
        info["pizarra"] = True
        info["tamanoTexto"] = archivo.tamano_legible(info["tamano"])
        if _clave(info["ruta"]) not in self._conexiones:
            self._conexiones[_clave(info["ruta"])] = Conexion(Sqlite(info["ruta"]), self)
            auditoria.conocer(info["ruta"], Path(info["ruta"]).name, "", "sqlite")
            self.recargarEsquema(info["ruta"])
        return info

    @Slot(str, result=bool)
    def esPizarra(self, ruta: str) -> bool:
        return pizarra.es_pizarra(ruta)

    @Slot(str)
    def vaciarPizarra(self, ruta: str) -> None:
        conexion = self._conexiones.get(_clave(ruta))
        if conexion is None or not pizarra.es_pizarra(ruta):
            return

        def hecho(_nada, error):
            self.aviso.emit(f"No se pudo vaciar la pizarra: {error.mensaje}" if error is not None
                            else "Pizarra vacía.")
            self.recargarEsquema(ruta)

        conexion.pedir(pizarra.vaciar, hecho)

    @Slot(str, str)
    def guardarComo(self, ruta: str, destino: str) -> None:
        """Una copia de la base (la pizarra, normalmente) en un archivo propio, y se abre."""
        conexion = self._conexiones.get(_clave(ruta))
        destino = str(_local_path(destino) or "")
        if conexion is None or not destino:
            return
        if Path(destino).exists():
            self.aviso.emit(f"Ya existe {Path(destino).name}: elige otro nombre.")
            return

        def hecho(_nada, error):
            if error is not None:
                self.aviso.emit(f"No se pudo guardar: {error.mensaje}")
                return
            self.aviso.emit(f"Guardada en {destino}")
            self.baseCreada.emit(self.abrirBase(destino))

        conexion.pedir(lambda m: m.copia(destino), hecho)

    @Slot(str, result="QVariantMap")
    def crearBase(self, destino: str) -> dict:
        """Un archivo SQLite nuevo y vacío, ya abierto."""
        destino = str(_local_path(destino) or "")
        if not destino:
            return {"ok": False, "error": "Falta el nombre del archivo."}
        if Path(destino).exists():
            return {"ok": False, "error": f"Ya existe {Path(destino).name}: elige otro nombre o ábrelo."}
        try:
            Path(destino).parent.mkdir(parents=True, exist_ok=True)
            pizarra.crear(destino)
        except Exception as e:
            return {"ok": False, "error": f"No se pudo crear: {getattr(e, 'strerror', None) or e}"}
        return self.abrirBase(destino)

    @Slot(str)
    def cerrarBase(self, ruta: str) -> None:
        self.empresa.soltar(ruta)
        conexion = self._conexiones.pop(_clave(ruta), None)
        self._por_anotar.pop(_clave(ruta), None)
        self._esquemas.pop(_clave(ruta), None)
        self._fallos_esquema.pop(_clave(ruta), None)
        self._catalogos.pop(_clave(ruta), None)
        for modelo in [m for m in self._modelos if m._con is conexion]:
            self._soltar(modelo)
        if conexion is not None:
            conexion.cerrar()
            conexion.deleteLater()

    def cerrar_todo(self) -> None:
        """Al cerrar la ventana: cada hilo termina y cada base se cierra bien. Luego, el
        servidor de Chimera (se apaga si así se eligió)."""
        for ruta in list(self._conexiones):
            self.cerrarBase(ruta)
        for prueba in list(self._pruebas):
            prueba.cerrar()
        self._pruebas.clear()
        self.empresa.cerrar_todo()
        self.servidor.al_cerrar()

    @Slot(str)
    def recargarEsquema(self, ruta: str) -> None:
        conexion = self._conexiones.get(_clave(ruta))
        if conexion is None:
            return

        def listo(esquema, error):
            if error is not None:
                self._fallos_esquema[_clave(ruta)] = error.mensaje
                if getattr(conexion.motor, "_con", None) is None:
                    # Ni llegó a conectar (contraseña, servidor apagado…): se suelta para reintentar.
                    self.cerrarBase(ruta)
                    if not self._servidor_apagado(ruta):
                        self.conexionFallida.emit(ruta, error.mensaje)
                    return
                self.esquemaFallo.emit(ruta, error.mensaje)
                return
            self._arranque_intentado.discard(ruta)
            self._fallos_esquema.pop(_clave(ruta), None)
            perfil = self._por_anotar.pop(_clave(ruta), None)
            if perfil is not None:
                recientes.anotar_conexion(perfil)
            datos = esquema.a_dict()
            self._esquemas[_clave(ruta)] = datos
            self.esquemaListo.emit(ruta, datos)

        conexion.pedir(lambda m: m.esquema(), listo)

    @Slot(str)
    def cancelar(self, ruta: str) -> None:
        conexion = self._conexiones.get(_clave(ruta))
        if conexion is not None:
            conexion.cancelar()

    # ── la rejilla ──────────────────────────────────────────────────────────
    @Slot(str, str, result=QObject)
    def modeloTabla(self, ruta: str, tabla: str) -> QObject | None:
        conexion = self._conexiones.get(_clave(ruta))
        datos = self._esquemas.get(_clave(ruta), {})
        info = next((t for t in datos.get("tablas", []) if t["nombre"] == tabla), None)
        if conexion is None or info is None:
            return None
        # Con padre: devuelto a QML sin él, el recolector de JavaScript se lo podía llevar.
        modelo = ModeloDatos(conexion, ruta, self)
        self._modelos.append(modelo)
        modelo.abrir_tabla(info, datos.get("motor", "sqlite"))
        return modelo

    @Slot(QObject)
    def soltarModelo(self, modelo: QObject) -> None:
        if isinstance(modelo, ModeloDatos) and modelo in self._modelos:
            self._soltar(modelo)

    def _soltar(self, modelo: ModeloDatos) -> None:
        self._modelos.remove(modelo)
        modelo.soltar()
        modelo.deleteLater()

    # ── estudiar la base ────────────────────────────────────────────────────
    def _estudiar(self, ruta: str, trabajo, entregar) -> None:
        """En el hilo de la base, con el esquema que ya tiene la ventana (sin releer el catálogo)."""
        conexion = self._conexiones.get(_clave(ruta))
        datos = self._esquemas.get(_clave(ruta))
        if conexion is None or datos is None:
            entregar({"error": "La base no está abierta."})
            return
        esquema = Esquema.desde_dict(datos)
        conexion.pedir(lambda m: trabajo(m, esquema),
                       lambda r, e: entregar(r if e is None else {"error": e.mensaje}))

    @Slot(str, str)
    def perfil(self, ruta: str, tabla: str) -> None:
        def trabajo(motor, esquema):
            info = esquema.tabla(tabla)
            if info is None:
                raise ErrorDeBase(f"«{tabla}» ya no está en la base.")
            return _perfil_para_qml(estudio.perfil(motor, info))

        self._estudiar(ruta, trabajo, lambda d: self.perfilListo.emit(ruta, tabla, d))

    @Slot(str)
    def salud(self, ruta: str) -> None:
        self._estudiar(ruta, estudio.salud, lambda d: self.saludLista.emit(ruta, d))

    @Slot(str)
    def diagrama(self, ruta: str) -> None:
        self.diagramaCon(ruta, {"recontar": True})

    @Slot(str, "QVariantMap")
    def diagramaCon(self, ruta: str, opciones: dict) -> None:
        """El diagrama en la notación pedida: {notacion: «tablas» · «er», columnas, atributos,
        recontar}. Las filas se cuentan una vez por base; colocar de otra forma no recuenta."""
        opciones = dict(opciones or {})
        clave = _clave(ruta)

        def dibujar(esquema: Esquema, filas: dict) -> dict:
            if opciones.get("notacion") == "er":
                return dbdiagrama_er.diagrama_er(esquema, str(opciones.get("atributos") or "todos"))
            return dbdiagrama.diagrama(esquema, filas, str(opciones.get("columnas") or "todas"))

        def entregar(r: dict) -> None:
            if "filas" in r:
                self._filas_diagrama[clave] = r["filas"]
                r = r["diagrama"]
            self.diagramaListo.emit(ruta, r)

        filas = self._filas_diagrama.get(clave)
        if opciones.get("notacion") == "er" or (filas is not None and not opciones.get("recontar")):
            datos = self._esquemas.get(clave)
            if datos is None:
                self.diagramaListo.emit(ruta, {"error": "La base no está abierta."})
                return
            esquema = Esquema.desde_dict(datos)
            self._tareas.lanzar(lambda: dibujar(esquema, filas or {}),
                                lambda r, e: entregar(r if e is None else {"error": str(e)}))
            return

        def trabajo(motor, esquema):
            try:
                filas = motor.filas_aproximadas()
            except Exception as e:
                estudio.si_cancelada(motor, e)
                filas = {}      # sin recuentos el diagrama sigue sirviendo
            return {"filas": filas, "diagrama": dibujar(esquema, filas)}

        self._estudiar(ruta, trabajo, entregar)

    @staticmethod
    def _clave_posiciones(ruta: str, notacion: str) -> str:
        return _clave(ruta) + ("" if notacion in ("", "tablas") else "#" + notacion)

    @Slot(str, result="QVariantMap")
    def posicionesDiagrama(self, ruta: str) -> dict:
        """Dónde se dejaron a mano las tarjetas del diagrama de esa base: {tabla: [x, y]}."""
        return dbdiagrama.posiciones(_clave(ruta))

    @Slot(str, "QVariantMap")
    def guardarPosicionesDiagrama(self, ruta: str, posiciones: dict) -> None:
        dbdiagrama.guardar_posiciones(_clave(ruta), dict(posiciones))

    @Slot(str, str, result="QVariantMap")
    def posicionesDiagramaDe(self, ruta: str, notacion: str) -> dict:
        """Lo mismo por notación: el entidad-relación recuerda sus figuras aparte."""
        return dbdiagrama.posiciones(self._clave_posiciones(ruta, notacion))

    @Slot(str, str, "QVariantMap")
    def guardarPosicionesDiagramaDe(self, ruta: str, notacion: str, posiciones: dict) -> None:
        dbdiagrama.guardar_posiciones(self._clave_posiciones(ruta, notacion), dict(posiciones))

    # ── el modelo como texto (ver `db/modelo.py`) ───────────────────────────
    @Slot(str, result="QVariantList")
    def modeloRelacional(self, ruta: str) -> list:
        """Cada tabla como relación, para la vista «Relacional» del diagrama."""
        datos = self._esquemas.get(_clave(ruta))
        return dbmodelo.relaciones(Esquema.desde_dict(datos), deducidas=True) if datos else []

    @Slot(str, result="QVariantMap")
    def estadoEsquema(self, ruta: str) -> dict:
        """En qué está la estructura de una base: {estado: listo · leyendo · error · cerrada, error}.
        Así «sin tablas» sólo se dice cuando de verdad no las hay."""
        clave = _clave(ruta)
        if clave in self._esquemas:
            return {"estado": "listo", "error": ""}
        if clave in self._fallos_esquema:
            return {"estado": "error", "error": self._fallos_esquema[clave]}
        return {"estado": "leyendo" if clave in self._conexiones else "cerrada", "error": ""}

    @Slot(result="QVariantList")
    def formatosModelo(self) -> list:
        return [{"formato": k, "texto": v[0], "extension": v[1]} for k, v in dbmodelo.FORMATOS.items()]

    @Slot(str, str, str, result=str)
    def exportarModelo(self, ruta: str, formato: str, titulo: str) -> str:
        """El modelo en ese formato (ver `modelo.FORMATOS`); vacío si la base no está abierta."""
        datos = self._esquemas.get(_clave(ruta))
        if not datos:
            return ""
        texto, _ = dbmodelo.exportar(Esquema.desde_dict(datos), formato, titulo,
                                     self._filas_diagrama.get(_clave(ruta)))
        return texto

    @Slot(str, str)
    def copiarHtml(self, html: str, texto: str) -> None:
        """Al portapapeles con formato (Word y Docs pegan el HTML) y como texto para lo demás."""
        mime = QMimeData()
        mime.setHtml(html)
        mime.setText(texto)
        QGuiApplication.clipboard().setMimeData(mime)

    @Slot(str, str, str, result="QVariantMap")
    def guardarTexto(self, url: str, texto: str, extension: str) -> dict:
        """Un texto a un archivo (sin extensión escrita, la del formato): {ok, ruta, nombre} o {ok: False, error}."""
        ruta = _local_path(url)
        if ruta is None:
            return {"ok": False, "error": "Falta el archivo."}
        if not ruta.suffix and extension:
            ruta = ruta.with_suffix("." + extension.lstrip("."))
        try:
            ruta.write_text(texto, encoding="utf-8")
        except OSError as e:
            return {"ok": False, "error": f"No se pudo guardar {ruta.name}: {e.strerror or e}"}
        return {"ok": True, "ruta": str(ruta), "nombre": ruta.name}

    def _svg_diagrama(self, datos: dict, posiciones: dict, paleta: dict) -> str:
        """El SVG de lo que se ve: tablas o entidad-relación (con sus posiciones) o, si `datos`
        es {notacion: "relacional", ruta, tipos}, el modelo relacional dibujado."""
        datos = dict(datos)
        if datos.get("notacion") == "relacional":
            rels = self.modeloRelacional(str(datos.get("ruta", "")))
            return dbsvg.relacional(rels, dict(paleta), bool(datos.get("tipos")))["svg"]
        return dbsvg.svg(datos, dict(posiciones), dict(paleta))

    @Slot(str, "QVariantMap", "QVariantMap", "QVariantMap", result="QVariantMap")
    def exportarSvg(self, url: str, datos: dict, posiciones: dict, paleta: dict) -> dict:
        """El diagrama tal como se ve (posiciones y paleta de la ventana), en SVG."""
        try:
            texto = self._svg_diagrama(datos, posiciones, paleta)
        except Exception as e:          # unos datos raros no deben tumbar la ventana
            return {"ok": False, "error": f"No se pudo dibujar el SVG: {e}"}
        return self.guardarTexto(url, texto, "svg")

    @Slot(str, "QVariantMap", "QVariantMap", "QVariantMap", result="QVariantMap")
    def exportarPng(self, url: str, datos: dict, posiciones: dict, paleta: dict) -> dict:
        """El diagrama en PNG, dibujado desde el vector a la mayor resolución que aguanta."""
        ruta = _local_path(url)
        if ruta is None:
            return {"ok": False, "error": "Falta el archivo."}
        if ruta.suffix.lower() != ".png":
            ruta = ruta.with_name(ruta.name + ".png")
        try:
            imagen = _imagen_de_svg(self._svg_diagrama(datos, posiciones, paleta))
        except Exception as e:
            return {"ok": False, "error": f"No se pudo dibujar la imagen: {e}"}
        if not imagen.save(str(ruta), "PNG"):
            return {"ok": False, "error": f"No se pudo guardar {ruta.name}"}
        return {"ok": True, "ruta": str(ruta), "nombre": ruta.name}

    @Slot("QVariantMap", "QVariantMap", "QVariantMap", result=str)
    def copiarDiagrama(self, datos: dict, posiciones: dict, paleta: dict) -> str:
        """El diagrama al portapapeles como imagen nítida (Word, Docs, Paint, chats) y como SVG
        para los que pegan vectores. Vacío si fue bien; si no, el error."""
        try:
            texto = self._svg_diagrama(datos, posiciones, paleta)
            imagen = _imagen_de_svg(texto)
        except Exception as e:
            return f"No se pudo dibujar la imagen: {e}"
        mime = QMimeData()
        mime.setImageData(imagen)
        mime.setData("image/svg+xml", texto.encode("utf-8"))
        QGuiApplication.clipboard().setMimeData(mime)
        return ""

    @Slot(str, "QVariantMap", bool, str, str, result="QVariantMap")
    def relacionalSvg(self, ruta: str, paleta: dict, tipos: bool, filtro: str, foco: str) -> dict:
        """El modelo relacional dibujado, para la vista «Relacional»: {url, ancho, alto, cajas}.
        Con `foco`, sólo esa tabla y las que se tocan con ella quedan encendidas."""
        rels = self.modeloRelacional(ruta)
        if not rels:
            return {"url": "", "ancho": 0, "alto": 0, "cajas": []}
        r = dbsvg.relacional(rels, dict(paleta), tipos, filtro, foco)
        carpeta = Path(tempfile.gettempdir()) / "chimera_db"
        carpeta.mkdir(parents=True, exist_ok=True)
        self._n_relacional = getattr(self, "_n_relacional", 0) + 1
        archivo_svg = carpeta / f"relacional_{os.getpid()}_{self._n_relacional}.svg"
        archivo_svg.write_text(r["svg"], encoding="utf-8")
        anterior = getattr(self, "_svg_relacional", None)
        if anterior is not None:
            anterior.unlink(missing_ok=True)
        self._svg_relacional = archivo_svg
        return {"url": QUrl.fromLocalFile(str(archivo_svg)).toString(), "ancho": r["ancho"], "alto": r["alto"],
                "cajas": r["cajas"]}

    # ── el tamaño de la interfaz ────────────────────────────────────────────
    def attach_context(self, contexto) -> None:
        """El contexto de QML, para cambiar el tema (la densidad) en vivo."""
        self._contexto = contexto

    def poner_tema(self) -> None:
        """Los colores de CODE (DB es un banco de trabajo como el editor) con las medidas de la densidad."""
        tema = para_qml(tema_code())
        tema.update(DENSIDADES[self.densidad()])
        if getattr(self, "_contexto", None) is not None:
            self._contexto.setContextProperty("theme", tema)

    @Slot(result=str)
    def densidad(self) -> str:
        valor = str(_prefs().get("densidad", "compacta"))
        return valor if valor in DENSIDADES else "compacta"

    @Slot(str)
    def setDensidad(self, valor: str) -> None:
        """En vivo: el tema se reescribe con las medidas nuevas."""
        if valor in DENSIDADES and valor != self.densidad():
            self._guardar_pref("densidad", valor)
            self.poner_tema()

    def _guardar_pref(self, clave: str, valor) -> None:
        # A .tmp y luego reemplazar: matado a mitad (el instalador), no queda el archivo roto.
        _save_json_atomico(_prefs_archivo(), {**_prefs(), clave: valor})

    @Slot(result="QVariantList")
    def escalas(self) -> list:
        return list(ESCALAS)

    @Slot(result=str)
    def escalaGuardada(self) -> str:
        return escala_guardada()

    @Slot(result=str)
    def escalaActual(self) -> str:
        """Con la que se abrió esta ventana (la guardada se aplica al volver a abrirla)."""
        return ESCALA_ARRANQUE[0]

    @Slot(str)
    def setEscala(self, valor: str) -> None:
        if valor in ESCALAS:
            self._guardar_pref("escala", valor)

    @Slot("QVariantList")
    def reabrir(self, bases: list) -> None:
        """Otra ventana de DB (con el tamaño nuevo) que abre las mismas bases; ésta se cierra
        después. La nueva espera a que ésta suelte su candado (`CHIMERA_REABRIENDO`, ver `app.run`)."""
        programa, argumentos = ipc.launch_command("db", {"cmd": "reabrir", "bases": [dict(b) for b in bases]})
        banderas = 0
        if os.name == "nt":
            banderas = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        subprocess.Popen([programa, *argumentos], env={**os.environ, "CHIMERA_REABRIENDO": "1"},
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=banderas, close_fds=True)

    @Slot(str)
    def panorama(self, ruta: str) -> None:
        self._estudiar(ruta, dbpanorama.panorama, lambda d: self.panoramaListo.emit(ruta, d))

    @Slot("QVariantList", float, float, result="QVariantList")
    def repartir(self, filas: list, ancho: float, alto: float) -> list:
        """El mapa del panorama: [x, y, ancho, alto] por tabla, el área por sus filas."""
        return dbpanorama.repartir(dbpanorama.pesos(list(filas)), ancho, alto)

    # ── gráficas ────────────────────────────────────────────────────────────
    @Slot(str, str, "QVariantMap", str, bool, result=int)
    def graficar(self, ruta: str, tabla: str, pedido: dict, sql_libre: str, conocer: bool) -> int:
        """En el hilo de la base y en SÓLO LECTURA; llega por `graficaLista(petición, datos)`.
        Con `conocer` (la primera vez) trae también qué es cada columna y un eje elegido."""
        self._peticion += 1
        peticion = self._peticion
        conexion = self._conexiones.get(_clave(ruta))
        datos = self._esquemas.get(_clave(ruta))
        info = Esquema.desde_dict(datos).tabla(tabla) if datos else None
        if conexion is None or info is None:
            self.graficaLista.emit(peticion, {"error": "La tabla no está abierta."})
            return peticion
        p = graficas.Pedido.desde_dict(dict(pedido))
        conexion.pedir(lambda m: graficas.graficar(m, info, p, sql_libre, conocer),
                       lambda r, e: self.graficaLista.emit(peticion, r if e is None else {"error": e.mensaje}))
        return peticion

    # ── con CODE: dónde se usa una tabla ────────────────────────────────────
    @Slot(str, result="QVariantMap")
    def usosDondeBuscar(self, ruta: str) -> dict:
        """El proyecto (o carpeta) donde buscar el código de esta base; {} si hay que preguntar."""
        return usos.donde_buscar(ruta)

    @Slot(str, result="QVariantList")
    def usosOpciones(self, ruta: str) -> list:
        return usos.opciones(ruta)

    @Slot(str, str, str, result="QVariantMap")
    def usosElegir(self, ruta: str, proyecto: str, carpeta: str) -> dict:
        return usos.elegir(ruta, proyecto, carpeta)

    @Slot(str, str, str, result=int)
    def buscarUsos(self, ruta: str, tabla: str, carpeta: str) -> int:
        """En un hilo aparte (no ocupa la conexión a la base); llega por `usosListos`."""
        for peticion in self._busquedas:
            self._busquedas[peticion] = True
        self._peticion += 1
        peticion = self._peticion
        self._busquedas[peticion] = False
        datos = self._esquemas.get(_clave(ruta))
        info = Esquema.desde_dict(datos).tabla(tabla) if datos else None
        nombre = usos.nombre_a_buscar(tabla, info.esquema if info else "")

        def hecho(resultado, error):
            self._busquedas.pop(peticion, None)
            self.usosListos.emit(peticion, resultado if error is None else {"error": str(error)})

        self._tareas.lanzar(lambda: usos.buscar(carpeta, nombre, cancelado=lambda: self._busquedas.get(peticion, True)),
                            hecho)
        return peticion

    @Slot(str, result="QVariant")
    def textoDeCode(self, ruta: str):
        """El texto de un .sql que mandó CODE (ver `db/destinos.py:guardar_texto`), o null."""
        return destinos.leer_texto(ruta)

    @Slot(str, int)
    def abrirEnCode(self, ruta: str, linea: int) -> None:
        """Un archivo en CODE, en esa línea: dentro de su proyecto si es de la biblioteca (con
        su árbol), si no, en una ventana sólo para él. CODE se abre si no lo estaba."""
        dentro = registry.project_for_path(Path(ruta))
        if dentro is not None:
            mensaje = {"cmd": "openFile", "project": dentro[0].name, "path": dentro[1], "line": linea}
        else:
            mensaje = {"cmd": "soloArchivo", "path": str(Path(ruta)), "line": linea}
        ipc.send("code", mensaje)

    @Slot(str, str, result="QVariantMap")
    def dependientes(self, ruta: str, tabla: str) -> dict:
        datos = self._esquemas.get(_clave(ruta))
        return dbdiagrama.dependientes(Esquema.desde_dict(datos), tabla) if datos else {}

    # ── el editor SQL ───────────────────────────────────────────────────────
    @Slot(str, result="QVariantList")
    def analizar(self, texto: str) -> list:
        return self.analizarEn("", texto)

    @Slot(str, str, result="QVariantList")
    def analizarEn(self, ruta: str, texto: str) -> list:
        """Las sentencias del texto: dónde están, qué hacen y si hay que confirmarlas.
        En MySQL la barra invertida escapa dentro de las cadenas: un `;` tras `\\'` no corta."""
        return [{"texto": s.texto, "inicio": s.inicio, "fin": s.fin, "clase": dbsql.clasificar(s.texto),
                 "riesgo": dbsql.riesgo(s.texto) or {}}
                for s in dbsql.dividir(texto, barra=ruta.startswith("mysql://"))]

    @Slot(str, int, result="QVariantMap")
    def sentenciaEn(self, texto: str, posicion: int) -> dict:
        return self.sentenciaEnDe("", texto, posicion)

    @Slot(str, str, int, result="QVariantMap")
    def sentenciaEnDe(self, ruta: str, texto: str, posicion: int) -> dict:
        s = dbsql.sentencia_en(texto, posicion, barra=ruta.startswith("mysql://"))
        if s is None:
            return {}
        return {"texto": s.texto, "inicio": s.inicio, "fin": s.fin, "clase": dbsql.clasificar(s.texto),
                "riesgo": dbsql.riesgo(s.texto) or {}}

    @Slot(str, "QVariantList", result=int)
    def ejecutar(self, ruta: str, sentencias: list) -> int:
        return self.ejecutarCon(ruta, sentencias, {})

    @Slot(str, "QVariantList", "QVariantMap", result=int)
    def ejecutarCon(self, ruta: str, sentencias: list, opciones: dict) -> int:
        """Ejecuta, en orden y en el hilo de la base, [{texto, inicio, fin}] y mide cada una.
        Opciones: `seguir` (no pararse en un error) y `ensayo` (todo dentro de una transacción
        que se deshace al final). Llega por `ejecutado(peticion, resultados)`."""
        conexion = self._conexiones.get(_clave(ruta))
        self._peticion += 1
        peticion = self._peticion
        if conexion is None:
            self.ejecutado.emit(peticion, [{"tipo": "error", "mensaje": "La base no está abierta."}])
            return peticion
        lista = [(str(s["texto"]), int(s.get("inicio", 0)), int(s.get("fin", 0))) for s in sentencias]
        clave = _clave(ruta)
        seguir, ensayo = bool(opciones.get("seguir")), bool(opciones.get("ensayo"))
        if ensayo and any(dbsql.clasificar(t) == dbsql.TRANSACCION for t, *_ in lista):
            self.ejecutado.emit(peticion, [{"tipo": "error", "sql": "", "inicio": 0, "fin": 0,
                                            "mensaje": "En un ensayo no caben BEGIN, COMMIT ni ROLLBACK: "
                                                       "ya va todo en una transacción que se deshace sola."}])
            return peticion

        def trabajo(motor):
            hechos, aviso = [], ""
            dentro = motor.en_transaccion
            if ensayo:
                if motor.nombre == "mysql" and any(dbsql.clasificar(t) == dbsql.ESTRUCTURA for t, *_ in lista):
                    aviso = ("Ojo: en MySQL, CREATE, ALTER y DROP confirman la transacción por su cuenta; "
                             "eso NO se deshace al terminar el ensayo.")
                motor.ejecutar("SAVEPOINT chimera_ensayo" if dentro else
                               ("START TRANSACTION" if motor.nombre == "mysql" else "BEGIN"), 1)
            try:
                for i, (texto, inicio, fin) in enumerate(lista):
                    medidor = dbmedir.Medidor(motor)
                    reloj = time.perf_counter()
                    try:
                        medidor.antes()
                        resultado = motor.ejecutar(texto, PAGINA)
                        medida = medidor.despues(resultado)
                        if ensayo and resultado.cursor:
                            # Al deshacer se cierran los cursores: se queda la primera página.
                            motor.soltar(resultado.cursor)
                            resultado.cursor, resultado.mas = 0, False
                        hechos.append((texto, inicio, fin, resultado, None, medida))
                    except Exception as e:      # ErrorDeBase y el «una sentencia cada vez» de sqlite3
                        # Lo que tardó en fallar también cuenta (como en dbfiddle).
                        hechos.append((texto, inicio, fin, None, getattr(e, "mensaje", str(e)),
                                       {"total_ms": round((time.perf_counter() - reloj) * 1000, 3)}))
                        if getattr(e, "cancelada", False) or not seguir:
                            break
                        if dentro or ensayo:
                            # En PostgreSQL una transacción con un error no admite nada más.
                            if motor.nombre == "postgres" and motor.en_transaccion:
                                break
                    if len(lista) > 1:
                        self.progreso.emit(peticion, i + 1, len(lista))
            finally:
                if ensayo:
                    try:
                        if dentro:
                            motor.ejecutar("ROLLBACK TO SAVEPOINT chimera_ensayo", 1)
                            motor.ejecutar("RELEASE SAVEPOINT chimera_ensayo", 1)
                        else:
                            motor.ejecutar("ROLLBACK", 1)
                    except Exception:
                        pass
            if clave not in self._versiones:
                try:
                    self._versiones[clave] = motor.version()
                except Exception:
                    self._versiones[clave] = ""
            return hechos, aviso

        def hecho(salida_trabajo, error):
            hechos, aviso = salida_trabajo or ([], "")
            servidor = self._versiones.get(clave, "")
            salida = []
            if error is not None:
                salida.append({"tipo": "error", "mensaje": error.mensaje, "sql": "", "inicio": 0, "fin": 0})
            for texto, inicio, fin, resultado, fallo, medida in hechos:
                base = {"sql": texto, "inicio": inicio, "fin": fin, "ensayo": ensayo, "servidor": servidor}
                if fallo is not None:
                    if not ensayo:
                        historial.anotar(ruta, texto, 0, error=fallo)
                        auditoria.anotar(ruta, texto, error=fallo)
                    salida.append({**base, "tipo": "error", "mensaje": fallo,
                                   "msExacto": (medida or {}).get("total_ms", 0)})
                    continue
                ms = int(resultado.duracion * 1000)
                base["medida"] = medida or {}
                base["msExacto"] = (medida or {}).get("total_ms", resultado.duracion * 1000)
                if resultado.columnas:
                    modelo = ModeloDatos(conexion, ruta, self)
                    self._modelos.append(modelo)
                    modelo.abrir_resultado(texto, resultado)
                    if not ensayo:
                        historial.anotar(ruta, texto, ms, len(resultado.filas))
                        auditoria.anotar(ruta, texto, len(resultado.filas), ms)     # p. ej. un RETURNING
                    salida.append({**base, "tipo": "filas", "modelo": modelo, "ms": ms,
                                   "filas": len(resultado.filas), "mas": resultado.mas,
                                   "transaccion": resultado.transaccion and not ensayo})
                else:
                    if not ensayo:
                        historial.anotar(ruta, texto, ms, resultado.afectadas)
                        auditoria.anotar(ruta, texto, resultado.afectadas, ms)
                    salida.append({**base, "tipo": "hecho", "ms": ms, "afectadas": resultado.afectadas,
                                   "clase": dbsql.clasificar(texto),
                                   "transaccion": resultado.transaccion and not ensayo})
            if ensayo and hechos:
                salida.append({"tipo": "ensayo", "sql": "", "inicio": 0, "fin": 0,
                               "mensaje": "Ensayo: todo se deshizo, la base sigue como estaba." +
                                          (" " + aviso if aviso else "")})
            # Algo cambió la estructura: el navegador tiene que verlo.
            if any(dbsql.clasificar(t) == dbsql.ESTRUCTURA for t, *_ in hechos):
                self.recargarEsquema(ruta)
            self.ejecutado.emit(peticion, salida)

        conexion.pedir(trabajo, hecho)
        return peticion

    # ── formato, completar, plan y pruebas ──────────────────────────────────
    def _catalogo(self, ruta: str) -> dbcompletar.Catalogo | None:
        datos = self._esquemas.get(_clave(ruta))
        if datos is None:
            return None
        guardado = self._catalogos.get(_clave(ruta))
        if guardado is None or guardado[0] != id(datos):
            guardado = (id(datos), dbcompletar.Catalogo(datos))
            self._catalogos[_clave(ruta)] = guardado
        return guardado[1]

    @Slot(str, str, result=str)
    def formatear(self, texto: str, ruta: str) -> str:
        """El SQL ordenado (ver `db/formato.py`); los nombres de la base no se pasan a mayúsculas."""
        nombres = set()
        for t in self._esquemas.get(_clave(ruta), {}).get("tablas", []):
            nombres.add(t["nombre"].lower())
            nombres.update(c["nombre"].lower() for c in t.get("columnas", []))
        return dbformato.formatear(texto, 4, nombres)

    def _usos(self) -> dict[str, int]:
        if self._usos_completar is None:
            self._usos_completar = dbcompletar.cargar_usos()
        return self._usos_completar

    @Slot(str, str, int, bool, result="QVariantMap")
    def completar(self, ruta: str, texto: str, posicion: int, forzado: bool) -> dict:
        """Sugerencias para el cursor: {lista: [{texto, insertar, tipo, detalle, ayuda, marcas}], largo}."""
        try:
            return dbcompletar.completar(texto, posicion, self._catalogo(ruta), forzado, self._usos())
        except Exception:
            return {"lista": [], "largo": 0}

    @Slot(str, str)
    def completado(self, tipo: str, texto: str) -> None:
        """Se eligió una propuesta: la próxima vez sale más arriba."""
        if not texto:
            return
        usos = self._usos()
        dbcompletar.apuntar_uso(usos, tipo, texto)
        try:
            dbcompletar.guardar_usos(usos)
        except OSError:
            pass

    @Slot(str, str, int, result="QVariantMap")
    def firma(self, ruta: str, texto: str, posicion: int) -> dict:
        """La función en cuyos paréntesis está el cursor (ver `completar.firma`); {} si ninguna."""
        catalogo = self._catalogo(ruta)
        try:
            return dbcompletar.firma(texto, posicion, catalogo.motor if catalogo else "sqlite")
        except Exception:
            return {}

    @Slot(str, str, int, result=str)
    def tablaEn(self, ruta: str, texto: str, posicion: int) -> str:
        """La tabla cuyo nombre o alias está en `posicion` (para abrirla con Ctrl+clic); «» si ninguna."""
        try:
            return dbcompletar.tabla_en(texto, posicion, self._catalogo(ruta))
        except Exception:
            return ""

    @Slot(str, str, bool, result=int)
    def analizarPlan(self, ruta: str, sql: str, ejecutar: bool) -> int:
        """El plan de una sentencia (`ejecutar`: medirla de verdad, deshaciéndola). Llega por `planListo`."""
        conexion = self._conexiones.get(_clave(ruta))
        self._peticion += 1
        peticion = self._peticion
        if conexion is None:
            self.planListo.emit(peticion, {"error": "La base no está abierta."})
            return peticion

        def hecho(plan, error):
            self.planListo.emit(peticion, {"error": error.mensaje} if error is not None else plan)

        conexion.pedir(lambda m: dbplan.analizar(m, sql, ejecutar), hecho)
        return peticion

    @Slot(str, str, int, result=int)
    def ejecutarPruebas(self, ruta: str, texto: str, posicion: int) -> int:
        """Todas las pruebas del texto, o sólo la del cursor si `posicion` ≥ 0. Llega por `pruebasListas`."""
        conexion = self._conexiones.get(_clave(ruta))
        self._peticion += 1
        peticion = self._peticion
        if conexion is None:
            self.pruebasListas.emit(peticion, {"error": "La base no está abierta."})
            return peticion
        if posicion >= 0:
            texto = dbpruebas.prueba_en(texto, posicion)

        def hecho(salida, error):
            self.pruebasListas.emit(peticion, {"error": error.mensaje} if error is not None else salida)

        conexion.pedir(lambda m: dbpruebas.ejecutar(m, texto, lambda h, t: self.progreso.emit(peticion, h, t)),
                       hecho)
        return peticion

    @Slot(result=str)
    def ayudaPruebas(self) -> str:
        return dbpruebas.AYUDA

    @Slot(str, result="QVariantMap")
    def leerSql(self, url: str) -> dict:
        """Un archivo .sql para el editor: {ok, texto, ruta, nombre} o {ok: False, error}."""
        ruta = _local_path(url)
        if ruta is None:
            return {"ok": False, "error": "Falta el archivo."}
        try:
            if ruta.stat().st_size > 20 * 1024 * 1024:
                return {"ok": False, "error": f"{ruta.name} pasa de 20 MB: demasiado para el editor."}
            datos = ruta.read_bytes()
        except OSError as e:
            return {"ok": False, "error": f"No se pudo leer {ruta.name}: {e.strerror or e}"}
        for codificacion in ("utf-8-sig", "cp1252"):
            try:
                texto = datos.decode(codificacion)
                break
            except UnicodeDecodeError:
                continue
        else:
            texto = datos.decode("utf-8", "replace")
        return {"ok": True, "texto": texto.replace("\r\n", "\n"), "ruta": str(ruta), "nombre": ruta.name}

    @Slot(str, str, result="QVariantMap")
    def guardarSql(self, url: str, texto: str) -> dict:
        ruta = _local_path(url)
        if ruta is None:
            return {"ok": False, "error": "Falta el archivo."}
        if not ruta.suffix:
            ruta = ruta.with_suffix(".sql")
        try:
            ruta.write_text(texto, encoding="utf-8")
        except OSError as e:
            return {"ok": False, "error": f"No se pudo guardar {ruta.name}: {e.strerror or e}"}
        return {"ok": True, "ruta": str(ruta), "nombre": ruta.name}

    @Slot(str, result="QVariantList")
    def historial(self, ruta: str) -> list:
        return historial.leer(ruta)

    @Slot(str, result="QVariantList")
    def nombres(self, ruta: str) -> list:
        """Para completar en el editor: [{texto, tipo («tabla», «vista», «columna»), de}]."""
        salida, vistas = [], set()
        for t in self._esquemas.get(_clave(ruta), {}).get("tablas", []):
            salida.append({"texto": t["nombre"], "tipo": t["tipo"], "de": ""})
            for c in t.get("columnas", []):
                if (c["nombre"], t["nombre"]) not in vistas:
                    vistas.add((c["nombre"], t["nombre"]))
                    salida.append({"texto": c["nombre"], "tipo": "columna", "de": t["nombre"]})
        return salida

    # ── copias de seguridad ─────────────────────────────────────────────────
    @Slot(str)
    def copiaDeSeguridad(self, ruta: str) -> None:
        conexion = self._conexiones.get(_clave(ruta))
        if conexion is None:
            return
        programa = copias.programas().get(ruta, {})

        def hecho(resultado, error):
            self.aviso.emit(f"No se pudo copiar: {getattr(error, 'mensaje', error)}" if error is not None
                            else f"Copia guardada en {resultado['copia']}")

        # Con su propia conexión y sin límite por sentencia, como las de ADMINISTRAR.
        self.empresa._hacer_copia(ruta, conexion.motor, "manual", int(programa.get("guardar") or copias.GUARDADAS),
                                  self.empresa._raiz(ruta), False, hecho)

    @Slot(str)
    def abrirCopias(self, ruta: str) -> None:
        carpeta = copias.carpeta(ruta)
        carpeta.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(carpeta)))

    # ── lo de siempre ───────────────────────────────────────────────────────
    @Slot(result="QVariantList")
    def recientes(self) -> list:
        return recientes.leer()

    @Slot(str)
    def olvidarReciente(self, ruta: str) -> None:
        recientes.olvidar(ruta)

    @Slot(result="QVariantList")
    def extensiones(self) -> list:
        """Para el filtro del diálogo de abrir: «*.db *.sqlite …»."""
        return ["*" + e for e in archivo.EXTENSIONES]

    @Slot(result="QVariantMap")
    def coloresSintaxis(self) -> dict:
        """Los de CODE: el SQL se lee igual en el editor y aquí."""
        return dict(SINTAXIS_CODE)

    @Slot(str, result=str)
    def localPath(self, url: str) -> str:
        path = _local_path(url)
        return str(path) if path is not None else ""

    @Slot(str, result=str)
    def rutaNativa(self, ruta: str) -> str:
        """La ruta como la escribe Windows (barras invertidas)."""
        return str(Path(ruta)) if ruta else ""

    @Slot(str)
    def copyText(self, texto: str) -> None:
        QGuiApplication.clipboard().setText(texto)

    @Slot(str)
    def mostrarEnCarpeta(self, ruta: str) -> None:
        """El Explorador con el archivo elegido."""
        if sys.platform == "win32":
            subprocess.Popen(["explorer", "/select,", str(Path(ruta))])
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(ruta).parent)))
