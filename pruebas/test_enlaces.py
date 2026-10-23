"""
test_enlaces.py — qué enlaces se abren en el navegador y cómo (`ui/enlaces.py`, sin ventana).

Las líneas de ejemplo son las que imprimen de verdad Flask, Vite, Django, uvicorn y
`python -m http.server`.
"""
from __future__ import annotations

import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QGuiApplication, QTextDocument  # noqa: E402

_app = QGuiApplication.instance() or QGuiApplication([])

from chimera.ui import bridge                              # noqa: E402
from chimera.ui import enlaces as E                        # noqa: E402
from chimera.ui.edicion import EditorTools                 # noqa: E402


class Normalizar(unittest.TestCase):
    def test_un_servidor_que_escucha_en_todas_partes_se_visita_en_este_equipo(self):
        self.assertEqual(E.normalizar("http://0.0.0.0:8000/"), "http://127.0.0.1:8000/")
        self.assertEqual(E.normalizar("http://[::]:8000"), "http://[::1]:8000")

    def test_con_ip_de_la_red_se_deja_tal_cual(self):
        url = "http://192.168.1.20:5173/app?x=1#parte"
        self.assertEqual(E.normalizar(url), url)
        self.assertEqual(E.normalizar("HTTP://LocalHost:3000/Ruta"), "http://localhost:3000/Ruta")

    def test_sin_esquema_se_asume_http(self):
        self.assertEqual(E.normalizar("localhost:3000"), "http://localhost:3000")
        self.assertEqual(E.normalizar("127.0.0.1:5000/api"), "http://127.0.0.1:5000/api")

    def test_solo_http_y_https(self):
        for url in ("file:///C:/Windows/notepad.exe", "javascript:alert(1)", "ms-settings:network",
                    "ftp://servidor/archivo", "C:\\Users\\yo\\app.py", ""):
            with self.subTest(url=url):
                self.assertIsNone(E.normalizar(url))

    def test_direcciones_rotas(self):
        for url in ("http://999.1.1.1:80", "http://", "http://host:99999", "http://:8080/"):
            with self.subTest(url=url):
                self.assertIsNone(E.normalizar(url))

    def test_la_puntuacion_de_la_frase_no_es_del_enlace(self):
        self.assertEqual(E.normalizar("http://127.0.0.1:5000/."), "http://127.0.0.1:5000/")
        self.assertEqual(E.normalizar("http://localhost:3000)"), "http://localhost:3000")
        self.assertEqual(E.normalizar("http://es.wikipedia.org/wiki/Python_(lenguaje)"),
                         "http://es.wikipedia.org/wiki/Python_(lenguaje)")


class Encontrar(unittest.TestCase):
    def enlaces(self, linea: str) -> list[str]:
        return [url for _d, _h, url in E.encontrar(linea)]

    def test_lo_que_imprimen_los_servidores(self):
        casos = {
            " * Running on http://127.0.0.1:5000": ["http://127.0.0.1:5000"],
            "  ➜  Local:   http://localhost:5173/": ["http://localhost:5173/"],
            "  ➜  Network: http://192.168.1.20:5173/": ["http://192.168.1.20:5173/"],
            "Serving HTTP on 0.0.0.0 port 8000 (http://0.0.0.0:8000/) ...": ["http://127.0.0.1:8000/"],
            "Starting development server at http://127.0.0.1:8000/": ["http://127.0.0.1:8000/"],
            "Uvicorn running on http://127.0.0.1:8000 (Press CTRL+C to quit)": ["http://127.0.0.1:8000"],
            "Listening on 127.0.0.1:8080": ["http://127.0.0.1:8080"],
            "Server running at localhost:3000": ["http://localhost:3000"],
        }
        for linea, esperado in casos.items():
            with self.subTest(linea=linea):
                self.assertEqual(self.enlaces(linea), esperado)

    def test_no_son_enlaces(self):
        for linea in ("  File \"C:\\p\\main.py\", line 12", "src/app.py:10:5", "main.py:80", "12:30:45 listo",
                      "version 1.2.3.4:5", "ws://localhost:3000", "correo@localhost:3000"):
            with self.subTest(linea=linea):
                self.assertEqual(self.enlaces(linea), [])

    def test_un_enlace_con_esquema_no_cuenta_dos_veces(self):
        self.assertEqual(len(E.encontrar("http://localhost:3000/ y http://127.0.0.1:9000/")), 2)
        self.assertEqual(len(E.encontrar("http://localhost:3000/")), 1)

    def test_el_tramo_es_el_del_enlace_sin_la_puntuacion(self):
        linea = "abre (http://localhost:3000/x), luego sigue"
        (desde, hasta, _), = E.encontrar(linea)
        self.assertEqual(linea[desde:hasta], "http://localhost:3000/x")

    def test_por_columna(self):
        linea = "Local: http://localhost:5173/"
        self.assertIsNone(E.en_columna(linea, 2))
        self.assertEqual(E.en_columna(linea, 10)[2], "http://localhost:5173/")
        self.assertIsNone(E.en_columna("sin dos puntos", 3))


class Puertos(unittest.TestCase):
    def test_solo_los_de_este_equipo(self):
        self.assertEqual(E.puerto_de("http://localhost:5173/"), 5173)
        self.assertEqual(E.puerto_de("http://192.168.1.20:3000"), 3000)
        self.assertEqual(E.puerto_de("http://0.0.0.0:8000"), 8000)
        self.assertEqual(E.puerto_de("http://10.0.0.5:9090"), 9090)
        self.assertEqual(E.puerto_de("https://github.com:443/x"), 0)
        self.assertEqual(E.puerto_de("http://8.8.8.8:80"), 0)
        self.assertEqual(E.puerto_de("http://localhost/"), 0, "sin el puerto escrito no se sabe cuál es")

    def test_puertos_de_una_salida(self):
        salida = ("  ➜  Local:   http://localhost:5173/\n  ➜  Network: http://192.168.1.20:5173/\n"
                  "API en 127.0.0.1:8000 y https://example.com/doc")
        self.assertEqual([p for p, _ in E.puertos_en(salida)], [5173, 8000])


class EnElEditor(unittest.TestCase):
    """`EditorTools.urlEn`: Ctrl+clic sobre una dirección web en el código la abre en el navegador."""

    LARGA = "x" * 30000

    def setUp(self):
        self.doc = QTextDocument()
        self.doc.setPlainText("# docs: http://localhost:5173/guia (ver)\n"
                              'print("🙂 http://192.168.1.5:8080/x")\n' + self.LARGA + " http://127.0.0.1:1/")
        self.tools = EditorTools()
        self.tools.usar_documento(self.doc)

    def en(self, marca: str, desplazo: int = 1) -> int:
        """La posición del editor (UTF-16) `desplazo` letras tras `marca`."""
        texto = self.doc.toPlainText()
        return len(texto[:texto.index(marca)].encode("utf-16-le")) // 2 + desplazo

    def test_la_direccion_bajo_el_cursor(self):
        r = self.tools.urlEn(self.en("localhost"))
        self.assertEqual(r["url"], "http://localhost:5173/guia")
        self.assertEqual(self.tools.texto(r["a"], r["b"]), "http://localhost:5173/guia")

    def test_con_emoji_antes_las_posiciones_siguen_siendo_del_editor(self):
        r = self.tools.urlEn(self.en("192.168"))
        self.assertEqual(r["url"], "http://192.168.1.5:8080/x")
        self.assertEqual(self.tools.texto(r["a"], r["b"]), "http://192.168.1.5:8080/x")

    def test_fuera_de_un_enlace_no_hay_nada(self):
        self.assertEqual(self.tools.urlEn(self.en("docs")), {})
        self.assertEqual(self.tools.urlEn(self.en("(ver)")), {})
        self.assertEqual(self.tools.urlEn(self.doc.characterCount() + 50), {})

    def test_una_linea_enorme_no_se_mira(self):
        self.assertEqual(self.tools.urlEn(self.en("127.0.0.1:1")), {})


class Vigilar(unittest.TestCase):
    def test_vite_pinta_el_puerto_en_negrita_a_media_url(self):
        v = E.VigilaPuertos()
        salida = "  \x1b[32m➜\x1b[39m  \x1b[1mLocal\x1b[22m:   \x1b[36mhttp://localhost:\x1b[1m5173\x1b[22m/\x1b[39m\r\n"
        self.assertEqual(v.alimentar(salida), [(5173, "http://localhost:5173/")])

    def test_un_enlace_partido_entre_dos_trozos(self):
        v = E.VigilaPuertos()
        self.assertEqual(v.alimentar("Local: http://local"), [])
        self.assertEqual(v.alimentar("host:\x1b[1"), [])
        self.assertEqual(v.alimentar("m3000\x1b[22m/\r\n"), [(3000, "http://localhost:3000/")])

    def test_una_secuencia_a_medias_no_ensucia_el_enlace(self):
        v = E.VigilaPuertos()
        self.assertEqual(v.alimentar("Local: http://localhost:3000/\x1b[3"), [(3000, "http://localhost:3000/")])

    def test_un_puerto_que_aun_se_escribe_no_se_avisa_a_medias(self):
        v = E.VigilaPuertos()
        avisados = []
        for trozo in ("echo http://127.0.0.1:5", "1", "99", "/", "\r\n"):
            avisados += v.alimentar(trozo)
        self.assertEqual(avisados, [(5199, "http://127.0.0.1:5199/")])

    def test_un_enlace_sin_nada_detras_espera_a_saber_donde_acaba(self):
        v = E.VigilaPuertos()
        self.assertEqual(v.alimentar(" * Running on http://127.0.0.1:5000"), [])
        self.assertEqual(v.alimentar("\r\n"), [(5000, "http://127.0.0.1:5000")])

    def test_cada_puerto_se_avisa_una_vez(self):
        v = E.VigilaPuertos()
        self.assertEqual(len(v.alimentar("Local: http://localhost:5173/ Network: http://192.168.1.20:5173/")), 1)
        self.assertEqual(v.alimentar("Local: http://localhost:5173/\r\n"), [])
        self.assertEqual([p for p, _ in v.alimentar("API en 127.0.0.1:8000\r\n")], [8000])
        v.olvidar()
        self.assertEqual([p for p, _ in v.alimentar("Local: http://localhost:5173/\r\n")], [5173])

    def test_lo_que_no_es_de_este_equipo_o_no_es_un_enlace_se_ignora(self):
        v = E.VigilaPuertos()
        for trozo in ("npm WARN https://registry.npmjs.org/x 200\r\n", "12:30:45 listo\r\n",
                      "\x1b[2J\x1b[H" + "x" * 8000, "ping 8.8.8.8:53"):
            with self.subTest(trozo=trozo[:30]):
                self.assertEqual(v.alimentar(trozo), [])


class AbrirEnElNavegador(unittest.TestCase):
    def test_solo_la_web_llega_al_navegador(self):
        with mock.patch.object(bridge, "QDesktopServices") as navegador:
            navegador.openUrl.return_value = True
            self.assertTrue(bridge.Bridge.abrirUrl(None, "http://0.0.0.0:8000/"))
            for peligro in ("file:///C:/Windows/notepad.exe", "ms-settings:network", "javascript:alert(1)", ""):
                with self.subTest(url=peligro):
                    self.assertFalse(bridge.Bridge.abrirUrl(None, peligro))
        navegador.openUrl.assert_called_once()
        self.assertEqual(navegador.openUrl.call_args.args[0].toString(), "http://127.0.0.1:8000/")


if __name__ == "__main__":
    unittest.main()
