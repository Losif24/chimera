"""
test_interrumpir.py — un solo Ctrl+C basta para cortar lo que corre en la terminal (`ui/interrumpir.py`).

La lógica va con un reloj y un árbol de procesos falsos; la última prueba usa una consola de
verdad (ConPTY) con un `.cmd` dentro de otro, que es lo que hacía pedir Ctrl+C varias veces.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from chimera.ui import interrumpir as I                   # noqa: E402

ES ="¿Desea terminar el trabajo por lotes (S/N)?"


class Reloj:
    def __init__(self) -> None:
        self.t = 100.0

    def __call__(self) -> float:
        return self.t


def lotes(hojas=("cmd.exe",)):
    reloj = Reloj()
    return I.RespondeLotes(hojas=lambda pid: None if hojas is None else list(hojas), reloj=reloj), reloj


class Pregunta(unittest.TestCase):
    def test_tras_un_ctrl_c_contesta_si_a_la_pregunta_de_cmd(self):
        r, _ = lotes()
        r.escrito("\x03")
        self.assertEqual(r.alimentar("^C" + ES, 1), "S\r")

    def test_en_cualquier_idioma_contesta_con_la_primera_letra(self):
        for texto, tecla in (("Terminate batch job (Y/N)? ", "Y"), ("Voulez-vous arrêter la procédure (O/N) ?", "O"),
                             ("Batchvorgang abbrechen (J/N)?", "J")):
            with self.subTest(texto=texto):
                r, _ = lotes()
                r.escrito("\x03")
                self.assertEqual(r.alimentar(texto, 1), tecla + "\r")

    def test_con_secuencias_de_escape_alrededor(self):
        r, _ = lotes()
        r.escrito("\x03")
        self.assertEqual(r.alimentar("\x1b[?25l\x1b[2K" + ES + "\x1b[?25h\x1b[3;44H", 1), "S\r")

    def test_sin_ctrl_c_no_contesta_nunca(self):
        r, _ = lotes()
        self.assertEqual(r.alimentar(ES, 1), "")
        r.escrito("npm run dev\r")
        self.assertEqual(r.alimentar(ES, 1), "")

    def test_si_despues_se_teclea_algo_no_contesta(self):
        # `del *.*` pregunta «(S/N)?» y contestarle sería borrar: lo último fue teclear, no Ctrl+C.
        r, _ = lotes()
        r.escrito("\x03")
        r.escrito("d")
        self.assertEqual(r.alimentar("¿Está seguro (S/N)?", 1), "")

    def test_ctrl_c_pegado_tras_texto_vale_pero_antes_de_texto_no(self):
        r, _ = lotes()
        r.escrito("abc\x03")
        self.assertEqual(r.alimentar(ES, 1), "S\r")
        r, _ = lotes()
        r.escrito("\x03abc")
        self.assertEqual(r.alimentar(ES, 1), "")

    def test_las_respuestas_de_la_propia_terminal_no_cuentan_como_teclear(self):
        r, _ = lotes()
        r.escrito("\x03")
        r.escrito("\x1b[24;80R")          # posición del cursor, que la terminal contesta sola
        r.escrito("\x1b[I")               # foco
        self.assertEqual(r.alimentar(ES, 1), "S\r")

    def test_la_ventana_caduca(self):
        r, reloj = lotes()
        r.escrito("\x03")
        reloj.t += I.VENTANA_S + 1
        self.assertEqual(r.alimentar(ES, 1), "")

    def test_un_servidor_lento_en_cerrar_aun_se_contesta(self):
        r, reloj = lotes()
        r.escrito("\x03")
        reloj.t += I.VENTANA_S - 2
        self.assertEqual(r.alimentar(ES, 1), "S\r")

    def test_la_pregunta_partida_en_dos_trozos(self):
        r, _ = lotes()
        r.escrito("\x03")
        self.assertEqual(r.alimentar("^C¿Desea terminar el trabajo por lotes (S/", 1), "")
        self.assertEqual(r.alimentar("N)?", 1), "S\r")

    def test_una_pregunta_con_mas_texto_detras_ya_no_es_la_pendiente(self):
        r, _ = lotes()
        r.escrito("\x03")
        self.assertEqual(r.alimentar(ES + " S\r\nsiguiente línea", 1), "")

    def test_no_contesta_dos_veces_a_la_misma_pregunta(self):
        r, _ = lotes()
        r.escrito("\x03")
        self.assertEqual(r.alimentar(ES, 1), "S\r")
        self.assertEqual(r.alimentar("", 1), "")
        self.assertEqual(r.alimentar(" S\r\n", 1), "")

    def test_contesta_a_cada_capa_y_la_ventana_se_alarga(self):
        r, reloj = lotes()
        r.escrito("\x03")
        reloj.t += I.VENTANA_S - 1
        self.assertEqual(r.alimentar(ES, 1), "S\r")
        reloj.t += I.REARME_S - 1                      # la capa de fuera pregunta algo después
        self.assertEqual(r.alimentar("\r\n" + ES, 1), "S\r")

    def test_si_queda_algo_que_no_es_cmd_no_contesta(self):
        # El programa que sigue vivo puede tener su propia pregunta: no es asunto nuestro.
        for hojas in (["node.exe"], ["cmd.exe", "python.exe"], [], None):
            with self.subTest(hojas=hojas):
                r, _ = lotes(hojas)
                r.escrito("\x03")
                self.assertEqual(r.alimentar("¿Salir (S/N)?", 1), "")

    def test_si_al_principio_aun_queda_algo_se_mira_otra_vez(self):
        vistas = iter([["node.exe"], ["cmd.exe"]])
        r = I.RespondeLotes(hojas=lambda pid: next(vistas), reloj=Reloj())
        r.escrito("\x03")
        self.assertEqual(r.alimentar(ES, 1), "S\r")


class Arbol(unittest.TestCase):
    #: pid → (padre, nombre)
    TABLA = {1: (0, "explorer.exe"), 10: (1, "pwsh.exe"), 11: (10, "node.exe"), 12: (11, "cmd.exe"),
             13: (11, "worker.exe"), 14: (10, "conhost.exe"), 20: (1, "otro.exe")}

    def test_las_hojas_son_lo_que_corre_de_verdad(self):
        self.assertEqual(sorted(I.hojas_del_arbol(10, self.TABLA)), ["cmd.exe", "worker.exe"])

    def test_la_consola_y_lo_de_otros_arboles_no_cuentan(self):
        self.assertEqual(I.hojas_del_arbol(20, self.TABLA), ["otro.exe"])
        tabla = {1: (0, "cmd.exe"), 2: (1, "conhost.exe")}
        self.assertEqual(I.hojas_del_arbol(1, tabla), ["cmd.exe"])

    def test_un_proceso_que_ya_no_existe(self):
        self.assertIsNone(I.hojas_del_arbol(999, self.TABLA))

    def test_un_ciclo_no_cuelga(self):
        tabla = {1: (2, "a.exe"), 2: (1, "b.exe")}
        self.assertEqual(I.hojas_del_arbol(1, tabla), ["b.exe"])

    @unittest.skipUnless(sys.platform == "win32", "Toolhelp es de Windows")
    def test_con_procesos_de_verdad(self):
        hijo = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"],
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            time.sleep(0.4)
            hojas = I.hojas_del_arbol(os.getpid())
            self.assertIsNotNone(hojas)
            self.assertTrue(any(h.startswith("python") for h in hojas), hojas)
            self.assertIn(hijo.pid, I.procesos())
        finally:
            hijo.kill()
            hijo.wait()
        time.sleep(0.2)
        self.assertNotIn(hijo.pid, I.procesos())


@unittest.skipUnless(sys.platform == "win32", "ConPTY es de Windows")
class ConsolaDeVerdad(unittest.TestCase):
    """Un `.cmd` que lanza otro `.cmd` en su propio cmd.exe (como `npm` con el `next.cmd` de
    node_modules/.bin): cada capa pregunta, y con una sola pulsación debe acabar todo."""

    def setUp(self):
        try:
            import winpty                                  # noqa: F401
        except ImportError:
            self.skipTest("sin pywinpty")
        self.carpeta = Path(tempfile.mkdtemp(prefix="test_interrumpir_"))
        interior = self.carpeta / "interior.cmd"
        interior.write_bytes(b"@echo off\r\necho listo interior\r\nping -n 120 127.0.0.1 >nul\r\n")
        self.exterior = self.carpeta / "exterior.cmd"
        self.exterior.write_bytes(("@echo off\r\ncd /d \"" + str(self.carpeta) + "\"\r\ncmd /d /s /c \""
                                   + str(interior) + "\"\r\nexit /b %errorlevel%\r\n").encode())
        self.pty = None

    def tearDown(self):
        if self.pty is not None:
            try:
                self.pty.terminate(force=True)
            except Exception:
                pass
        shutil.rmtree(self.carpeta, ignore_errors=True)

    def _lanzar(self):
        import winpty
        from chimera.ui.terminal import _ctrl_c_heredable
        with _ctrl_c_heredable():
            self.pty = winpty.PtyProcess.spawn([os.environ.get("ComSpec", "cmd.exe"), "/d", "/c", str(self.exterior)],
                                               cwd=str(self.carpeta), dimensions=(30, 120))
        self.texto = ""
        self.contestadas = []
        self.responde = I.RespondeLotes()

        def leer():
            try:
                while True:
                    trozo = self.pty.read(8192)
                    if not trozo:
                        break
                    self.texto += trozo
                    respuesta = self.responde.alimentar(trozo, self.pty.pid)
                    if respuesta:
                        self.contestadas.append(respuesta)
                        self.pty.write(respuesta)
            except (EOFError, OSError):
                pass

        threading.Thread(target=leer, daemon=True).start()

    def _esperar(self, condicion, segundos):
        fin = time.monotonic() + segundos
        while time.monotonic() < fin:
            if condicion():
                return True
            time.sleep(0.05)
        return condicion()

    def _en_marcha(self):
        """Espera a que el `.cmd` interior escriba y a que `ping` esté corriendo: un Ctrl+C justo al
        arrancar la consola llega como un «^C» escrito, no como la señal."""
        self.assertTrue(self._esperar(lambda: "listo interior" in self.texto, 30), self.texto)
        time.sleep(1.0)

    def test_un_ctrl_c_corta_los_dos_cmd(self):
        self._lanzar()
        self._en_marcha()
        self.responde.escrito("\x03")
        self.pty.write("\x03")
        self.assertTrue(self._esperar(lambda: not self.pty.isalive(), 10),
                        f"sigue vivo tras un Ctrl+C; salida: {self.texto[-200:]!r}")
        self.assertGreaterEqual(len(self.contestadas), 1)

    def test_sin_el_detector_se_queda_esperando_la_respuesta(self):
        """El fallo de origen, para saber que la prueba de arriba prueba algo."""
        self._lanzar()
        self._en_marcha()
        self.pty.write("\x03")                              # sin `escrito`: el detector no está armado
        self.assertTrue(self._esperar(lambda: "(S/N)" in self.texto or "(Y/N)" in self.texto, 10), self.texto)
        time.sleep(1.0)
        self.assertTrue(self.pty.isalive())
        self.assertEqual(self.contestadas, [])


if __name__ == "__main__":
    unittest.main()
