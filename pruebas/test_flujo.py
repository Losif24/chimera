"""
test_flujo.py — el diagrama de flujo sólo dice lo que demuestra una línea del código.

Cada prueba monta un proyecto de juguete, lo indexa entero y pregunta por el camino desde su
arranque.  La mitad de las comprobaciones son de lo que NO debe salir: una flecha inventada se cree
y una perdida se nota, así que la primera es peor.  Por eso hay una copia del proyecto C++ metida
dentro de sí mismo (como la carpeta oculta de TradingTuff): sus métodos no pueden colarse.
"""
from __future__ import annotations

import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path

from .util import ProyectoTemporal, escribir
from chimera.core.analysis import ProjectView
from chimera.core.analysis import flujo as F
from chimera.core.build import build
from chimera.core.store import Repository


def _destinos(flujo: F.Flujo, origen: str, clase: str | None = None) -> set[str]:
    return {ll.destino for ll in flujo.llamadas if ll.origen == origen and (clase is None or ll.clase == clase)}


class Python(ProyectoTemporal):
    archivos = {
        "app/__init__.py": "",
        "app/main.py": (
            "import subprocess\n"
            "import sqlite3\n"
            "import sys\n"
            "from .motor import Motor, arrancar\n"
            "from .ordenes import Orden, elegir\n"
            "from . import util\n"
            "\n"
            "\n"
            "def main():\n"
            "    m = Motor()\n"
            "    m.correr()\n"
            "    arrancar()\n"
            "    util.ayuda()\n"
            "    o: Orden = elegir()\n"
            "    o.run()\n"
            "    subprocess.run([sys.executable, \"herramienta.py\"])\n"
            "    con = sqlite3.connect(\"datos.db\")\n"
            "    obj = dame()\n"
            "    obj.correr()\n"
            "    print(len([1, 2]))\n"
            "    {}.get(\"x\")\n"
            "\n"
            "\n"
            "if __name__ == \"__main__\":\n"
            "    main()\n"),
        "app/motor.py": (
            "from PySide6.QtCore import QObject, Signal\n"
            "\n"
            "\n"
            "class Motor(QObject):\n"
            "    listo = Signal()\n"
            "\n"
            "    def __init__(self):\n"
            "        super().__init__()\n"
            "        self.listo.connect(self.al_listo)\n"
            "\n"
            "    def correr(self):\n"
            "        self.paso()\n"
            "        self.listo.emit()\n"
            "\n"
            "    def paso(self):\n"
            "        pass\n"
            "\n"
            "    def al_listo(self):\n"
            "        pass\n"
            "\n"
            "\n"
            "def arrancar():\n"
            "    return 1\n"),
        "app/ordenes.py": (
            "class Orden:\n"
            "    def run(self):\n"
            "        raise NotImplementedError\n"
            "\n"
            "\n"
            "class Hola(Orden):\n"
            "    def run(self):\n"
            "        return 'hola'\n"
            "\n"
            "\n"
            "def elegir() -> Orden:\n"
            "    return Hola()\n"),
        "app/util.py": "def ayuda():\n    pass\n",
        "herramienta.py": "def tarea():\n    pass\n\n\nif __name__ == '__main__':\n    tarea()\n",
    }

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.flujo = cls.vista.flujo("app/main.py", 6)

    def test_el_modulo_con_bloque_main_es_una_entrada(self):
        ids = {e.id for e in self.vista.entradas}
        self.assertIn("app/main.py", ids)
        self.assertIn("herramienta.py", ids)

    def test_el_camino_sigue_el_orden_de_las_lineas(self):
        orden = list(self.flujo.orden)
        for pid in ("app/main.py::main", "app/motor.py::Motor.__init__", "app/motor.py::Motor.correr",
                    "app/motor.py::Motor.paso", "app/motor.py::arrancar", "app/util.py::ayuda"):
            self.assertIn(pid, orden)
        self.assertLess(orden.index("app/motor.py::Motor.__init__"), orden.index("app/motor.py::Motor.correr"))
        self.assertLess(orden.index("app/motor.py::Motor.correr"), orden.index("app/motor.py::arrancar"))

    def test_la_variable_con_tipo_escrito_resuelve_su_metodo(self):
        self.assertIn("app/motor.py::Motor.correr", _destinos(self.flujo, "app/main.py::main"))

    def test_señal_conectada_y_emitida(self):
        señal = "app/motor.py::Motor.listo"
        self.assertIn(señal, _destinos(self.flujo, "app/motor.py::Motor.correr", "senal_slot"))
        self.assertIn("app/motor.py::Motor.al_listo", _destinos(self.flujo, señal, "senal_slot"))
        self.assertEqual(self.flujo.pasos[señal].tipo, "senal")

    def test_el_metodo_abstracto_llega_a_quien_lo_escribe(self):
        self.assertIn("app/ordenes.py::Orden.run", _destinos(self.flujo, "app/main.py::main"))
        self.assertIn("app/ordenes.py::Hola.run", _destinos(self.flujo, "app/ordenes.py::Orden.run"))

    def test_proceso_y_datos_son_piezas_propias(self):
        tipos = {self.flujo.pasos[d].tipo for d in _destinos(self.flujo, "app/main.py::main")}
        self.assertIn("proceso", tipos)
        self.assertIn("datos", tipos)
        proceso = next(d for d in _destinos(self.flujo, "app/main.py::main", "proceso"))
        # El literal «herramienta.py» es un archivo del proyecto: la flecha llega a él.
        self.assertIn("herramienta.py", _destinos(self.flujo, proceso, "proceso"))

    def test_lo_que_no_se_puede_leer_va_aparte_y_no_se_inventa(self):
        sin = {ll.destino for ll in self.flujo.sin_resolver}
        self.assertIn("?obj.correr", sin)
        for ll in self.flujo.llamadas:
            self.assertTrue(ll.resuelta)
            self.assertIn(ll.destino, self.flujo.pasos)
        nada = {"print", "len", "get"}
        self.assertFalse([p for p in self.flujo.pasos if p.rsplit("::", 1)[-1] in nada])
        self.assertFalse([d for d in sin if d.endswith(".get") or d in ("?print", "?len")])

    def test_cada_flecha_lleva_su_linea_literal(self):
        texto = (self.carpeta / "app/main.py").read_text(encoding="utf-8").split("\n")
        for ll in self.flujo.llamadas:
            if ll.archivo == "app/main.py":
                self.assertEqual(ll.literal, texto[ll.linea - 1].strip())

    def test_archivos_en_orden_de_aparicion(self):
        self.assertEqual(self.flujo.archivos[0], "app/main.py")
        self.assertIn("app/motor.py", self.flujo.archivos)

    def test_detalle_de_un_archivo(self):
        d = self.vista.detalle_archivo("app/motor.py")
        self.assertEqual(set(d), {"archivo", "funciones", "llama_a", "le_llaman", "sin_resolver"})
        nombres = {f["simbolo"] for f in d["funciones"]}
        self.assertTrue({"Motor.correr", "Motor.paso", "arrancar"} <= nombres)
        self.assertIn("app/main.py::main", {x["origen"] for x in d["le_llaman"]})


class QmlYPython(ProyectoTemporal):
    archivos = {
        "ui/app.py": (
            "from PySide6.QtQml import QQmlApplicationEngine\n"
            "from PySide6.QtCore import QObject, Slot, Property, Signal\n"
            "\n"
            "\n"
            "class Puente(QObject):\n"
            "    cambiado = Signal()\n"
            "\n"
            "    @Slot(str)\n"
            "    def abrir(self, ruta):\n"
            "        self._leer(ruta)\n"
            "\n"
            "    def _leer(self, ruta):\n"
            "        pass\n"
            "\n"
            "    def _nombre(self):\n"
            "        return 'x'\n"
            "\n"
            "    nombre = Property(str, _nombre, notify=cambiado)\n"
            "\n"
            "\n"
            "def run():\n"
            "    engine = QQmlApplicationEngine()\n"
            "    puente = Puente()\n"
            "    engine.rootContext().setContextProperty(\"puente\", puente)\n"
            "    engine.load(\"ui/Main.qml\")\n"
            "\n"
            "\n"
            "if __name__ == '__main__':\n"
            "    run()\n"),
        "ui/Main.qml": (
            "import QtQuick\n"
            "import \"componentes\"\n"
            "\n"
            "Item {\n"
            "    id: raiz\n"
            "    function iniciar() { puente.abrir(\"a\") }\n"
            "    Boton { id: b; onPulsado: raiz.iniciar() }\n"
            "    Text { text: puente.nombre }\n"
            "    Connections {\n"
            "        target: puente\n"
            "        function onCambiado() { b.parpadear() }\n"
            "    }\n"
            "}\n"),
        "ui/componentes/Boton.qml": (
            "import QtQuick\n"
            "\n"
            "Rectangle {\n"
            "    signal pulsado()\n"
            "    function parpadear() { }\n"
            "}\n"),
    }

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.grafo = cls.vista.grafo_flujo

    def salidas(self, origen: str, clase: str | None = None) -> set[str]:
        return {ll.destino for ll in self.grafo.salidas.get(origen, ()) if clase is None or ll.clase == clase}

    def test_python_carga_la_vista(self):
        self.assertIn("ui/Main.qml", self.salidas("ui/app.py::run", "qml_bridge"))

    def test_la_vista_llama_al_puente(self):
        self.assertIn("ui/app.py::Puente.abrir", self.salidas("ui/Main.qml::iniciar", "qml_bridge"))
        self.assertIn("ui/app.py::Puente._leer", self.salidas("ui/app.py::Puente.abrir"))

    def test_leer_una_propiedad_es_tocar_su_getter(self):
        self.assertIn("ui/app.py::Puente.nombre", self.salidas("ui/Main.qml", "qml_bridge"))
        self.assertIn("ui/app.py::Puente._nombre", self.salidas("ui/app.py::Puente.nombre"))

    def test_componente_de_la_carpeta_importada(self):
        self.assertIn("ui/componentes/Boton.qml", self.salidas("ui/Main.qml", "import"))

    def test_manejador_y_connections(self):
        self.assertIn("ui/Main.qml", self.salidas("ui/componentes/Boton.qml::pulsado", "senal_slot"))
        self.assertIn("ui/Main.qml::onCambiado", self.salidas("ui/app.py::Puente.cambiado", "senal_slot"))
        self.assertIn("ui/componentes/Boton.qml::parpadear", self.salidas("ui/Main.qml::onCambiado"))

    def test_el_camino_desde_python_llega_a_lo_que_escucha_la_vista(self):
        flujo = self.vista.flujo("ui/app.py", 8)
        for pid in ("ui/Main.qml", "ui/app.py::Puente.abrir", "ui/app.py::Puente.cambiado",
                    "ui/Main.qml::onCambiado", "ui/componentes/Boton.qml::parpadear"):
            self.assertIn(pid, flujo.pasos)

    def test_la_vista_raiz_figura_entre_las_entradas(self):
        ids = [e.id for e in self.vista.entradas]
        self.assertIn("ui/app.py", ids)
        self.assertIn("ui/Main.qml", ids)
        self.assertNotIn("ui/componentes/Boton.qml", ids)


class Cpp(ProyectoTemporal):
    _MOTOR_H = (
        "#pragma once\n"
        "#include <QObject>\n"
        "\n"
        "class Motor : public QObject {\n"
        "    Q_OBJECT\n"
        "public:\n"
        "    Motor();\n"
        "    void arrancar();\n"
        "signals:\n"
        "    void listo(int n);\n"
        "private slots:\n"
        "    void alListo(int n);\n"
        "private:\n"
        "    void paso();\n"
        "};\n")
    _MOTOR_CPP = (
        "#include \"Motor.h\"\n"
        "\n"
        "Motor::Motor() : QObject(nullptr) {\n"
        "    connect(this, &Motor::listo, this, &Motor::alListo);\n"
        "}\n"
        "\n"
        "void Motor::arrancar() {\n"
        "    paso();\n"
        "    emit listo(3);\n"
        "}\n"
        "\n"
        "void Motor::paso() {}\n"
        "\n"
        "void Motor::alListo(int n) {\n"
        "    QFile f(\"registro.txt\");\n"
        "}\n")
    archivos = {
        "src/main.cpp": (
            "#include \"Motor.h\"\n"
            "#include <QProcess>\n"
            "\n"
            "int main(int argc, char** argv) {\n"
            "    Motor m;\n"
            "    m.arrancar();\n"
            "    QProcess::startDetached(\"otro.exe\");\n"
            "    return 0;\n"
            "}\n"),
        "src/Motor.h": _MOTOR_H,
        "src/Motor.cpp": _MOTOR_CPP,
        # La misma clase copiada en otra carpeta: el compilador de src/ no la ve.
        "copia/Motor.h": _MOTOR_H,
        "copia/Motor.cpp": _MOTOR_CPP,
    }

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.flujo = cls.vista.flujo("src/main.cpp::main", 6)

    def test_main_es_la_entrada(self):
        self.assertIn("src/main.cpp::main", {e.id for e in self.vista.entradas})
        self.assertEqual(self.flujo.entrada.tipo, "entrada")

    def test_objeto_construido_y_metodo_por_su_tipo(self):
        desde_main = _destinos(self.flujo, "src/main.cpp::main")
        self.assertIn("src/Motor.cpp::Motor.Motor", desde_main)
        self.assertIn("src/Motor.cpp::Motor.arrancar", desde_main)

    def test_metodo_propio_señal_y_ranura(self):
        self.assertIn("src/Motor.cpp::Motor.paso", _destinos(self.flujo, "src/Motor.cpp::Motor.arrancar"))
        señal = "src/Motor.h::Motor.listo"
        self.assertIn(señal, _destinos(self.flujo, "src/Motor.cpp::Motor.arrancar", "senal_slot"))
        self.assertIn("src/Motor.cpp::Motor.alListo", _destinos(self.flujo, señal, "senal_slot"))

    def test_proceso_y_archivo(self):
        tipos = {self.flujo.pasos[d].tipo for d in _destinos(self.flujo, "src/main.cpp::main")}
        self.assertIn("proceso", tipos)
        datos = _destinos(self.flujo, "src/Motor.cpp::Motor.alListo", "datos")
        self.assertTrue(datos)
        self.assertIn("registro.txt", self.flujo.pasos[next(iter(datos))].simbolo)

    def test_la_copia_no_se_cuela(self):
        self.assertFalse([p for p in self.flujo.pasos if p.startswith("copia/")])

    def test_cabecera_y_cola(self):
        self.assertEqual(F._cabecera("void Motor::arrancar() const override", True)[0], "Motor::arrancar")
        self.assertEqual(F._cabecera("Motor::Motor(int x) : QObject(nullptr), m{2}", True)[0], "Motor::Motor")
        self.assertIsNone(F._cabecera("if (x > 0)", True))
        self.assertIsNone(F._cabecera("int x = calcula(3)", True))
        self.assertTrue(F._cola_cpp(" const noexcept -> std::vector<int>"))
        self.assertFalse(F._cola_cpp(" + otra(1)"))


class TablaGigante(unittest.TestCase):
    """Una tabla de miles de `{…},` no puede tardar: I18nDiccionario.hpp de TradingTuff se colgaba."""

    def test_rapido(self):
        filas = "".join(f'    {{ "texto {i}", "text {i}" }},\n' for i in range(6000))
        carpeta = Path(tempfile.mkdtemp(prefix="chimera_flujo_"))
        try:
            escribir(carpeta, {"dic.hpp": f"struct E {{ const char* a; const char* b; }};\n"
                                          f"inline constexpr E k[] = {{\n{filas}}};\n",
                               "main.cpp": "#include \"dic.hpp\"\nint main() { return 0; }\n"})
            build(carpeta, carpeta / ".indice.db")
            with Repository(carpeta / ".indice.db") as repo:
                inicio = time.perf_counter()
                vista = ProjectView(repo, "tabla")
                self.assertIn("main.cpp::main", {e.id for e in vista.entradas})
                self.assertLess(time.perf_counter() - inicio, 5.0)
        finally:
            shutil.rmtree(carpeta, ignore_errors=True)


class Cache(unittest.TestCase):
    """La segunda vez se lee de la caché; un archivo cambiado la invalida."""

    def test_se_guarda_y_se_invalida(self):
        carpeta = Path(tempfile.mkdtemp(prefix="chimera_flujo_"))
        try:
            escribir(carpeta, {"a.py": "def f():\n    pass\n\n\nif __name__ == '__main__':\n    f()\n"})
            db = carpeta / ".indice.db"
            build(carpeta, db)
            with Repository(db) as repo:
                self.assertIn("a.py::f", ProjectView(repo, "c").grafo_flujo.pasos)
            self.assertTrue(list(carpeta.glob(".indice.flujo-*.pickle")))
            (carpeta / "a.py").write_text("def g():\n    pass\n\n\nif __name__ == '__main__':\n    g()\n",
                                          encoding="utf-8")
            os.utime(carpeta / "a.py", (time.time() + 5, time.time() + 5))
            build(carpeta, db)
            with Repository(db) as repo:
                pasos = ProjectView(repo, "c").grafo_flujo.pasos
            self.assertIn("a.py::g", pasos)
            self.assertNotIn("a.py::f", pasos)
        finally:
            shutil.rmtree(carpeta, ignore_errors=True)

    def test_lo_leido_de_cada_archivo_se_reutiliza_sin_cambiar_nada(self):
        """Tras tocar un archivo, los que siguen igual salen de la caché por archivo y el grafo es el
        mismo, paso a paso y flecha a flecha, que leyéndolo todo de nuevo."""
        carpeta = Path(tempfile.mkdtemp(prefix="chimera_flujo_"))
        try:
            escribir(carpeta, {
                "motor.hpp": "class Motor {\npublic:\n    void correr();\n    void paso();\n"
                             "signals:\n    void listo();\n};\n",
                "motor.cpp": "#include \"motor.hpp\"\nvoid Motor::correr() { paso(); emit listo(); }\n"
                             "void Motor::paso() {}\n",
                "main.cpp": "#include \"motor.hpp\"\nint main() { Motor m; m.correr(); return 0; }\n"})
            db = carpeta / ".indice.db"
            build(carpeta, db)
            with Repository(db) as repo:
                self.assertIn("main.cpp::main", ProjectView(repo, "c").grafo_flujo.pasos)
            lecturas = carpeta / ".indice.flujo-lecturas.pickle"
            self.assertTrue(lecturas.is_file())
            (carpeta / "main.cpp").write_text("#include \"motor.hpp\"\nint main() {\n    Motor m;\n    m.paso();\n"
                                              "    return 0;\n}\n", encoding="utf-8")
            os.utime(carpeta / "main.cpp", (time.time() + 5, time.time() + 5))
            build(carpeta, db)
            with Repository(db) as repo:
                vista = ProjectView(repo, "c")
                guardadas = F._cargar(lecturas, (F.VERSION_CACHE, F._VERSION_LECTURAS))
                usadas: dict = {}
                con_cache = F._construir(vista, guardadas, usadas)
                de_cero = F._construir(vista)
            reutilizadas = [k for k in usadas if k in guardadas and usadas[k] is guardadas[k]]
            self.assertEqual(len(reutilizadas), 2)
            self.assertEqual(list(con_cache.pasos.items()), list(de_cero.pasos.items()))
            self.assertEqual(list(con_cache.salidas.items()), list(de_cero.salidas.items()))
            self.assertEqual(con_cache.sin, de_cero.sin)
            self.assertEqual(con_cache.entradas, de_cero.entradas)
            destinos = {ll.destino for ll in con_cache.salidas["main.cpp::main"]}
            self.assertIn("motor.cpp::Motor.paso", destinos)
            self.assertNotIn("motor.cpp::Motor.correr", destinos)
            self.assertIn("motor.hpp::Motor.listo",
                          {ll.destino for ll in con_cache.salidas["motor.cpp::Motor.correr"]})
        finally:
            shutil.rmtree(carpeta, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
