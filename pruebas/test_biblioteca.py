"""
test_biblioteca.py — un proyecto por dentro desde el launcher, y `ch` / `ch-code` / `ch-an`.

Los archivos se tocan en carpetas temporales y el registro se desvía a una
propia: nada de esto puede rozar los proyectos reales ni la Papelera del
usuario (mandar a la Papelera se simula).
"""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from chimera.cli.commands import encargo_para                 # noqa: E402
from chimera.core.store import registry                       # noqa: E402
from chimera.ui import archivos_proyecto as archivos          # noqa: E402

from .util import escribir                                    # noqa: E402

ARBOL = {
    "main.py": "print(1)\n",
    "Zeta.md": "# z\n",
    "paquete/__init__.py": "",
    "paquete/util.py": "def f():\n    return 1\n",
    ".git/HEAD": "ref: refs/heads/main\n",
    "__pycache__/main.cpython-313.pyc": "",
}


class Carpeta(unittest.TestCase):
    def setUp(self) -> None:
        self.raiz = Path(tempfile.mkdtemp(prefix="chimera_biblioteca_"))
        escribir(self.raiz, ARBOL)

    def tearDown(self) -> None:
        shutil.rmtree(self.raiz, ignore_errors=True)


class Listar(Carpeta):
    def test_carpetas_primero_sin_ruido_de_herramientas(self):
        nombres = [e["name"] for e in archivos.listar(self.raiz)]
        self.assertEqual(nombres, ["paquete", "main.py", "Zeta.md"])

    def test_subcarpeta_con_rutas_relativas_a_la_raiz(self):
        entradas = archivos.listar(self.raiz, "paquete")
        self.assertEqual([e["rel"] for e in entradas], ["paquete/__init__.py", "paquete/util.py"])
        self.assertEqual(entradas[1]["ext"], "py")
        self.assertFalse(entradas[1]["dir"])

    def test_nada_fuera_de_la_raiz(self):
        for rel in ("..", "../..", "paquete/../../fuera"):
            with self.assertRaises(ValueError, msg=rel):
                archivos.dentro(self.raiz, rel)


class Tocar(Carpeta):
    def test_renombrar_devuelve_la_ruta_nueva(self):
        self.assertEqual(archivos.renombrar(self.raiz, "paquete/util.py", "herramientas.py"),
                         "paquete/herramientas.py")
        self.assertTrue((self.raiz / "paquete" / "herramientas.py").is_file())

    def test_renombrar_no_pisa_y_deja_cambiar_mayusculas(self):
        with self.assertRaises(ValueError):
            archivos.renombrar(self.raiz, "main.py", "Zeta.md")
        self.assertEqual(archivos.renombrar(self.raiz, "main.py", "Main.py"), "Main.py")

    def test_nombres_no_validos_y_la_raiz_no_se_renombra(self):
        for malo in ("", "  ", "a/b", "a:b", "..", "que?"):
            with self.assertRaises(ValueError, msg=malo):
                archivos.renombrar(self.raiz, "main.py", malo)
        with self.assertRaises(ValueError):
            archivos.renombrar(self.raiz, "", "otra")

    def test_mover_entre_carpetas_y_a_la_raiz(self):
        self.assertEqual(archivos.mover(self.raiz, "main.py", "paquete"), "paquete/main.py")
        self.assertTrue((self.raiz / "paquete" / "main.py").is_file())
        self.assertEqual(archivos.mover(self.raiz, "paquete/main.py", ""), "main.py")
        self.assertTrue((self.raiz / "main.py").is_file())

    def test_mover_no_pisa_ni_sale_ni_se_mete_en_si_misma(self):
        (self.raiz / "paquete" / "Zeta.md").write_text("otro", encoding="utf-8")
        casos = (("Zeta.md", "paquete"),          # ya existe allí
                 ("main.py", ""),                  # ya está en esa carpeta
                 ("main.py", ".."),                # fuera del proyecto
                 ("paquete", "paquete"),           # dentro de sí misma
                 ("", "paquete"),                  # la raíz no se mueve
                 ("main.py", "no_existe"))         # destino que no está
        for rel, carpeta in casos:
            with self.assertRaises(ValueError, msg=f"{rel} -> {carpeta}"):
                archivos.mover(self.raiz, rel, carpeta)
        self.assertEqual((self.raiz / "Zeta.md").read_text(encoding="utf-8"), ARBOL["Zeta.md"])

    def test_crear_archivo_y_carpeta_sin_repetir(self):
        self.assertEqual(archivos.crear(self.raiz, "paquete", "nuevo.py", False), "paquete/nuevo.py")
        self.assertEqual(archivos.crear(self.raiz, "", "datos", True), "datos")
        self.assertTrue((self.raiz / "datos").is_dir())
        with self.assertRaises(ValueError):
            archivos.crear(self.raiz, "", "main.py", False)

    def test_crear_carpetas_anidadas_de_una_vez(self):
        self.assertEqual(archivos.crear_carpetas(self.raiz, "paquete", "modelos/usuarios"), "paquete/modelos/usuarios")
        self.assertTrue((self.raiz / "paquete" / "modelos" / "usuarios").is_dir())
        self.assertEqual(archivos.crear_carpetas(self.raiz, "", "\\datos\\crudos\\"), "datos/crudos")
        for padre, malo in (("", "paquete"), ("", ""), ("", "a/../b"), ("", "a:b"), ("..", "fuera")):
            with self.assertRaises(ValueError, msg=f"{padre} + {malo}"):
                archivos.crear_carpetas(self.raiz, padre, malo)
        self.assertFalse((self.raiz.parent / "fuera").exists())

    def test_carpetas_vacias_solo_las_hojas_sin_nada(self):
        for rel in ("vacia", "a/b", ".oculta", "__pycache__/x"):
            (self.raiz / rel).mkdir(parents=True, exist_ok=True)
        vacias = archivos.carpetas_vacias(self.raiz, frozenset({"__pycache__"}))
        self.assertEqual(sorted(vacias), ["a/b", "vacia"])
        self.assertEqual(len(archivos.carpetas_vacias(self.raiz, frozenset(), tope=1)), 1)

    def test_papelera_nunca_la_raiz_ni_lo_que_no_existe(self):
        with mock.patch.object(archivos, "mandar_a_papelera") as papelera:
            archivos.a_papelera(self.raiz, "paquete/util.py", 1234)
            papelera.assert_called_once_with(self.raiz.resolve() / "paquete" / "util.py", 1234)
            with self.assertRaises(ValueError):
                archivos.a_papelera(self.raiz, "")
            with self.assertRaises(ValueError):
                archivos.a_papelera(self.raiz, "no_existe.py")

    def test_eliminar_el_proyecto_entero_pero_no_carpetas_del_sistema(self):
        with mock.patch.object(archivos, "mandar_a_papelera") as papelera:
            archivos.eliminar_proyecto(self.raiz)
            papelera.assert_called_once_with(self.raiz.resolve(), 0)
            for prohibida in (Path.home(), Path(Path.home().anchor)):
                with self.assertRaises(ValueError, msg=str(prohibida)):
                    archivos.eliminar_proyecto(prohibida)
            with self.assertRaises(ValueError):
                archivos.eliminar_proyecto(self.raiz / "no_existe")
            self.assertEqual(papelera.call_count, 1)

    @unittest.skipUnless(os.name == "nt", "Windows")
    def test_la_llamada_a_windows_esta_bien_armada(self):
        """Con una COPIA (no toca la Papelera): si la estructura estuviera mal,
        Windows no encontraría el origen ni el destino."""
        destino = self.raiz / "destino"
        destino.mkdir()
        codigo, cancelado = archivos._shfileop(archivos._FO_COPY, self.raiz / "main.py", destino, 0,
                                               archivos._FOF_SILENT | archivos._FOF_NOCONFIRMATION
                                               | archivos._FOF_NOERRORUI | archivos._FOF_NOCONFIRMMKDIR)
        self.assertEqual((codigo, cancelado), (0, False))
        self.assertEqual((destino / "main.py").read_text(encoding="utf-8"), "print(1)\n")

    @unittest.skipUnless(os.name == "nt", "Windows")
    def test_si_windows_no_puede_se_dice(self):
        with mock.patch.object(archivos, "_shfileop", return_value=(0x78, False)):
            with self.assertRaises(ValueError):
                archivos.mandar_a_papelera(self.raiz / "main.py")
        with mock.patch.object(archivos, "_shfileop", return_value=(0, True)):
            with self.assertRaisesRegex(ValueError, "Cancelado"):
                archivos.mandar_a_papelera(self.raiz / "main.py")


class Copiar(Carpeta):
    def test_copiar_nunca_pisa(self):
        hechos = archivos.copiar_a([self.raiz / "main.py"], self.raiz)
        hechos += archivos.copiar_a([self.raiz / "main.py"], self.raiz)
        self.assertEqual([p.name for p in hechos], ["main - copia.py", "main - copia (2).py"])

    def test_copiar_una_carpeta_entera_y_no_dentro_de_si_misma(self):
        destino = Path(tempfile.mkdtemp(prefix="chimera_destino_"))
        try:
            hechos = archivos.copiar_a([self.raiz], destino)
            self.assertTrue((hechos[0] / "paquete" / "util.py").is_file())
            with self.assertRaises(ValueError):
                archivos.copiar_a([self.raiz], self.raiz / "paquete")
            carpeta = archivos.copiar_a([self.raiz / "paquete"], self.raiz)
            self.assertEqual(carpeta[0].name, "paquete - copia")
        finally:
            shutil.rmtree(destino, ignore_errors=True)


class RegistroPropio(Carpeta):
    """El registro en una carpeta temporal."""

    def setUp(self) -> None:
        super().setUp()
        self.home = Path(tempfile.mkdtemp(prefix="chimera_home_"))
        self._parches = [mock.patch.object(registry, "HOME", self.home),
                         mock.patch.object(registry, "STORE", self.home / "proyectos"),
                         mock.patch.object(registry, "REGISTRY_FILE", self.home / "proyectos.json")]
        for p in self._parches:
            p.start()
        registry.register(self.raiz, "Demo", files=2, lines=3, languages=["Python"])
        registry.register(self.raiz / "paquete", "Interno", files=1, lines=2, languages=["Python"])

    def tearDown(self) -> None:
        for p in self._parches:
            p.stop()
        shutil.rmtree(self.home, ignore_errors=True)
        super().tearDown()


class Registro(RegistroPropio):
    def test_renombrar_conserva_el_indice(self):
        db = registry.get("Demo").db
        self.assertEqual(registry.rename("Demo", "  Nuevo  ").name, "Nuevo")
        self.assertIsNone(registry.get("Demo"))
        self.assertEqual(registry.get("Nuevo").db, db)

    def test_renombrar_a_un_nombre_ocupado_falla(self):
        with self.assertRaises(ValueError):
            registry.rename("Demo", "interno")
        self.assertIsNone(registry.rename("NoExiste", "Otro"))

    def test_reubicar_solo_a_una_carpeta_que_existe(self):
        otra = Path(tempfile.mkdtemp(prefix="chimera_movido_"))
        try:
            self.assertEqual(Path(registry.relocate("Demo", otra).root), otra.resolve())
            self.assertIsNone(registry.relocate("Demo", otra / "no_existe"))
        finally:
            shutil.rmtree(otra, ignore_errors=True)

    def test_leer_mientras_otro_guarda_no_pierde_la_biblioteca(self):
        """Un hilo guarda sin parar y otro lee: ninguna lectura puede salir vacía."""
        import threading
        parar = threading.Event()

        def guardar():
            while not parar.is_set():
                registry.rename("Demo", "Demo2")
                registry.rename("Demo2", "Demo")

        hilo = threading.Thread(target=guardar)
        hilo.start()
        try:
            vistas = [len(registry.all_projects()) for _ in range(300)]
        finally:
            parar.set()
            hilo.join()
        self.assertEqual(set(vistas), {2})
        self.assertIsNotNone(registry.get("Demo"))

    def test_buscar_sin_mayusculas(self):
        self.assertEqual(registry.find("demo").name, "Demo")
        self.assertIsNone(registry.find("nada"))

    def test_la_ruta_es_del_proyecto_mas_hondo(self):
        proyecto, rel = registry.project_for_path(self.raiz / "paquete" / "util.py")
        self.assertEqual((proyecto.name, rel), ("Interno", "util.py"))
        proyecto, rel = registry.project_for_path(self.raiz / "main.py")
        self.assertEqual((proyecto.name, rel), ("Demo", "main.py"))
        self.assertEqual(registry.project_for_path(self.raiz)[1], "")
        self.assertIsNone(registry.project_for_path(self.home))


class Comandos(RegistroPropio):
    """Lo que piden `ch`, `ch-code` y `ch-an` con lo que se escriba detrás."""

    def test_ch_code_con_carpeta_archivo_o_punto(self):
        self.assertEqual(encargo_para("code", ".", self.raiz),
                         ({"cmd": "openFolder", "folder": str(self.raiz.resolve())}, None))
        self.assertEqual(encargo_para("code", "paquete/util.py", self.raiz),
                         ({"cmd": "soloArchivo", "path": str((self.raiz / "paquete" / "util.py").resolve())}, None))
        self.assertEqual(encargo_para("code", f'"{self.raiz}"', Path.home())[0]["cmd"], "openFolder")

    def test_ch_code_y_ch_an_con_un_proyecto(self):
        self.assertEqual(encargo_para("code", "demo", self.home), ({"cmd": "openProject", "name": "Demo"}, "Demo"))
        self.assertEqual(encargo_para("analysis", "DEMO", self.home), ({"cmd": "openProject", "name": "Demo"}, "Demo"))

    def test_ch_an_y_ch_con_una_ruta(self):
        self.assertEqual(encargo_para("analysis", "main.py", self.raiz)[0],
                         {"cmd": "openPath", "path": str((self.raiz / "main.py").resolve())})
        self.assertEqual(encargo_para("launcher", ".", self.raiz)[0]["cmd"], "abrirRuta")
        self.assertEqual(encargo_para("launcher", "demo", self.home), ({"cmd": "abrirProyecto", "name": "Demo"}, None))

    def test_la_raiz_de_una_unidad_desde_el_explorador(self):
        unidad = Path.home().anchor[:2]
        self.assertEqual(encargo_para("code", unidad, self.home)[0], {"cmd": "openFolder", "folder": unidad + "\\"})

    def test_lo_que_no_existe_se_dice(self):
        mensaje, nombre = encargo_para("code", "no_existe_de_ninguna_manera", self.home)
        self.assertEqual((mensaje["cmd"], nombre), ("focus", None))
        self.assertIn("no_existe_de_ninguna_manera", mensaje["aviso"])


if __name__ == "__main__":
    unittest.main()
