"""
test_arbol_vivo.py — el árbol de CODE al día con lo que pasa fuera: el vigía de la carpeta
(crear, borrar, renombrar; no lo de build/.git ni el contenido; una ráfaga, un aviso) y las filas
de un proyecto (lo indexado que sigue en disco + lo nuevo que el índice aún no sabe).
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEventLoop

from ..ui.vigia_carpeta import Vigia, cuenta


def _app():
    return QCoreApplication.instance() or QCoreApplication([])


def _bombear(segundos: float) -> None:
    fin = time.perf_counter() + segundos
    while time.perf_counter() < fin:
        QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 20)


class Cuenta(unittest.TestCase):
    def test_lo_de_build_git_y_temporales_no_cuenta(self):
        self.assertTrue(cuenta("src/nuevo.py"))
        self.assertFalse(cuenta("build/x.obj"))
        self.assertFalse(cuenta(".git/index.lock"))
        self.assertFalse(cuenta("src/node_modules/a/b.js"))
        self.assertFalse(cuenta("~$informe.docx"))
        self.assertFalse(cuenta("a.py.tmp"))


@unittest.skipUnless(sys.platform == "win32", "el vigía de Windows (ReadDirectoryChangesW)")
class VigiaWindows(unittest.TestCase):
    def setUp(self):
        _app()
        self.dir = tempfile.mkdtemp(prefix="vigia_")
        os.makedirs(os.path.join(self.dir, "src"))
        os.makedirs(os.path.join(self.dir, "build"))
        self.v = Vigia()
        self.avisos = []
        self.v.cambio.connect(self.avisos.append)
        self.v.vigilar(self.dir)
        _bombear(0.3)

    def tearDown(self):
        self.v.parar()
        _bombear(0.1)
        shutil.rmtree(self.dir, ignore_errors=True)

    def esperar_aviso(self, segundos: float = 2.0) -> int:
        fin = time.perf_counter() + segundos
        while time.perf_counter() < fin and not self.avisos:
            _bombear(0.05)
        _bombear(0.4)                       # que no llegue otro de la misma ráfaga
        n, self.avisos[:] = len(self.avisos), []
        return n

    def test_crear_borrar_y_renombrar_avisan(self):
        ruta = os.path.join(self.dir, "src", "nuevo.py")
        Path(ruta).write_text("x", encoding="utf-8")
        self.assertEqual(self.esperar_aviso(), 1)
        os.rename(ruta, ruta + ".bak.py")
        self.assertEqual(self.esperar_aviso(), 1)
        os.remove(ruta + ".bak.py")
        self.assertEqual(self.esperar_aviso(), 1)

    def test_una_rafaga_avisa_una_vez(self):
        for i in range(40):
            Path(self.dir, f"r{i}.txt").write_text("x", encoding="utf-8")
        self.assertEqual(self.esperar_aviso(), 1)

    def test_build_y_el_contenido_no_avisan(self):
        Path(self.dir, "build", "a.obj").write_text("x", encoding="utf-8")
        Path(self.dir, "src", "b.py").write_text("x", encoding="utf-8")
        self.esperar_aviso()
        with open(Path(self.dir, "src", "b.py"), "a", encoding="utf-8") as f:
            f.write("más")
        Path(self.dir, "build", "c.obj").write_text("x", encoding="utf-8")
        self.assertEqual(self.esperar_aviso(1.0), 0)

    def test_lo_escrito_llega_aparte_con_su_ruta(self):
        ruta = Path(self.dir, "src", "b.py")
        ruta.write_text("x", encoding="utf-8")
        self.esperar_aviso()
        tocados = []
        self.v.tocados.connect(tocados.extend)
        with open(ruta, "a", encoding="utf-8") as f:
            f.write("más")
        Path(self.dir, "build", "c.obj").write_text("x", encoding="utf-8")
        fin = time.perf_counter() + 2
        while time.perf_counter() < fin and not tocados:
            _bombear(0.05)
        _bombear(0.3)
        self.assertEqual({os.path.normcase(t) for t in tocados}, {os.path.normcase(str(ruta))})

    def test_cambiar_de_carpeta_o_parar_suelta_la_anterior(self):
        otra = tempfile.mkdtemp(prefix="vigia_otra_")
        try:
            self.v.vigilar(otra)
            _bombear(0.3)
            Path(self.dir, "src", "viejo.py").write_text("x", encoding="utf-8")
            self.assertEqual(self.esperar_aviso(1.0), 0)
            Path(otra, "nuevo.py").write_text("x", encoding="utf-8")
            self.assertEqual(self.esperar_aviso(), 1)
            self.v.parar()
            _bombear(0.3)
            self.assertEqual(sum(t.name == "vigia-carpeta" and t.is_alive() for t in threading.enumerate()), 0)
        finally:
            shutil.rmtree(otra, ignore_errors=True)


class FilasDeProyecto(unittest.TestCase):
    def test_lo_indexado_que_sigue_y_lo_nuevo_que_el_indice_no_sabe(self):
        from ..ui.bridge import _filas_proyecto
        with tempfile.TemporaryDirectory() as d:
            raiz = Path(d)
            (raiz / "src").mkdir()
            (raiz / "src" / "a.py").write_text("x = 1\n", encoding="utf-8")
            (raiz / "src" / "nuevo.py").write_text("y = 2\n", encoding="utf-8")
            (raiz / "README.md").write_text("# r\n", encoding="utf-8")
            indice = [("src/a.py", "core", "Python"), ("src/borrado.py", "core", "Python")]
            filas = {f["path"]: f for f in _filas_proyecto(raiz, indice)}
            self.assertEqual(set(filas), {"src/a.py", "src/nuevo.py", "README.md"})
            self.assertEqual(filas["src/nuevo.py"]["folder"], "src")
            self.assertEqual(filas["README.md"]["folder"], "(raíz)")

    def test_carpeta_y_nombre_de_verdad_cualquier_extension_y_carpetas_vacias(self):
        # Stoic: casi todo en client/ → el índice quitaba «client» de las carpetas, todo client/
        # salía en la raíz y server/index.js colgaba de ella como «server/index.js».
        from ..ui.bridge import _filas_proyecto
        with tempfile.TemporaryDirectory() as d:
            raiz = Path(d)
            for rel in ("client/main.js", "client/index.js", "server/index.js", "admin.json",
                        "Change.txt", "stoic", "client/node_modules/x/y.js"):
                (raiz / rel).parent.mkdir(parents=True, exist_ok=True)
                (raiz / rel).write_text("x", encoding="utf-8")
            (raiz / "nueva" / "dentro").mkdir(parents=True)
            indice = [("client/main.js", "core", "JavaScript"), ("client/index.js", "core", "JavaScript"),
                      ("server/index.js", "core", "JavaScript")]
            filas = _filas_proyecto(raiz, indice)
            archivos = {f["path"]: f for f in filas if not f.get("vacia")}
            self.assertEqual(set(archivos), {"client/main.js", "client/index.js", "server/index.js",
                                             "admin.json", "Change.txt", "stoic"})
            self.assertEqual((archivos["server/index.js"]["name"], archivos["server/index.js"]["folder"]),
                             ("index.js", "server"))
            self.assertEqual(archivos["client/main.js"]["folder"], "client")
            self.assertEqual(archivos["Change.txt"]["folder"], "(raíz)")
            self.assertEqual([f["folder"] for f in filas if f.get("vacia")], ["nueva/dentro"])


if __name__ == "__main__":
    unittest.main()
