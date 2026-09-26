"""
test_archivos.py — abrir y guardar un archivo desde el editor sin cambiarlo.

Un editor que reescribe lo que no se le ha pedido no es un editor, y esto
pasaba de verdad: `readFile` leía con traducción automática de saltos de
línea y `writeFile` no la deshacía, así que abrir un archivo de un proyecto
Windows y guardarlo convertía sus CRLF en LF. En `MainWindow.cpp` eso eran
17.247 finales de línea cambiados y 17 KB menos, con git dando el archivo
entero por tocado sin que nadie hubiera escrito una letra.

La prueba de fondo es la de siempre para esto: abrir y guardar sin editar
tiene que dejar el archivo **byte a byte** como estaba.
"""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QGuiApplication                   # noqa: E402

_app = QGuiApplication.instance() or QGuiApplication([])

from chimera.ui.bridge import _dominant_newline            # noqa: E402


class SaltoDominante(unittest.TestCase):
    """Qué convención se le atribuye a un archivo."""

    def test_los_tres_casos_limpios(self):
        self.assertEqual(_dominant_newline("a\r\nb\r\n"), "CRLF")
        self.assertEqual(_dominant_newline("a\nb\n"), "LF")
        self.assertEqual(_dominant_newline("a\rb\r"), "CR")

    def test_sin_ningun_salto_vale_lf(self):
        """No dice nada, y LF es lo que el editor usa por dentro: guardarlo
        así no cambia ni un byte."""
        self.assertEqual(_dominant_newline(""), "LF")
        self.assertEqual(_dominant_newline("una linea suelta"), "LF")

    def test_con_mezcla_manda_la_mayoria(self):
        """Un archivo mezclado no tiene respuesta correcta; se hace lo que
        hacen todos: quedarse con la que manda."""
        self.assertEqual(_dominant_newline("a\r\nb\r\nc\n"), "CRLF")
        self.assertEqual(_dominant_newline("a\nb\nc\r\n"), "LF")

    def test_un_cr_dentro_de_un_crlf_no_cuenta_como_cr_suelto(self):
        """`count('\\r')` los ve a los dos; restar los CRLF es lo que separa
        un archivo Windows de uno del Mac de los ochenta."""
        self.assertEqual(_dominant_newline("a\r\nb\r\n"), "CRLF")


class IdaYVuelta(unittest.TestCase):
    """Abrir y guardar sin tocar nada no puede cambiar el archivo."""

    def setUp(self) -> None:
        self.carpeta = Path(tempfile.mkdtemp(prefix="chimera_archivos_"))
        self.addCleanup(shutil.rmtree, self.carpeta, ignore_errors=True)

    def _puente(self):
        """El puente de verdad, apuntando a una carpeta de usar y tirar.

        `Bridge` resuelve las rutas contra el proyecto abierto; aquí no
        hay ninguno, así que se le cambia esa resolución por la carpeta de la
        prueba. Lo que se quiere comprobar es `readFile`/`writeFile`, no de
        dónde sacan la raíz.
        """
        from chimera.ui import bridge as puente
        objeto = puente.Bridge.__new__(puente.Bridge)
        objeto._resolve_editable_path = lambda ruta: self.carpeta / ruta
        return objeto

    def _ida_y_vuelta(self, contenido: bytes, nombre: str) -> bytes:
        (self.carpeta / nombre).write_bytes(contenido)
        puente = self._puente()
        leido = puente.readFile(nombre)
        self.assertTrue(leido["ok"], leido["error"])
        # …y se guarda tal cual, como haría Ctrl+S sin editar nada.
        escrito = puente.writeFile(nombre, leido["text"], leido["newline"])
        self.assertTrue(escrito["ok"], escrito["error"])
        return (self.carpeta / nombre).read_bytes()

    def test_un_archivo_windows_sigue_siendo_windows(self):
        """La regresión: 17.247 finales de línea cambiados por guardar."""
        original = b"#include <a>\r\nint main() {\r\n    return 0;\r\n}\r\n"
        self.assertEqual(self._ida_y_vuelta(original, "win.cpp"), original)

    def test_un_archivo_unix_sigue_siendo_unix(self):
        original = b"def a():\n    return 1\n"
        self.assertEqual(self._ida_y_vuelta(original, "unix.py"), original)

    def test_uno_sin_salto_final_no_gana_uno(self):
        """Añadir el salto que falta también es reescribir el archivo."""
        original = b"solo una linea sin salto"
        self.assertEqual(self._ida_y_vuelta(original, "corto.txt"), original)

    def test_el_editor_recibe_el_texto_ya_normalizado(self):
        """Por dentro se trabaja con `\\n`: el documento de Qt no entiende
        otra cosa, y la columna del cursor contaría de más con los `\\r`."""
        (self.carpeta / "win.cpp").write_bytes(b"a\r\nb\r\n")
        leido = self._puente().readFile("win.cpp")
        self.assertEqual(leido["text"], "a\nb\n")
        self.assertEqual(leido["newline"], "CRLF")

    def test_lo_que_se_escribe_de_nuevo_sale_con_los_saltos_del_archivo(self):
        """Una línea añadida en el editor tiene que salir en CRLF también,
        no dejar el archivo a medias entre las dos convenciones."""
        (self.carpeta / "win.cpp").write_bytes(b"a\r\n")
        puente = self._puente()
        leido = puente.readFile("win.cpp")
        puente.writeFile("win.cpp", leido["text"] + "b\n", leido["newline"])
        self.assertEqual((self.carpeta / "win.cpp").read_bytes(), b"a\r\nb\r\n")

    def test_escribir_y_borrar_lo_mismo_no_es_un_cambio(self):
        """Al cerrar CODE, lo que dejaría el archivo tal cual no pide «Descartar cambios»;
        cambiarle los saltos de línea (aunque el texto sea igual) sí es un cambio."""
        (self.carpeta / "win.cpp").write_bytes(b"a\r\nb\r\n")
        puente = self._puente()
        leido = puente.readFile("win.cpp")
        self.assertTrue(puente.igualQueEnDisco("win.cpp", leido["text"], leido["newline"]))
        self.assertFalse(puente.igualQueEnDisco("win.cpp", leido["text"] + "c", leido["newline"]))
        self.assertFalse(puente.igualQueEnDisco("win.cpp", leido["text"], "LF"))
        self.assertFalse(puente.igualQueEnDisco("no_existe.cpp", "", "LF"))

    def test_lo_que_no_es_utf8_no_se_abre(self):
        """Abrirlo sería poder guardarlo, y guardarlo sería cambiarle la
        codificación a un archivo que no tenía nada malo."""
        (self.carpeta / "latin.txt").write_bytes(b"a\xf1o\n")   # latin-1
        leido = self._puente().readFile("latin.txt")
        self.assertFalse(leido["ok"])
        self.assertIn("UTF-8", leido["error"])


if __name__ == "__main__":
    unittest.main()
