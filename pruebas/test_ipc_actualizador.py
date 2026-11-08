"""
test_ipc_actualizador.py — los tres .exe hablándose y el actualizador.

El canal (`ui/ipc.py`) se prueba de verdad, con una tubería con nombre de
esta misma sesión; el actualizador, con releases de GitHub escritas a mano:
la red no entra en las pruebas.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication                 # noqa: E402
from PySide6.QtGui import QGuiApplication                   # noqa: E402

_app = QGuiApplication.instance() or QGuiApplication([])

from chimera.ui import ipc, updater                        # noqa: E402


def _esperar(condicion, segundos=3.0) -> bool:
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        QCoreApplication.processEvents()
        if condicion():
            return True
        time.sleep(0.01)
    return condicion()


class Canal(unittest.TestCase):
    def setUp(self):
        # Un CHIMERA_HOME propio da nombres de tubería propios: nada de
        # hablar con un Chimera de verdad abierto en esta máquina.
        self._home = tempfile.mkdtemp(prefix="rq_ipc_")
        self._env = mock.patch.dict(os.environ, {"CHIMERA_HOME": self._home})
        self._env.start()

    def tearDown(self):
        self._env.stop()
        shutil.rmtree(self._home, ignore_errors=True)

    def test_nombre_por_rol_y_por_carpeta_de_datos(self):
        self.assertNotEqual(ipc.server_name("code"), ipc.server_name("analysis"))
        with mock.patch.dict(os.environ, {"CHIMERA_HOME": self._home + "_otro"}):
            otro = ipc.server_name("code")
        self.assertNotEqual(ipc.server_name("code"), otro)

    def test_mensaje_en_la_linea_de_ordenes(self):
        args, mensaje = ipc.split_message(["demo", "--mensaje", '{"cmd": "openFile", "line": 3}'])
        self.assertEqual(args, ["demo"])
        self.assertEqual(mensaje, {"cmd": "openFile", "line": 3})
        self.assertEqual(ipc.split_message(["demo"]), (["demo"], None))
        self.assertEqual(ipc.split_message(["--mensaje", "no es json"]), ([], None))

    def test_arranque_en_desarrollo_lleva_comando_y_mensaje(self):
        programa, args = ipc.launch_command("analysis", {"cmd": "focus"})
        self.assertTrue(args[0].endswith("chimera.py"))
        self.assertEqual(args[1:3], ["analisis", ipc.MESSAGE_FLAG])
        self.assertIn('"focus"', args[3])
        self.assertIn(Path(programa).name.lower(), ("python.exe", "pythonw.exe", "python", "pythonw"))

    def test_despedir_no_espera_y_no_se_repite(self):
        # Con candado y sin escuchar (una reserva a medio montar): vuelve al instante y no deja
        # nada en vuelo, para que la vuelta siguiente reintente.
        self.assertTrue(ipc._acquire("db"))
        try:
            inicio = time.monotonic()
            ipc.despedir("db")
            self.assertLess(time.monotonic() - inicio, 0.5)
            self.assertTrue(_esperar(lambda: "db" not in ipc._DESPEDIDAS, 2))
        finally:
            ipc._release("db")
        # Escuchando: le llega «quit» una sola vez aunque se pida en cada vuelta.
        hub = ipc.Hub("analysis")
        recibidos = []
        hub.messageReceived.connect(recibidos.append)
        self.assertTrue(hub.listen())
        try:
            for _ in range(3):
                ipc.despedir("analysis")
            self.assertTrue(_esperar(lambda: recibidos, 3))
            self.assertFalse(_esperar(lambda: len(recibidos) > 1, 0.3))
            self.assertEqual(recibidos, [{"cmd": "quit"}])
        finally:
            hub.close()
        self.assertTrue(_esperar(lambda: "analysis" not in ipc._DESPEDIDAS, 3))

    def test_mensajes_de_ida_y_candado_por_rol(self):
        hub = ipc.Hub("code")
        recibidos = []
        hub.messageReceived.connect(recibidos.append)
        self.assertTrue(hub.listen())
        try:
            self.assertTrue(ipc.is_running("code"))
            self.assertFalse(ipc.is_running("analysis"))
            # Otro proceso: no consigue el candado y entrega dos mensajes, que
            # sólo cuentan como entregados cuando este contesta «ok».
            codigo = ("import json, os; os.environ['QT_QPA_PLATFORM'] = 'offscreen';"
                      "from chimera.ui import ipc;"
                      "print(ipc.Hub('code').listen(), ipc.is_running('code'),"
                      " ipc.deliver('code', json.loads(os.environ['RQ_MSG'])),"
                      " ipc.deliver('code', {'cmd': 'focus'}))")
            otra = subprocess.Popen(
                [sys.executable, "-c", codigo], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                cwd=str(Path(__file__).resolve().parents[2]),
                env={**os.environ, "RQ_MSG": '{"cmd": "openFile", "path": "ñandú/á.py", "line": 7}',
                     "PYTHONIOENCODING": "utf-8"})
            self.assertTrue(_esperar(lambda: otra.poll() is not None, 60))
            salida, errores = otra.communicate()
            self.assertEqual(salida.split(), ["False", "True", "True", "True"], errores)
            self.assertTrue(_esperar(lambda: len(recibidos) == 2))
            self.assertEqual(recibidos[0], {"cmd": "openFile", "path": "ñandú/á.py", "line": 7})
            self.assertEqual(recibidos[1]["cmd"], "focus")
        finally:
            hub.close()
        self.assertFalse(ipc.is_running("code"))
        self.assertFalse(ipc.deliver("code", {"cmd": "focus"}))

    @unittest.skipUnless(sys.platform == "win32", "tuberías con nombre de Windows")
    def test_entrega_rapida_sin_qt_y_a_la_reserva(self):
        """`ch-code archivo` con CODE (o su reserva) abierto: lo pasa por la
        tubería sin cargar Qt, y si no hay nadie no finge haberlo entregado."""
        from chimera import entrega_rapida as rapida
        self.assertEqual(rapida.nombre_tuberia("code"), ipc.server_name("code"))
        archivo = Path(self._home) / "nota ñ.md"
        archivo.write_text("# hola\n", encoding="utf-8")
        self.assertFalse(rapida.intentar(["code", str(archivo)]))
        self.assertFalse(rapida.intentar(["code", "UnProyectoPorNombre"]))
        hub = ipc.Hub(ipc.RESERVA)
        recibidos = []
        hub.messageReceived.connect(recibidos.append)
        self.assertTrue(hub.listen())
        try:
            # A medio montar no escucha: no se le entrega nada ni se le espera.
            empezado = time.monotonic()
            self.assertFalse(rapida.intentar(["code", str(archivo)]))
            self.assertFalse(ipc.deliver_a_reserva("code", {"cmd": "focus"}))
            self.assertLess(time.monotonic() - empezado, 1.0)
            self.assertTrue(hub.reserva_montada())
            resultado = []
            hilo = threading.Thread(target=lambda: resultado.append(rapida.intentar(["code", str(archivo)])))
            hilo.start()
            self.assertTrue(_esperar(lambda: not hilo.is_alive(), 10))
            self.assertEqual(resultado, [True])
            self.assertTrue(_esperar(lambda: len(recibidos) == 1))
            self.assertEqual(recibidos[0], {"cmd": "soloArchivo", "path": str(archivo.resolve())})
            # Sólo la reserva, sin CODE abierto: abrirlo sin nada la despierta, no es otra ventana.
            hilo = threading.Thread(target=lambda: rapida.intentar(["code"]))
            hilo.start()
            self.assertTrue(_esperar(lambda: len(recibidos) == 2, 10))
            self.assertEqual(recibidos[1], {"cmd": "focus"})
            hilo.join(10)
        finally:
            hub.close()

    @unittest.skipUnless(sys.platform == "win32", "tuberías con nombre de Windows")
    def test_abrir_code_otra_vez_es_una_ventana_mas(self):
        """Inicio, Mayús+clic en la barra de tareas o `ch-code` a secas con CODE abierto: una
        ventana nueva (como en cualquier editor). Las demás apps sólo salen al frente."""
        from chimera import entrega_rapida as rapida
        hub = ipc.Hub("code")
        recibidos = []
        hub.messageReceived.connect(recibidos.append)
        self.assertTrue(hub.listen())
        try:
            resultado = []
            hilo = threading.Thread(target=lambda: resultado.append(rapida.intentar(["code"])))
            hilo.start()
            self.assertTrue(_esperar(lambda: not hilo.is_alive(), 10))
            self.assertEqual(resultado, [True])
            self.assertTrue(_esperar(lambda: len(recibidos) == 1))
            self.assertEqual(recibidos[0], {"cmd": "newWindow"})
        finally:
            hub.close()


def _release(tag, *, nombre=None, digest="", size=10):
    assets = [] if nombre is None else [{
        "name": nombre, "size": size, "digest": digest,
        "browser_download_url": f"https://example.invalid/{nombre}",
    }]
    return {"tag_name": tag, "body": "- Arreglos", "published_at": "2026-09-13T10:00:00Z", "assets": assets}


class Actualizador(unittest.TestCase):
    def setUp(self):
        self._dir = Path(tempfile.mkdtemp(prefix="rq_upd_"))
        self._patch = mock.patch.object(updater, "download_dir", lambda: self._dir)
        self._patch.start()

    def tearDown(self):
        self._patch.stop()
        shutil.rmtree(self._dir, ignore_errors=True)

    def test_versiones(self):
        self.assertEqual(updater.parse_version("v3.10.2"), (3, 10, 2))
        self.assertTrue(updater.is_newer("3.1.0", "3.0.9"))
        self.assertTrue(updater.is_newer("v3.0.0.1", "3.0.0"))
        self.assertFalse(updater.is_newer("3.0", "3.0.0"))
        self.assertFalse(updater.is_newer("2.9.9", "3.0.0"))

    def test_elige_el_instalador_y_su_huella(self):
        release = _release("v9.0.0", nombre="ChimeraSetup-9.0.0.exe", digest="sha256:ABC")
        release["assets"].insert(0, {"name": "notas.txt", "size": 1})
        asset = updater.pick_asset(release)
        self.assertEqual(asset["name"], "ChimeraSetup-9.0.0.exe")
        self.assertEqual(asset["sha256"], "abc")
        self.assertIsNone(updater.pick_asset(_release("v9.0.0")))

    def test_estados(self):
        u = updater.Updater()
        u.apply_release(_release("v0.0.1", nombre="ChimeraSetup-0.0.1.exe"))
        self.assertEqual(u.state, "uptodate")
        u.apply_release(_release("v99.0.0"))
        self.assertEqual(u.state, "error")
        u.apply_release(_release("v99.0.0", nombre="ChimeraSetup-99.0.0.exe"))
        self.assertEqual((u.state, u.latestVersion), ("available", "99.0.0"))

    def test_descarga_previa_valida_queda_lista(self):
        datos = b"instalador de mentira"
        (self._dir / "ChimeraSetup-99.0.0.exe").write_bytes(datos)
        huella = "sha256:" + hashlib.sha256(datos).hexdigest()
        u = updater.Updater()
        u.apply_release(_release("v99.0.0", nombre="ChimeraSetup-99.0.0.exe", digest=huella, size=len(datos)))
        self.assertEqual(u.state, "ready")
        # Con otra huella el archivo no vale: hay que volver a bajarlo.
        u2 = updater.Updater()
        u2.apply_release(_release("v99.0.0", nombre="ChimeraSetup-99.0.0.exe",
                                  digest="sha256:" + "0" * 64, size=len(datos)))
        self.assertEqual(u2.state, "available")


class NotasEnElLauncher(unittest.TestCase):
    def test_solo_la_lista_de_cambios_sin_html_ni_imagenes(self):
        import importlib.util
        ruta = Path(__file__).resolve().parents[1] / "commands" / "publicar.py"
        spec = importlib.util.spec_from_file_location("publicar_notas", ruta)
        publicar = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(publicar)
        cuerpo = publicar.notas_release("9.0.0", ["Pestañas fijas", "Arregla el cursor"], sha256="ab" * 32)
        self.assertEqual(updater.resumen_notas(cuerpo), "- Pestañas fijas\n- Arregla el cursor")

    def test_notas_antiguas_y_sin_seccion(self):
        self.assertEqual(updater.resumen_notas("## Chimera 1.0\n\n### Qué cambia\n- A\n- B\n\n### Commits\n- x"),
                         "- A\n- B")
        self.assertEqual(updater.resumen_notas("## Cambios\n\n- C\n\n## Visualización\n<table></table>"), "- C")
        self.assertEqual(updater.resumen_notas('<p align="center"><img src="x.png"></p>\n\nTexto ![i](y.png) suelto'),
                         "Texto  suelto")
        self.assertEqual(updater.resumen_notas(""), "")


class VolverAtras(unittest.TestCase):
    def setUp(self):
        self._dir = Path(tempfile.mkdtemp(prefix="rq_hist_"))
        self._patch = mock.patch.object(updater, "download_dir", lambda: self._dir)
        self._patch.start()

    def tearDown(self):
        self._patch.stop()
        shutil.rmtree(self._dir, ignore_errors=True)

    def _releases(self):
        return [_release("v1.0.0", nombre="RayoSetup.exe"),               # sin instalador válido
                _release("v1.2.0", nombre="ChimeraSetup-1.2.0.exe"),
                dict(_release("v1.3.0", nombre="ChimeraSetup-1.3.0.exe"), draft=True),
                _release("v1.1.0", nombre="ChimeraSetup-1.1.0.exe")]

    def test_historial_ordenado_sin_borradores_ni_releases_vacias(self):
        historia = updater.parse_history(self._releases(), current="1.1.0")
        self.assertEqual([e["version"] for e in historia], ["1.2.0", "1.1.0"])
        self.assertTrue(historia[0]["newer"])
        self.assertTrue(historia[1]["installed"])

    def test_bajar_una_version_ya_descargada_queda_lista(self):
        datos = b"instalador viejo"
        (self._dir / "ChimeraSetup-1.1.0.exe").write_bytes(datos)
        u = updater.Updater()
        releases = [_release("v1.2.0", nombre="ChimeraSetup-1.2.0.exe"),
                    _release("v1.1.0", nombre="ChimeraSetup-1.1.0.exe", size=len(datos),
                             digest="sha256:" + hashlib.sha256(datos).hexdigest())]
        with mock.patch.object(updater, "__version__", "1.2.0"):
            u._history = updater.parse_history(releases, current="1.2.0")
        self.assertTrue(u.downloadVersion("1.1.0"))
        self.assertEqual((u.state, u.targetVersion), ("ready", "1.1.0"))

    def test_no_se_reinstala_la_misma(self):
        u = updater.Updater()
        u._history = updater.parse_history([_release("v1.1.0", nombre="ChimeraSetup-1.1.0.exe")], current="1.1.0")
        self.assertFalse(u.downloadVersion("1.1.0"))

    def test_la_version_omitida_no_se_ofrece(self):
        u = updater.Updater()
        u.setIgnoredVersion("v99.0.0")
        u.apply_release(_release("v99.0.0", nombre="ChimeraSetup-99.0.0.exe"))
        self.assertEqual(u.state, "ignored")
        u.setIgnoredVersion("")
        self.assertEqual(u.state, "available")

    def test_sin_red_no_busca(self):
        u = updater.Updater()
        with mock.patch.dict(os.environ, {"CHIMERA_SIN_RED": "1"}):
            u.check(True)
            u.loadHistory()
        self.assertEqual((u.state, u.historyState), ("idle", "idle"))


class ActualizacionSegura(unittest.TestCase):
    """Que una actualización no deje a medias ni en silencio: registro, comprobación al volver
    a abrir y limpieza de descargas. Nada de esto lanza un instalador de verdad."""

    def setUp(self):
        self._dir = Path(tempfile.mkdtemp(prefix="rq_seg_"))
        self._patches = [mock.patch.object(updater, "download_dir", lambda: self._dir / "dl"),
                         mock.patch.object(updater.registry, "HOME", self._dir)]
        for p in self._patches:
            p.start()
        (self._dir / "dl").mkdir()

    def tearDown(self):
        for p in self._patches:
            p.stop()
        shutil.rmtree(self._dir, ignore_errors=True)

    def test_el_instalador_lleva_registro_y_cierra_lo_que_quede(self):
        linea = updater.argumentos_instalador(Path(r"C:\Users\Mi Usuario\logs\actualizacion.log"))
        self.assertIn("/VERYSILENT", linea)
        self.assertIn("/FORCECLOSEAPPLICATIONS", linea)
        self.assertTrue(linea.endswith(r'/LOG="C:\Users\Mi Usuario\logs\actualizacion.log"'))

    def test_veredictos(self):
        marca = {"de": "1.0.0", "a": "1.1.0", "cuando": 1000.0}
        v = lambda actual, ahora: updater.veredicto_instalacion(marca, actual, ahora)
        self.assertEqual(updater.veredicto_instalacion({}, "1.0.0", 5.0), "")
        self.assertEqual(v("1.1.0", 1005.0), "ok")
        self.assertEqual(v("1.0.0", 1010.0), "curso")
        self.assertEqual(v("1.0.0", 1000.0 + updater.GRACIA_INSTALACION_S + 1), "fallo")
        self.assertEqual(v("0.9.0", 9999.0), "otra")
        self.assertEqual(updater.veredicto_instalacion({"de": "1", "a": "2", "cuando": "x"}, "1", 5.0), "otra")

    def test_marca_ida_y_vuelta(self):
        self.assertEqual(updater.leer_marca(), {})
        self.assertTrue(updater.escribir_marca("9.9.9", "x.exe", ahora=5.0))
        marca = updater.leer_marca()
        self.assertEqual((marca["a"], marca["de"], marca["instalador"]), ("9.9.9", updater.__version__, "x.exe"))
        updater.marca_instalacion().write_text("{roto", encoding="utf-8")
        self.assertEqual(updater.leer_marca(), {})

    def test_resultado_previo_cuenta_el_fallo_y_se_reconoce(self):
        u = updater.Updater()
        self.assertEqual(u.resultadoPrevio()["estado"], "")
        updater.escribir_marca("99.0.0", "x.exe", ahora=time.time() - updater.GRACIA_INSTALACION_S - 5)
        r = u.resultadoPrevio()
        self.assertEqual((r["estado"], r["a"]), ("fallo", "99.0.0"))
        u.reconocerResultado()
        self.assertEqual(u.resultadoPrevio()["estado"], "")

    def test_resultado_previo_ok_y_en_curso(self):
        u = updater.Updater()
        updater.escribir_marca(updater.__version__, "x.exe")
        self.assertEqual(u.resultadoPrevio()["estado"], "ok")
        updater.escribir_marca("99.0.0", "x.exe")
        self.assertEqual(u.resultadoPrevio()["estado"], "")                # aún puede estar instalándose
        self.assertTrue(updater.marca_instalacion().exists())

    def test_reintentar_necesita_el_instalador(self):
        u = updater.Updater()
        self.assertFalse(u.reintentar())
        instalador = self._dir / "dl" / "ChimeraSetup-99.0.0.exe"
        updater.escribir_marca("99.0.0", str(instalador))
        self.assertFalse(u.reintentar())
        instalador.write_bytes(b"x")
        self.assertTrue(u.reintentar())
        self.assertEqual((u.state, u.targetVersion, u.installerPath()), ("ready", "99.0.0", str(instalador)))

    def test_limpieza_deja_solo_lo_que_sirve(self):
        dl = self._dir / "dl"
        viejo, mismo, nuevo = "ChimeraSetup-1.0.0.exe", f"ChimeraUpdate-{updater.__version__}_R-4.6.1-1.exe", "ChimeraSetup-99.0.0.exe"
        for nombre in (viejo, mismo, nuevo, "otra-cosa.txt", "ChimeraSetup-0.5.0.exe.part", "ChimeraSetup-99.1.0.exe.part"):
            (dl / nombre).write_bytes(b"x")
        antiguo = time.time() - updater.PART_CADUCA_S - 60
        os.utime(dl / "ChimeraSetup-0.5.0.exe.part", (antiguo, antiguo))
        sobran = {p.name for p in updater.instaladores_obsoletos(dl)}
        self.assertEqual(sobran, {viejo, mismo, "ChimeraSetup-0.5.0.exe.part"})
        updater.Updater().limpiarDescargas()
        self.assertEqual({p.name for p in dl.iterdir()}, {nuevo, "otra-cosa.txt", "ChimeraSetup-99.1.0.exe.part"})

    def test_no_se_limpia_con_una_instalacion_en_curso(self):
        (self._dir / "dl" / "ChimeraSetup-1.0.0.exe").write_bytes(b"x")
        updater.escribir_marca("99.0.0", "x.exe")
        updater.Updater().limpiarDescargas()
        self.assertEqual(len(list((self._dir / "dl").iterdir())), 1)

    def test_carpeta_inexistente_no_rompe(self):
        self.assertEqual(updater.instaladores_obsoletos(self._dir / "nada"), [])

    def test_arrancado_vale_con_bool_y_con_tupla(self):
        self.assertTrue(updater.arrancado(True))
        self.assertTrue(updater.arrancado((True, 1234)))
        self.assertFalse(updater.arrancado(False))
        self.assertFalse(updater.arrancado((False, 0)))

    def test_instalar_lanza_y_devuelve_true(self):
        # 1.18.2-1.21.0: `ok, _pid = startDetached()` reventaba con el instalador ya lanzado y el
        # launcher no se cerraba. Aquí el «instalador» es pythonw: sin ventana, sale con error.
        programa = Path(sys.executable).with_name("pythonw.exe")
        if not programa.is_file():
            self.skipTest("sin pythonw.exe")
        u = updater.Updater()
        u._state, u._installer, u._target = "ready", str(programa), "99.0.0"
        self.assertTrue(u.install())
        self.assertEqual(updater.leer_marca()["a"], "99.0.0")
        self.assertEqual(len(list((self._dir / "copias").glob("antes-de-99.0.0-*"))), 1)

    def test_copia_los_datos_y_guarda_las_ultimas(self):
        (self._dir / "proyectos.json").write_text('{"X": {}}', encoding="utf-8")
        (self._dir / "sesion_code.json").write_text("{}", encoding="utf-8")
        (self._dir / "logs").mkdir()
        (self._dir / "logs" / "launcher.log").write_text("x", encoding="utf-8")
        hechas = [updater.copiar_datos(v, ahora=1_760_000_000 + i * 60)
                  for i, v in enumerate(("1.9.0", "1.10.0", "1.2.0", "1.21.2", "1.21.3"))]
        quedan = sorted(p.name for p in (self._dir / "copias").iterdir())
        self.assertEqual(quedan, sorted(p.name for p in hechas[-updater.COPIAS_GUARDADAS:]))
        self.assertEqual(sorted(p.name for p in hechas[-1].iterdir()), ["proyectos.json", "sesion_code.json"])
        self.assertEqual((hechas[-1] / "proyectos.json").read_text(encoding="utf-8"), '{"X": {}}')


if __name__ == "__main__":
    unittest.main()
