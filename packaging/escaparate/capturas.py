"""
capturas.py — las imágenes de Chimera para GitHub: banner y capturas reales.

    python packaging\\escaparate\\capturas.py

Todo sale del programa de verdad, pero con proyectos de demostración en una
carpeta temporal: ni los proyectos del usuario ni su código (el repositorio es
privado) aparecen en una imagen pública. El launcher se renderiza con la GPU en
una ventana oculta (la portada necesita su shader); CODE y ANÁLISIS, sin
pantalla. Nada se enseña en el escritorio.

Escribe en esta carpeta el banner y una imagen por cada entrada de
`publicar.CAPTURAS`. `commands/escaparate.py` las sube a chimera-releases.
Dos escenas dependen del equipo: «compilar» necesita `g++` y «novedades» lee las
versiones publicadas con `gh`; si falta alguno, se conserva la imagen anterior.
"""
from __future__ import annotations

import importlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parents[1]
if str(RAIZ.parent) not in sys.path:
    sys.path.insert(0, str(RAIZ.parent))
PAQUETE = RAIZ.name

FONDO = (10, 9, 7)
BORDE = (47, 40, 31)
#: CODE tiene los grises de un IDE: un filo cálido alrededor se ve pegado.
BORDE_CODE = (58, 58, 58)

#: Autores de la historia de demostración: nombres que se leen al instante como inventados.
FULANO = ("Fulano de Tal", "fulano@example.com")
MENGANA = ("Mengana de Cual", "mengana@example.com")


# ── proyectos de demostración ───────────────────────────────────────────────
PEDIDOS = (
    "\"\"\"Pedidos: crearlos, cancelarlos y resumirlos por cliente.\"\"\"\n"
    "from modelos.pedido import Pedido, Linea\nfrom modelos.producto import Producto\n"
    "from servicios.inventario import reservar, liberar\nfrom util.dinero import redondear\n\n\n"
    "def crear_pedido(usuario, peticion):\n    pedido = Pedido(cliente=usuario)\n"
    "    for item in peticion.items:\n        producto = Producto.por_codigo(item.codigo)\n"
    "        if producto is None:\n            continue\n        if not reservar(producto, item.cantidad):\n"
    "            for linea in pedido.lineas:\n                liberar(linea.producto, linea.cantidad)\n"
    "            raise ValueError(f\"sin existencias de {producto.nombre}\")\n"
    "        pedido.lineas.append(Linea(producto, item.cantidad))\n"
    "    pedido.total = redondear(sum(l.subtotal for l in pedido.lineas))\n    return pedido\n\n\n"
    "def cancelar_pedido(usuario, peticion):\n    pedido = Pedido.por_id(peticion.pedido)\n"
    "    if pedido.cliente != usuario:\n        raise PermissionError(\"el pedido es de otro cliente\")\n"
    "    for linea in pedido.lineas:\n        liberar(linea.producto, linea.cantidad)\n"
    "    pedido.estado = \"cancelado\"\n    return pedido\n\n\n"
    "def resumen(usuario, peticion):\n    pedidos = Pedido.de_cliente(usuario)\n"
    "    return {\n        \"pedidos\": len(pedidos),\n        \"gastado\": redondear(sum(p.total for p in pedidos)),\n    }\n")

TIENDA = {
    "main.py": "\"\"\"Arranque de la tienda.\"\"\"\nfrom api.rutas import crear_app\nfrom config import Ajustes\n\n\n"
               "def main():\n    app = crear_app(Ajustes.desde_entorno())\n    app.arrancar()\n\n\n"
               "if __name__ == \"__main__\":\n    main()\n",
    "config.py": "\"\"\"Ajustes leídos del entorno.\"\"\"\nimport os\n\n\nclass Ajustes:\n"
                 "    def __init__(self, base, clave):\n        self.base = base\n        self.clave = clave\n\n"
                 "    @classmethod\n    def desde_entorno(cls):\n"
                 "        return cls(os.environ.get(\"BASE\", \"tienda.db\"), os.environ.get(\"CLAVE\", \"\"))\n",
    "chimera.reglas": "# Arquitectura de la tienda: Chimera la vigila al escribir.\n\n"
                      "# Los modelos son la base: no usan servicios ni API.\n"
                      "modelos   !-> servicios, api\n\n"
                      "# Los servicios no saben cómo se sirven.\n"
                      "servicios !-> api\n",
    "api/__init__.py": "",
    "api/rutas.py": "\"\"\"Las rutas de la API y quién atiende cada una.\"\"\"\n"
                    "from api.auth import exigir_sesion\nfrom servicios.clientes import buscar_cliente\n"
                    "from servicios.pedidos import crear_pedido, resumen\nfrom servicios.pagos import cobrar\n\n\n"
                    "def crear_app(ajustes):\n    rutas = {}\n    rutas[\"/pedidos\"] = exigir_sesion(crear_pedido)\n"
                    "    rutas[\"/resumen\"] = exigir_sesion(resumen)\n    rutas[\"/cobrar\"] = exigir_sesion(cobrar)\n"
                    "    rutas[\"/clientes\"] = buscar_cliente\n    return rutas\n",
    "api/auth.py": "\"\"\"Sesiones: sin token válido no se entra.\"\"\"\n"
                   "from modelos.usuario import Usuario\nfrom util.tokens import validar\n\n\n"
                   "def exigir_sesion(vista):\n    def envuelta(peticion):\n        usuario = validar(peticion.token)\n"
                   "        if not isinstance(usuario, Usuario):\n            raise PermissionError(\"sin sesión\")\n"
                   "        return vista(usuario, peticion)\n    return envuelta\n",
    "servicios/__init__.py": "",
    "servicios/pedidos.py": PEDIDOS,
    "servicios/inventario.py": "\"\"\"Existencias: reservar y devolver unidades.\"\"\"\n"
                               "from db.sesion import sesion\nfrom modelos.producto import Producto\n\n\n"
                               "def reservar(producto: Producto, cantidad: int) -> bool:\n"
                               "    with sesion() as s:\n        if producto.existencias < cantidad:\n            return False\n"
                               "        producto.existencias -= cantidad\n        s.guardar(producto)\n    return True\n\n\n"
                               "def liberar(producto: Producto, cantidad: int) -> None:\n    with sesion() as s:\n"
                               "        producto.existencias += cantidad\n        s.guardar(producto)\n",
    "servicios/clientes.py": "\"\"\"Búsqueda de clientes.\"\"\"\nfrom db.sesion import sesion\nfrom modelos.usuario import Usuario\n\n\n"
                             "def buscar_cliente(peticion):\n    with sesion() as s:\n"
                             "        return s.buscar(Usuario, correo=peticion.correo)\n",
    "servicios/pagos.py": "\"\"\"Cobros de pedidos.\"\"\"\nfrom modelos.pedido import Pedido\nfrom util.dinero import redondear\n\n\n"
                          "def cobrar(usuario, peticion):\n    pedido = Pedido.por_id(peticion.pedido)\n"
                          "    return {\"cobrado\": redondear(pedido.total), \"cliente\": usuario.correo}\n",
    "modelos/__init__.py": "",
    "modelos/pedido.py": "\"\"\"Un pedido y sus líneas.\n\nLos modelos son la base del proyecto: guardan datos y no\n"
                         "saben nada de los servicios que los usan.\n\"\"\"\nfrom dataclasses import dataclass, field\n\n"
                         "from modelos.producto import Producto\nfrom modelos.usuario import Usuario\n\n\n"
                         "@dataclass\nclass Linea:\n    producto: Producto\n"
                         "    cantidad: int\n\n    @property\n    def subtotal(self):\n        return self.producto.precio * self.cantidad\n\n\n"
                         "@dataclass\nclass Pedido:\n    cliente: Usuario\n    lineas: list = field(default_factory=list)\n    total: float = 0.0\n",
    "modelos/producto.py": "\"\"\"Un producto del catálogo.\"\"\"\nfrom dataclasses import dataclass\n\n\n@dataclass\nclass Producto:\n"
                           "    codigo: str\n    nombre: str\n    precio: float\n    existencias: int = 0\n",
    "modelos/usuario.py": "\"\"\"Un cliente registrado.\"\"\"\nfrom dataclasses import dataclass\n\n\n@dataclass\nclass Usuario:\n"
                          "    correo: str\n    nombre: str\n",
    "db/__init__.py": "",
    "db/sesion.py": "\"\"\"Conexión con la base de datos.\"\"\"\nfrom contextlib import contextmanager\n\nfrom config import Ajustes\n\n\n"
                    "@contextmanager\ndef sesion():\n    ajustes = Ajustes.desde_entorno()\n    yield Conexion(ajustes.base)\n\n\n"
                    "class Conexion:\n    def __init__(self, base):\n        self.base = base\n",
    "util/__init__.py": "",
    "util/dinero.py": "\"\"\"Redondeo de importes.\"\"\"\n\n\ndef redondear(valor: float) -> float:\n    return round(valor + 1e-9, 2)\n",
    "util/tokens.py": "\"\"\"Validación de tokens de sesión.\"\"\"\nimport hmac\n\nfrom config import Ajustes\n\n\ndef validar(token):\n"
                      "    clave = Ajustes.desde_entorno().clave.encode()\n    return hmac.compare_digest(token or b\"\", clave)\n",
    "pruebas/test_pedidos.py": "\"\"\"Pruebas de los pedidos.\"\"\"\nfrom servicios.pedidos import crear_pedido\n\n\n"
                               "def test_pedido_vacio():\n    assert crear_pedido\n",
    "README.md": "# Tienda\n\nProyecto de demostración para las capturas de Chimera.\n",
}


def _sin(texto: str, trozo: str, por: str = "") -> str:
    """`texto` con `trozo` cambiado por `por`; si no está, falla: la historia saldría mal sin avisar."""
    if trozo not in texto:
        raise ValueError(f"no está en la versión: {trozo[:50]!r}")
    return texto.replace(trozo, por, 1)


def _versiones_pedidos() -> list[str]:
    """`servicios/pedidos.py` de la primera versión a la de hoy (`PEDIDOS`): cada commit añade algo."""
    v6 = PEDIDOS
    v5 = _sin(v6, "    if pedido.cliente != usuario:\n        raise PermissionError(\"el pedido es de otro cliente\")\n")
    v4 = v5[:v5.index("\n\n\ndef resumen")] + "\n"
    v3 = _sin(_sin(v4, "from util.dinero import redondear\n"),
              "redondear(sum(l.subtotal for l in pedido.lineas))", "sum(l.subtotal for l in pedido.lineas)")
    v2 = v3[:v3.index("\n\n\ndef cancelar_pedido")] + "\n"
    v1 = _sin(_sin(v2, "reservar, liberar", "reservar"),
              "            for linea in pedido.lineas:\n                liberar(linea.producto, linea.cantidad)\n")
    return [v1, v2, v3, v4, v5, v6]


#: Un servicio que tira de la API: lo prohíbe `chimera.reglas`, y ANÁLISIS lo pinta en rojo.
CLIENTES_CON_SESION = ("\"\"\"Búsqueda de clientes.\"\"\"\nfrom api.auth import exigir_sesion\n"
                       "from db.sesion import sesion\nfrom modelos.usuario import Usuario\n\n\n"
                       "@exigir_sesion\ndef buscar_cliente(usuario, peticion):\n    with sesion() as s:\n"
                       "        return s.buscar(Usuario, correo=peticion.correo)\n")


def historia_tienda() -> list[tuple[float, tuple[str, str], str, dict[str, str]]]:
    """(hace cuántos días, autor, mensaje, archivos que cambia): seis versiones de
    `servicios/pedidos.py` y, entre medias, el commit que rompe una regla."""
    v = _versiones_pedidos()
    return [(41, FULANO, "Primera versión de la tienda", {**TIENDA, "servicios/pedidos.py": v[0]}),
            (34, MENGANA, "Pedidos: si falta existencia, devuelve lo ya reservado", {"servicios/pedidos.py": v[1]}),
            (26, FULANO, "Cancelar pedidos", {"servicios/pedidos.py": v[2]}),
            (17, MENGANA, "Redondea el total con util.dinero", {"servicios/pedidos.py": v[3]}),
            (9, FULANO, "Resumen de pedidos por cliente", {"servicios/pedidos.py": v[4]}),
            (6, FULANO, "Clientes: la búsqueda exige sesión", {"servicios/clientes.py": CLIENTES_CON_SESION}),
            (3, MENGANA, "Cancelar: sólo los pedidos del propio cliente", {"servicios/pedidos.py": v[5]})]

#: Lo que se toca en la tienda después del último commit: el margen, el árbol y el pie
#: de CODE enseñan cambios de git de verdad (una línea nueva, dos cambiadas y un
#: archivo sin seguimiento).
PEDIDOS_CON_CUPON = (PEDIDOS
                     .replace("from servicios.inventario import reservar, liberar\n",
                              "from servicios.cupones import aplicar_cupon\n"
                              "from servicios.inventario import reservar, liberar\n")
                     .replace("def crear_pedido(usuario, peticion):", "def crear_pedido(usuario, peticion, cupon=None):")
                     .replace("    pedido.total = redondear(sum(l.subtotal for l in pedido.lineas))\n",
                              "    bruto = sum(l.subtotal for l in pedido.lineas)\n"
                              "    pedido.total = redondear(aplicar_cupon(bruto, cupon))\n"))
CUPONES = ("\"\"\"Cupones de descuento.\"\"\"\n\nCUPONES = {\n"
           "    \"BIENVENIDA\": 0.10,\n    \"VERANO\":     0.15,\n    \"AMIGOS\":     0.05,\n"
           "    \"NAVIDAD\":    0.20,\n    \"FIDELIDAD\":  0.12,\n}\n\n\n"
           "def aplicar_cupon(total, codigo):\n"
           "    descuento = CUPONES.get((codigo or \"\").upper(), 0)\n"
           "    return total * (1 - descuento)\n")
CAMBIOS_TIENDA = {"servicios/pedidos.py": PEDIDOS_CON_CUPON, "servicios/cupones.py": CUPONES}

NOTAS = (
    "# Ejercicio 3: la nota media de cada alumno\n"
    "alumnos = {\"Ana\": [4.5, 3.8, 5.0], \"Luis\": [], \"Marta\": [3.2, 4.1]}\n\n\n"
    "def promedio(notas):\n    suma = 0\n    for nota in notas:\n        suma = suma + nota\n"
    "    return suma / len(notas)\n\n\n"
    "def aprobado(media):\n    return media >= 3.0\n\n\n"
    "for nombre, notas in alumnos.items():\n    media = promedio(notas)\n"
    "    estado = \"aprobó\" if aprobado(media) else \"reprobó\"\n"
    "    print(f\"{nombre}: {media:.1f} ({estado})\")\n")
EJERCICIOS = {
    "hola.py": "nombre = input(\"¿Cómo te llamas? \")\nprint(f\"Hola, {nombre}\")\n",
    "calculadora.py": "a = float(input(\"Primer número: \"))\nb = float(input(\"Segundo número: \"))\n"
                      "print(\"Suma:\", a + b)\nprint(\"División:\", a / b)\n",
    "adivina_numero.py": "import random\n\nsecreto = random.randint(1, 100)\nintento = None\n"
                         "while intento != secreto:\n    intento = int(input(\"Número: \"))\n"
                         "    print(\"Más alto\" if intento < secreto else \"Más bajo\" if intento > secreto else \"¡Bien!\")\n",
    "notas.py": NOTAS,
}

#: Un motor en C++ con dos fallos de verdad para «compilar»: a la escena le falta la lista
#: de mallas y la cámara no sabe decir qué ve (más un aviso en main.cpp).
ESCENA_CPP = ("#include \"escena.h\"\n\n"
              "// Dibuja lo que la cámara ve y devuelve cuántas mallas pintó.\n"
              "int Escena::dibujar() {\n    int dibujadas = 0;\n"
              "    for (const Malla& malla : mallas) {\n        if (camara.ve(malla.origen))\n"
              "            dibujadas++;\n    }\n    return dibujadas;\n}\n")
MOTOR = {
    "build.bat": "@echo off\r\ng++ -std=c++17 -Wall -Wextra -o motor.exe src\\main.cpp src\\render\\escena.cpp\r\n",
    "run.bat": "@echo off\r\nmotor.exe\r\n",
    "src/main.cpp": "#include \"render/escena.h\"\n\nint main() {\n    int fotogramas = 0;\n    Escena escena;\n"
                    "    return escena.dibujar() > 0 ? 0 : 1;\n}\n",
    "src/render/escena.h": "#pragma once\n#include \"malla.h\"\n#include \"camara.h\"\n\n"
                           "class Escena {\npublic:\n    int dibujar();\n\nprivate:\n    Camara camara;\n};\n",
    "src/render/escena.cpp": ESCENA_CPP,
    "src/render/malla.h": "#pragma once\n#include \"../util/vector.h\"\n\nstruct Malla { Vector3 origen; };\n",
    "src/render/camara.h": "#pragma once\n#include \"../util/vector.h\"\n\nstruct Camara { Vector3 posicion; };\n",
    "src/util/vector.h": "#pragma once\n\nstruct Vector3 { float x, y, z; };\n",
}
PANEL = {
    "src/index.ts": "import { crearPanel } from './panel';\n\ncrearPanel(document.body);\n",
    "src/panel.ts": "import { Grafica } from './grafica';\nimport { api } from './api';\n\n"
                    "export function crearPanel(raiz: HTMLElement) {\n  const g = new Grafica(raiz);\n  api.ventas().then(g.pintar);\n}\n",
    "src/grafica.ts": "export class Grafica {\n  constructor(private raiz: HTMLElement) {}\n  pintar = (datos: number[]) => datos;\n}\n",
    "src/api.ts": "export const api = { ventas: async () => [1, 2, 3] };\n",
}


def _linea(texto: str, empieza: str) -> int:
    """El número de la primera línea de `texto` que empieza por `empieza`."""
    return next(i for i, linea in enumerate(texto.splitlines(), 1) if linea.startswith(empieza))


def escribir(raiz: Path, archivos: dict[str, str]) -> None:
    for ruta, texto in archivos.items():
        destino = raiz / ruta
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(texto, encoding="utf-8", newline="")


def _git(carpeta: Path, *orden: str, autor: tuple[str, str] = ("Demo", "demo@example.com"),
         dias: float = 0) -> None:
    # Identidad de demostración: ni el nombre ni el correo del usuario.
    cuando = (datetime.now() - timedelta(days=dias)).replace(microsecond=0).isoformat()
    env = {**os.environ, "GIT_AUTHOR_NAME": autor[0], "GIT_AUTHOR_EMAIL": autor[1], "GIT_AUTHOR_DATE": cuando,
           "GIT_COMMITTER_NAME": autor[0], "GIT_COMMITTER_EMAIL": autor[1], "GIT_COMMITTER_DATE": cuando}
    subprocess.run(["git", "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false", *orden],
                   cwd=carpeta, check=True, capture_output=True, env=env)


def _historia(tienda: Path) -> None:
    """La tienda con los commits de `historia_tienda`, de dos autores inventados."""
    tienda.mkdir(parents=True, exist_ok=True)
    _git(tienda, "init", "-q", "-b", "main")
    for dias, autor, mensaje, archivos in historia_tienda():
        escribir(tienda, archivos)
        _git(tienda, "add", "-A")
        _git(tienda, "commit", "-q", "-m", mensaje, autor=autor, dias=dias - 0.3)


def preparar_datos(home: Path) -> None:
    cli = importlib.import_module(f"{PAQUETE}.cli.main").main
    tienda = home / "demo" / "tienda"
    escribir(home / "demo" / "motor-render", MOTOR)
    escribir(home / "demo" / "panel-web", PANEL)
    try:
        _historia(tienda)
    except (OSError, subprocess.CalledProcessError):
        print("  (sin git: CODE saldrá sin marcas de cambios ni historia)")
        escribir(tienda, {**TIENDA, "servicios/clientes.py": CLIENTES_CON_SESION})
    # Después de la historia: el mapa de calor cuenta los commits de cada archivo.
    for nombre in ("motor-render", "panel-web", "tienda"):
        cli(["index", str(home / "demo" / nombre), nombre])
    escribir(home / "demo" / "ejercicios", EJERCICIOS)
    (home / "launcher_prefs.json").write_text(json.dumps({
        "launcher.autoUpdate": "false", "launcher.codeAlInstante": "false",
        "recentCode": [{"kind": "project", "value": "tienda"}, {"kind": "project", "value": "motor-render"},
                       {"kind": "project", "value": "panel-web"}],
        "lastCodeKind": "project", "lastCodeValue": "tienda"}), encoding="utf-8")


def versiones_publicadas(home: Path) -> None:
    """Las versiones publicadas de verdad (notas, fechas, tamaños y huellas) para NOVEDADES."""
    spec = importlib.util.spec_from_file_location("publicar", RAIZ / "commands" / "publicar.py")
    publicar = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(publicar)
    try:
        r = subprocess.run(["gh", "api", f"repos/{publicar.RELEASES_REPO}/releases?per_page=30"],
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        datos = json.loads(r.stdout) if r.returncode == 0 else None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        datos = None
    if isinstance(datos, list) and datos:
        (home / "versiones.json").write_text(json.dumps(datos), encoding="utf-8")
    else:
        print("  (sin gh o sin red: NOVEDADES conserva la imagen anterior)")


# ── ventanas ────────────────────────────────────────────────────────────────
def _esperar(ms: int, hasta=None) -> bool:
    from PySide6.QtCore import QCoreApplication
    fin = time.monotonic() + ms / 1000
    while time.monotonic() < fin:
        QCoreApplication.processEvents()
        if hasta is not None and hasta():
            return True
        time.sleep(0.01)
    return bool(hasta and hasta())


def _js(ventana, expresion):
    from PySide6.QtQml import QQmlExpression
    e = QQmlExpression(ventana.engine.contextForObject(ventana.root), ventana.root, expresion)
    valor, _ = e.evaluate()
    if e.hasError():
        print("  JS:", e.error().toString(), file=sys.stderr)
    return valor


def _buscar(item, condicion):
    pendientes = [item]
    while pendientes:
        actual = pendientes.pop()
        if condicion(actual):
            return actual
        pendientes.extend(actual.childItems())
    return None


def _evaluador(ventana, item, dentro):
    """Evalúa sobre `item` con el contexto de `dentro`: los ids internos de un componente
    (`editor`, `historiaArchivo`…) sólo se ven desde un item creado por él."""
    from PySide6.QtQml import QQmlExpression
    contexto = ventana.engine.contextForObject(dentro)

    def evaluar(expresion):
        e = QQmlExpression(contexto, item, expresion)
        valor, _ = e.evaluate()
        if e.hasError():
            print("  JS:", e.error().toString(), file=sys.stderr)
        return valor
    return evaluar


def _panel_activo(ventana):
    """Evalúa dentro del EditorPane activo (su `editor`, sus funciones)."""
    panel = _buscar(ventana.root.contentItem(),
                    lambda it: it.property("extraCursors") is not None and it.property("isActive"))
    interno = _buscar(panel, lambda it: it.metaObject().className().startswith("QQuickTextEdit")
                      and it.property("readOnly") is False)
    return _evaluador(ventana, panel, interno)


def _en_code(ventana):
    """Evalúa con los ids de CodeEditor.qml (`root`, `historiaArchivo`…)."""
    pila = _buscar(ventana.root.contentItem(), lambda it: it.property("anchoIzquierda") is not None)
    return _evaluador(ventana, ventana.root, pila)


def _punto(pe, linea: int, columna: int) -> tuple[float, float]:
    """Borde izquierdo de `columna` en `linea` y mitad de su alto, en coordenadas del texto."""
    x, y = json.loads(pe(f"JSON.stringify((function() {{ var r = editor.positionToRectangle(_offsetOfLine({linea}));"
                         f" return [r.x + ({columna} - 1) * ceroMetrics.advanceWidth + 1, r.y + r.height / 2]; }})())"))
    return x, y


def _abrir_code(uiapp, ipc, Updater, app, home: Path, carpeta: Path, archivos=(), esquema=True):
    # Cada escena empieza sin pestañas: CODE reabriría las que dejó la anterior.
    (home / "sesion_code.json").unlink(missing_ok=True)
    v = uiapp.montar("code", ipc.Hub("code", {"cmd": "openFolder", "folder": carpeta.as_posix()}), Updater(app))
    _esperar(1200)
    # Sin esquema (dos mitades): tampoco minimapa, que se come el ancho de cada una.
    _js(v, f"codeEditor.outlineOpen = {'true' if esquema else 'false'}")
    _js(v, f"codeEditor.minimapOpen = {'true' if esquema else 'false'}")
    for ruta in archivos:
        _js(v, f"codeEditor.openFile('{carpeta.as_posix()}/{ruta}', 1)")
        _esperar(700)
    return v


def _foto(v, nombre: str, espera: int = 1200) -> None:
    _esperar(espera)
    v.root.grabWindow().save(str(AQUI / f"_{nombre}.png"))
    os._exit(0)


def escena_launcher(uiapp, ipc, Updater, app, home):
    v = uiapp.montar("launcher", ipc.Hub("launcher"), Updater(app), oculta=True)
    _js(v, "win.selectedApp = 'code'")
    _js(v, "portada.play()")
    _esperar(10000, lambda: _js(v, "portada.shown") is True)
    _esperar(2600)
    v.root.grabWindow().save(str(AQUI / "_launcher.png"))
    # La ruta de verdad es una carpeta temporal con el usuario de Windows:
    # en la imagen, una ruta de ejemplo (la lista ya está cargada).
    _js(v, "win.projectList = win.projectList.map(function(p) { "
           "return Object.assign({}, p, { root: 'D:\\\\Proyectos\\\\' + p.name }); })")
    _js(v, "win.page = 'library'")
    _esperar(900)
    v.root.grabWindow().save(str(AQUI / "_biblioteca.png"))
    _js(v, "win.abrirProyecto('tienda'); paginaProyecto.irA('servicios'); paginaProyecto.seleccion = 'servicios/pedidos.py'")
    _esperar(600)
    _js(v, "win.projectList = win.projectList.map(function(p) { "
           "return Object.assign({}, p, { root: 'D:\\\\Proyectos\\\\' + p.name }); })")
    _esperar(600)
    v.root.grabWindow().save(str(AQUI / "_proyecto.png"))
    versiones = home / "versiones.json"
    if versiones.is_file():
        v.updater.apply_history(json.loads(versiones.read_text(encoding="utf-8")))
        _js(v, "win.page = 'news'")
        _esperar(1200)
        v.root.grabWindow().save(str(AQUI / "_novedades.png"))
    os._exit(0)


def escena_code(uiapp, ipc, Updater, app, home):
    # Cambios guardados sobre el último commit: marcas en el margen, «M»/«U» en el árbol.
    tienda = home / "demo" / "tienda"
    escribir(tienda, CAMBIOS_TIENDA)
    v = _abrir_code(uiapp, ipc, Updater, app, home, tienda, ("servicios/cupones.py", "servicios/pedidos.py"))
    _esperar(800)
    pe = _panel_activo(v)
    pe(f"toggleFold({_linea(PEDIDOS_CON_CUPON, 'def cancelar_pedido')})")
    _js(v, "codeEditor.refreshGit(true)")
    _esperar(5000, lambda: (_js(v, "codeEditor.gitInfo.changes") or 0) >= 2)
    _js(v, "codeEditor._activePane().focusEditor()")
    pe("editor.cursorPosition = editor.text.indexOf('aplicar_cupon(bruto') + 14")
    _foto(v, "code")


def escena_dividido(uiapp, ipc, Updater, app, home):
    """Dos archivos lado a lado; a la derecha, los descuentos elegidos en columna (Alt+arrastre)."""
    tienda = home / "demo" / "tienda"
    escribir(tienda, CAMBIOS_TIENDA)
    v = _abrir_code(uiapp, ipc, Updater, app, home, tienda, ("servicios/pedidos.py", "servicios/cupones.py"),
                    esquema=False)
    _js(v, "codeEditor.dividirEditor()")
    _esperar(900)
    _js(v, "codeEditor.irALaMitad(0)")
    _esperar(300)
    _panel_activo(v)("editor.cursorPosition = editor.text.indexOf('aplicar_cupon(bruto') + 14")
    _js(v, "codeEditor.irALaMitad(1)")
    _esperar(400)
    pe = _panel_activo(v)
    primera = _linea(CUPONES, '    "BIENVENIDA"')
    columna = len('    "BIENVENIDA": ') + 1
    x0, y0 = _punto(pe, primera, columna)
    x1, y1 = _punto(pe, primera + 4, columna + 4)
    pe("editor.forceActiveFocus()")
    pe(f"seleccionColumna(Qt.point({x0}, {y0}), Qt.point({x1}, {y1}))")
    _foto(v, "dividido")


def escena_avisos(uiapp, ipc, Updater, app, home):
    """Escribir un import que rompe `chimera.reglas`: el aviso sale al momento, sin guardar."""
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest
    tienda = home / "demo" / "tienda"
    v = _abrir_code(uiapp, ipc, Updater, app, home, tienda, ("modelos/pedido.py", "chimera.reglas"), esquema=False)
    _js(v, "codeEditor.dividirEditor()")
    _esperar(900)
    _js(v, "codeEditor.irALaMitad(0)")
    _esperar(400)
    pe = _panel_activo(v)
    linea = _linea(TIENDA["modelos/pedido.py"], "from modelos.usuario") + 1
    pe(f"editor.insert(_offsetOfLine({linea}), 'from servicios.pagos import cobrar\\n')")
    pe(f"editor.cursorPosition = _offsetOfLine({linea}) + 34; editor.forceActiveFocus()")
    _esperar(8000, lambda: (pe("diagnostics.length") or 0) > 0)
    x, y = _punto(pe, linea, 8)
    punto = json.loads(pe(f"JSON.stringify((function() {{ var s = editor.mapToItem(null, {x}, {y}); return [s.x, s.y]; }})())"))
    QTest.mouseMove(v.root, QPoint(round(punto[0]), round(punto[1])))
    _foto(v, "avisos", 1600)


def escena_historia(uiapp, ipc, Updater, app, home):
    """La historia del archivo en la columna derecha y lo que cambió en uno de sus commits."""
    tienda = home / "demo" / "tienda"
    escribir(tienda, CAMBIOS_TIENDA)
    v = _abrir_code(uiapp, ipc, Updater, app, home, tienda, ("servicios/pedidos.py",))
    _js(v, "codeEditor.verPanelDerecho('historia')")
    ce = _en_code(v)
    _esperar(20000, lambda: (ce("historiaArchivo.commits.length") or 0) >= len(_versiones_pedidos()))
    asuntos = json.loads(ce("JSON.stringify(historiaArchivo.commits.map(function(c) { return c.asunto; }))") or "[]")
    k = next((i for i, a in enumerate(asuntos) if a.startswith("Cancelar: sólo")), 0)
    linea = _linea(PEDIDOS_CON_CUPON, "    if pedido.cliente != usuario")      # en disco va con el cupón
    ce(f"root.verCommit(historiaArchivo.commits[{k}], {linea})")
    pe = _panel_activo(v)
    _esperar(15000, lambda: pe("comparacion !== null && !comparacion.cargando") is True)
    _foto(v, "historia", 1500)


def escena_compilar(uiapp, ipc, Updater, app, home):
    """Un proyecto en C++ compilado de verdad con g++: los errores, enlazados a su línea."""
    motor = home / "demo" / "motor-render"
    tareas = importlib.import_module(f"{PAQUETE}.ui.tareas")
    tareas.guardar(motor, tareas.sugerir(motor))
    v = _abrir_code(uiapp, ipc, Updater, app, home, motor, ("src/render/escena.cpp",), esquema=False)
    _js(v, "codeEditor._revTareas++")
    _js(v, "codeEditor.compilarProyecto()")
    _esperar(90000, lambda: _js(v, "codeEditor.referencesMode") == "compilacion")
    _foto(v, "compilar", 1800)


def escena_reemplazar(uiapp, ipc, Updater, app, home):
    tienda = home / "demo" / "tienda"
    # Otro archivo que el del editor, y sin mover el cursor: dentro de una
    # palabra abre el autocompletado.
    v = _abrir_code(uiapp, ipc, Updater, app, home, tienda, ("modelos/pedido.py",))
    _esperar(800)
    _js(v, "codeEditor.openReplace()")
    _esperar(300)
    panel = _buscar(v.root.contentItem(),
                    lambda it: it.property("replaceMode") is not None and it.property("modeLabel") is not None)
    panel.setProperty("searchQuery", "cantidad")
    panel.setProperty("replaceText", "unidades")
    _js(v, "codeEditor.runReplacePreview('cantidad', 'unidades')")
    _esperar(800)
    # Un archivo desmarcado: la vista previa deja elegir dónde se reemplaza.
    clave = _js(v, "codeEditor.referencesData.length > 2 ? codeEditor.referencesData[2].key : ''")
    if clave:
        _evaluador(v, panel, panel)("excluded = ({'" + clave + "': true})")
    _foto(v, "reemplazar")


def escena_depurar(uiapp, ipc, Updater, app, home):
    carpeta = home / "demo" / "ejercicios"
    archivo = f"{carpeta.as_posix()}/notas.py"
    v = _abrir_code(uiapp, ipc, Updater, app, home, carpeta, ("notas.py",))
    _esperar(800)
    # Un punto de parada en el print (para una vez, con Ana) y luego el error de Luis.
    _js(v, f"codeEditor.ponerPuntosDe('{archivo}', [{_linea(NOTAS, '    print(')}])")
    _js(v, "codeEditor.ejecutarPython('depurar')")
    _esperar(40000, lambda: _js(v, "codeEditor.depurador.estado") == "pausa")
    _js(v, "codeEditor.depurador.orden('seguir')")
    _esperar(40000, lambda: _js(v, "codeEditor.depurador.motivo") == "error")
    _foto(v, "depurar", 1800)


def _analisis(uiapp, ipc, Updater, app, archivo: str | None):
    v = uiapp.montar("analysis", ipc.Hub("analysis"), Updater(app), "tienda")
    _esperar(2500)
    if archivo:
        _js(v, f"window.handleMessage({{cmd: 'selectFile', project: 'tienda', path: '{archivo}'}})")
        _esperar(1500)
    # Igual que en la biblioteca: una ruta de ejemplo en vez de la temporal.
    _js(v, "(function buscar(item) { for (var i = 0; i < item.children.length; i++) { var c = item.children[i];"
           " if (c.text !== undefined && String(c.text).indexOf('indexado el') >= 0) {"
           " c.text = 'D:\\\\Proyectos\\\\tienda' + String(c.text).substring(String(c.text).indexOf('   ·'));"
           " return true; } if (buscar(c)) return true; } return false; })(projectBar)")
    return v


def escena_analisis(uiapp, ipc, Updater, app, home):
    v = _analisis(uiapp, ipc, Updater, app, "servicios/pedidos.py")
    _js(v, "canvas.fit()")
    _foto(v, "analisis")


def escena_impacto(uiapp, ipc, Updater, app, home):
    """Un archivo en el centro y lo que se rompe si se toca; a la derecha, el informe de impacto."""
    v = _analisis(uiapp, ipc, Updater, app, "modelos/producto.py")
    _js(v, "app.graph.setMode('vecindario')")
    _js(v, "app.graph.setHops(2)")
    _js(v, "app.reportsPane.setTab('impacto')")
    _esperar(1500)
    _js(v, "canvas.fit()")
    _foto(v, "impacto")


def escena_capas(uiapp, ipc, Updater, app, home):
    """Una columna por carpeta; en rojo, la dependencia que prohíbe `chimera.reglas`. Sin
    archivo elegido: con uno, los colores pasan a ser «depende de» y «usado por»."""
    v = _analisis(uiapp, ipc, Updater, app, None)
    _js(v, "app.graph.setMode('capas')")
    _js(v, "canvas.leyendaAbierta = false")       # tapaba media columna: el rojo lo explica el pie de foto
    _esperar(1500)
    _js(v, "canvas.fit()")
    _foto(v, "capas")


ESCENAS = {"launcher": escena_launcher, "code": escena_code, "dividido": escena_dividido,
           "avisos": escena_avisos, "historia": escena_historia, "compilar": escena_compilar,
           "reemplazar": escena_reemplazar, "depurar": escena_depurar, "analisis": escena_analisis,
           "impacto": escena_impacto, "capas": escena_capas}


def capturar(que: str, home: Path) -> None:
    from PySide6.QtGui import QGuiApplication
    uiapp = importlib.import_module(f"{PAQUETE}.ui.app")
    ipc = importlib.import_module(f"{PAQUETE}.ui.ipc")
    Updater = importlib.import_module(f"{PAQUETE}.ui.updater").Updater
    app = QGuiApplication(sys.argv[:1])
    ESCENAS[que](uiapp, ipc, Updater, app, home)


# ── componer ────────────────────────────────────────────────────────────────
def enmarcar(origen: Path, destino: Path, ancho: int = 1600, borde: tuple = BORDE) -> None:
    """Esquinas redondeadas y un filo fino, igual en el tema claro y el oscuro."""
    from PIL import Image, ImageDraw
    imagen = Image.open(origen).convert("RGBA")
    if imagen.width > ancho:
        imagen = imagen.resize((ancho, round(imagen.height * ancho / imagen.width)), Image.LANCZOS)
    radio = max(10, imagen.width // 90)
    mascara = Image.new("L", imagen.size, 0)
    ImageDraw.Draw(mascara).rounded_rectangle((0, 0, imagen.width - 1, imagen.height - 1), radio, fill=255)
    marco = Image.new("RGBA", imagen.size, (0, 0, 0, 0))
    marco.paste(imagen, (0, 0), mascara)
    ImageDraw.Draw(marco).rounded_rectangle((0, 0, imagen.width - 1, imagen.height - 1), radio,
                                            outline=borde + (255,), width=2)
    marco.save(destino, optimize=True)
    origen.unlink()


def _fuente(tamano: int, peso: str = "Regular"):
    from PIL import ImageFont
    fuente = ImageFont.truetype(str(Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / "bahnschrift.ttf"), tamano)
    try:
        fuente.set_variation_by_name(peso)
    except (OSError, ValueError, AttributeError):
        pass
    return fuente


def banner(destino: Path) -> None:
    from PIL import Image, ImageDraw, ImageFilter
    ancho, alto = 1600, 520
    lienzo = Image.new("RGBA", (ancho, alto), FONDO + (255,))
    # Un resplandor cálido detrás de la lámina.
    luz = Image.new("L", (ancho, alto), 0)
    ImageDraw.Draw(luz).ellipse((ancho - 900, -200, ancho + 100, alto + 200), fill=70)
    luz = luz.filter(ImageFilter.GaussianBlur(120))
    lienzo = Image.composite(Image.new("RGBA", (ancho, alto), (60, 44, 26, 255)), lienzo, luz)

    lamina = Image.open(RAIZ / "icon" / "chimera-portada.png").convert("RGBA")
    lamina = lamina.resize((round(lamina.width * (alto - 40) / lamina.height), alto - 40), Image.LANCZOS)
    lienzo.alpha_composite(lamina, (ancho - lamina.width - 70, 20))

    sello = Image.open(RAIZ / "icon" / "chimera-sello.png").convert("RGBA").resize((96, 96), Image.LANCZOS)
    lienzo.alpha_composite(sello, (90, 92))
    dibujo = ImageDraw.Draw(lienzo)
    x = 90
    titulo = _fuente(132, "Bold")
    for letra in "CHIMERA":
        dibujo.text((x, 196), letra, font=titulo, fill=(246, 241, 231, 255))
        x += dibujo.textlength(letra, font=titulo) + 10
    dibujo.text((94, 350), "El mapa que un proyecto se dibuja a sí mismo", font=_fuente(34), fill=(194, 184, 166, 255))
    x = 94
    for texto, color in (("LAUNCHER", (200, 160, 96)), ("CODE", (212, 112, 63)), ("ANÁLISIS", (201, 164, 92))):
        fuente = _fuente(24, "SemiBold")
        w = dibujo.textlength(texto, font=fuente) + 36
        dibujo.rounded_rectangle((x, 420, x + w, 462), 21, outline=color + (255,), width=2)
        dibujo.text((x + 18, 427), texto, font=fuente, fill=color + (255,))
        x += w + 14
    lienzo.save(destino, optimize=True)


#: El launcher (y sus páginas) mide distinto que CODE y ANÁLISIS: filo cálido; CODE, gris.
DEL_LAUNCHER = ("launcher", "biblioteca", "proyecto", "novedades")
DE_ANALISIS = ("analisis", "impacto", "capas")


def main() -> int:
    if len(sys.argv) > 2 and sys.argv[1] == "--capturar":
        capturar(sys.argv[2], Path(sys.argv[3]))
        return 0
    solo = set(sys.argv[1:])                      # p. ej. `capturas.py historia avisos`: sólo ésas
    home = Path(tempfile.mkdtemp(prefix="chimera_escaparate_"))
    env = {**os.environ, "CHIMERA_HOME": str(home), "CHIMERA_SIN_RED": "1", "CHIMERA_SIN_RESERVA": "1",
           "QT_QPA_FONTDIR": str(Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts")}
    os.environ.update(env)
    print("· proyectos de demostración")
    preparar_datos(home)
    if not solo or "launcher" in solo:
        versiones_publicadas(home)
    # Sin pantalla, la «pantalla» de Qt mide 800x800 y las ventanas maximizadas
    # salían estrechas: una de 1600x975 a escala 1,25 (1280x780 lógicos). La
    # ruta va relativa: Qt parte los parámetros por «:» y el de «C:» los rompe.
    (home / "pantalla.json").write_text(json.dumps({"screens": [{
        "name": "escaparate", "x": 0, "y": 0, "width": 1600, "height": 975,
        "logicalDpi": 96, "logicalBaseDpi": 96}]}), encoding="utf-8")
    sin_pantalla = {"QT_QPA_PLATFORM": "offscreen:configfile=pantalla.json", "QT_SCALE_FACTOR": "1.25"}
    # ANÁLISIS antes que CODE: las escenas de CODE cambian archivos de la tienda
    # después de indexarla.
    trabajos = [("launcher", {})] + [(que, sin_pantalla) for que in ESCENAS if que != "launcher"]
    trabajos.sort(key=lambda t: t[0] not in ("launcher",) + DE_ANALISIS)
    sin_hacer = []
    for que, extra in trabajos:
        if solo and que not in solo:
            continue
        if que == "compilar" and shutil.which("g++") is None:
            print("· compilar: sin g++, se conserva la imagen anterior")
            continue
        print(f"· {que}")
        r = subprocess.run([sys.executable, __file__, "--capturar", que, str(home)], env={**env, **extra}, cwd=home,
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        if r.returncode:
            print(r.stdout[-1500:], r.stderr[-1500:])
            return 1
    # Lo que no salió esta vez (sin g++ o sin gh) se queda como estaba; si tampoco había, falta.
    for nombre in dict.fromkeys(DEL_LAUNCHER + tuple(ESCENAS)):
        crudo, final = AQUI / f"_{nombre}.png", AQUI / f"{nombre}.png"
        escena = "launcher" if nombre in DEL_LAUNCHER else nombre
        if crudo.exists():
            enmarcar(crudo, final, borde=BORDE if nombre in DEL_LAUNCHER + DE_ANALISIS else BORDE_CODE)
        elif not final.exists() and (not solo or escena in solo):
            sin_hacer.append(nombre)
    if not solo:
        banner(AQUI / "banner.png")
    if sin_hacer:
        print("✗ faltan: " + ", ".join(sin_hacer))
        return 1
    print("✓ capturas en " + str(AQUI))
    return 0


if __name__ == "__main__":
    sys.exit(main())
