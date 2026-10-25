"""
test_db_modelo.py — el diagrama entidad-relación, el modelo relacional y lo que se
exporta de ellos (`db/diagrama_er.py`, `db/modelo.py`, `db/diagrama_svg.py`).

Sin base ni ventana: un esquema escrito a mano con todo lo que hay que deducir.
alumno y curso por matricula (N:M, con nota); pedido de cliente (1:N y todo pedido
tiene cliente); linea, débil, de pedido; perfil 1:1 de cliente; empleado con su
jefe (recursiva); registro, sin claves ni relaciones.
"""
from __future__ import annotations

import unittest
import xml.etree.ElementTree as ET

from chimera.db import diagrama, diagrama_er, diagrama_svg, modelo
from chimera.db.esquema import ClaveForanea, Columna, Esquema, Indice, Tabla


def _tabla(nombre, columnas, foraneas=(), indices=()):
    return Tabla(nombre, columnas=list(columnas), claves_foraneas=list(foraneas), indices=list(indices))


def _pk(nombre, posicion=1):
    return Columna(nombre, "INTEGER", nula=False, pk=posicion)


def _esquema() -> Esquema:
    return Esquema([
        _tabla("alumno", [_pk("id"), Columna("nombre", "TEXT", nula=False)]),
        _tabla("curso", [_pk("id"), Columna("titulo", "TEXT")]),
        _tabla("matricula", [_pk("alumno_id", 1), _pk("curso_id", 2), Columna("nota", "REAL")],
               [ClaveForanea(["alumno_id"], "alumno", ["id"]), ClaveForanea(["curso_id"], "curso", ["id"])]),
        _tabla("cliente", [_pk("id"), Columna("nombre", "TEXT", nula=False)]),
        _tabla("pedido", [_pk("id"), Columna("cliente_id", "INTEGER", nula=False), Columna("total", "REAL")],
               [ClaveForanea(["cliente_id"], "cliente", ["id"], al_borrar="CASCADE")]),
        _tabla("linea", [_pk("pedido_id", 1), _pk("numero", 2), Columna("cantidad", "INTEGER")],
               [ClaveForanea(["pedido_id"], "pedido", ["id"])]),
        _tabla("perfil", [_pk("id"), Columna("cliente_id", "INTEGER", nula=False), Columna("bio", "TEXT")],
               [ClaveForanea(["cliente_id"], "cliente", ["id"])],
               [Indice("perfil_cliente", ["cliente_id"], unico=True, origen="unique")]),
        _tabla("empleado", [_pk("id"), Columna("jefe_id", "INTEGER")],
               [ClaveForanea(["jefe_id"], "empleado", ["id"])]),
        _tabla("registro", [Columna("texto", "TEXT")]),
    ])


class Deducir(unittest.TestCase):
    def setUp(self) -> None:
        self.entidades, self.relaciones, self.lineas = diagrama_er.deducir(_esquema())

    def lados(self, relacion: str) -> dict:
        return {li["entidad"]: li for li in self.lineas if li["relacion"] == relacion}

    def test_la_tabla_puente_es_un_rombo_n_m(self):
        self.assertNotIn("e:matricula", [e.nombre for e in self.entidades])
        nm = next(r for r in self.relaciones if r.nombre == "nm:matricula")
        self.assertEqual(sorted(li["card"] for li in self.lados(nm.nombre).values()), ["M", "N"])
        # Lo que la tabla puente guarda además de las claves es de la relación.
        self.assertEqual([a["nombre"] for a in nm.atributos], ["nota"])

    def test_uno_a_muchos_con_participacion_total(self):
        lados = self.lados("r:pedido>cliente:cliente_id")
        self.assertEqual((lados["e:cliente"]["card"], lados["e:pedido"]["card"]), ("1", "N"))
        # cliente_id es obligatoria: todo pedido tiene cliente (no todo cliente, pedido).
        self.assertTrue(lados["e:pedido"]["total"])
        self.assertFalse(lados["e:cliente"]["total"])
        self.assertEqual((lados["e:pedido"]["min"], lados["e:pedido"]["max"]), ("1", "1"))
        # La foránea dibujada como relación no se repite como atributo.
        pedido = next(e for e in self.entidades if e.nombre == "e:pedido")
        self.assertEqual([a["nombre"] for a in pedido.atributos], ["id", "total"])

    def test_foranea_unica_es_uno_a_uno(self):
        lados = self.lados("r:perfil>cliente:cliente_id")
        self.assertEqual((lados["e:cliente"]["card"], lados["e:perfil"]["card"]), ("1", "1"))

    def test_entidad_debil_con_su_clave_parcial(self):
        linea = next(e for e in self.entidades if e.nombre == "e:linea")
        self.assertTrue(linea.debil)
        self.assertEqual([a["nombre"] for a in linea.atributos if a["parcial"]], ["numero"])
        self.assertTrue(next(r for r in self.relaciones if r.nombre == "r:linea>pedido:pedido_id").debil)

    def test_recursiva_con_dos_lados_y_su_papel(self):
        lineas = [li for li in self.lineas if li["relacion"] == "r:empleado>empleado:jefe_id"]
        self.assertEqual(len(lineas), 2)
        self.assertNotEqual(lineas[0]["lado"], lineas[1]["lado"])
        self.assertIn("jefe", [li["rol"] for li in lineas])


class Colocar(unittest.TestCase):
    def test_nada_se_pisa_y_la_suelta_va_aparte(self):
        d = diagrama_er.diagrama_er(_esquema())
        cajas = d["nodos"]
        for i, a in enumerate(cajas):
            for b in cajas[i + 1:]:
                solapan = a["x"] < b["x"] + b["ancho"] and b["x"] < a["x"] + a["ancho"] and \
                    a["y"] < b["y"] + b["alto"] and b["y"] < a["y"] + a["alto"]
                self.assertFalse(solapan, (a["nombre"], b["nombre"]))
        self.assertTrue(next(c for c in cajas if c["texto"] == "registro")["suelta"])
        self.assertEqual((d["entidades"], d["relaciones"], d["nm"], d["debiles"], d["sueltas"], d["islas"]),
                         (8, 5, 1, 1, 1, 3))

    def test_sin_atributos(self):
        d = diagrama_er.diagrama_er(_esquema(), "ninguno")
        self.assertEqual({len(c["atributos"]) for c in d["nodos"]}, {0})


class Relacional(unittest.TestCase):
    def setUp(self) -> None:
        self.e = _esquema()

    def test_las_madres_antes_que_las_hijas(self):
        r = modelo.relaciones(self.e)
        nombres = [x["nombre"] for x in r]
        self.assertLess(nombres.index("cliente"), nombres.index("pedido"))
        self.assertLess(nombres.index("pedido"), nombres.index("linea"))
        pedido = next(x for x in r if x["nombre"] == "pedido")
        cliente = next(x for x in r if x["nombre"] == "cliente")
        self.assertEqual((pedido["clave"], pedido["foraneas"][0]["tabla"]), (["id"], "cliente"))
        self.assertEqual([x["tabla"] for x in cliente["referenciadaPor"]], ["pedido", "perfil"])

    def test_texto(self):
        t = modelo.texto(self.e)
        self.assertIn("Clave foránea: cliente_id → cliente (id)", t)
        self.assertIn("(sin clave primaria)", t)

    def test_cada_formato_con_su_extension(self):
        for formato, (_, extension) in modelo.FORMATOS.items():
            texto, ext = modelo.exportar(self.e, formato, "Prueba")
            self.assertEqual(ext, extension)
            self.assertTrue(texto.strip(), formato)
        with self.assertRaises(ValueError):
            modelo.exportar(self.e, "pdf")

    def test_sql_madres_primero_y_con_sus_reglas(self):
        s = modelo.sql(self.e)
        self.assertLess(s.index("CREATE TABLE cliente"), s.index("CREATE TABLE pedido"))
        self.assertIn("REFERENCES cliente (id) ON DELETE CASCADE", s)

    def test_mermaid_y_dbml(self):
        m = modelo.mermaid(self.e)
        self.assertEqual(m.splitlines()[0], "erDiagram")
        self.assertIn('cliente ||..o{ pedido : "cliente_id"', m)
        self.assertIn('cliente ||..o| perfil : "cliente_id"', m)
        self.assertIn("Ref: matricula.alumno_id > alumno.id", modelo.dbml(self.e))
        p = modelo.plantuml(self.e).strip().splitlines()
        self.assertEqual((p[0], p[-1]), ("@startuml", "@enduml"))


class Svg(unittest.TestCase):
    def test_las_dos_notaciones_son_svg_valido(self):
        e = _esquema()
        for datos in (diagrama.diagrama(e), diagrama_er.diagrama_er(e)):
            raiz = ET.fromstring(diagrama_svg.svg(datos))
            self.assertEqual(raiz.tag, "{http://www.w3.org/2000/svg}svg")
            self.assertIn("cliente", "".join(raiz.itertext()))


if __name__ == "__main__":
    unittest.main()
