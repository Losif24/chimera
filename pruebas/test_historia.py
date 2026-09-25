"""
test_historia.py — la historia de un archivo en CODE (`ui/historia.py`).

Lo que se lee de git se prueba sobre un repositorio de mentira con fechas fijas,
y lo que se pinta y se devuelve al editor, sin git: rehacer los dos lados a
partir de las filas y aplicar los bloques tiene que dar el texto exacto.
"""
from __future__ import annotations

import os
import random
import shutil
import subprocess
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QEventLoop  # noqa: E402
from PySide6.QtGui import QGuiApplication, QTextDocument  # noqa: E402

_app = QGuiApplication.instance() or QGuiApplication([])

from chimera.ui import historia as H  # noqa: E402
from chimera.ui.edicion import EditorTools  # noqa: E402

AHORA = 1790000000          # 2026-09-21 (lunes) 09:13 en Bogotá
#: Letras y líneas vacías: una línea vacía que se restaura es `texto` "" con `nuevas` 1.
LETRAS = ["a", "b", "c", "d", "e", "f", "", ""]


def texto_de(lineas: list[str]) -> str:
    return "".join(linea + "\n" for linea in lineas)


def aplicar(lineas: list[str], cambios: list[dict]) -> list[str]:
    """Lo mismo que `EditorTools.reemplazarLineas`, sobre una lista: de abajo arriba."""
    out = list(lineas)
    for c in sorted(cambios, key=lambda c: c["linea"], reverse=True):
        nuevas = c["texto"].split("\n") if c["nuevas"] else []
        out[c["linea"] - 1:c["linea"] - 1 + c["cuantas"]] = nuevas
    return out


def lados(dif: dict) -> tuple[list[str], list[str]]:
    """Rehace los dos textos a partir de las filas: ' ' y '-' son antes, ' ' y '+' después."""
    filas = dif["texto"].split("\n") if dif["texto"] or dif["tipos"] else []
    antes = [f for f, t in zip(filas, dif["tipos"]) if t in " -"]
    despues = [f for f, t in zip(filas, dif["tipos"]) if t in " +"]
    return antes, despues


class Fechas(unittest.TestCase):
    def test_lo_que_se_lee_de_un_vistazo(self):
        self.assertEqual(H.cuando(AHORA - 20, AHORA), "ahora mismo")
        self.assertEqual(H.cuando(AHORA - 5 * 60, AHORA), "hace 5 min")
        self.assertEqual(H.cuando(AHORA - 3 * 3600, AHORA), "hace 3 h")
        self.assertEqual(H.cuando(AHORA - 30 * 3600, AHORA), "ayer")
        self.assertEqual(H.cuando(AHORA - 4 * 86400, AHORA), "hace 4 días")
        self.assertEqual(H.cuando(AHORA - 20 * 86400, AHORA), "1 sep")
        self.assertEqual(H.cuando(AHORA - 400 * 86400, AHORA), "17 ago 2025")

    def test_la_hora_es_la_de_bogota(self):
        self.assertEqual(H.fecha_larga(AHORA), "21 sep 2026, 09:13")

    def test_de_madrugada_lo_de_anoche_es_ayer(self):
        # 00:30 en Bogotá; el commit fue a las 22:00 del día anterior (hace 2,5 h).
        madrugada = int(datetime(2026, 9, 22, 0, 30, tzinfo=H.BOGOTA).timestamp())
        self.assertEqual(H.cuando(madrugada - int(2.5 * 3600), madrugada), "ayer")


class LineaEnHead(unittest.TestCase):
    def test_lo_nuevo_no_tiene_autor_y_lo_de_debajo_se_corre(self):
        marcas = [{"line": 3, "count": 2, "kind": "added", "oldCount": 0}]
        self.assertEqual(H.linea_en_head(2, marcas), 2)
        self.assertEqual(H.linea_en_head(3, marcas), 0)
        self.assertEqual(H.linea_en_head(4, marcas), 0)
        self.assertEqual(H.linea_en_head(5, marcas), 3)

    def test_cambiadas_y_borradas(self):
        marcas = [{"line": 2, "count": 1, "kind": "modified", "oldCount": 3},
                  {"line": 6, "count": 0, "kind": "deleted", "oldCount": 2}]
        self.assertEqual(H.linea_en_head(1, marcas), 1)
        self.assertEqual(H.linea_en_head(2, marcas), 0)
        self.assertEqual(H.linea_en_head(3, marcas), 5)      # 1 línea por 3: +2
        self.assertEqual(H.linea_en_head(5, marcas), 7)
        self.assertEqual(H.linea_en_head(6, marcas), 10)     # y 2 borradas justo encima: +2 más

    def test_lo_borrado_al_final_no_mueve_nada(self):
        marcas = [{"line": 4, "count": 0, "kind": "deleted", "oldCount": 3, "atEnd": True}]
        self.assertEqual(H.linea_en_head(4, marcas), 4)

    def test_coincide_con_git_lineas(self):
        from chimera.ui.git_lineas import comparar
        rnd = random.Random(7)
        for _ in range(60):
            head = [f"l{i}" for i in range(rnd.randint(0, 25))]
            ahora = list(head)
            for _ in range(rnd.randint(0, 5)):
                p = rnd.randint(0, len(ahora))
                if rnd.random() < 0.4 and p < len(ahora):
                    del ahora[p]
                elif rnd.random() < 0.5 and p < len(ahora):
                    ahora[p] = "nuevo" + str(rnd.random())
                else:
                    ahora.insert(p, "nuevo" + str(rnd.random()))
            marcas = comparar("\n".join(head), "\n".join(ahora))
            for n, linea in enumerate(ahora, start=1):
                en_head = H.linea_en_head(n, marcas)
                if en_head:
                    self.assertEqual(head[en_head - 1], linea, (head, ahora, n))
                else:
                    self.assertTrue(linea.startswith("nuevo"), (head, ahora, n))


class Diferencias(unittest.TestCase):
    ANTES = "def a():\n    return 1\n\n\ndef b():\n    x = 2\n    return x\n" + "".join(f"# {i}\n" for i in range(20)) \
        + "def c():\n    pass\n"
    DESPUES = "def a():\n    return 10\n\n\ndef b():\n    x = 2\n    return x\n" \
        + "".join(f"# {i}\n" for i in range(20)) + "def c():\n    print('hola')\n    pass\n"

    def test_dos_trozos_con_su_contexto_y_su_funcion(self):
        d = H.diferencias(self.ANTES, self.DESPUES, 3, ".py")
        self.assertEqual((d["mas"], d["menos"]), (2, 1))
        self.assertEqual(len(d["cabeceras"]), 2)
        self.assertEqual(len(d["bloques"]), 2)
        self.assertIn("def a", d["cabeceras"][0]["titulo"])
        self.assertIn("def c", d["cabeceras"][1]["titulo"])
        self.assertEqual(d["tipos"][d["cabeceras"][0]["fila"]], "@")
        antes, despues = lados(d)
        self.assertIn("    return 1", antes)
        self.assertIn("    return 10", despues)
        self.assertNotIn("# 10", antes)              # lo lejano no sale con 3 de contexto

    def test_completo_rehace_los_dos_archivos(self):
        d = H.diferencias(self.ANTES, self.DESPUES, None, ".py")
        self.assertNotIn("@", d["tipos"])
        antes, despues = lados(d)
        self.assertEqual(antes, H._lineas(self.ANTES))
        self.assertEqual(despues, H._lineas(self.DESPUES))

    def test_los_numeros_de_cada_lado(self):
        d = H.diferencias("a\nb\nc\n", "a\nX\nc\n", 3)
        self.assertEqual(d["tipos"], "@ -+ ")
        self.assertEqual(d["numA"], [0, 1, 2, 0, 3])
        self.assertEqual(d["numB"], [0, 1, 0, 2, 3])

    def test_marca_la_palabra_que_cambio(self):
        d = H.diferencias("x = valor + 1\n", "x = valor + 2\n", 3)
        cambiadas = {(p["t"], d["texto"][p["pos"]:p["pos"] + p["largo"]]) for p in d["palabras"]}
        self.assertEqual(cambiadas, {("-", "1"), ("+", "2")})

    def test_iguales_y_archivo_nuevo(self):
        self.assertTrue(H.diferencias("a\n", "a\n")["iguales"])
        nuevo = H.diferencias(None, "a\nb\n", 3)
        self.assertEqual((nuevo["mas"], nuevo["menos"]), (2, 0))
        self.assertEqual(nuevo["bloques"][0]["na"], 0)

    def test_el_salto_final_no_es_una_linea_pero_se_restaura(self):
        d = H.diferencias("a\nb", "a\nb\n")
        self.assertEqual((d["iguales"], d["soloSalto"], d["bloques"]), (False, True, []))
        self.assertEqual(H.restaurar(d), [{"salto": False}])

    def test_la_palabra_se_empareja_con_su_linea_aunque_entre_otra_encima(self):
        d = H.diferencias("    return x * 2\n", "    # sin negativos\n    return max(0, x) * 2\n", 3)
        marcadas = {(p["t"], d["texto"][p["pos"]:p["pos"] + p["largo"]]) for p in d["palabras"]}
        self.assertIn(("+", "max(0, "), {(t, s.replace("x)", "")) for t, s in marcadas} | marcadas)
        self.assertTrue(any(t == "+" and "max" in s for t, s in marcadas), marcadas)

    def test_al_azar_las_filas_rehacen_los_dos_lados(self):
        rnd = random.Random(11)
        for _ in range(200):
            a = [rnd.choice(LETRAS) for _ in range(rnd.randint(0, 30))]
            b = list(a)
            for _ in range(rnd.randint(0, 6)):
                p = rnd.randint(0, len(b))
                if rnd.random() < 0.5 and p < len(b):
                    b[p] = rnd.choice(["x", "y", ""])
                elif rnd.random() < 0.5 and p < len(b):
                    del b[p]
                else:
                    b.insert(p, rnd.choice(["x", "y", ""]))
            ta, tb = texto_de(a), texto_de(b)
            completo = H.diferencias(ta, tb, None)
            self.assertEqual(lados(completo), (a, b))
            corto = H.diferencias(ta, tb, rnd.randint(0, 3))
            ra, rb = lados(corto)
            self.assertLessEqual(len(ra), len(a))
            # Cada bloque trae lo de antes y lo de después tal cual.
            for bl in corto["bloques"]:
                self.assertEqual(bl["antes"].split("\n") if bl["na"] else [], a[bl["a0"] - 1:bl["a0"] - 1 + bl["na"]])
                self.assertEqual(bl["despues"].split("\n") if bl["nb"] else [], b[bl["b0"] - 1:bl["b0"] - 1 + bl["nb"]])
            # Restaurar todos los bloques deja `b` como `a`.
            self.assertEqual(aplicar(b, H.restaurar(corto)), a)

    def test_con_git_sale_lo_mismo_que_sin_git(self):
        rnd = random.Random(3)
        a = [f"linea {rnd.randint(0, 40)}" for _ in range(300)]
        b = list(a)
        for _ in range(25):
            p = rnd.randint(0, len(b) - 1)
            b[p:p + rnd.randint(0, 3)] = [f"otra {rnd.random()}" for _ in range(rnd.randint(0, 3))]
        viejo = H.DIFFLIB_MAX
        try:
            H.DIFFLIB_MAX = 10
            con_git = H.diferencias("\n".join(a), "\n".join(b), None)
        finally:
            H.DIFFLIB_MAX = viejo
        self.assertEqual(lados(con_git), (a, b))
        self.assertEqual(aplicar(b, H.restaurar(con_git)), a)


class Ventana(unittest.TestCase):
    """La vista pide a Python sólo las filas que se ven: el corte tiene que dar lo mismo que filtrar."""

    def test_corta_igual_que_filtrar_todo(self):
        rnd = random.Random(9)
        a = [rnd.choice(LETRAS + ["x"] * 3) for _ in range(400)]
        b = list(a)
        for _ in range(40):
            p = rnd.randint(0, len(b) - 1)
            b[p:p + rnd.randint(0, 3)] = [rnd.choice(["n1", "n2 = valor + 1", ""]) for _ in range(rnd.randint(0, 3))]
        d = H.diferencias(texto_de(a), texto_de(b), 3)
        for desde, hasta in ((0, 50), (37, 91), (120, 400), (len(d["tipos"]) - 5, len(d["tipos"]) + 50)):
            v = H.ventana_de(d, desde, hasta)
            self.assertEqual(v["t"], d["tipos"][max(0, desde):hasta])
            self.assertEqual(v["b"], d["numB"][max(0, desde):hasta])
            for clave in ("tramos", "bloques"):
                esperado = [x["fila"] for x in d[clave] if x["fila"] < hasta and x["fila"] + x["filas"] > desde]
                self.assertEqual([x["fila"] for x in v[clave]], esperado, (clave, desde, hasta))
            for clave in ("palabras", "cabeceras"):
                esperado = [x["fila"] for x in d[clave] if desde <= x["fila"] < hasta]
                self.assertEqual([x["fila"] for x in v[clave]], esperado, (clave, desde, hasta))

    def test_el_resumen_no_lleva_lo_grande(self):
        d = H.diferencias("a\nb\n", "a\nc\n", 3)
        r = H.resumen_diferencias(d)
        self.assertFalse(set(H._GRANDES) & set(r))
        self.assertEqual((r["filas"], r["bloquesFila"], r["mas"]), (len(d["tipos"]), [d["bloques"][0]["fila"]], 1))


class Ubicar(unittest.TestCase):
    def bloque(self, antes, despues):
        d = H.diferencias(antes, despues, 3)
        self.assertEqual(len(d["bloques"]), 1)
        return d["bloques"][0]

    def test_deshacer_un_cambio_que_ya_se_movio_de_sitio(self):
        antes = "a\nb\nc\nd\n"
        commit = "a\nb\nNUEVA\nc\nd\n"
        bl = self.bloque(antes, commit)
        hoy = "cabecera\notra\na\nb\nNUEVA\nc\nd\nfin\n"
        u = H.ubicar(bl, hoy)
        self.assertTrue(u["ok"])
        self.assertEqual(aplicar(H._lineas(hoy), [u]), H._lineas("cabecera\notra\na\nb\nc\nd\nfin\n"))

    def test_entre_dos_iguales_gana_el_que_conserva_su_contexto(self):
        antes = "x\nuno\ny\nz\n"
        commit = "x\nuno\nDOS\ny\nz\n"
        bl = self.bloque(antes, commit)
        hoy = "DOS\nx\nuno\nDOS\ny\nz\n"
        u = H.ubicar(bl, hoy)
        self.assertEqual(u["linea"], 4)

    def test_un_borrado_se_devuelve_por_lo_que_tenia_alrededor(self):
        antes = "a\nb\nBORRADA\nc\nd\n"
        commit = "a\nb\nc\nd\n"
        bl = self.bloque(antes, commit)
        hoy = "cero\na\nb\nc\nd\n"
        u = H.ubicar(bl, hoy)
        self.assertTrue(u["ok"])
        self.assertEqual(aplicar(H._lineas(hoy), [u]), ["cero", "a", "b", "BORRADA", "c", "d"])

    def test_si_ya_no_esta_lo_dice(self):
        bl = self.bloque("a\n", "a\nb\n")
        self.assertFalse(H.ubicar(bl, "otra cosa\n")["ok"])


class ReemplazarLineas(unittest.TestCase):
    def doc(self, texto: str) -> tuple[QTextDocument, EditorTools]:
        doc = QTextDocument()
        doc.setPlainText(texto)
        doc.documentLayout()
        tools = EditorTools()
        tools.usar_documento(doc)
        return doc, tools

    def test_igual_que_la_lista_y_un_solo_deshacer(self):
        rnd = random.Random(5)
        for _ in range(120):
            a = [rnd.choice(LETRAS) for _ in range(rnd.randint(1, 15))]
            b = list(a)
            for _ in range(rnd.randint(1, 4)):
                p = rnd.randint(0, len(b))
                if rnd.random() < 0.3 and p < len(b):
                    del b[p]
                elif rnd.random() < 0.5 and p < len(b):
                    b[p] = rnd.choice(["x", ""])
                else:
                    b.insert(p, rnd.choice(["x", "y", ""]))
            final = rnd.random() < 0.5
            texto_b = "\n".join(b) + ("\n" if final else "")
            doc, tools = self.doc(texto_b)
            cambios = H.restaurar(H.diferencias(texto_de(a), texto_b, 3))
            tools.reemplazarLineas(cambios)
            # Exacto, salto del final incluido; y todo se deshace de una vez.
            self.assertEqual(doc.toPlainText(), texto_de(a), (a, b, final))
            doc.undo()
            self.assertEqual(doc.toPlainText(), texto_b)

    def test_escribir_al_final_y_revertir_devuelve_el_salto(self):
        head = "a\nb\n"
        doc, tools = self.doc(head + "# nota")          # se escribió en la última línea (vacía)
        tools.reemplazarLineas(H.restaurar(H.diferencias(head, doc.toPlainText(), 3)))
        self.assertEqual(doc.toPlainText(), head)

    def test_en_un_documento_vacio(self):
        doc, tools = self.doc("")
        tools.reemplazarLineas([{"linea": 1, "cuantas": 0, "texto": "hola\nmundo"}])
        self.assertEqual(doc.toPlainText(), "hola\nmundo")


# ── contra git de verdad ────────────────────────────────────────────────────
def _git(raiz: Path, *args: str, fecha: int = AHORA - 10 * 86400) -> None:
    subprocess.run(["git", "-C", str(raiz), *args], check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "Ana", "GIT_AUTHOR_EMAIL": "ana@x",
                        "GIT_COMMITTER_NAME": "Ana", "GIT_COMMITTER_EMAIL": "ana@x",
                        "GIT_AUTHOR_DATE": f"@{fecha} -0500", "GIT_COMMITTER_DATE": f"@{fecha} -0500"})


FUNCIONES = "def uno():\n    return 1\n\n\ndef dos():\n    return 2\n"


class ContraGit(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.raiz = Path(tempfile.mkdtemp(prefix="chimera_historia_prueba_")).resolve()
        r = cls.raiz
        _git(r, "init", "-q")
        _git(r, "config", "user.email", "ana@x")
        _git(r, "config", "user.name", "Ana")
        (r / "viejo.py").write_text(FUNCIONES, encoding="utf-8")
        _git(r, "add", ".")
        _git(r, "commit", "-q", "-m", "Crea el módulo", fecha=AHORA - 30 * 86400)
        _git(r, "mv", "viejo.py", "modulo.py")
        _git(r, "commit", "-q", "-m", "Lo renombra", fecha=AHORA - 20 * 86400)
        (r / "modulo.py").write_text(FUNCIONES.replace("return 2", "return 22"), encoding="utf-8")
        _git(r, "commit", "-q", "-am", "Cambia dos", fecha=AHORA - 10 * 86400)
        (r / "suelto.py").write_text("x = 1\n", encoding="utf-8")

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.raiz, ignore_errors=True)

    def test_la_historia_sigue_el_renombrado(self):
        h = H.historial(self.raiz / "modulo.py")
        self.assertEqual(h["estado"], "ok")
        self.assertEqual([c["asunto"] for c in h["commits"]], ["Cambia dos", "Lo renombra", "Crea el módulo"])
        cambia, renombra, crea = h["commits"]
        self.assertEqual((cambia["mas"], cambia["menos"]), (1, 1))
        self.assertTrue(renombra["renombrado"])
        self.assertEqual((renombra["rutaAntes"], renombra["ruta"]), ("viejo.py", "modulo.py"))
        self.assertEqual(crea["ruta"], "viejo.py")
        self.assertTrue(all(c["tuyo"] for c in h["commits"]))
        self.assertEqual(h["resumen"]["total"], 3)
        self.assertEqual(h["resumen"]["autores"][0]["nombre"], "Ana")
        self.assertTrue(h["resumen"]["primero"]["creacion"])

    def test_cada_version_con_el_nombre_de_su_momento(self):
        h = H.historial(self.raiz / "modulo.py")
        crea = h["commits"][-1]
        self.assertEqual(H.version(self.raiz, crea["hash"], crea["ruta"]), FUNCIONES)
        self.assertIsNone(H.version(self.raiz, crea["hash"], "modulo.py"))

    def test_la_historia_de_una_funcion(self):
        # `dos` son las líneas 5-6 de HEAD: sólo la crearon y la cambiaron.
        h = H.historial_de_lineas(self.raiz / "modulo.py", 5, 6)
        self.assertEqual([c["asunto"] for c in h["commits"]], ["Cambia dos", "Crea el módulo"])
        self.assertEqual((h["commits"][0]["mas"], h["commits"][0]["menos"]), (1, 1))
        uno = H.historial_de_lineas(self.raiz / "modulo.py", 1, 2)
        self.assertEqual([c["asunto"] for c in uno["commits"]], ["Crea el módulo"])

    def test_quien_escribio_cada_linea(self):
        a = H.autoria(self.raiz / "modulo.py")
        self.assertEqual(a["estado"], "ok")
        por_linea = [a["commits"][i]["asunto"] for i in a["lineas"]]
        self.assertEqual(por_linea[5], "Cambia dos")
        self.assertEqual(por_linea[0], "Crea el módulo")
        cambio = a["commits"][a["lineas"][5]]
        self.assertEqual(cambio["rutaAntes"], "modulo.py")
        self.assertTrue(cambio["padre"])

    def test_sin_seguimiento_y_sin_git(self):
        self.assertEqual(H.historial(self.raiz / "suelto.py")["estado"], "sin_seguimiento")
        fuera = Path(tempfile.mkdtemp(prefix="chimera_sin_git_"))
        try:
            (fuera / "a.py").write_text("x\n", encoding="utf-8")
            self.assertEqual(H.historial(fuera / "a.py")["estado"], "sin_git")
        finally:
            shutil.rmtree(fuera, ignore_errors=True)

    def esperar(self, hasta, segundos: float = 10.0) -> bool:
        fin = time.monotonic() + segundos
        while time.monotonic() < fin:
            QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 50)
            if hasta():
                return True
            time.sleep(0.01)
        return False

    def test_el_objeto_de_qml(self):
        obj = H.HistoriaArchivo()
        ruta = str(self.raiz / "modulo.py")
        obj.cargar(ruta, False)
        self.assertTrue(self.esperar(lambda: obj.estado == "ok"))
        self.assertEqual(len(obj.commits), 3)
        # Diferencias del commit que cambió `dos`, y frente a lo que hay en el editor.
        respuestas = {}
        obj.diferenciasListas.connect(lambda n, d: respuestas.__setitem__(n, d))
        n1 = obj.pedirDiferencias(ruta, obj.commits[0], "commit", "", False)
        editor = FUNCIONES.replace("return 1", "return 100")
        n2 = obj.pedirDiferencias(ruta, obj.commits[-1], "ahora", editor, False)
        self.assertTrue(self.esperar(lambda: n1 in respuestas and n2 in respuestas))
        self.assertEqual((respuestas[n1]["mas"], respuestas[n1]["menos"]), (1, 1))
        # A QML sólo le llega lo pequeño; el bloque entero se pide al aplicarlo.
        self.assertNotIn("texto", respuestas[n2])
        self.assertEqual(len(respuestas[n2]["bloquesFila"]), 1)
        self.assertIn("return 1", obj.bloque(n2, 0)["antes"])
        self.assertEqual(obj.texto(n2).count("\n") + 1, respuestas[n2]["filas"])
        ventana = obj.ventana(n2, 0, 100)
        self.assertEqual(len(ventana["t"]), respuestas[n2]["filas"])
        self.assertEqual(obj.cambiosParaRestaurar(n2)[0]["texto"], obj.bloque(n2, 0)["antes"])
        # La autoría llega por señal y luego se contesta al momento.
        listas = []
        obj.autoriaLista.connect(listas.append)
        self.assertEqual(obj.autoriaDe(ruta, 6, []), {})
        self.assertTrue(self.esperar(lambda: listas))
        linea6 = obj.autoriaDe(ruta, 6, [])
        self.assertEqual(linea6["asunto"], "Cambia dos")
        self.assertEqual(linea6["lineaOrigen"], 6)
        # Con 3 líneas nuevas encima, la 9 del editor es la 6 de HEAD.
        corrida = obj.autoriaDe(ruta, 9, [{"line": 1, "count": 3, "kind": "added", "oldCount": 0}])
        self.assertEqual(corrida["asunto"], "Cambia dos")
        nueva = obj.autoriaDe(ruta, 2, [{"line": 2, "count": 1, "kind": "modified", "oldCount": 1}])
        self.assertTrue(nueva["sinConfirmar"])


if __name__ == "__main__":
    unittest.main()
