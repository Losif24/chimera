"""
test_git_y_reemplazar.py — marcas de git para el editor y reemplazar en el proyecto.

Un repositorio de verdad en una carpeta temporal (si hay git en la máquina) y
archivos con CRLF, cp1252 y binarios para comprobar que reemplazar no rompe
lo que no toca.
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from chimera.ui import git_lineas as gl
from chimera.ui import reemplazar as rp

from .util import escribir


class Comparar(unittest.TestCase):
    def test_nuevas_cambiadas_y_borradas(self):
        base = "uno\ndos\ntres\ncuatro\ncinco\n"
        actual = "uno\nDOS\ntres\nnueva\ncuatro\n"
        marcas = gl.comparar(base, actual)
        tipos = [(m["kind"], m["line"], m["count"]) for m in marcas]
        self.assertIn(("modified", 2, 1), tipos)
        self.assertIn(("added", 4, 1), tipos)
        borrada = next(m for m in marcas if m["kind"] == "deleted")
        self.assertEqual(borrada["old"], "cinco")
        self.assertEqual(next(m for m in marcas if m["kind"] == "modified")["old"], "dos")

    def test_sin_base_o_igual_no_hay_marcas(self):
        self.assertEqual(gl.comparar(None, "x"), [])
        self.assertEqual(gl.comparar("a\nb\n", "a\nb\n"), [])


@unittest.skipUnless(shutil.which("git"), "necesita git")
class RepositorioReal(unittest.TestCase):
    def setUp(self) -> None:
        self.raiz = Path(tempfile.mkdtemp(prefix="chimera_git_"))
        escribir(self.raiz, {"app/main.py": "print(1)\nprint(2)\n", "leeme.md": "hola\n"})
        for orden in (["init", "-q", "-b", "trabajo"], ["add", "-A"],
                      ["-c", "user.name=Prueba", "-c", "user.email=p@p", "commit", "-q", "-m", "inicio"]):
            subprocess.run(["git", *orden], cwd=self.raiz, check=True, capture_output=True)
        gl.olvidar_estado()

    def tearDown(self) -> None:
        shutil.rmtree(self.raiz, ignore_errors=True)

    def test_marcas_contra_el_ultimo_commit(self):
        archivo = self.raiz / "app" / "main.py"
        marcas = gl.marcas(archivo, "print(1)\nprint(20)\nprint(3)\n")
        # Un solo trozo: la 2 cambió y la 3 entró en su lugar (revertir los devuelve juntos).
        self.assertEqual([(m["kind"], m["line"], m["count"], m["old"]) for m in marcas],
                         [("modified", 2, 2, "print(2)")])
        marcas = gl.marcas(archivo, "print(1)\nprint(2)\nprint(3)\n")
        self.assertEqual([(m["kind"], m["line"], m["count"]) for m in marcas], [("added", 3, 1)])
        self.assertEqual(gl.marcas(self.raiz / "nuevo.py", "x"), [])

    def test_estado_rama_archivos_y_carpetas(self):
        (self.raiz / "app" / "main.py").write_text("print(9)\n", encoding="utf-8")
        (self.raiz / "app" / "nuevo.py").write_text("x = 1\n", encoding="utf-8")
        estado = gl.estado(self.raiz / "app")
        self.assertEqual(estado["branch"], "trabajo")
        self.assertEqual(estado["changes"], 2)
        clave = (self.raiz / "app" / "main.py").as_posix().lower()
        self.assertEqual(estado["files"][clave], "M")
        self.assertEqual(estado["files"][(self.raiz / "app" / "nuevo.py").as_posix().lower()], "U")
        self.assertTrue(estado["folders"][(self.raiz / "app").as_posix().lower()])

    def test_una_carpeta_nueva_sale_entera(self):
        for n in range(30):
            escribir(self.raiz, {f"venv/lib/m{n}.py": "x = 1\n"})
        estado = gl.estado(self.raiz)
        self.assertEqual(estado["changes"], 1)
        self.assertTrue(estado["untracked"][(self.raiz / "venv").as_posix().lower()])
        self.assertEqual(estado["files"], {})
        antes = estado["stamp"]
        gl.olvidar_estado()
        self.assertEqual(gl.estado(self.raiz)["stamp"], antes)          # nada cambió: la misma marca
        (self.raiz / "leeme.md").write_text("adiós\n", encoding="utf-8")
        gl.olvidar_estado()
        self.assertNotEqual(gl.estado(self.raiz)["stamp"], antes)

    def test_fuera_de_un_repositorio(self):
        suelta = Path(tempfile.mkdtemp(prefix="chimera_sin_git_"))
        try:
            self.assertEqual(gl.estado(suelta)["branch"], "")
        finally:
            shutil.rmtree(suelta, ignore_errors=True)


class Reemplazar(unittest.TestCase):
    def setUp(self) -> None:
        self.raiz = Path(tempfile.mkdtemp(prefix="chimera_reemplazar_"))
        escribir(self.raiz, {
            "servicios/pedidos.py": "total = redondear(x)\nparcial = redondear(y)  # redondear\n",
            "util/dinero.py": "def redondear(v):\n    return round(v)\n",
            "node_modules/lib/x.js": "redondear()\n",
            "dist/salida.py": "redondear()\n",
            "notas.md": "Redondear siempre\n",
        })
        (self.raiz / "crlf.txt").write_bytes(b"redondear\r\notra\r\n")
        (self.raiz / "latino.txt").write_bytes("redondear año\n".encode("cp1252"))
        (self.raiz / "imagen.bin").write_bytes(b"\0\0redondear")

    def tearDown(self) -> None:
        shutil.rmtree(self.raiz, ignore_errors=True)

    def test_buscar_con_vista_previa_y_sin_carpetas_de_dependencias(self):
        r = rp.buscar(self.raiz, "redondear", "redondear_cop")
        rutas = {h["rel"] for h in r["hits"]}
        self.assertNotIn("node_modules/lib/x.js", rutas)
        self.assertNotIn("dist/salida.py", rutas)
        self.assertNotIn("imagen.bin", rutas)
        self.assertIn("notas.md", rutas)                    # sin distinguir mayúsculas
        self.assertEqual(r["total"], 7)
        hit = next(h for h in r["hits"] if h["rel"] == "servicios/pedidos.py" and h["line"] == 1)
        self.assertEqual((hit["before"], hit["match"], hit["after"]), ("total = ", "redondear", "(x)"))

    def test_mayusculas_y_palabra_completa(self):
        self.assertEqual(rp.buscar(self.raiz, "Redondear", mayusculas=True)["total"], 1)
        escribir(self.raiz, {"extra.py": "redondearlo = 1\n"})
        self.assertEqual(rp.buscar(self.raiz, "redondear", palabra=True)["total"], 7)

    def test_aplicar_respeta_exclusiones_codificacion_y_saltos(self):
        r = rp.buscar(self.raiz, "redondear", "redondear_cop", mayusculas=True)
        excluida = next(h["key"] for h in r["hits"] if h["rel"] == "servicios/pedidos.py" and h["line"] == 2
                        and h["col"] > 20)
        hecho = rp.aplicar(self.raiz, "redondear", "redondear_cop", mayusculas=True, excluidas=[excluida])
        pedidos = (self.raiz / "servicios" / "pedidos.py").read_text(encoding="utf-8")
        self.assertIn("total = redondear_cop(x)", pedidos)
        self.assertIn("parcial = redondear_cop(y)  # redondear", pedidos)      # el comentario se excluyó
        self.assertEqual((self.raiz / "crlf.txt").read_bytes(), b"redondear_cop\r\notra\r\n")
        self.assertEqual((self.raiz / "latino.txt").read_bytes(), "redondear_cop año\n".encode("cp1252"))
        self.assertEqual((self.raiz / "dist" / "salida.py").read_text(encoding="utf-8"), "redondear()\n")
        self.assertEqual(hecho["count"], 5)
        self.assertTrue(rp.puede_deshacer())
        rp.deshacer()
        self.assertEqual((self.raiz / "crlf.txt").read_bytes(), b"redondear\r\notra\r\n")
        self.assertIn("total = redondear(x)", (self.raiz / "servicios" / "pedidos.py").read_text(encoding="utf-8"))

    def test_los_abiertos_con_cambios_se_saltan(self):
        pedidos = self.raiz / "servicios" / "pedidos.py"
        hecho = rp.aplicar(self.raiz, "redondear", "r", saltar=[str(pedidos)])
        self.assertEqual([s["path"] for s in hecho["skipped"]], [pedidos.as_posix()])
        self.assertIn("redondear", pedidos.read_text(encoding="utf-8"))

    def test_expresion_regular_con_grupos(self):
        r = rp.buscar(self.raiz, r"redondear\((\w)\)", r"round(\1)", regex=True)
        self.assertEqual(r["total"], 3)                         # (x), (y) y el def redondear(v)
        hit = next(h for h in r["hits"] if h["line"] == 1 and h["rel"] == "servicios/pedidos.py")
        self.assertEqual((hit["match"], hit["nuevo"]), ("redondear(x)", "round(x)"))
        # El tramo, sobre la línea sin sangría (lo que enseña el panel).
        self.assertEqual(hit["text"][hit["span"][0]:hit["span"][1]], "redondear(x)")
        # También como en VS Code: $1.
        hecho = rp.aplicar(self.raiz, r"redondear\((\w)\)", "round($1)", regex=True)
        self.assertEqual(hecho["count"], 3)
        self.assertEqual((self.raiz / "servicios" / "pedidos.py").read_text(encoding="utf-8"),
                         "total = round(x)\nparcial = round(y)  # redondear\n")

    def test_sin_regex_los_simbolos_son_texto(self):
        escribir(self.raiz, {"precio.txt": "vale $1.00 (o más)\n"})
        self.assertEqual(rp.buscar(self.raiz, "$1.00 (o", "")["total"], 1)
        rp.aplicar(self.raiz, "$1.00", r"\1 $2")
        self.assertEqual((self.raiz / "precio.txt").read_text(encoding="utf-8"), "vale \\1 $2 (o más)\n")

    def test_una_regex_o_un_grupo_mal_escritos_no_tocan_nada(self):
        with self.assertRaises(rp.PatronInvalido):
            rp.buscar(self.raiz, "redondear(", "", regex=True)
        antes = (self.raiz / "servicios" / "pedidos.py").read_text(encoding="utf-8")
        with self.assertRaises(rp.PatronInvalido):
            rp.aplicar(self.raiz, r"redondear\((\w)\)", r"round(\2)", regex=True)
        self.assertEqual((self.raiz / "servicios" / "pedidos.py").read_text(encoding="utf-8"), antes)

    def test_deshacer_no_pisa_lo_tocado_despues(self):
        rp.aplicar(self.raiz, "redondear", "r")
        (self.raiz / "notas.md").write_text("otra cosa\n", encoding="utf-8")
        resultado = rp.deshacer()
        self.assertIn((self.raiz / "notas.md").as_posix(), resultado["skipped"])
        self.assertEqual((self.raiz / "notas.md").read_text(encoding="utf-8"), "otra cosa\n")


if __name__ == "__main__":
    unittest.main()
