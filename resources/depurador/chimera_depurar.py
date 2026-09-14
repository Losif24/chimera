"""
chimera_depurar.py — corre un archivo de Python para CODE y para donde toca.

    python chimera_depurar.py --puerto P --token T --modo depurar|paso|seguido archivo.py [args…]

Corre con el Python del usuario (no con el de Chimera), así que sólo usa la
biblioteca estándar y funciona desde Python 3.8.

- `depurar`: se para en los puntos de parada y, si hay un error, en la línea
  que falla, con sus variables, hasta que CODE diga seguir o parar.
- `paso`: igual, pero empieza parado en la primera línea.
- `seguido`: sin pausas; el error se explica igual y se marca en el editor.

CODE escucha en 127.0.0.1:P; aquí se habla con él en líneas JSON. Si no hay
CODE al otro lado, el programa corre igual y el error se explica en la consola.
El error se explica en español para quien empieza: qué pasó, en qué línea, qué
valían las variables y qué suele arreglarlo.
"""
from __future__ import annotations

import argparse
import bdb
import builtins
import difflib
import json
import linecache
import os
import queue
import re
import reprlib
import socket
import sys
import threading
import time
import types

#: Módulos cuyo paquete de pip se llama distinto (el mismo dato que ui/depuracion.py).
PAQUETES = {"cv2": "opencv-python", "PIL": "pillow", "sklearn": "scikit-learn", "skimage": "scikit-image",
            "bs4": "beautifulsoup4", "yaml": "pyyaml", "dotenv": "python-dotenv", "docx": "python-docx",
            "pptx": "python-pptx", "dateutil": "python-dateutil", "Crypto": "pycryptodome", "serial": "pyserial",
            "win32api": "pywin32", "win32con": "pywin32", "win32gui": "pywin32", "jwt": "PyJWT", "fitz": "PyMuPDF",
            "attr": "attrs", "OpenSSL": "pyOpenSSL", "MySQLdb": "mysqlclient", "psycopg2": "psycopg2-binary",
            "speech_recognition": "SpeechRecognition", "mysql": "mysql-connector-python", "wx": "wxPython",
            "Bio": "biopython", "telegram": "python-telegram-bot"}

ROJO, VERDE, AZUL, CIAN, GRIS, NEGRITA, FIN = ("\x1b[91m", "\x1b[92m", "\x1b[94m", "\x1b[96m", "\x1b[90m",
                                               "\x1b[1m", "\x1b[0m")


# ── el canal con CODE ───────────────────────────────────────────────────────
class Canal:
    def __init__(self, puerto: int, token: str):
        self.ordenes: "queue.Queue[dict]" = queue.Queue()
        self.inicio: dict = {}
        self._sock = None
        self._lock = threading.Lock()
        self._leido = threading.Event()
        self.alPuntos = None
        self.alPausar = None
        if not puerto:
            return
        try:
            self._sock = socket.create_connection(("127.0.0.1", puerto), timeout=3)
            self._sock.settimeout(None)
            self._fichero = self._sock.makefile("r", encoding="utf-8")
            self.enviar({"t": "hola", "token": token, "pid": os.getpid(),
                         "python": "%d.%d.%d" % sys.version_info[:3]})
            linea = self._fichero.readline()
            self.inicio = json.loads(linea) if linea else {}
        except (OSError, ValueError):
            self._sock = None
            return
        threading.Thread(target=self._leer, daemon=True).start()

    @property
    def conectado(self) -> bool:
        return self._sock is not None

    def enviar(self, mensaje: dict) -> None:
        if self._sock is None:
            return
        try:
            with self._lock:
                self._sock.sendall((json.dumps(mensaje, ensure_ascii=False) + "\n").encode("utf-8"))
        except OSError:
            self._sock = None

    def _leer(self) -> None:
        try:
            for linea in self._fichero:
                try:
                    orden = json.loads(linea)
                except ValueError:
                    continue
                if orden.get("c") == "puntos" and self.alPuntos:
                    self.alPuntos(orden.get("puntos") or {})
                elif orden.get("c") == "pausar" and self.alPausar:
                    self.alPausar()
                else:
                    self.ordenes.put(orden)
        except (OSError, ValueError):
            pass
        self._sock = None
        self._leido.set()
        self.ordenes.put({"c": "parar"})

    def cerrar(self) -> None:
        """Cierre ordenado: sin él, Windows corta la conexión al salir el proceso
        y el último mensaje («fin», con el error) se perdía por el camino."""
        sock = self._sock
        if sock is None:
            return
        try:
            sock.shutdown(socket.SHUT_WR)
        except OSError:
            return
        self._leido.wait(3)                   # CODE cierra en cuanto lee «fin»

    def esperar(self) -> dict:
        if self._sock is None:
            return {"c": "seguir"}
        return self.ordenes.get()


# ── cómo se enseñan los valores ─────────────────────────────────────────────
_REPR = reprlib.Repr()
_REPR.maxstring = 90
_REPR.maxother = 90
_REPR.maxlist = _REPR.maxtuple = _REPR.maxset = _REPR.maxdict = 12
_REPR.maxlevel = 3


def corto(valor) -> str:
    try:
        tipo = type(valor)
        # Un objeto sin __repr__ propio: sus atributos, no «<… object at 0x…>».
        if tipo.__repr__ is object.__repr__ and hasattr(valor, "__dict__"):
            partes = ", ".join("%s=%s" % (k, _REPR.repr(v)) for k, v in list(vars(valor).items())[:8])
            return "%s(%s)" % (tipo.__name__, partes)
        return _REPR.repr(valor)
    except Exception:  # noqa: BLE001 — un __repr__ roto no puede tumbar la pausa
        return "<%s>" % type(valor).__name__


def tipo_de(valor) -> str:
    nombre = type(valor).__name__
    try:
        if isinstance(valor, (list, tuple, dict, set, str, frozenset)):
            return "%s · %d" % (nombre, len(valor))
    except Exception:  # noqa: BLE001
        pass
    return nombre


def variables(frame) -> list:
    salida = []
    en_modulo = frame.f_code.co_name == "<module>"
    for nombre, valor in list(frame.f_locals.items()):
        if nombre.startswith("__") or isinstance(valor, types.ModuleType):
            continue
        # En el módulo: fuera lo importado (funciones y clases de otros módulos).
        if en_modulo and callable(valor) and getattr(valor, "__module__", "__main__") not in ("__main__", None):
            continue
        salida.append({"nombre": nombre, "tipo": tipo_de(valor), "valor": corto(valor)})
        if len(salida) >= 200:
            break
    return salida


# ── explicar el error ───────────────────────────────────────────────────────
def _parecidos(nombre: str, candidatos) -> str:
    cerca = difflib.get_close_matches(nombre, [c for c in candidatos if not c.startswith("_")], n=1, cutoff=0.75)
    return cerca[0] if cerca else ""


def _nombres_en(texto: str) -> list:
    return re.findall(r"[A-Za-z_][A-Za-z0-9_]*", texto or "")


def explicar(error: BaseException, frame=None, codigo_linea: str = "") -> str:
    """Qué pasó, en palabras de alguien que empieza, y qué suele arreglarlo."""
    tipo, mensaje = type(error).__name__, str(error)
    locales = dict(frame.f_globals, **frame.f_locals) if frame is not None else {}

    if isinstance(error, (IndentationError, TabError)):
        if "unexpected indent" in mensaje:
            return "Esta línea tiene más sangría de la que toca. Quita los espacios del principio."
        if "expected an indented block" in mensaje:
            return "Después de una línea que acaba en «:» (if, for, def, while…) la siguiente va sangrada con 4 espacios."
        if "unindent does not match" in mensaje:
            return "La sangría no cuadra con las líneas de arriba. Usa siempre 4 espacios por nivel."
        return "La sangría (los espacios al principio) no es correcta. Usa 4 espacios por nivel, sin mezclar con tabuladores."
    if isinstance(error, SyntaxError):
        if "expected ':'" in mensaje:
            return "Falta «:» al final de la línea (después de if, elif, else, for, while, def o class)."
        if "never closed" in mensaje:
            return "Se abre un paréntesis, corchete o llave y no se cierra."
        if "unterminated string" in mensaje or "EOL while scanning" in mensaje:
            return "Un texto empieza con comillas y no las cierra."
        if "Missing parentheses in call to 'print'" in mensaje:
            return "En Python 3, print lleva paréntesis: print(\"hola\")."
        if "invalid syntax. Maybe you meant '==' or ':='" in mensaje or "cannot assign to" in mensaje:
            return "Para comparar se usa «==»; un solo «=» sirve para guardar un valor en una variable."
        return "Python no entiende cómo está escrita esta línea. Revisa paréntesis, comillas, comas y dos puntos."
    if isinstance(error, UnboundLocalError):
        m = re.search(r"'([^']+)'", mensaje)
        nombre = getattr(error, "name", None) or (m.group(1) if m else "esa variable")
        return ("«%s» se usa dentro de la función antes de darle un valor ahí. Si querías la variable de fuera, "
                "pásala como parámetro." % nombre)
    if isinstance(error, NameError):
        m = re.search(r"name '([^']+)'", mensaje)
        nombre = getattr(error, "name", None) or (m.group(1) if m else "")
        texto = "Usas «%s», pero en ese punto no existe." % nombre
        parecido = _parecidos(nombre, list(locales) + dir(builtins))
        if parecido:
            return texto + " ¿Quisiste decir «%s»?" % parecido
        return texto + " Revisa que esté escrita igual (las mayúsculas cuentan) y que le das un valor antes de usarla."
    if isinstance(error, ZeroDivisionError):
        return "Estás dividiendo entre cero. Comprueba antes que el divisor no sea 0, por ejemplo con un if."
    if isinstance(error, TypeError):
        if "can only concatenate str" in mensaje:
            return ("Estás uniendo texto con un número. Convierte el número con str(…) o usa un f-string: "
                    "f\"Total: {total}\".")
        m = re.search(r"unsupported operand type\(s\) for (.+?): '(\w+)' and '(\w+)'", mensaje)
        if m:
            texto = "No se puede hacer «%s» entre un %s y un %s." % (m.group(1), m.group(2), m.group(3))
            if "str" in (m.group(2), m.group(3)):
                texto += " Si el texto viene de input(), conviértelo antes con int(…) o float(…)."
            return texto
        m = re.search(r"'(\w+)' object is not callable", mensaje)
        if m:
            return ("Pones paréntesis detrás de algo que no es una función (un %s). ¿Usaste para una variable el "
                    "mismo nombre que una función, como sum, list o input?" % m.group(1))
        if "required positional argument" in mensaje:
            return "A la función le faltan datos al llamarla: %s. Revisa cuántos valores le pasas." % mensaje
        if "positional argument" in mensaje and "were given" in mensaje:
            return ("Le pasas más valores de los que acepta la función. Si es un método de una clase, "
                    "su primer parámetro tiene que ser «self».")
        m = re.search(r"'(\w+)' object is not subscriptable", mensaje)
        if m:
            return "Usas corchetes […] con un %s, que no es una lista, un texto ni un diccionario." % m.group(1)
        m = re.search(r"'(\w+)' object is not iterable", mensaje)
        if m:
            return ("Intentas recorrer con for un %s, que no es una colección. Para repetir N veces se usa "
                    "range(N)." % m.group(1))
        return "Una operación recibió un tipo de dato que no esperaba (%s)." % mensaje
    if isinstance(error, ValueError):
        m = re.search(r"invalid literal for int\(\) with base \d+: (.+)$", mensaje)
        if m:
            return ("int() no puede convertir %s en un número entero. Si viene de input(), revisa lo que se "
                    "escribió; para decimales usa float()." % m.group(1))
        if "could not convert string to float" in mensaje:
            return "float() no puede convertir ese texto en un número. Usa punto para los decimales: 3.5, no 3,5."
        if "too many values to unpack" in mensaje or "not enough values to unpack" in mensaje:
            return "El número de variables a la izquierda del «=» no coincide con los valores de la derecha."
        return "El tipo de dato es el correcto, pero el valor no sirve aquí (%s)." % mensaje
    if isinstance(error, IndexError):
        texto = "Pides una posición que no existe. Las posiciones empiezan en 0: una lista de N elementos va de 0 a N-1."
        for nombre in _nombres_en(codigo_linea):
            valor = locales.get(nombre)
            if isinstance(valor, (list, tuple, str)):
                return texto + " «%s» tiene %d elemento%s." % (nombre, len(valor), "" if len(valor) == 1 else "s")
        return texto
    if isinstance(error, KeyError):
        texto = "La clave %s no está en el diccionario. Usa .get(clave) si puede faltar, o compruébalo con «in»." % mensaje
        for nombre in _nombres_en(codigo_linea):
            valor = locales.get(nombre)
            if isinstance(valor, dict):
                claves = ", ".join(repr(k) for k in list(valor)[:8])
                return texto + " Claves de «%s»: %s." % (nombre, claves or "ninguna")
        return texto
    if isinstance(error, AttributeError):
        obj, nombre = getattr(error, "obj", None), getattr(error, "name", None)
        m = re.search(r"'(\w+)' object has no attribute '(\w+)'", mensaje)
        texto = ("Un %s no tiene «%s»." % (m.group(1), m.group(2))) if m else "Ese objeto no tiene lo que pides."
        if obj is not None and nombre:
            parecido = _parecidos(nombre, dir(obj))
            if parecido:
                texto += " ¿Quisiste decir «%s»?" % parecido
        if m and m.group(1) == "NoneType":
            texto += " La variable vale None: seguramente una función no devolvió nada (le falta return)."
        return texto
    if isinstance(error, ModuleNotFoundError):
        nombre = (getattr(error, "name", "") or "").split(".")[0]
        return ("Este Python no tiene instalado «%s». Instálalo con: %s -m pip install %s"
                % (nombre, os.path.basename(sys.executable), PAQUETES.get(nombre, nombre)))
    if isinstance(error, ImportError):
        return "No se pudo importar: %s. Revisa el nombre de lo que importas." % mensaje
    if isinstance(error, FileNotFoundError):
        return ("No existe el archivo «%s». Se busca desde la carpeta %s; revisa el nombre o usa la ruta completa."
                % (getattr(error, "filename", "") or "", os.getcwd()))
    if isinstance(error, RecursionError):
        return "Una función se llama a sí misma sin parar. Le falta el caso que corta la recursión."
    if isinstance(error, EOFError):
        return "input() esperaba que escribieras algo y la entrada se cerró."
    if isinstance(error, AssertionError):
        return "Una comprobación con assert no se cumplió%s." % ((": " + mensaje) if mensaje else "")
    if isinstance(error, KeyboardInterrupt):
        return "Lo detuviste con Ctrl+C."
    return "Python avisó de un %s: %s" % (tipo, mensaje or "sin mensaje")


# ── el depurador ────────────────────────────────────────────────────────────
class Depurador(bdb.Bdb):
    def __init__(self, canal: Canal, archivo: str, modo: str):
        super().__init__()
        self.canal = canal
        self.modo = modo
        self._arrancado = False
        #: Se pidió parar: `Bdb.run` se traga el BdbQuit y vuelve como si nada.
        self.detenido = False
        canal.alPuntos = self.poner_puntos
        canal.alPausar = self.set_step
        self.poner_puntos((canal.inicio or {}).get("puntos") or {})

    def es_mio(self, frame) -> bool:
        return es_propio(frame.f_code.co_filename)

    def trace_dispatch(self, frame, event, arg):
        # Las llamadas dentro de librerías no se siguen: sin esto, importar
        # pandas con la traza puesta tardaba varias veces más.
        if event == "call" and not es_propio(frame.f_code.co_filename):
            return None
        return super().trace_dispatch(frame, event, arg)

    def poner_puntos(self, puntos: dict) -> None:
        self.clear_all_breaks()
        for archivo, lineas in puntos.items():
            ruta = self.canonic(os.path.abspath(archivo))
            for linea in lineas:
                self.set_break(ruta, int(linea))

    def stop_here(self, frame):
        return self.es_mio(frame) and super().stop_here(frame)

    def break_here(self, frame):
        return self.es_mio(frame) and super().break_here(frame)

    def set_continue(self):
        # Bdb quita la traza si no hay puntos; aquí se deja, para que un punto
        # puesto con el programa en marcha también pare.
        super().set_continue()
        if sys.gettrace() is None:
            sys.settrace(self.trace_dispatch)
            actual = sys._getframe().f_back
            while actual is not None:
                actual.f_trace = self.trace_dispatch
                actual = actual.f_back

    def user_line(self, frame):
        if not self._arrancado:
            self._arrancado = True
            if self.modo != "paso" and not self.break_here(frame):
                self.set_continue()
                return
        motivo = "punto" if self.break_here(frame) else "paso"
        self.pausar(frame, motivo)

    def pausar(self, frame, motivo: str) -> None:
        self.canal.enviar(estado_pausa(frame, frame.f_lineno, motivo))
        orden = self.canal.esperar().get("c")
        if orden == "sobre":
            self.set_next(frame)
        elif orden == "entrar":
            self.set_step()
        elif orden == "salir":
            self.set_return(frame)
        elif orden == "parar":
            self.detenido = True
            self.set_quit()
        else:
            self.set_continue()


_PROPIOS: dict = {}


def es_propio(nombre: str) -> bool:
    """Código del usuario: dentro de la carpeta del proyecto y no instalado ahí (.venv)."""
    propio = _PROPIOS.get(nombre)
    if propio is None:
        ruta = os.path.normcase(os.path.abspath(nombre)) if not nombre.startswith("<") else ""
        propio = bool(ruta) and ruta.startswith(_CARPETA) and "site-packages" not in ruta \
            and "dist-packages" not in ruta
        _PROPIOS[nombre] = propio
    return propio


def pila(frame, depurador=None, carpeta: str = "") -> list:
    salida = []
    while frame is not None:
        nombre = frame.f_code.co_filename
        if es_propio(nombre):
            salida.append({"archivo": os.path.abspath(nombre).replace("\\", "/"), "linea": frame.f_lineno,
                           "funcion": frame.f_code.co_name})
        frame = frame.f_back
    return salida


_CARPETA = ""


def estado_pausa(frame, linea: int, motivo: str, error: dict | None = None) -> dict:
    return {"t": "pausa", "motivo": motivo, "archivo": os.path.abspath(frame.f_code.co_filename).replace("\\", "/"),
            "linea": linea, "funcion": frame.f_code.co_name, "pila": pila(frame, carpeta=_CARPETA),
            "variables": variables(frame), "error": error}


def _codigo(archivo: str, linea: int) -> str:
    return linecache.getline(archivo, linea).rstrip("\n")


def describir(error: BaseException, carpeta: str):
    """(frame que falla, datos del error). El frame es el último del usuario."""
    frame, linea, traza = None, 0, []
    tb = error.__traceback__
    while tb is not None:
        nombre = tb.tb_frame.f_code.co_filename
        if es_propio(nombre):
            frame, linea = tb.tb_frame, tb.tb_lineno
            traza.append({"archivo": os.path.abspath(nombre).replace("\\", "/"), "linea": tb.tb_lineno,
                          "funcion": tb.tb_frame.f_code.co_name, "codigo": _codigo(nombre, tb.tb_lineno).strip()})
        tb = tb.tb_next
    archivo = traza[-1]["archivo"] if traza else ""
    codigo = traza[-1]["codigo"] if traza else ""
    if isinstance(error, SyntaxError):
        archivo = os.path.abspath(error.filename or "").replace("\\", "/")
        linea = error.lineno or 0
        codigo = (error.text or "").rstrip("\n").strip()
    datos = {"tipo": type(error).__name__, "mensaje": str(error) if not isinstance(error, SyntaxError) else error.msg,
             "explicacion": explicar(error, frame, codigo), "archivo": archivo, "linea": linea,
             "codigo": codigo, "traza": traza}
    return frame, datos


def imprimir_error(datos: dict, variables_: list) -> None:
    salida = sys.stderr
    nombre = os.path.basename(datos["archivo"]) if datos["archivo"] else "el programa"
    salida.write("\n%s%s✗ Error en la línea %s de %s%s\n" % (ROJO, NEGRITA, datos["linea"], nombre, FIN))
    if datos["codigo"]:
        salida.write("%s  %4s │%s %s\n" % (GRIS, datos["linea"], FIN, datos["codigo"]))
    salida.write("  %s%s%s: %s\n" % (ROJO, datos["tipo"], FIN, datos["mensaje"]))
    salida.write("  %s→%s %s\n" % (CIAN, FIN, datos["explicacion"]))
    if variables_:
        texto = "  ·  ".join("%s = %s" % (v["nombre"], v["valor"]) for v in variables_[:6])
        salida.write("  %sVariables: %s%s\n" % (GRIS, texto, FIN))
    if len(datos["traza"]) > 1:
        salida.write("  %sLlegó ahí desde:%s\n" % (GRIS, FIN))
        for paso in datos["traza"][:-1]:
            salida.write("  %s  línea %s, en %s: %s%s\n" % (GRIS, paso["linea"], paso["funcion"], paso["codigo"], FIN))
    salida.flush()


def main(argv=None) -> int:
    global _CARPETA
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--puerto", type=int, default=0)
    parser.add_argument("--token", default="")
    parser.add_argument("--modo", default="depurar")
    parser.add_argument("--raiz", default="")
    parser.add_argument("archivo")
    parser.add_argument("resto", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)

    for flujo in (sys.stdout, sys.stderr):
        try:
            flujo.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    archivo = os.path.abspath(args.archivo)
    carpeta = os.path.dirname(archivo)
    raiz = os.path.abspath(args.raiz) if args.raiz else carpeta
    if not os.path.normcase(archivo).startswith(os.path.normcase(raiz)):
        raiz = carpeta
    _CARPETA = os.path.normcase(raiz)
    canal = Canal(args.puerto, args.token)
    sys.argv = [archivo] + list(args.resto)
    # La carpeta del archivo y la del proyecto, como al ejecutar desde la raíz:
    # `from paquete import algo` funciona también en un archivo de una subcarpeta.
    sys.path[0] = carpeta
    if raiz != carpeta and raiz not in sys.path:
        sys.path.insert(1, raiz)
    os.environ["PYTHONPATH"] = os.pathsep.join(filter(None, [raiz, os.environ.get("PYTHONPATH", "")]))
    # Un __main__ de verdad (como `python archivo.py`): pickle y multiprocessing
    # buscan ahí las funciones y clases del ejercicio.
    principal = types.ModuleType("__main__")
    principal.__file__ = archivo
    principal.__builtins__ = builtins
    sys.modules["__main__"] = principal
    globales = principal.__dict__
    inicio = time.perf_counter()
    codigo_salida, datos = 0, None
    nombre = os.path.basename(archivo)

    try:
        with open(archivo, "rb") as f:
            fuente = f.read()
        codigo = compile(fuente, archivo, "exec")
        puntos = (canal.inicio or {}).get("puntos") or {}
        # Sin puntos de parada no hace falta la traza: el error se atrapa igual
        # y el programa (y lo que importe) corre a su velocidad.
        trazar = args.modo == "paso" or (args.modo == "depurar" and any(puntos.values()))
        canal.enviar({"t": "arranque", "trazado": bool(trazar and canal.conectado)})
        if not trazar or not canal.conectado:
            exec(codigo, globales)
        else:
            depurador = Depurador(canal, archivo, args.modo)
            depurador.run(codigo, globales)
            if depurador.detenido:
                raise bdb.BdbQuit
    except bdb.BdbQuit:
        codigo_salida = 130
        sys.stderr.write("\n%s■ Detenido%s\n" % (GRIS, FIN))
    except KeyboardInterrupt:
        sys.settrace(None)
        codigo_salida = 130
        sys.stderr.write("\n%s■ Detenido con Ctrl+C%s\n" % (GRIS, FIN))
    except SystemExit as salida:
        codigo_salida = salida.code if isinstance(salida.code, int) else (0 if salida.code is None else 1)
        if not isinstance(salida.code, (int, type(None))):
            sys.stderr.write(str(salida.code) + "\n")
    except BaseException as error:  # noqa: BLE001 — explicar CUALQUIER error es el trabajo de este archivo
        sys.settrace(None)
        codigo_salida = 1
        frame, datos = describir(error, _CARPETA)
        vars_ = variables(frame) if frame is not None else []
        imprimir_error(datos, vars_)
        if args.modo != "seguido" and canal.conectado and datos["linea"]:
            sys.stderr.write("  %s⏸ En pausa en la línea %s. Continúa o detén desde CODE.%s\n"
                             % (AZUL, datos["linea"], FIN))
            sys.stderr.flush()
            mensaje = {"t": "pausa", "motivo": "error", "archivo": datos["archivo"], "linea": datos["linea"],
                       "funcion": frame.f_code.co_name if frame is not None else "",
                       "pila": [{"archivo": p["archivo"], "linea": p["linea"], "funcion": p["funcion"]}
                                for p in reversed(datos["traza"])],
                       "variables": vars_, "error": datos}
            canal.enviar(mensaje)
            canal.esperar()
    segundos = time.perf_counter() - inicio
    if datos is None and codigo_salida == 0:
        sys.stdout.flush()
        sys.stderr.write("\n%s✓ %s terminó sin errores%s %s· %.2f s%s\n" % (VERDE, nombre, FIN, GRIS, segundos, FIN))
    elif datos is None and codigo_salida not in (0, 130):
        sys.stderr.write("\n%s%s terminó con código %s%s\n" % (GRIS, nombre, codigo_salida, FIN))
    sys.stderr.flush()
    canal.enviar({"t": "fin", "codigo": codigo_salida, "segundos": round(segundos, 3), "error": datos})
    canal.cerrar()
    return codigo_salida


if __name__ == "__main__":
    sys.exit(main())
