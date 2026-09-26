"""
test_r.py — Chimera R por dentro: qué se manda a la consola, la ayuda, los recientes,
dónde está el R de Chimera, qué instalador baja el actualizador y lo que piden
`ch-r` y «Abrir con Chimera R».

Lo que necesita R de verdad (`SesionReal`) se salta si este equipo no tiene el
runtime preparado (`python packaging/r_runtime.py`).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

from chimera.cli.commands import encargo_para
from chimera.core.store import registry
from chimera.entrega_rapida import encargo_por_ruta
from chimera.r import ayuda, codigo, recientes, runtime
from chimera.ui import updater

RAIZ = Path(__file__).resolve().parents[1]

SCRIPT = """# datos de ejemplo
library(stats)

limpiar <- function(x) {
  x[!is.na(x)]
}

datos <- data.frame(a = 1:3,
                    b = c("x", "y", "z"))
datos |>
  subset(a > 1) |>
  nrow()
if (nrow(datos) > 2)
  print("grande")
texto <- "no # es comentario"
"""


class Ordenes(unittest.TestCase):
    def test_cada_orden_con_sus_lineas(self):
        self.assertEqual(codigo.ordenes(SCRIPT),
                         [(1, 1), (3, 5), (7, 8), (9, 11), (12, 13), (14, 14)])

    def test_la_del_cursor_aunque_este_en_medio(self):
        self.assertEqual(codigo.orden_en(SCRIPT, 4), (3, 5))        # dentro de la función
        self.assertEqual(codigo.orden_en(SCRIPT, 10), (9, 11))      # a mitad de la tubería
        self.assertEqual(codigo.orden_en(SCRIPT, 13), (12, 13))     # el cuerpo del if

    def test_en_una_linea_vacia_la_siguiente(self):
        self.assertEqual(codigo.orden_en(SCRIPT, 2), (3, 5))
        self.assertEqual(codigo.orden_en(SCRIPT, 0), (1, 1))        # un comentario
        self.assertIsNone(codigo.orden_en(SCRIPT, 99))

    def test_tras_ejecutar_baja_a_la_siguiente(self):
        self.assertEqual(codigo.siguiente_linea(SCRIPT, 5), 7)

    def test_una_cadena_de_varias_lineas_sigue(self):
        self.assertEqual(codigo.ordenes('x <- "uno\ndos"\ny <- 2'), [(0, 1), (2, 2)])

    def test_una_llamada_que_no_es_cabecera_no_sigue(self):
        self.assertEqual(codigo.ordenes("sapply(1:3, function(i) i)\nz <- 1"), [(0, 0), (1, 1)])


class ParaLaConsola(unittest.TestCase):
    def test_corto_se_escribe_tal_cual(self):
        self.assertEqual(codigo.para_consola("\nx <- 1\ny <- 2\n"), "x <- 1\ry <- 2")

    def test_largo_con_tabuladores_o_lineas_enormes_va_por_archivo(self):
        self.assertIsNone(codigo.para_consola("\n".join(f"x{i} <- {i}" for i in range(60))))
        self.assertIsNone(codigo.para_consola("f <- function() {\n\t1\n}"))
        self.assertIsNone(codigo.para_consola("x <- '" + "a" * 2000 + "'"))

    def test_source_con_barras_de_r(self):
        self.assertEqual(codigo.orden_source(r"C:\datos\mi script.R", eco=False),
                         'source("C:/datos/mi script.R", echo = FALSE, max.deparse.length = Inf, encoding = "UTF-8")')


class Ayuda(unittest.TestCase):
    def test_sin_scripts_y_con_enlaces_completos(self):
        html = ('<!DOCTYPE html><html><head><title>R: Arithmetic Mean</title><link rel="stylesheet" href="R.css">'
                '<script>alert(1)</script></head><body><img class="toplogo" src="../../../doc/html/Rlogo.svg" '
                'alt="[R logo]" /><a href="../../stats/html/sd.html">sd</a>'
                '<a href="#ejemplos">x</a><a href="https://cran.r-project.org">cran</a></body></html>')
        limpio = ayuda.limpiar(html, "http://127.0.0.1:5000/library/base/html/mean.html")
        self.assertNotIn("<script", limpio)
        self.assertNotIn("<link", limpio)
        self.assertNotIn("<img", limpio)                    # ni el logo de R: la marca es de Chimera
        self.assertIn('href="http://127.0.0.1:5000/library/stats/html/sd.html"', limpio)
        self.assertIn('href="#ejemplos"', limpio)
        self.assertEqual(ayuda.titulo(html), "Arithmetic Mean")

    def test_solo_se_sigue_dentro_lo_de_esta_sesion(self):
        self.assertTrue(ayuda.es_de_r("http://127.0.0.1:5000/library/base/html/sum.html", 5000))
        self.assertFalse(ayuda.es_de_r("http://127.0.0.1:5001/x", 5000))
        self.assertFalse(ayuda.es_de_r("https://cran.r-project.org", 5000))


class ConHome(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="chimera_r_home_"))
        self.carpeta = Path(tempfile.mkdtemp(prefix="chimera_r_"))
        self._home = mock.patch.object(registry, "HOME", self.home)
        self._home.start()

    def tearDown(self) -> None:
        self._home.stop()
        shutil.rmtree(self.home, ignore_errors=True)
        shutil.rmtree(self.carpeta, ignore_errors=True)


class Recientes(ConHome):
    def test_el_ultimo_primero_sin_repetir(self):
        a, b = self.carpeta / "a.R", self.carpeta / "b.R"
        a.write_text("1", encoding="utf-8")
        b.write_text("2", encoding="utf-8")
        recientes.anotar(str(a))
        recientes.anotar(str(self.carpeta), "carpeta")
        recientes.anotar(str(b))
        recientes.anotar(str(a).upper())                   # en Windows, el mismo archivo
        lista = recientes.leer()
        self.assertEqual([d["nombre"] for d in lista], ["A.R", "b.R", self.carpeta.name])
        self.assertEqual(lista[2]["tipo"], "carpeta")
        recientes.olvidar(str(b))
        self.assertEqual(len(recientes.leer()), 2)

    def test_lo_que_ya_no_esta_se_marca(self):
        recientes.anotar(str(self.carpeta / "borrado.R"))
        self.assertFalse(recientes.leer()[0]["existe"])


class Runtime(ConHome):
    def test_chimera_r_manda(self):
        falso = self.carpeta / "R"
        (falso / "bin" / "x64").mkdir(parents=True)
        (falso / "bin" / "x64" / "Rterm.exe").write_bytes(b"")
        (falso / runtime.MARCA).write_text(json.dumps({"id": "4.6.1-1", "r": "4.6.1"}), encoding="utf-8")
        with mock.patch.dict(os.environ, {"CHIMERA_R": str(falso)}):
            self.assertEqual(runtime.carpeta(), falso)
            self.assertEqual(runtime.version(), "4.6.1")
        self.assertEqual(runtime.programa(falso)[1:], ["--no-save", "--no-restore-data", "--quiet"])

    def test_el_entorno_no_mira_otro_r(self):
        sesion = runtime.nueva_sesion()
        entorno = runtime.entorno(sesion, "4.6.1")
        self.assertTrue(sesion.is_dir() and sesion.name.startswith(f"{os.getpid()}-"))
        for ajena in ("R_HOME", "R_LIBS", "R_LIBS_SITE"):
            self.assertIsNone(entorno[ajena])
        self.assertEqual(entorno["R_PROFILE_USER"], str(runtime.SESION_R))
        self.assertTrue(runtime.SESION_R.is_file())
        biblioteca = Path(entorno["R_LIBS_USER"])
        self.assertEqual(biblioteca, self.home / "r" / "paquetes" / "4.6")
        self.assertTrue(biblioteca.is_dir())            # si no existe, R pregunta si la crea

    def test_limpia_las_sesiones_de_ventanas_que_ya_no_estan(self):
        huerfana = runtime.carpeta_sesiones() / "999999-1"
        huerfana.mkdir(parents=True)
        propia = runtime.nueva_sesion()
        self.assertFalse(huerfana.exists())
        self.assertTrue(propia.exists())


class Encargos(ConHome):
    def test_un_script_se_abre_y_una_carpeta_es_la_de_trabajo(self):
        script = self.carpeta / "analisis.R"
        script.write_text("x <- 1", encoding="utf-8")
        self.assertEqual(encargo_por_ruta("r", "analisis.R", self.carpeta), {"cmd": "abrirScript", "path": str(script)})
        self.assertEqual(encargo_por_ruta("r", ".", self.carpeta), {"cmd": "abrirCarpeta", "folder": str(self.carpeta)})
        mensaje, proyecto = encargo_para("r", "no-existe.R", self.carpeta)
        self.assertEqual(mensaje["cmd"], "focus")
        self.assertIsNone(proyecto)


class Actualizador(unittest.TestCase):
    RELEASE = {"assets": [
        {"name": "ChimeraSetup-1.16.0.exe", "browser_download_url": "u1", "size": 200},
        {"name": "ChimeraUpdate-1.16.0_R-4.6.1-1.exe", "browser_download_url": "u2", "size": 120},
    ]}

    def test_con_el_mismo_r_baja_la_ligera(self):
        self.assertEqual(updater.pick_asset(self.RELEASE, "4.6.1-1")["name"], "ChimeraUpdate-1.16.0_R-4.6.1-1.exe")

    def test_sin_r_o_con_otro_baja_la_completa(self):
        self.assertEqual(updater.pick_asset(self.RELEASE, "")["name"], "ChimeraSetup-1.16.0.exe")
        self.assertEqual(updater.pick_asset(self.RELEASE, "4.5.2-1")["name"], "ChimeraSetup-1.16.0.exe")

    def test_las_de_antes_de_r_siguen_valiendo(self):
        vieja = {"assets": [{"name": "ChimeraSetup-1.15.1.exe", "browser_download_url": "u", "size": 1}]}
        self.assertEqual(updater.pick_asset(vieja, "4.6.1-1")["name"], "ChimeraSetup-1.15.1.exe")


class Instalador(unittest.TestCase):
    def setUp(self) -> None:
        self.iss = (RAIZ / "installer" / "chimera.iss").read_text(encoding="utf-8-sig")

    def test_r_solo_en_el_completo(self):
        bloques = re.findall(r'#if ConR == "1"\n(.*?)#endif', self.iss.replace("\r\n", "\n"), re.S)
        juntos = "\n".join(bloques)
        self.assertIn(r'Source: "build\r_runtime\R\*"; DestDir: "{app}\r"', juntos)
        self.assertIn(r'Type: filesandordirs; Name: "{app}\r"', juntos)     # sin restos del R anterior
        self.assertIn("OutputBaseFilename=ChimeraSetup-", juntos)
        self.assertIn("OutputBaseFilename=ChimeraUpdate-{#MyAppVersion}_R-{#RuntimeR}", self.iss)
        self.assertIsNotNone(updater.LIGERA_RE.match("ChimeraUpdate-1.16.0_R-4.6.1-1.exe"))

    def test_abrir_con_chimera_r(self):
        self.assertIn(r'SystemFileAssociations\.r\shell\ChimeraR\command', self.iss)


def _runtime_de_build() -> Path | None:
    base = RAIZ / "build" / "r_runtime" / "R"
    return base if (base / "bin" / "x64" / "Rterm.exe").is_file() else None


@unittest.skipUnless(_runtime_de_build(), "sin runtime de R preparado (python packaging/r_runtime.py)")
class SesionReal(ConHome):
    """Rterm en una consola sin ventana (ConPTY), con `sesion.R`: lo mismo que la ventana."""

    def setUp(self) -> None:
        super().setUp()
        import winpty
        from chimera.ui.terminal import _ctrl_c_heredable
        base = _runtime_de_build()
        self.sesion = runtime.nueva_sesion()
        entorno = dict(os.environ)
        for clave, valor in runtime.entorno(self.sesion, runtime.version(base)).items():
            if valor is None:
                entorno.pop(clave, None)
            else:
                entorno[clave] = valor
        with _ctrl_c_heredable():
            self.pty = winpty.PtyProcess.spawn(runtime.programa(base), cwd=str(self.carpeta), env=entorno,
                                               dimensions=(30, 120))
        self.salida: list[str] = []
        threading.Thread(target=self._leer, daemon=True).start()
        self.assertTrue(self._esperar(lambda e: e.get("fin") == "inicio", 60), "R no arrancó")

    def tearDown(self) -> None:
        try:
            self.pty.write("q()\r")
            time.sleep(0.5)
            if self.pty.isalive():
                self.pty.terminate(force=True)
        finally:
            super().tearDown()

    def _leer(self) -> None:
        while True:
            try:
                self.salida.append(self.pty.read(4096))
            except Exception:
                return

    def _estado(self) -> dict:
        try:
            return json.loads((self.sesion / "estado.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _esperar(self, condicion, limite: float = 20) -> bool:
        fin = time.monotonic() + limite
        while time.monotonic() < fin:
            if condicion(self._estado()):
                return True
            time.sleep(0.05)
        return False

    def _orden(self, texto: str, limite: float = 20) -> dict:
        n = self._estado().get("n", 0)
        self.pty.write(texto + "\r")
        self.assertTrue(self._esperar(lambda e: e.get("n", 0) > n, limite), f"sin respuesta a {texto!r}")
        return self._estado()

    def _http(self, camino: str):
        puerto = json.loads((self.sesion / "sesion.json").read_text(encoding="utf-8"))["puerto"]
        with urllib.request.urlopen(f"http://127.0.0.1:{puerto}/custom/chimera/{camino}", timeout=10) as r:
            return r.headers.get("content-type"), r.read()

    def test_una_sesion_de_trabajo(self):
        e = self._orden("df <- head(mtcars, 12)")
        self.assertEqual([o["nombre"] for o in e["objetos"]], ["df"])
        self.assertEqual(e["objetos"][0]["resumen"], "12 obs. de 11 variables")

        # Los datos por páginas, ordenados por una columna, con sus nombres de fila.
        _tipo, cuerpo = self._http("datos?id=global:df&desde=0&n=3&orden=1&desc=1")
        datos = json.loads(cuerpo)
        self.assertEqual(datos["total"], 12)
        self.assertEqual(datos["columnas"][0]["nombre"], "mpg")
        self.assertEqual(datos["filas"][0][0], "24.4")                    # el mayor mpg de las 12
        self.assertEqual(datos["nombres"][0], "Merc 240D")
        # Una sola fila, una sola opción: siguen siendo listas (jsonlite las dejaba sueltas).
        self.assertEqual(json.loads(self._http("datos?id=global:df&desde=0&n=1")[1])["nombres"], ["Mazda RX4"])
        self.assertEqual(json.loads(self._http("completar?linea=Sys.getp")[1])["opciones"], ["Sys.getpid"])
        self.assertIn("Sys.time", json.loads(self._http("completar?linea=x%20%3C-%20Sys.ti")[1])["opciones"])

        # Una gráfica: se pide, y se entrega a otro tamaño.
        e = self._orden("plot(df$mpg, df$hp)")
        self.assertEqual(e["graficas"], ["1"])
        tipo, png = self._http("grafica?id=1&ancho=300&alto=200&escala=1")
        self.assertEqual((tipo, png[:4]), ("image/png", b"\x89PNG"))

        # View(), la ayuda y los errores, en español.
        e = self._orden("View(iris)")
        self.assertIn({"tipo": "ver", "id": "v1", "titulo": "iris"}, e["peticiones"])
        e = self._orden("?mean")
        self.assertTrue(any(p["tipo"] == "ayuda" and p["url"].endswith("/library/base/html/mean.html")
                            for p in e["peticiones"]))
        # El aviso lo escribe R al terminar la orden, después de avisar a la ventana.
        e = self._orden("log(-1)")
        fin = time.monotonic() + 5
        while "Se han producido NaNs" not in "".join(self.salida) and time.monotonic() < fin:
            time.sleep(0.05)
        self.assertIn("Se han producido NaNs", "".join(self.salida))
        e = self._orden("stop('se rompió')")
        self.assertEqual((e["fin"], e["mensaje"].strip()), ("error", "Error: se rompió"))

        # Paquetes: los de serie de Chimera, distinguidos de los de R.
        paquetes = {p["nombre"]: p for p in json.loads(self._http("paquetes")[1])}
        self.assertTrue(paquetes["RSQLite"]["serie"] and not paquetes["RSQLite"]["base"])
        self.assertTrue(paquetes["stats"]["base"])

    def test_ctrl_c_corta_y_la_sesion_sigue(self):
        n = self._estado()["n"]
        self.pty.write("Sys.sleep(30)\r")
        time.sleep(1)
        antes = time.monotonic()
        self.pty.write("\x03")
        self.assertTrue(self._esperar(lambda e: e.get("n", 0) > n, 10))
        self.assertLess(time.monotonic() - antes, 5)
        self.assertEqual(self._estado()["fin"], "interrumpida")
        self.assertEqual(self._orden("y <- 2")["fin"], "ok")


if __name__ == "__main__":
    unittest.main()
