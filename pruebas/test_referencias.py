"""
test_referencias.py — ir a una definición, buscar referencias y renombrar,
sin inventar cuando hay más de un dueño posible.

La mitad de las pruebas de abajo no comprueban que algo SÍ se encuentre:
comprueban que algo se NIEGA a adivinar. `abrir` está definido dos veces en
el proyecto de mentira, en dos clases sin ninguna relación entre ellas —
igual que `Overview` o `Index` en un proyecto real (ver
`test_resolve.py`) —, y confundirlas renombraría la mitad equivocada de un
archivo que nadie pidió tocar.
"""
from __future__ import annotations

import unittest

from .util import ProyectoTemporal


class ProyectoReferencias(ProyectoTemporal):

    archivos = {
        "app/__init__.py": "",
        "app/util.py": (
            '"""Utilidades sueltas."""\n'
            "def ayudar():\n"
            '    """Hace algo pequeño."""\n'
            "    return 1\n"
        ),
        "app/uno.py": (
            "from .util import ayudar\n"
            "\n"
            "def usar_uno():\n"
            "    return ayudar() + ayudar()\n"
        ),
        "app/dos.py": (
            "from .util import ayudar\n"
            "\n"
            "def usar_dos():\n"
            "    return ayudar()\n"
        ),
        "app/ventana.py": (
            "class Ventana:\n"
            '    """La principal."""\n'
            "    def abrir(self):\n"
            '        """La enseña."""\n'
            "        return 1\n"
            "\n"
            "    def cerrar(self):\n"
            "        self.abrir()\n"
        ),
        "app/otra_ventana.py": (
            "class OtraVentana:\n"
            '    """Sin relación con Ventana."""\n'
            "    def abrir(self):\n"
            "        return 2\n"
        ),
    }

    # ── by_short_name ───────────────────────────────────────────────────────
    def test_by_short_name_encuentra_las_dos_definiciones_sin_relacion(self):
        hits = self.repo.by_short_name("abrir")
        self.assertEqual({path for path, _s in hits},
                         {"app/ventana.py", "app/otra_ventana.py"})

    def test_by_short_name_vacio_si_no_existe(self):
        self.assertEqual(self.repo.by_short_name("esto_no_existe_en_ningun_sitio"), [])

    # ── find_references: nombre sin ambigüedad, cruza archivos ─────────────
    def test_find_references_cruza_archivos_para_un_dueno_unico(self):
        refs = self.vista.find_references("ayudar", "app/uno.py")
        paths = {r.path for r in refs}
        self.assertEqual(paths, {"app/util.py", "app/uno.py", "app/dos.py"})
        # Por LÍNEA, no por ocurrencia: el import y la línea de la llamada
        # —con dos usos seguidos, `ayudar() + ayudar()`— cuentan una vez
        # cada una.
        self.assertEqual(sum(1 for r in refs if r.path == "app/uno.py"), 2)
        self.assertEqual(sum(1 for r in refs if r.path == "app/dos.py"), 2)
        definicion = [r for r in refs if r.is_definition]
        self.assertEqual(len(definicion), 1)
        self.assertEqual(definicion[0].path, "app/util.py")

    def test_find_references_no_necesita_archivo_de_partida_si_no_hay_ambiguedad(self):
        # "" tampoco es ninguno de los definidores, pero como sólo hay UNO,
        # no hace falta desempatar nada.
        refs = self.vista.find_references("ayudar", "")
        self.assertTrue(any(r.path == "app/dos.py" for r in refs))

    # ── find_references: nombre ambiguo, se limita al archivo de partida ───
    def test_find_references_metodo_ambiguo_se_limita_a_su_propio_archivo(self):
        refs = self.vista.find_references("abrir", "app/ventana.py")
        paths = {r.path for r in refs}
        self.assertEqual(paths, {"app/ventana.py"})
        self.assertEqual(len(refs), 2)  # la definición y el self.abrir() de cerrar()

    def test_find_references_metodo_ambiguo_cambia_de_lado_segun_quien_pregunta(self):
        refs = self.vista.find_references("abrir", "app/otra_ventana.py")
        paths = {r.path for r in refs}
        self.assertEqual(paths, {"app/otra_ventana.py"})

    def test_find_references_metodo_ambiguo_sin_archivo_de_partida_no_inventa(self):
        self.assertEqual(self.vista.find_references("abrir", ""), [])
        self.assertEqual(self.vista.find_references("abrir", "app/uno.py"), [])

    # ── rename_plan: los frenos ─────────────────────────────────────────────
    def test_rename_plan_rechaza_nombre_nuevo_invalido(self):
        plan = self.vista.rename_plan("ayudar", "123malo", "app/uno.py")
        self.assertFalse(plan.ok)
        self.assertIn("identificador", plan.error)

    def test_rename_plan_rechaza_mismo_nombre(self):
        plan = self.vista.rename_plan("ayudar", "ayudar", "app/uno.py")
        self.assertFalse(plan.ok)

    def test_rename_plan_rechaza_nombre_demasiado_corto(self):
        plan = self.vista.rename_plan("ab", "cd", "app/uno.py")
        self.assertFalse(plan.ok)
        self.assertIn("corto", plan.error)

    def test_rename_plan_rechaza_nombre_desconocido(self):
        plan = self.vista.rename_plan("esto_no_existe", "nuevo", "app/uno.py")
        self.assertFalse(plan.ok)
        self.assertIn("no se define", plan.error)

    def test_rename_plan_metodo_ambiguo_sin_archivo_pide_ir_a_la_definicion(self):
        plan = self.vista.rename_plan("abrir", "abrir_v2", "")
        self.assertFalse(plan.ok)
        self.assertIn("definición", plan.error)

    def test_rename_plan_metodo_ambiguo_con_archivo_solo_toca_ese_archivo(self):
        plan = self.vista.rename_plan("abrir", "abrir_v2", "app/ventana.py")
        self.assertTrue(plan.ok, plan.error)
        self.assertEqual({f.path for f in plan.files}, {"app/ventana.py"})
        # no debe aparecer "abrir_v2" en el archivo de la otra clase
        for f in plan.files:
            self.assertNotIn("otra_ventana", f.path)

    def test_rename_plan_cuenta_las_apariciones_correctas(self):
        plan = self.vista.rename_plan("ayudar", "ayudar_v2", "app/uno.py")
        self.assertTrue(plan.ok, plan.error)
        counts = {f.path: f.count for f in plan.files}
        # Por OCURRENCIA, no por línea: `return ayudar() + ayudar()` cuenta
        # dos veces — las dos se van a sustituir de verdad.
        self.assertEqual(counts["app/util.py"], 1)          # def ayudar():
        self.assertEqual(counts["app/uno.py"], 3)            # import + 2 llamadas
        self.assertEqual(counts["app/dos.py"], 2)            # import + 1 llamada
        self.assertEqual(plan.total, 6)

    def test_rename_plan_avisa_si_el_nombre_nuevo_ya_existe(self):
        plan = self.vista.rename_plan("usar_uno", "usar_dos", "app/uno.py")
        self.assertTrue(plan.ok, plan.error)
        self.assertNotEqual(plan.warning, "")

    def test_rename_plan_no_escribe_nada_en_disco(self):
        antes = (self.vista.root / "app/util.py").read_text(encoding="utf-8")
        self.vista.rename_plan("ayudar", "ayudar_v2", "app/uno.py")
        despues = (self.vista.root / "app/util.py").read_text(encoding="utf-8")
        self.assertEqual(antes, despues)


class RenombradoAplicado(ProyectoTemporal):
    """Aparte, con su propio proyecto: `apply_rename` SÍ escribe en disco, y
    reutilizar el proyecto de la clase de arriba dejaría los archivos
    tocados a medio camino de las pruebas que vienen detrás —el orden de
    ejecución de `unittest` es alfabético, no el orden en que están escritas
    aquí, así que «se ejecuta después» no es una garantía en la que apoyarse."""

    archivos = {
        "app/__init__.py": "",
        "app/util.py": (
            "def ayudar():\n"
            "    return 1\n"
        ),
        "app/uno.py": (
            "from .util import ayudar\n"
            "\n"
            "def usar_uno():\n"
            "    return ayudar()\n"
        ),
    }

    def test_apply_rename_escribe_y_el_nombre_viejo_deja_de_estar(self):
        resultado = self.vista.apply_rename("ayudar", "ayudar_v2", "app/uno.py")
        self.assertTrue(resultado.ok, resultado.error)
        self.assertEqual(set(resultado.changed_paths), {"app/util.py", "app/uno.py"})

        nuevo_util = (self.vista.root / "app/util.py").read_text(encoding="utf-8")
        nuevo_uno = (self.vista.root / "app/uno.py").read_text(encoding="utf-8")
        self.assertIn("def ayudar_v2():", nuevo_util)
        self.assertNotIn("ayudar()", nuevo_util)
        self.assertIn("import ayudar_v2", nuevo_uno)
        self.assertIn("return ayudar_v2()", nuevo_uno)
        self.assertNotRegex(nuevo_uno, r"\bayudar\b")


class UsosPosibles(ProyectoTemporal):
    """`possible_method_uses` — la conjetura declarada, aparte de todo lo
    de arriba. Mismo método ambiguo (`abrir`), pero aquí lo que se
    comprueba es justo lo que `find_references` se niega a hacer: cruzar
    de archivo para un método, con una pista textual en vez de una prueba
    del grafo."""

    archivos = {
        "app/__init__.py": "",
        "app/ventana.py": (
            "class Ventana:\n"
            "    def abrir(self):\n"
            "        return 1\n"
        ),
        "app/otra_ventana.py": (
            "class OtraVentana:\n"
            "    def abrir(self):\n"
            "        return 2\n"
        ),
        "app/lanzador.py": (
            "from .ventana import Ventana\n"
            "\n"
            "def iniciar():\n"
            "    v = Ventana()\n"
            "    return v.abrir()\n"
        ),
        "app/sin_relacion.py": (
            "def suelto():\n"
            "    return 1\n"
        ),
    }

    def test_encuentra_el_uso_cruzando_de_archivo(self):
        usos = self.vista.possible_method_uses("app/ventana.py", "abrir")
        paths = {u.path for u in usos}
        self.assertIn("app/lanzador.py", paths)
        self.assertNotIn("app/otra_ventana.py", paths)
        self.assertNotIn("app/sin_relacion.py", paths)

    def test_la_propia_definicion_sale_aunque_no_se_construya_a_si_misma(self):
        usos = self.vista.possible_method_uses("app/ventana.py", "abrir")
        definicion = [u for u in usos if u.is_definition]
        self.assertEqual(len(definicion), 1)
        self.assertEqual(definicion[0].path, "app/ventana.py")
        self.assertEqual(definicion[0].line, 2)

    def test_esto_llega_donde_find_references_se_niega(self):
        """La diferencia con el camino seguro: `find_references` no cruza
        de archivo para un método, aunque aquí no haya ninguna ambigüedad
        real que lo justifique —es la regla, no el caso concreto—."""
        seguro = self.vista.find_references("abrir", "app/ventana.py")
        self.assertEqual({r.path for r in seguro}, {"app/ventana.py"})

        posible = self.vista.possible_method_uses("app/ventana.py", "abrir")
        self.assertIn("app/lanzador.py", {r.path for r in posible})

    def test_metodo_desconocido_sale_vacio(self):
        self.assertEqual(
            self.vista.possible_method_uses("app/ventana.py", "no_existe"), [])

    def test_funcion_suelta_no_es_un_metodo_y_sale_vacio(self):
        """Sólo para métodos —nombres cualificados—: una función suelta ya
        la cubre `find_references` sin necesidad de adivinar nada."""
        self.assertEqual(
            self.vista.possible_method_uses("app/sin_relacion.py", "suelto"), [])


if __name__ == "__main__":
    unittest.main()
