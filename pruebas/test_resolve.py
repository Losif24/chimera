"""
test_resolve.py — a qué archivo apunta un import, lenguaje por lenguaje.

Es el archivo de pruebas más largo del proyecto y tiene que serlo: aquí es donde
se cayó el programa entero durante toda una versión.  El que resolvía sabía
casar `#include "UI/Theme.hpp"` con un archivo llamado así, y ningún otro
lenguaje escribe el nombre del archivo, sino el del módulo.  El resultado no era
un error: era un proyecto Python indexado, dibujado y resumido con CERO
dependencias internas, cien por cien de salud de capas y ningún ciclo.  Un mapa
en blanco no se distingue de un mapa perfecto si nadie comprueba la diferencia.

Por eso la mitad de las pruebas de abajo no comprueban que algo resuelva:
comprueban que algo NO resuelva.  Un resolvedor que casa demasiado inventa
dependencias, y una dependencia inventada es peor que una perdida — la perdida
se nota al usar el mapa, la inventada se cree.
"""
from __future__ import annotations

import unittest

from .util import resolver


class Python(unittest.TestCase):

    ARBOL = ("chimera.py", "chimera/__init__.py", "chimera/cli/__init__.py",
             "chimera/cli/main.py", "chimera/cli/command.py",
             "chimera/core/__init__.py", "chimera/core/model.py",
             "chimera/core/build.py", "chimera/core/langs/__init__.py",
             "chimera/core/langs/spec.py", "chimera/core/scan/__init__.py",
             "chimera/core/scan/scanner.py", "testing.py")

    def setUp(self) -> None:
        self.r = resolver(*self.ARBOL)

    def resolver(self, crudo: str, desde: str) -> list[str]:
        return self.r.resolve(crudo, desde, ".py")

    def test_relativo_de_un_punto(self):
        """`from .model import Edge` es el hermano de al lado."""
        self.assertEqual(self.resolver(".model", "chimera/core/build.py"),
                         ["chimera/core/model.py"])

    def test_relativo_de_dos_puntos_sube_uno(self):
        """`from ..model import x` desde `core/scan/` sale de `core/`."""
        self.assertEqual(self.resolver("..model", "chimera/core/scan/scanner.py"),
                         ["chimera/core/model.py"])

    def test_relativo_a_una_carpeta_es_su_init(self):
        """`from ..langs import of` apunta al `__init__.py` del paquete."""
        self.assertEqual(self.resolver("..langs", "chimera/core/scan/scanner.py"),
                         ["chimera/core/langs/__init__.py"])

    def test_el_paquete_gana_al_lanzador_del_mismo_nombre(self):
        """`from .. import __version__` desde dentro no habla del lanzador.

        `chimera.py` y `chimera/` compiten por la misma ruta en cuanto un proyecto
        tiene un guión de arranque junto a su paquete, y los puntos de un import
        relativo se cuentan sobre el árbol de paquetes, no sobre el del disco.
        """
        self.assertEqual(self.resolver("..", "chimera/cli/main.py"),
                         ["chimera/__init__.py"])

    def test_un_punto_solo_es_el_paquete_de_uno(self):
        self.assertEqual(self.resolver(".", "chimera/cli/main.py"),
                         ["chimera/cli/__init__.py"])

    def test_nombre_colgado_de_su_modulo(self):
        """`from . import command` deja el rastro `.command`, y eso sí existe."""
        self.assertEqual(self.resolver(".command", "chimera/cli/main.py"),
                         ["chimera/cli/command.py"])

    def test_absoluto_punteado(self):
        self.assertEqual(self.resolver("chimera.core.model", "chimera/cli/main.py"),
                         ["chimera/core/model.py"])

    def test_biblioteca_de_fuera_no_resuelve(self):
        self.assertEqual(self.resolver("numpy", "chimera/core/build.py"), [])

    def test_una_palabra_en_comun_no_basta(self):
        """`import numpy.testing` no puede acabar en el `testing.py` de casa.

        Es el freno que separa «resolver más» de «inventar más»: para casar una
        ruta de varias partes hay que acertar al menos dos.
        """
        self.assertEqual(self.resolver("numpy.testing", "chimera/core/build.py"),
                         [])

    def test_un_simbolo_importado_de_fuera_no_es_un_archivo(self):
        """`from dataclasses import field` deja `dataclasses.field`, y nada más.

        Con el nombre suelto —`field`— cualquier archivo del proyecto llamado
        igual que una función importada de fuera se llevaba una flecha falsa.
        """
        self.assertEqual(self.resolver("dataclasses.field", "chimera/core/model.py"),
                         [])

    def test_lo_que_no_existe_dentro_del_paquete_propio_tampoco(self):
        self.assertEqual(self.resolver(".inventado", "chimera/cli/main.py"), [])


class DisposicionSrc(unittest.TestCase):
    """Flask: el paquete vive en `src/flask/` y una prueba tiene un `flask.py` de cuatro líneas."""

    def setUp(self) -> None:
        self.r = resolver("src/flask/__init__.py", "src/flask/app.py", "src/flask/json/__init__.py",
                          "tests/test_basic.py", "tests/test_apps/cliapp/inner1/inner2/flask.py",
                          "store.py", "store/__init__.py", "store/items.py")

    def test_el_paquete_de_arriba_gana_al_archivo_de_una_prueba(self):
        self.assertEqual(self.r.resolve("flask", "tests/test_basic.py", ".py"), ["src/flask/__init__.py"])

    def test_un_modulo_dentro_del_paquete(self):
        self.assertEqual(self.r.resolve("flask.json", "tests/test_basic.py", ".py"),
                         ["src/flask/json/__init__.py"])

    def test_archivo_y_carpeta_juntos_sigue_el_archivo(self):
        self.assertEqual(self.r.resolve("store", "src/flask/app.py", ".py"), ["store.py"])


class OtroLenguaje(unittest.TestCase):
    """CPython: un `import sys` de Python no puede ir a un `sys.c`."""

    def setUp(self) -> None:
        self.r = resolver("Lib/os.py", "Lib/json/__init__.py", "Modules/_testlimitedcapi/sys.c",
                          "Modules/_json.c", "Include/json.h")

    def test_un_modulo_de_python_no_casa_con_un_archivo_de_c(self):
        self.assertEqual(self.r.resolve("sys", "Lib/os.py", ".py"), [])
        self.assertEqual(self.r.resolve("_json", "Lib/os.py", ".py"), [])

    def test_el_paquete_de_python_sigue_encontrandose(self):
        self.assertEqual(self.r.resolve("json", "Lib/os.py", ".py"), ["Lib/json/__init__.py"])

    def test_un_include_con_extension_no_cambia(self):
        self.assertEqual(self.r.resolve("json.h", "Modules/_json.c", ".c"), ["Include/json.h"])

    def test_un_include_de_cpp_no_es_una_carpeta(self):
        """Qt Creator: `#include <QObject>` acababa en `tests/manual/qobject/` (511 flechas)."""
        r = resolver("tests/manual/qobject/tst_manual_qobject.cpp", "src/app/main.cpp",
                     "src/libs/utils/algorithm.h")
        self.assertEqual(r.resolve("QObject", "src/app/main.cpp", ".cpp"), [])
        # Y `<algorithm>` es la de la biblioteca estándar, no `utils/algorithm.h`.
        self.assertEqual(r.resolve("algorithm", "src/app/main.cpp", ".cpp"), [])
        self.assertEqual(r.resolve("utils/algorithm.h", "src/app/main.cpp", ".cpp"),
                         ["src/libs/utils/algorithm.h"])


class Cpp(unittest.TestCase):
    """El caso que ya funcionaba.  Está aquí para que siga funcionando."""

    ARBOL = ("App/UI/Theme.hpp", "App/UI/Theme.cpp", "App/Core/Theme.hpp",
             "App/Core/Engine.cpp", "App/Main.cpp")

    def setUp(self) -> None:
        self.r = resolver(*self.ARBOL)

    def test_include_con_carpeta_elige_la_carpeta(self):
        self.assertEqual(self.r.resolve("UI/Theme.hpp", "App/Main.cpp", ".cpp"),
                         ["App/UI/Theme.hpp"])

    def test_include_ambiguo_prefiere_al_vecino(self):
        """Dos `Theme.hpp`: gana el de la carpeta de quien lo incluye."""
        self.assertEqual(self.r.resolve("Theme.hpp", "App/UI/Theme.cpp", ".cpp"),
                         ["App/UI/Theme.hpp"])
        self.assertEqual(self.r.resolve("Theme.hpp", "App/Core/Engine.cpp", ".cpp"),
                         ["App/Core/Theme.hpp"])

    def test_include_relativo_hacia_arriba(self):
        self.assertEqual(self.r.resolve("../Core/Theme.hpp", "App/UI/Theme.cpp",
                                        ".cpp"),
                         ["App/Core/Theme.hpp"])

    def test_cabecera_del_sistema_no_resuelve(self):
        self.assertEqual(self.r.resolve("vector", "App/Main.cpp", ".cpp"), [])


class JavaScript(unittest.TestCase):

    ARBOL = ("src/app.js", "src/utils.js", "src/components/index.js",
             "src/components/Boton.js")

    def setUp(self) -> None:
        self.r = resolver(*self.ARBOL)

    def test_relativo_sin_extension(self):
        self.assertEqual(self.r.resolve("./utils", "src/app.js", ".js"),
                         ["src/utils.js"])

    def test_relativo_con_extension(self):
        self.assertEqual(self.r.resolve("./utils.js", "src/app.js", ".js"),
                         ["src/utils.js"])

    def test_una_carpeta_es_su_indice(self):
        self.assertEqual(self.r.resolve("./components", "src/app.js", ".js"),
                         ["src/components/index.js"])

    def test_paquete_instalado_no_resuelve(self):
        self.assertEqual(self.r.resolve("react", "src/app.js", ".js"), [])


class Rust(unittest.TestCase):

    ARBOL = ("src/main.rs", "src/model.rs", "src/ui/mod.rs", "src/ui/panel.rs")

    def setUp(self) -> None:
        self.r = resolver(*self.ARBOL)

    def test_crate_cuenta_desde_la_raiz(self):
        self.assertEqual(self.r.resolve("crate::model", "src/ui/panel.rs", ".rs"),
                         ["src/model.rs"])

    def test_super_sube_uno(self):
        self.assertEqual(self.r.resolve("super::model", "src/ui/panel.rs", ".rs"),
                         ["src/model.rs"])

    def test_self_es_la_carpeta_de_uno(self):
        self.assertEqual(self.r.resolve("self::panel", "src/ui/mod.rs", ".rs"),
                         ["src/ui/panel.rs"])

    def test_una_carpeta_es_su_mod(self):
        self.assertEqual(self.r.resolve("crate::ui", "src/main.rs", ".rs"),
                         ["src/ui/mod.rs"])

    def test_biblioteca_externa_no_resuelve(self):
        self.assertEqual(self.r.resolve("std::collections", "src/main.rs", ".rs"),
                         [])


class Java(unittest.TestCase):

    ARBOL = ("src/main/java/com/ejemplo/App.java",
             "src/main/java/com/ejemplo/datos/Cliente.java")

    def setUp(self) -> None:
        self.r = resolver(*self.ARBOL)

    def test_paquete_punteado_casa_por_el_final(self):
        self.assertEqual(
            self.r.resolve("com.ejemplo.datos.Cliente",
                           "src/main/java/com/ejemplo/App.java", ".java"),
            ["src/main/java/com/ejemplo/datos/Cliente.java"])

    def test_biblioteca_del_jdk_no_resuelve(self):
        self.assertEqual(
            self.r.resolve("java.util.List",
                           "src/main/java/com/ejemplo/App.java", ".java"),
            [])


class CarpetaEntera(unittest.TestCase):
    """Importar una carpeta sin índice —Go, C#— es importar lo que hay dentro."""

    def test_carpeta_pequena_se_enlaza_entera(self):
        r = resolver("app/main.go", "app/store/db.go", "app/store/query.go")
        self.assertEqual(sorted(r.resolve("app/store", "app/main.go", ".go")),
                         ["app/store/db.go", "app/store/query.go"])

    def test_carpeta_enorme_se_deja_estar(self):
        """Cien archivos son cien flechas que dicen lo mismo, y tapan el mapa."""
        muchos = [f"app/enorme/m{i}.go" for i in range(60)]
        r = resolver("app/main.go", *muchos)
        self.assertEqual(r.resolve("app/enorme", "app/main.go", ".go"), [])


if __name__ == "__main__":
    unittest.main()
