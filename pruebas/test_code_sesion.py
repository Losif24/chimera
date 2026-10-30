"""
test_code_sesion.py — lo que CODE recuerda y lo que enseña.

Tres cosas que fallaban juntas: el .exe guardaba sus datos dentro de
`dist\\Chimera` y cada `build.bat` los borraba; CODE sólo recordaba carpetas,
no proyectos; y los `.md` no salían en el árbol porque el recorrido era el del
indexador, que sólo deja pasar código.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QUrl                             # noqa: E402
from PySide6.QtGui import QGuiApplication, QTextDocument   # noqa: E402

_app = QGuiApplication.instance() or QGuiApplication([])

from chimera.core.scan.walker import walk                  # noqa: E402
from chimera.core.store import registry                    # noqa: E402
from chimera.ui import bridge                              # noqa: E402
from chimera.ui.highlighter import CodeHighlighter         # noqa: E402

from .util import escribir                                  # noqa: E402


class _Temporal(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="chimera_code_"))

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)


class CopiaDeDatos(_Temporal):
    """Los datos de la ubicación antigua pasan UNA vez a la nueva."""

    def _migrar(self, nuevo: Path, antiguo: Path):
        env = {k: v for k, v in os.environ.items() if k != "CHIMERA_HOME"}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(registry, "HOME", nuevo), \
                mock.patch.object(registry, "LEGACY_HOMES", (antiguo,)):
            registry.migrate_legacy_home()

    def test_copia_registro_indices_y_preferencias_sin_borrar_el_origen(self):
        antiguo = escribir(self.dir / "antiguo", {
            "proyectos.json": '{"X": {}}',
            "proyectos/X.db": "indice",
            "launcher_prefs.json": '{"lastCodeFolder": "C:/algo"}',
        })
        nuevo = self.dir / "nuevo"
        self._migrar(nuevo, antiguo)
        self.assertEqual((nuevo / "proyectos.json").read_text(encoding="utf-8"), '{"X": {}}')
        self.assertEqual((nuevo / "proyectos" / "X.db").read_text(encoding="utf-8"), "indice")
        self.assertTrue((nuevo / "launcher_prefs.json").exists())
        self.assertTrue((antiguo / "proyectos.json").exists(), "copiar, no mover")

    def test_no_pisa_lo_que_ya_hay_ni_repite(self):
        antiguo = escribir(self.dir / "antiguo", {"editor_theme.json": "viejo"})
        nuevo = escribir(self.dir / "nuevo", {"editor_theme.json": "nuevo"})
        self._migrar(nuevo, antiguo)
        self.assertEqual((nuevo / "editor_theme.json").read_text(encoding="utf-8"), "nuevo")
        # Con la marca puesta, ni lo que falte se vuelve a traer.
        escribir(antiguo, {"theme_presets.json": "[]"})
        self._migrar(nuevo, antiguo)
        self.assertFalse((nuevo / "theme_presets.json").exists())


class Markdown(_Temporal):
    def test_el_recorrido_de_code_ve_los_md_y_el_del_indexador_no(self):
        escribir(self.dir, {"main.py": "x = 1\n", "README.md": "# Hola\n",
                            "docs/guia.markdown": "texto\n"})
        nombres = lambda rutas: sorted(p.name for p in rutas)
        self.assertEqual(nombres(walk(self.dir)), ["main.py"])
        self.assertEqual(nombres(walk(self.dir, extra_exts=bridge._DOC_EXTS)),
                         ["README.md", "guia.markdown", "main.py"])

    def test_lenguaje_por_extension(self):
        self.assertEqual(bridge._language_for_ext(".md"), "Markdown")
        self.assertEqual(bridge._language_for_ext(".MD"), "Markdown")
        self.assertEqual(bridge._language_for_ext(".py"), "Python")
        self.assertEqual(bridge._language_for_ext(".txt"), "")

    def test_el_esquema_son_los_titulos_y_no_lo_que_hay_dentro_de_un_bloque(self):
        md = escribir(self.dir, {"README.md": "\n".join([
            "# Chimera", "texto", "## Instalar", "```bash",
            "# esto es un comentario de shell", "```", "### Detalle ###",
        ])}) / "README.md"
        falso = SimpleNamespace(_resolve_editable_path=lambda p: Path(p),
                                _MD_HEADING=bridge.Bridge._MD_HEADING,
                                _MD_FENCE=bridge.Bridge._MD_FENCE)
        titulos = bridge.Bridge._markdown_headings(falso, str(md))
        self.assertEqual([(t["name"], t["line"]) for t in titulos],
                         [("Chimera", 1), ("  Instalar", 3), ("    Detalle", 7)])


class SesionDeCode(_Temporal):
    def setUp(self):
        super().setUp()
        # Sin lista, los recientes salen de `HOME/sesion_code.json`: nunca de los de verdad.
        parche = mock.patch.object(registry, "HOME", self.dir)
        parche.start()
        self.addCleanup(parche.stop)

    def test_recuerda_proyecto_o_carpeta_y_entiende_el_formato_viejo(self):
        prefs = self.dir / "launcher_prefs.json"
        prefs.write_text('{"lastCodeFolder": "C:/viejo"}', encoding="utf-8")
        with mock.patch.object(bridge, "_LAUNCHER_PREFS_FILE", prefs):
            leer = lambda: bridge.Bridge.lastCodeSession(None)
            self.assertEqual(leer(), {"kind": "folder", "value": "C:/viejo"})
            bridge.Bridge.setLastCodeSession(None, "project", "TradingTuff")
            self.assertEqual(leer(), {"kind": "project", "value": "TradingTuff"})
            bridge.Bridge.setLastCodeSession(None, "folder", "C:/otra")
            self.assertEqual(leer(), {"kind": "folder", "value": "C:/otra"})


    def test_recientes_sin_repetidos_el_ultimo_primero_y_con_tope(self):
        prefs = self.dir / "launcher_prefs.json"
        carpeta = escribir(self.dir, {"c/x.py": ""}) / "c"
        with mock.patch.object(bridge, "_LAUNCHER_PREFS_FILE", prefs), \
                mock.patch.object(bridge.registry, "all_projects", return_value=[]):
            poner = lambda k, v: bridge.Bridge.setLastCodeSession(None, k, v)
            poner("folder", str(carpeta))
            poner("project", "TradingTuff")
            poner("folder", str(carpeta))          # vuelve arriba, no se duplica
            recientes = bridge.Bridge.recentCodeSessions(None)
            self.assertEqual([(r["kind"], r["value"]) for r in recientes],
                             [("folder", str(carpeta)), ("project", "TradingTuff")])
            self.assertTrue(recientes[0]["exists"])
            self.assertFalse(recientes[1]["exists"], "proyecto que ya no está registrado")
            for i in range(15):
                poner("folder", f"C:/no/existe/{i}")
            self.assertEqual(len(bridge.Bridge.recentCodeSessions(None)), bridge._RECENT_MAX)
            poner("", "")                           # cerrar carpeta: no borra la lista
            self.assertEqual(len(bridge.Bridge.recentCodeSessions(None)), bridge._RECENT_MAX)
            bridge.Bridge.clearRecentCodeSessions(None)
            self.assertEqual(bridge.Bridge.recentCodeSessions(None), [])

    def test_lista_perdida_sale_de_las_sesiones_y_vaciarla_no_la_resucita(self):
        # 18/10: «Continuar en CODE» sólo con lo abierto después, y las sesiones aún guardadas.
        prefs = self.dir / "launcher_prefs.json"
        guardado = {"launcher.selectedApp": "analysis", "recentCode": [{"kind": "project", "value": "Stoic"}]}
        prefs.write_text(json.dumps(guardado), encoding="utf-8")
        carpeta = escribir(self.dir, {"Eje 4/x.py": ""}) / "Eje 4"
        clave = bridge.sesion_code._normalizar(f"folder:{carpeta}")
        (self.dir / "sesion_code.json").write_text(json.dumps(
            {"project:Cartas": {"hora": 1}, clave: {"hora": 3}, "project:Stoic": {"hora": 2}}), encoding="utf-8")
        with mock.patch.object(bridge, "_LAUNCHER_PREFS_FILE", prefs), \
                mock.patch.object(bridge.registry, "all_projects", return_value=[]):
            recientes = bridge.Bridge.recentCodeSessions(None)
            self.assertEqual([r["kind"] for r in recientes], ["project", "folder", "project"])
            self.assertEqual([recientes[0]["value"], recientes[2]["value"]], ["Stoic", "Cartas"])
            self.assertEqual(Path(recientes[1]["value"]), carpeta.resolve())
            self.assertTrue(recientes[1]["value"].endswith("Eje 4"), "la clave va en minúsculas")
            self.assertEqual(json.loads(prefs.read_text(encoding="utf-8")), guardado, "leer no escribe")
            bridge.Bridge.clearRecentCodeSessions(None)
            self.assertEqual(bridge.Bridge.recentCodeSessions(None), [])
            bridge.Bridge.setLastCodeSession(None, "project", "Cartas")
            self.assertEqual([r["value"] for r in bridge.Bridge.recentCodeSessions(None)], ["Cartas"])


class EncargoAVentana(unittest.TestCase):
    """A qué sesión va lo que piden las otras apps (ver `AnfitrionCode._destino`): con eso
    CODE manda lo ya abierto a su ventana y lo demás a una nueva. El registro, simulado."""

    def _clave(self, mensaje, hallado=None):
        with mock.patch.object(registry, "project_for_path", return_value=hallado):
            return bridge.sesion_code.clave_de_encargo(mensaje)

    def test_proyecto_archivo_y_lo_que_no_pide_nada(self):
        self.assertEqual(self._clave({"cmd": "openProject", "name": "tienda"}), "project:tienda")
        self.assertEqual(self._clave({"cmd": "openFile", "project": "tienda", "path": "a.py"}), "project:tienda")
        self.assertEqual(self._clave({"cmd": "openFile", "path": "C:/x/a.py"}), "")
        self.assertEqual(self._clave({"cmd": "focus"}), "")
        self.assertEqual(self._clave({"cmd": "soloArchivo", "path": "C:/x/a.py"}), "")

    def test_carpeta_la_raiz_de_un_proyecto_es_el_proyecto(self):
        tienda = SimpleNamespace(name="tienda")
        self.assertEqual(self._clave({"cmd": "openFolder", "folder": "C:/x/tienda"}, (tienda, "")), "project:tienda")
        dentro = self._clave({"cmd": "openFolder", "folder": "C:/x/tienda/sql"}, (tienda, "sql"))
        self.assertTrue(bridge.sesion_code.misma(dentro, "folder:C:\\X\\Tienda\\SQL"), dentro)
        url = QUrl.fromLocalFile("C:/Otra carpeta").toString()
        self.assertTrue(bridge.sesion_code.misma(self._clave({"cmd": "openFolder", "folder": url}), "folder:c:/otra carpeta"))

    def test_misma(self):
        misma = bridge.sesion_code.misma
        self.assertTrue(misma("project:tienda", "project:tienda"))
        self.assertFalse(misma("project:tienda", "project:Tienda"), "los nombres de proyecto no se igualan")
        self.assertFalse(misma("", ""))


class ResaltadoMarkdown(unittest.TestCase):
    def _colores(self, texto: str) -> list[set[str]]:
        doc = QTextDocument()
        hl = CodeHighlighter()
        hl.setDocument(doc)
        hl.language = "Markdown"
        hl.loadText(texto)
        hl.rehighlight()
        out = []
        for i in range(doc.blockCount()):
            out.append({r.format.foreground().color().name()
                        for r in doc.findBlockByNumber(i).layout().formats()})
        return out

    def test_titulos_y_bloques_de_codigo(self):
        hl = CodeHighlighter()
        lineas = self._colores("# Título\ntexto\n```\nif x:\n```\ndespués `a`")
        self.assertIn(hl.conditionalColor.lower(), lineas[0])      # título
        self.assertEqual(lineas[1], set())                        # texto llano
        self.assertEqual(lineas[3], {hl.stringColor.lower()})     # dentro del bloque
        self.assertIn(hl.stringColor.lower(), lineas[5])          # `a` tras cerrarlo


if __name__ == "__main__":
    unittest.main()
