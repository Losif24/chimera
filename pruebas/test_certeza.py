"""
test_certeza.py — cada flecha dice si la confirma el proyecto o si es deducida.

Se indexan proyectos de mentira con las trampas que aparecieron en los de verdad:
`<sys/types.h>` casando con un `types.h` de casa (CPython), `import http` con el
`http.py` de un paquete (FastAPI), `from django.apps import apps` con un `tests/apps/apps.py`.
"""
from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from chimera.core import raices as R
from chimera.core.model import EdgeKind
from chimera.core.resolve import ADIVINADA, EXACTA
from chimera.core.store import Repository
from chimera.core.analysis import ProjectView
from chimera.render.layout import ColorScheme, concept_map, marcar_probables
from chimera.render.painter import TRAZOS, ScenePainter
from chimera.render.scene import Emphasis

from .util import ProyectoTemporal, escribir, hechos, resolver


def seguro(caso: ProyectoTemporal, src: str, dst: str, tipo: EdgeKind = EdgeKind.INCLUDE) -> bool:
    for e in caso.aristas(tipo):
        if e.src == src and e.dst == dst and e.resolved:
            return e.seguro
    raise AssertionError(f"no hay flecha {src} → {dst}")


class Via(unittest.TestCase):
    """Cómo encontró el resolver cada destino."""

    def test_junto_a_quien_incluye_es_exacta(self):
        r = resolver("ui/a.cpp", "ui/theme.hpp", "core/theme.hpp")
        self.assertEqual(r.resolve_con_via("theme.hpp", "ui/a.cpp", ".cpp"), (["ui/theme.hpp"], EXACTA))

    def test_la_ruta_entera_dice_su_raiz(self):
        r = resolver("src/libs/utils/x.h", "src/plugins/a.cpp")
        self.assertEqual(r.resolve_con_via("utils/x.h", "src/plugins/a.cpp", ".cpp"),
                         (["src/libs/utils/x.h"], "raiz:src/libs"))

    def test_una_cabecera_del_sistema_no_es_la_de_casa(self):
        r = resolver("third/mimalloc/types.h", "a.c")
        self.assertEqual(r.resolve("sys/types.h", "a.c", ".c"), [])

    def test_python_relativo_es_exacto(self):
        r = resolver("pkg/__init__.py", "pkg/a.py", "pkg/b.py")
        self.assertEqual(r.resolve_con_via(".b", "pkg/a.py", ".py"), (["pkg/b.py"], EXACTA))

    def test_python_no_busca_dentro_de_un_paquete(self):
        r = resolver("app/__init__.py", "app/security/__init__.py", "app/security/http.py", "tests/t.py")
        self.assertEqual(r.resolve("http", "tests/t.py", ".py"), [])

    def test_python_junto_a_un_script_es_exacto(self):
        r = resolver("scripts/tarea.py", "scripts/vecino.py")
        self.assertEqual(r.resolve_con_via("vecino", "scripts/tarea.py", ".py"),
                         (["scripts/vecino.py"], EXACTA))

    def test_una_carpeta_sin_init_no_es_un_paquete(self):
        r = resolver("examples/celery/make_celery.py", "app/tareas.py")
        self.assertEqual(r.resolve("celery", "app/tareas.py", ".py"), [])

    def test_el_empate_lo_decide_la_raiz_que_usan_todos(self):
        r = resolver("include/frameobject.h", "include/cpython/frameobject.h", "modules/m.c")
        self.assertEqual(r.resolve_con_via("frameobject.h", "modules/m.c", ".c")[1], ADIVINADA)
        r.conocidas = {"include"}
        self.assertEqual(r.resolve_con_via("frameobject.h", "modules/m.c", ".c"),
                         (["include/frameobject.h"], "raiz:include"))


class Declaradas(unittest.TestCase):
    """Lo que el proyecto escribe sobre sus carpetas de búsqueda."""

    def setUp(self):
        self.raiz = Path(tempfile.mkdtemp(prefix="chimera_raices_")).resolve()

    def leer(self, archivos: dict[str, str]) -> R.Raices:
        escribir(self.raiz, archivos)
        return R.leer(self.raiz, [p for p in self.raiz.rglob("*") if p.is_file()])

    def test_jsonc_con_comentarios_y_comas(self):
        texto = '{\n // nota\n "paths": {"@/*": ["src/*"],}, /* fin */\n}'
        self.assertEqual(json.loads(R._sin_comentarios(texto)), {"paths": {"@/*": ["src/*"]}})

    def test_compile_commands(self):
        unidad = {"directory": str(self.raiz / "build"), "file": "a.cpp",
                  "command": f'cl /I"{self.raiz / "src" / "libs"}" -I../include -isystem /usr/include a.cpp'}
        (self.raiz / "build").mkdir()
        leidas = self.leer({"build/compile_commands.json": json.dumps([unidad])})
        self.assertLessEqual({"src/libs", "include"}, leidas.carpetas)

    def test_vcxproj_cmake_y_pyproject(self):
        leidas = self.leer({
            "App/App.vcxproj": "<AdditionalIncludeDirectories>$(ProjectDir)ui;.;$(QtIncludes);"
                               "%(AdditionalIncludeDirectories)</AdditionalIncludeDirectories>",
            "lib/CMakeLists.txt": "target_include_directories(lib PUBLIC\n"
                                  "  $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/..> PRIVATE inc)\n",
            "py/pyproject.toml": '[tool.setuptools]\npackage-dir = {"" = "src"}\n',
        })
        self.assertLessEqual({"app/ui", "app", "", "lib/inc", "py", "py/src"}, leidas.carpetas)

    def test_alias_de_go_y_de_typescript(self):
        leidas = self.leer({
            "go.mod": "module github.com/Org/App\n\ngo 1.21\n",
            "web/package.json": "{}",
            "web/tsconfig.json": '{"compilerOptions": {"baseUrl": ".", "paths": {"@/*": ["src/*"]}}}',
        })
        self.assertIn(("github.com/org/app/", ""), leidas.alias)
        self.assertIn(("@/", "web/src/"), leidas.alias)


class CertezaCpp(ProyectoTemporal):
    archivos = {
        "src/libs/utils/qtcassert.h": "#pragma once\nclass QtcAssert {};\n",
        "src/libs/utils/fileutils.h": "#pragma once\n#include <utils/qtcassert.h>\nclass FilePath {};\n",
        "src/plugins/core/a.cpp": "#include <utils/fileutils.h>\nvoid a() { FilePath p; QtcAssert q; }\n",
        "src/plugins/core/b.cpp": "#include <utils/fileutils.h>\n",
        "src/plugins/core/c.cpp": "#include <utils/qtcassert.h>\n",
        "src/plugins/core/core.h": "#pragma once\n",
        "src/plugins/core/d.cpp": "#include \"core.h\"\n",
        "src/plugins/core/raro.cpp": "#include <sys/types.h>\n#include \"lejos.h\"\n",
        "src/third/mimalloc/types.h": "#pragma once\n",
        "otra/cosa/lejos.h": "#pragma once\n",
        "src/plugins/core/vista.h": "#pragma once\nclass FilePath;\nclass Vista { FilePath *p; };\n",
    }

    def test_una_raiz_que_usan_muchos_es_segura(self):
        self.assertTrue(seguro(self, "src/plugins/core/a.cpp", "src/libs/utils/fileutils.h"))

    def test_junto_a_quien_incluye_es_segura(self):
        self.assertTrue(seguro(self, "src/plugins/core/d.cpp", "src/plugins/core/core.h"))

    def test_una_raiz_de_un_solo_archivo_es_probable(self):
        self.assertFalse(seguro(self, "src/plugins/core/raro.cpp", "otra/cosa/lejos.h"))

    def test_sys_types_es_de_fuera(self):
        self.assertNotIn("src/third/mimalloc/types.h", self.destinos("src/plugins/core/raro.cpp"))
        self.assertIn("sys/types.h", self.externos("src/plugins/core/raro.cpp"))

    def test_un_simbolo_que_llega_por_la_cadena_de_cabeceras_es_seguro(self):
        self.assertTrue(seguro(self, "src/plugins/core/a.cpp", "src/libs/utils/qtcassert.h", EdgeKind.SYMBOL))

    def test_una_declaracion_adelantada_confirma_el_simbolo(self):
        self.assertTrue(seguro(self, "src/plugins/core/vista.h", "src/libs/utils/fileutils.h", EdgeKind.SYMBOL))

    def test_el_grafo_y_el_dibujo_marcan_las_probables(self):
        par = ("src/plugins/core/raro.cpp", "otra/cosa/lejos.h")
        self.assertIn(par, self.vista.graph.probables)
        self.assertNotIn(("src/plugins/core/a.cpp", "src/libs/utils/fileutils.h"), self.vista.graph.probables)
        escena = marcar_probables(concept_map(self.vista, ColorScheme(self.vista)), self.vista)
        marcadas = {(l.src, l.dst) for l in escena.links if l.probable}
        self.assertEqual(marcadas, {par})
        pintor = ScenePainter()
        link = next(l for l in escena.links if l.probable)
        estilo = pintor._link_style(link, Emphasis.NORMAL)
        self.assertTrue(estilo[3])
        self.assertEqual(pintor.pen(*estilo[:3], trazos=True).dashPattern(), TRAZOS)


class CertezaPython(ProyectoTemporal):
    archivos = {
        "pyproject.toml": '[tool.setuptools.packages.find]\nwhere = ["src"]\n',
        "src/app/__init__.py": "",
        "src/app/util.py": "def ayuda():\n    pass\n",
        "src/app/http.py": "",
        "src/app/core.py": "import app.util\nfrom app.registro import registro\n",
        "src/app/web.py": "import http\n",
        "src/app/registro/__init__.py": "registro = 1\n",
        "tests/registro/registro.py": "",
    }

    def test_la_raiz_declarada_es_segura(self):
        self.assertTrue(seguro(self, "src/app/core.py", "src/app/util.py"))

    def test_import_http_es_la_biblioteca(self):
        self.assertEqual(self.destinos("src/app/web.py"), set())

    def test_un_nombre_de_dentro_no_es_un_archivo_que_se_le_parece(self):
        self.assertEqual(self.destinos("src/app/core.py"),
                         {"src/app/util.py", "src/app/registro/__init__.py"})


class CertezaAlias(ProyectoTemporal):
    archivos = {
        "tsconfig.json": '{\n // alias\n "compilerOptions": {"baseUrl": ".", "paths": {"@/*": ["src/*"]},},\n}\n',
        "package.json": "{}",
        "src/api/cliente.ts": "export const x = 1;\n",
        "src/vistas/inicio.ts": "import { x } from '@/api/cliente';\n",
        "go.mod": "module github.com/org/app\n",
        "pkg/util/util.go": "package util\n",
        "cmd/main.go": 'package main\n\nimport "github.com/org/app/pkg/util"\n',
    }

    def test_alias_de_tsconfig(self):
        self.assertTrue(seguro(self, "src/vistas/inicio.ts", "src/api/cliente.ts"))

    def test_modulo_de_go(self):
        self.assertTrue(seguro(self, "cmd/main.go", "pkg/util/util.go"))


class CertezaQml(ProyectoTemporal):
    archivos = {
        "ui/Main.qml": 'import QtQuick\nimport "components"\nItem {\n    Boton { }\n}\n',
        "ui/components/Boton.qml": "import QtQuick\nRectangle { }\n",
    }

    def test_en_qml_el_tipo_es_el_archivo(self):
        self.assertTrue(seguro(self, "ui/Main.qml", "ui/components/Boton.qml", EdgeKind.SYMBOL))


class IndiceAntiguo(ProyectoTemporal):
    archivos = {"a.py": "import b\n", "b.py": ""}

    def test_un_indice_v3_no_inventa_probables(self):
        copia = self.carpeta / "viejo.db"
        copia.write_bytes(self.db.read_bytes())
        con = sqlite3.connect(copia)
        con.execute("ALTER TABLE edges DROP COLUMN seguro")
        con.execute("UPDATE meta SET value = '3' WHERE key = 'schema_version'")
        con.commit()
        con.close()
        repo = Repository(copia)
        try:
            self.assertFalse(repo.certeza_conocida)
            self.assertTrue(all(e.seguro for e in repo.edges()))
            self.assertEqual(ProjectView(repo, "v").graph.probables, frozenset())
        finally:
            repo.close()


if __name__ == "__main__":
    unittest.main()
