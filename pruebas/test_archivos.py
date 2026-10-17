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

    def test_lo_que_no_es_texto_no_se_abre(self):
        """Un binario abierto como texto se estropea al guardarlo."""
        (self.carpeta / "datos.bin").write_bytes(b"\x00\x01\x02\xff\xfe\x00\x10")
        leido = self._puente().readFile("datos.bin")
        self.assertFalse(leido["ok"])
        self.assertIn("binario", leido["error"])


class Codificaciones(unittest.TestCase):
    """Un archivo «ANSI» o «Unicode» se abre con sus tildes y vuelve a disco con los mismos bytes."""

    def setUp(self) -> None:
        self.carpeta = Path(tempfile.mkdtemp(prefix="chimera_codif_"))
        self.addCleanup(shutil.rmtree, self.carpeta, ignore_errors=True)
        from chimera.ui import bridge as puente
        self.puente = puente.Bridge.__new__(puente.Bridge)
        self.puente._resolve_editable_path = lambda ruta: self.carpeta / ruta

    def _guardar_sin_tocar(self, nombre: str, crudo: bytes, explicita: bool) -> tuple[dict, bytes]:
        (self.carpeta / nombre).write_bytes(crudo)
        leido = self.puente.readFile(nombre)
        self.assertTrue(leido["ok"], leido["error"])
        if explicita:
            escrito = self.puente.writeFile(nombre, leido["text"], leido["newline"], leido["encoding"])
        else:
            escrito = self.puente.writeFile(nombre, leido["text"], leido["newline"])   # recuerda la que leyó
        self.assertTrue(escrito["ok"], escrito["error"])
        self.assertEqual(escrito["aviso"], "")
        return leido, (self.carpeta / nombre).read_bytes()

    def test_ida_y_vuelta_exacta_de_cada_codificacion(self):
        casos = (
            ("ansi.txt", "canción\r\nñandú\r\n".encode("cp1252"), "Windows 1252", "canción\nñandú\n"),
            ("bom.txt", b"\xef\xbb\xbf" + "canción\n".encode("utf-8"), "UTF-8 con BOM", "canción\n"),
            ("u16.txt", b"\xff\xfe" + "canción\r\n".encode("utf-16-le"), "UTF-16 LE", "canción\n"),
            ("u8.txt", "canción\n".encode("utf-8"), "UTF-8", "canción\n"),
        )
        for nombre, crudo, codificacion, texto in casos:
            for explicita in (True, False):
                with self.subTest(nombre=nombre, explicita=explicita):
                    leido, vuelto = self._guardar_sin_tocar(nombre, crudo, explicita)
                    self.assertEqual((leido["encoding"], leido["text"]), (codificacion, texto))
                    self.assertEqual(vuelto, crudo)

    def test_un_caracter_que_no_cabe_pasa_a_utf8_y_avisa(self):
        (self.carpeta / "viejo.txt").write_bytes("año\n".encode("cp1252"))
        leido = self.puente.readFile("viejo.txt")
        escrito = self.puente.writeFile("viejo.txt", leido["text"] + "→\n", "LF", leido["encoding"])
        self.assertTrue(escrito["ok"])
        self.assertEqual(escrito["encoding"], "UTF-8")
        self.assertIn("→", escrito["aviso"])
        self.assertEqual((self.carpeta / "viejo.txt").read_bytes(), "año\n→\n".encode("utf-8"))

    def test_reabrir_con_otra_codificacion(self):
        (self.carpeta / "dos.txt").write_bytes("canción\n".encode("cp850"))
        automatica = self.puente.readFile("dos.txt")
        self.assertNotEqual(automatica["text"], "canción\n")          # parece 1252: sale mal
        elegida = self.puente.readFileAs("dos.txt", "DOS 850")
        self.assertEqual((elegida["ok"], elegida["text"], elegida["encoding"]), (True, "canción\n", "DOS 850"))
        # La elección a mano se recuerda al volver a abrir y al guardar sin decir nada.
        self.assertEqual(self.puente.readFile("dos.txt")["text"], "canción\n")
        self.puente.writeFile("dos.txt", "canción\nmás\n", "LF")
        self.assertEqual((self.carpeta / "dos.txt").read_bytes(), "canción\nmás\n".encode("cp850"))

    def test_reabrir_con_una_que_no_cuadra_no_abre_nada(self):
        (self.carpeta / "ansi.txt").write_bytes("canción\n".encode("cp1252"))
        fallida = self.puente.readFileAs("ansi.txt", "UTF-8")
        self.assertFalse(fallida["ok"])
        self.assertIn("UTF-8", fallida["error"])
        self.assertFalse(self.puente.readFileAs("ansi.txt", "KOI8-Z")["ok"])

    def test_igual_que_en_disco_con_su_codificacion(self):
        (self.carpeta / "u16.txt").write_bytes(b"\xff\xfe" + "hola\r\n".encode("utf-16-le"))
        leido = self.puente.readFile("u16.txt")
        self.assertTrue(self.puente.igualQueEnDisco("u16.txt", leido["text"], leido["newline"], leido["encoding"]))
        self.assertTrue(self.puente.igualQueEnDisco("u16.txt", leido["text"], leido["newline"]))
        self.assertFalse(self.puente.igualQueEnDisco("u16.txt", "hola", leido["newline"], leido["encoding"]))

    def test_las_reglas_del_proyecto_llegan_al_editor(self):
        (self.carpeta / ".editorconfig").write_text("root = true\n[*.py]\nindent_style = tab\n", encoding="utf-8")
        self.assertEqual(self.puente.editorconfigDe("a.py"), {"estilo": "tabs"})
        self.assertEqual(self.puente.editorconfigDe("a.txt"), {})

    def test_el_menu_de_codificaciones(self):
        nombres = [c["nombre"] for c in self.puente.encodings()]
        self.assertIn("UTF-8", nombres)
        self.assertIn("Windows 1252", nombres)


if __name__ == "__main__":
    unittest.main()
