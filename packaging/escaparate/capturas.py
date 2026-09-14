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
"""
from __future__ import annotations

import importlib
import json
import os
import subprocess
import sys
import tempfile
import time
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


# ── proyectos de demostración ───────────────────────────────────────────────
PEDIDOS = (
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
    "main.py": "from api.rutas import crear_app\nfrom config import Ajustes\n\n\ndef main():\n"
               "    app = crear_app(Ajustes.desde_entorno())\n    app.arrancar()\n\n\nif __name__ == \"__main__\":\n    main()\n",
    "config.py": "import os\n\n\nclass Ajustes:\n    def __init__(self, base, clave):\n        self.base = base\n"
                 "        self.clave = clave\n\n    @classmethod\n    def desde_entorno(cls):\n"
                 "        return cls(os.environ.get(\"BASE\", \"tienda.db\"), os.environ.get(\"CLAVE\", \"\"))\n",
    "api/__init__.py": "",
    "api/rutas.py": "from api.auth import exigir_sesion\nfrom servicios.clientes import buscar_cliente\n"
                    "from servicios.pedidos import crear_pedido, resumen\nfrom servicios.pagos import cobrar\n\n\n"
                    "def crear_app(ajustes):\n    rutas = {}\n    rutas[\"/pedidos\"] = exigir_sesion(crear_pedido)\n"
                    "    rutas[\"/resumen\"] = exigir_sesion(resumen)\n    rutas[\"/cobrar\"] = exigir_sesion(cobrar)\n"
                    "    rutas[\"/clientes\"] = buscar_cliente\n    return rutas\n",
    "api/auth.py": "from modelos.usuario import Usuario\nfrom util.tokens import validar\n\n\n"
                   "def exigir_sesion(vista):\n    def envuelta(peticion):\n        usuario = validar(peticion.token)\n"
                   "        if not isinstance(usuario, Usuario):\n            raise PermissionError(\"sin sesión\")\n"
                   "        return vista(usuario, peticion)\n    return envuelta\n",
    "servicios/__init__.py": "",
    "servicios/pedidos.py": PEDIDOS,
    "servicios/inventario.py": "from db.sesion import sesion\nfrom modelos.producto import Producto\n\n\n"
                               "def reservar(producto: Producto, cantidad: int) -> bool:\n"
                               "    with sesion() as s:\n        if producto.existencias < cantidad:\n            return False\n"
                               "        producto.existencias -= cantidad\n        s.guardar(producto)\n    return True\n\n\n"
                               "def liberar(producto: Producto, cantidad: int) -> None:\n    with sesion() as s:\n"
                               "        producto.existencias += cantidad\n        s.guardar(producto)\n",
    "servicios/clientes.py": "from db.sesion import sesion\nfrom modelos.usuario import Usuario\n\n\n"
                             "def buscar_cliente(peticion):\n    with sesion() as s:\n"
                             "        return s.buscar(Usuario, correo=peticion.correo)\n",
    "servicios/pagos.py": "from modelos.pedido import Pedido\nfrom util.dinero import redondear\n\n\n"
                          "def cobrar(usuario, peticion):\n    pedido = Pedido.por_id(peticion.pedido)\n"
                          "    return {\"cobrado\": redondear(pedido.total), \"cliente\": usuario.correo}\n",
    "modelos/__init__.py": "",
    "modelos/pedido.py": "from dataclasses import dataclass, field\n\nfrom modelos.producto import Producto\n"
                         "from modelos.usuario import Usuario\n\n\n@dataclass\nclass Linea:\n    producto: Producto\n"
                         "    cantidad: int\n\n    @property\n    def subtotal(self):\n        return self.producto.precio * self.cantidad\n\n\n"
                         "@dataclass\nclass Pedido:\n    cliente: Usuario\n    lineas: list = field(default_factory=list)\n    total: float = 0.0\n",
    "modelos/producto.py": "from dataclasses import dataclass\n\n\n@dataclass\nclass Producto:\n    codigo: str\n"
                           "    nombre: str\n    precio: float\n    existencias: int = 0\n",
    "modelos/usuario.py": "from dataclasses import dataclass\n\n\n@dataclass\nclass Usuario:\n    correo: str\n    nombre: str\n",
    "db/__init__.py": "",
    "db/sesion.py": "from contextlib import contextmanager\n\nfrom config import Ajustes\n\n\n@contextmanager\n"
                    "def sesion():\n    ajustes = Ajustes.desde_entorno()\n    yield Conexion(ajustes.base)\n\n\n"
                    "class Conexion:\n    def __init__(self, base):\n        self.base = base\n",
    "util/__init__.py": "",
    "util/dinero.py": "def redondear(valor: float) -> float:\n    return round(valor + 1e-9, 2)\n",
    "util/tokens.py": "import hmac\n\nfrom config import Ajustes\n\n\ndef validar(token):\n"
                      "    clave = Ajustes.desde_entorno().clave.encode()\n    return hmac.compare_digest(token or b\"\", clave)\n",
    "pruebas/test_pedidos.py": "from servicios.pedidos import crear_pedido\n\n\ndef test_pedido_vacio():\n"
                               "    assert crear_pedido\n",
    "README.md": "# Tienda\n\nDemostración para las capturas de Chimera.\n",
}

#: Lo que se toca en la tienda después del commit: el margen, el árbol y el pie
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
CAMBIOS_TIENDA = {
    "servicios/pedidos.py": PEDIDOS_CON_CUPON,
    "servicios/cupones.py": "CUPONES = {\"BIENVENIDA\": 0.10, \"VERANO\": 0.15}\n\n\n"
                            "def aplicar_cupon(total, codigo):\n"
                            "    descuento = CUPONES.get((codigo or \"\").upper(), 0)\n"
                            "    return total * (1 - descuento)\n",
}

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

MOTOR = {
    "src/main.cpp": "#include \"render/escena.h\"\n\nint main() {\n    Escena escena;\n    return escena.dibujar();\n}\n",
    "src/render/escena.h": "#pragma once\n#include \"malla.h\"\n#include \"camara.h\"\n\nclass Escena {\npublic:\n    int dibujar();\n};\n",
    "src/render/escena.cpp": "#include \"escena.h\"\n\nint Escena::dibujar() { return 0; }\n",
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
        destino.write_text(texto, encoding="utf-8", newline="\n")


def _git(carpeta: Path, *orden: str) -> None:
    # Identidad de demostración: ni el nombre ni el correo del usuario.
    subprocess.run(["git", "-c", "user.name=Demo", "-c", "user.email=demo@example.com",
                    "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false", *orden],
                   cwd=carpeta, check=True, capture_output=True)


def preparar_datos(home: Path) -> None:
    cli = importlib.import_module(f"{PAQUETE}.cli.main").main
    for nombre, archivos in (("motor-render", MOTOR), ("panel-web", PANEL), ("tienda", TIENDA)):
        carpeta = home / "demo" / nombre
        escribir(carpeta, archivos)
        cli(["index", str(carpeta), nombre])
    try:
        tienda = home / "demo" / "tienda"
        _git(tienda, "init", "-q", "-b", "main")
        _git(tienda, "add", "-A")
        _git(tienda, "commit", "-q", "-m", "Primera versión")
    except (OSError, subprocess.CalledProcessError):
        print("  (sin git: CODE saldrá sin marcas de cambios)")
    escribir(home / "demo" / "ejercicios", EJERCICIOS)
    (home / "launcher_prefs.json").write_text(json.dumps({
        "launcher.autoUpdate": "false", "launcher.codeAlInstante": "false",
        "recentCode": [{"kind": "project", "value": "tienda"}, {"kind": "project", "value": "motor-render"},
                       {"kind": "project", "value": "panel-web"}],
        "lastCodeKind": "project", "lastCodeValue": "tienda"}), encoding="utf-8")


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


def _panel_activo(ventana):
    """Evalúa dentro del EditorPane activo: sus ids internos (`editor`) sólo se
    ven con el contexto de un item de dentro."""
    from PySide6.QtQml import QQmlExpression
    panel = _buscar(ventana.root.contentItem(),
                    lambda it: it.property("extraCursors") is not None and it.property("isActive"))
    interno = _buscar(panel, lambda it: it.metaObject().className().startswith("QQuickTextEdit")
                      and it.property("readOnly") is False)
    contexto = ventana.engine.contextForObject(interno)

    def evaluar(expresion):
        e = QQmlExpression(contexto, panel, expresion)
        valor, _ = e.evaluate()
        if e.hasError():
            print("  JS:", e.error().toString(), file=sys.stderr)
        return valor
    return evaluar


def capturar(que: str, home: Path) -> None:
    from PySide6.QtGui import QGuiApplication
    uiapp = importlib.import_module(f"{PAQUETE}.ui.app")
    ipc = importlib.import_module(f"{PAQUETE}.ui.ipc")
    Updater = importlib.import_module(f"{PAQUETE}.ui.updater").Updater
    app = QGuiApplication(sys.argv[:1])
    demo = (home / "demo" / "tienda").as_posix()

    if que == "launcher":
        v = uiapp.montar("launcher", ipc.Hub("launcher"), Updater(app), oculta=True)
        _js(v, "win.selectedApp = 'code'")
        _js(v, "portada.play()")
        _esperar(10000, lambda: _js(v, "portada.shown") is True)
        _esperar(2600)
        v.root.grabWindow().save(str(AQUI / "_launcher.png"))
        _js(v, "win.abrirProyecto('tienda'); paginaProyecto.irA('servicios'); paginaProyecto.seleccion = 'servicios/pedidos.py'")
        _esperar(600)
        # La ruta de verdad es una carpeta temporal con el usuario de Windows:
        # en la imagen, una ruta de ejemplo (la lista ya está cargada).
        _js(v, "win.projectList = win.projectList.map(function(p) { "
               "return Object.assign({}, p, { root: 'D:\\\\Proyectos\\\\' + p.name }); })")
        _esperar(600)
        v.root.grabWindow().save(str(AQUI / "_proyecto.png"))
        os._exit(0)

    if que == "code":
        # Cambios guardados sobre el commit: marcas en el margen, «M»/«U» en el árbol.
        escribir(home / "demo" / "tienda", CAMBIOS_TIENDA)
        v = uiapp.montar("code", ipc.Hub("code", {"cmd": "openFolder", "folder": demo}), Updater(app))
        _esperar(1200)
        _js(v, "codeEditor.outlineOpen = true")
        _js(v, f"codeEditor.openFile('{demo}/servicios/cupones.py', 1)")
        _esperar(400)
        _js(v, f"codeEditor.openFile('{demo}/servicios/pedidos.py', 1)")
        _esperar(1500)
        pe = _panel_activo(v)
        pe(f"toggleFold({_linea(PEDIDOS_CON_CUPON, 'def cancelar_pedido')})")
        _js(v, "codeEditor.refreshGit(true)")
        _esperar(5000, lambda: (_js(v, "codeEditor.gitInfo.changes") or 0) >= 2)
        _js(v, "codeEditor._activePane().focusEditor()")
        pe("editor.cursorPosition = editor.text.indexOf('aplicar_cupon(bruto') + 14")
        _esperar(1200)
        v.root.grabWindow().save(str(AQUI / "_code.png"))
        os._exit(0)

    if que == "reemplazar":
        v = uiapp.montar("code", ipc.Hub("code", {"cmd": "openFolder", "folder": demo}), Updater(app))
        _esperar(1200)
        # Otro archivo que el del editor, y sin mover el cursor: dentro de una
        # palabra abre el autocompletado.
        _js(v, f"codeEditor.openFile('{demo}/modelos/pedido.py', 1)")
        _esperar(1500)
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
            from PySide6.QtQml import QQmlExpression
            QQmlExpression(v.engine.contextForObject(panel), panel, "excluded = ({'" + clave + "': true})").evaluate()
        _esperar(1200)
        v.root.grabWindow().save(str(AQUI / "_reemplazar.png"))
        os._exit(0)

    if que == "depurar":
        carpeta = (home / "demo" / "ejercicios").as_posix()
        archivo = f"{carpeta}/notas.py"
        v = uiapp.montar("code", ipc.Hub("code", {"cmd": "openFolder", "folder": carpeta}), Updater(app))
        _esperar(1200)
        _js(v, f"codeEditor.openFile('{archivo}', 1)")
        _esperar(1500)
        # Un punto de parada en el print (para una vez, con Ana) y luego el error de Luis.
        _js(v, f"codeEditor.ponerPuntosDe('{archivo}', [{_linea(NOTAS, '    print(')}])")
        _js(v, "codeEditor.ejecutarPython('depurar')")
        _esperar(40000, lambda: _js(v, "codeEditor.depurador.estado") == "pausa")
        _js(v, "codeEditor.depurador.orden('seguir')")
        _esperar(40000, lambda: _js(v, "codeEditor.depurador.motivo") == "error")
        _esperar(1800)
        v.root.grabWindow().save(str(AQUI / "_depurar.png"))
        os._exit(0)

    if que == "analisis":
        v = uiapp.montar("analysis", ipc.Hub("analysis"), Updater(app), "tienda")
        _esperar(2500)
        _js(v, "window.handleMessage({cmd: 'selectFile', project: 'tienda', path: 'servicios/pedidos.py'})")
        _esperar(1500)
        _js(v, "canvas.fit()")
        _esperar(600)
        _js(v, "canvas.zoomIn()")
        # Igual que en la biblioteca: una ruta de ejemplo en vez de la temporal.
        _js(v, "(function buscar(item) { for (var i = 0; i < item.children.length; i++) { var c = item.children[i];"
               " if (c.text !== undefined && String(c.text).indexOf('indexado el') >= 0) {"
               " c.text = 'D:\\\\Proyectos\\\\tienda' + String(c.text).substring(String(c.text).indexOf('   ·'));"
               " return true; } if (buscar(c)) return true; } return false; })(projectBar)")
        _esperar(1200)
        v.root.grabWindow().save(str(AQUI / "_analisis.png"))
        os._exit(0)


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


def main() -> int:
    if len(sys.argv) > 2 and sys.argv[1] == "--capturar":
        capturar(sys.argv[2], Path(sys.argv[3]))
        return 0
    home = Path(tempfile.mkdtemp(prefix="chimera_escaparate_"))
    env = {**os.environ, "CHIMERA_HOME": str(home), "CHIMERA_SIN_RED": "1", "CHIMERA_SIN_RESERVA": "1",
           "QT_QPA_FONTDIR": str(Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts")}
    os.environ.update(env)
    print("· proyectos de demostración")
    preparar_datos(home)
    # Sin pantalla, la «pantalla» de Qt mide 800x800 y las ventanas maximizadas
    # salían estrechas: una de 1600x975 a escala 1,25 (1280x780 lógicos). La
    # ruta va relativa: Qt parte los parámetros por «:» y el de «C:» los rompe.
    (home / "pantalla.json").write_text(json.dumps({"screens": [{
        "name": "escaparate", "x": 0, "y": 0, "width": 1600, "height": 975,
        "logicalDpi": 96, "logicalBaseDpi": 96}]}), encoding="utf-8")
    sin_pantalla = {"QT_QPA_PLATFORM": "offscreen:configfile=pantalla.json", "QT_SCALE_FACTOR": "1.25"}
    # ANÁLISIS antes que CODE: la escena de CODE cambia archivos de la tienda
    # después de indexarla.
    trabajos = (("launcher", {}),                                   # GPU, ventana oculta
                ("analisis", sin_pantalla),
                ("code", sin_pantalla),
                ("reemplazar", sin_pantalla),
                ("depurar", sin_pantalla))
    for que, extra in trabajos:
        print(f"· {que}")
        r = subprocess.run([sys.executable, __file__, "--capturar", que, str(home)], env={**env, **extra}, cwd=home,
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240)
        if r.returncode:
            print(r.stdout[-1500:], r.stderr[-1500:])
            return 1
    for nombre in ("launcher", "proyecto", "analisis"):
        enmarcar(AQUI / f"_{nombre}.png", AQUI / f"{nombre}.png")
    for nombre in ("code", "reemplazar", "depurar"):
        enmarcar(AQUI / f"_{nombre}.png", AQUI / f"{nombre}.png", borde=BORDE_CODE)
    banner(AQUI / "banner.png")
    print("✓ banner.png, launcher.png, proyecto.png, analisis.png, code.png, reemplazar.png, depurar.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())
