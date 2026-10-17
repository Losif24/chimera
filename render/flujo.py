"""flujo.py — el DIAGRAMA DE FLUJO: desde una entrada, los pasos que se recorren, de arriba abajo.

Una calle por archivo (con franja alterna y cabecera: archivo, carpeta y pasos), una fila por paso
en el orden de `Flujo.orden` y, a la izquierda, las fases del recorrido: las ramas en que se abre
tras el arranque. Cada fila lleva una sola tarjeta, así que las flechas viajan por la fila de su
origen y por un carril propio en el margen de la calle destino sin cruzar ninguna; el camino por el
que se llega a cada paso va intenso y las demás llamadas, tenues. Sólo se dibuja lo demostrado: lo
que el núcleo no pudo confirmar no sale ni en pantalla ni al copiar o exportar (el panel lo lista
aparte), y las llamadas a librerías de fuera se resumen por librería bajo la leyenda.
"""
from __future__ import annotations

import unicodedata

from ..core.analysis import ProjectView
from .layout import ColorScheme, _title
from .scene import Frame, Label, Link, Node, NodeShape, Scene
from .theme import THEME

#: Tarjeta de un paso (nombre en negrita y, debajo, «#n · archivo:línea»), calle y fila.
STEP_W, STEP_H = 260.0, 64.0
#: Margen a cada lado de la tarjeta dentro de su calle: por ahí bajan las flechas.
LANE_PAD = 48.0
LANE_W = STEP_W + 2 * LANE_PAD
LANE_GAP = 16.0
ROW = STEP_H + 30.0
#: Alto de la cabecera de cada calle (archivo, carpeta y cuántos pasos), sobre la primera fila.
HEAD = 96.0
#: Carriles de una calle para las flechas que bajan por su margen: el primero, a esto de la tarjeta.
CARRILES = 4
CARRIL_0 = 10.0
CARRIL_GAP = 8.0
#: Aire de más entre dos fases y ancho de la columna que las nombra, a la izquierda de las calles.
FASE_GAP = 26.0
FASE_W = 190.0
#: Con menos pasos que esto no se parte en fases: no hay nada que ordenar.
FASE_MIN_PASOS = 6
#: La leyenda, a la izquierda de todo.
LEYENDA_W = 230.0
LEYENDA_AIRE = 56.0
LEYENDA_FILA = 21.0
#: Cómo llama el panel a lo que el dibujo deja fuera por no estar demostrado.
PENDIENTES = "Pendientes de confirmar"
#: Librerías de fuera que se nombran bajo la leyenda; las demás se cuentan.
LIBRERIAS_MAX = 8

#: Cada clase de llamada con su color, grosor, trazo propio (en grosores) y lo que dice la leyenda.
ESTILOS: dict[str, tuple[str, float, tuple, str]] = {
    "llamada": (THEME.palette.ink_dim, 1.2, (), "Llamada directa"),
    "import": ("#2EC5C5", 1.2, (), "Importa (se ejecuta al cargar)"),
    "proceso": (THEME.palette.warning, 2.2, (), "Lanza otro proceso"),
    "ipc": (THEME.palette.info, 1.6, (1.0, 2.5), "Mensaje entre procesos"),
    "senal": (THEME.palette.positive, 1.6, (6.0, 2.5, 1.0, 2.5), "Señal que llega a un slot"),
    "qml": ("#B388FF", 1.8, (), "Puente entre QML y Python"),
    "datos": ("#E04A9B", 1.5, (8.0, 2.5, 1.0, 2.5, 1.0, 2.5), "Lee o escribe datos"),
}
#: La marca de cada tarjeta según su tipo; la entrada, en blanco.
TIPO_COLOR = {
    "entrada": THEME.palette.accent, "proceso": THEME.palette.warning, "ipc": THEME.palette.info,
    "senal": THEME.palette.positive, "qml": "#B388FF", "datos": "#E04A9B",
    "externo": THEME.palette.ink_faint,
}
#: La marca de una función o un método corrientes: gris, para que los tipos de verdad destaquen.
MARCA_CORRIENTE = THEME.palette.muted
#: Los tipos que explica la leyenda, en su orden.
TIPOS_LEYENDA = (("entrada", "Entrada"), ("funcion", "Función"), ("proceso", "Proceso"),
                 ("ipc", "IPC"), ("senal", "Señal"), ("qml", "QML"), ("datos", "Datos"))
#: Opacidad de las flechas en reposo: intenso el camino por el que se llega a cada paso; las demás
#: llamadas a media luz y las corrientes (llamada, import) casi de fondo.
ALFA_CAMINO = 0.92
ALFA_FLECHA = 0.5
ALFA_CORRIENTE = 0.22


def _llano(texto: object) -> str:
    """Sin tildes y en minúsculas: «Señal» y «senal» son la misma clase."""
    return unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode().lower()


def clase_de(texto: object) -> str:
    """La clase de una llamada en una de las de la leyenda; lo que no se reconoce, llamada normal."""
    t = _llano(texto)
    if t == "import":
        return "import"
    if "proces" in t:
        return "proceso"
    if "ipc" in t:
        return "ipc"
    if "senal" in t or "signal" in t or "slot" in t:
        return "senal"
    if "qml" in t:
        return "qml"
    if "dato" in t or "data" in t:
        return "datos"
    return "llamada"


def tipo_de(paso) -> str:
    """El tipo de un paso en llano («señal» y «senal_slot» son «senal»); sin tipo, función."""
    tipo = _llano(getattr(paso, "tipo", "")) or "funcion"
    return "senal" if tipo.startswith("senal") else tipo


def diagrama_flujo(view: ProjectView, painter: ColorScheme, size: tuple[float, float] | None = None,
                   entrada: str | None = None, profundidad: int = 8, flujo=None) -> Scene:
    """El flujo desde `entrada`: el ya calculado si llega en `flujo`, si no `view.flujo(entrada, profundidad)`.

    Arriba la entrada y hacia abajo los pasos en el orden del recorrido; una calle por archivo."""
    scene = Scene(mode="flujo")
    if flujo is None:
        sacar = getattr(view, "flujo", None)
        if sacar is None:
            return _aviso(scene, "Este análisis todavía no sabe sacar el flujo del código.")
        try:
            flujo = sacar(entrada, profundidad)
        except Exception as error:      # el núcleo falla: se dice, no se inventa un dibujo
            return _aviso(scene, f"No se pudo sacar el flujo: {error}")
    pasos = _pasos(flujo)
    if not pasos:
        return _aviso(scene, "Elige por dónde entra el programa y aquí sale, paso a paso, "
                             "lo que se recorre desde ahí.")

    filas = _orden(flujo, pasos)
    sueltas = _confirmadas(flujo, pasos)
    padre = _padres(filas, sueltas)
    fases = _fases(filas, padre, pasos)

    # Calles: por orden de aparición y luego los archivos del flujo sin pasos propios.
    calles: list[str] = []
    for clave in filas:
        archivo = str(pasos[clave].archivo)
        if archivo not in calles:
            calles.append(archivo)
    for archivo in getattr(flujo, "archivos", None) or ():
        if str(archivo) not in calles:
            calles.append(str(archivo))
    x_calle = {archivo: i * (LANE_W + LANE_GAP) for i, archivo in enumerate(calles)}

    # La altura de cada fila: un hueco de más al empezar cada fase, para que se vea el corte.
    ys: list[float] = []
    fase = 0
    for fila in range(len(filas)):
        while fase + 1 < len(fases) and fases[fase + 1][0] <= fila:
            fase += 1
        ys.append(fila * ROW + fase * FASE_GAP + STEP_H / 2)
    alto = ys[-1] + STEP_H / 2

    # Las tarjetas, una por fila: nombre en negrita, «#n · archivo:línea» y la raya de su tipo.
    cuenta = {archivo: 0 for archivo in calles}
    for fila, clave in enumerate(filas):
        paso = pasos[clave]
        archivo = str(paso.archivo)
        cuenta[archivo] += 1
        tipo = tipo_de(paso)
        sitio = _sitio(archivo, getattr(paso, "linea", None))
        scene.add_node(Node(
            path=clave, label=str(getattr(paso, "simbolo", "") or clave), x=x_calle[archivo] + LANE_W / 2,
            y=ys[fila], color=TIPO_COLOR.get(tipo) or painter.of(archivo), shape=NodeShape.MODULE,
            width=STEP_W, height=STEP_H, group=archivo, role=tipo, detail=f"#{fila + 1} · {sitio}",
            pie=sitio, rank=float(len(filas) - fila),
            reparto=((TIPO_COLOR.get(tipo, MARCA_CORRIENTE), 1.0),)))

    # Las calles: una franja del alto de todo el flujo y, encima, el archivo, su carpeta y sus pasos.
    nombres = [a.rsplit("/", 1)[-1] for a in calles]
    for i, archivo in enumerate(calles):
        titulo = nombres[i] if nombres.count(nombres[i]) == 1 else archivo
        _calle(scene, i, x_calle[archivo], archivo, titulo, painter.of(archivo), alto, cuenta[archivo])

    ancho = len(calles) * (LANE_W + LANE_GAP) - LANE_GAP
    izquierda = -FASE_W if fases else 0.0
    _fases_dibujo(scene, fases, ys, izquierda, ancho)
    _flechas(scene, sueltas, {clave: fila for fila, clave in enumerate(filas)},
             {(o, d) for d, o in padre.items()})
    libs = librerias(flujo)
    _leyenda(scene, libs, izquierda)
    # A medida del lienzo: si se va a ver de lejos, el título crece para leerse (como en el vecindario).
    k = 1.0
    if size is not None:
        zoom = min(size[0] / (ancho - izquierda + LEYENDA_AIRE + LEYENDA_W),
                   size[1] / (alto + HEAD + 200.0))
        k = min(4.0, max(1.0, 1.0 / max(zoom, 1e-4)))
    # Entero, un flujo de cientos de pasos es una tira ilegible: se abre por la entrada y sus primeras filas.
    primeras = filas[:10]
    x_ini = min(x_calle[str(pasos[c].archivo)] for c in primeras)
    x_fin = max(x_calle[str(pasos[c].archivo)] for c in primeras) + LANE_W
    y_fin = ys[len(primeras) - 1] + STEP_H
    scene.__dict__["_inicio"] = (min(x_ini, 0.0) + izquierda, -HEAD - 14.0,
                                 x_fin - min(x_ini, 0.0) - izquierda, y_fin + HEAD + 14.0)
    entrada_paso = pasos[filas[0]]
    _title(scene, f"Flujo desde {getattr(entrada_paso, 'simbolo', '') or filas[0]}",
           f"{len(filas)} paso{'s' if len(filas) != 1 else ''} en {len(calles)} "
           f"archivo{'s' if len(calles) != 1 else ''}"
           + (f" · {len(fases)} fases" if fases else "")
           + (f" · usa {len(libs)} librería{'s' if len(libs) != 1 else ''} de fuera" if libs else "")
           + (" · recortado: el flujo sigue más allá de lo que se dibuja"
              if getattr(flujo, "recortado", False) else ""),
           "de arriba abajo, en el orden en que se recorren las llamadas desde la entrada",
           bottom=-HEAD - 34.0 * k, k=k, x=ancho / 2)
    return scene.index()


# ── lo que llega del núcleo, leído con tolerancia ───────────────────────────
def _pasos(flujo) -> dict:
    """Los pasos por id, vengan en lista o en diccionario."""
    pasos = getattr(flujo, "pasos", None) or ()
    if isinstance(pasos, dict):
        return {str(k): v for k, v in pasos.items()}
    return {str(p.id): p for p in pasos}


def _orden(flujo, pasos: dict) -> list[str]:
    """El orden del recorrido, con la entrada la primera y sin repetidos; lo que falte, detrás."""
    orden: list[str] = []
    for clave in list(getattr(flujo, "orden", None) or ()) + list(pasos):
        clave = str(clave)
        if clave in pasos and clave not in orden:
            orden.append(clave)
    # El núcleo da la entrada como `Paso`; un id suelto también vale.
    entrada = getattr(flujo, "entrada", None)
    entrada = str(getattr(entrada, "id", entrada) or "")
    if entrada in orden and orden[0] != entrada:
        orden.remove(entrada)
        orden.insert(0, entrada)
    return orden


def _firma(llamada) -> tuple:
    return tuple(str(getattr(llamada, k, "") or "") for k in ("origen", "destino", "archivo", "linea", "clase"))


def externas(flujo) -> list:
    """Las llamadas a librerías de fuera (`Flujo.externas`; un núcleo sin ese campo, ninguna)."""
    return list(getattr(flujo, "externas", None) or ())


def pendientes(flujo) -> list:
    """Lo que el dibujo deja fuera: las sin resolver y las llamadas no demostradas o sin paso de
    destino, sin repetir y sin las de librerías de fuera (ésas se resumen aparte)."""
    pasos = _pasos(flujo)
    vistas = {_firma(l) for l in externas(flujo)}
    fuera = []
    todas = list(getattr(flujo, "sin_resolver", None) or ()) + list(getattr(flujo, "llamadas", None) or ())
    for llamada in todas:
        demostrada = (bool(getattr(llamada, "resuelta", True))
                      and str(getattr(llamada, "destino", "") or "") in pasos)
        firma = _firma(llamada)
        if demostrada or firma in vistas:
            continue
        vistas.add(firma)
        fuera.append(llamada)
    return fuera


def libreria_de(llamada) -> str:
    """La librería de una llamada de fuera: la que diga su `motivo` («externa: requests») o, si no,
    el primer trozo de su destino («?requests.get» → «requests», «std::vector» → «std»)."""
    motivo = str(getattr(llamada, "motivo", "") or "")
    cabeza, _, resto = motivo.partition(":")
    if resto.strip() and _llano(cabeza).strip() in ("externa", "externo", "libreria", "libreria externa"):
        return resto.split()[0]
    destino = str(getattr(llamada, "destino", "") or "").lstrip("?")
    for prefijo in ("externa:", "externo:", "fuera:", "ext:"):
        if destino.startswith(prefijo):
            destino = destino[len(prefijo):]
    for corte in ("::", ".", "/", "("):
        destino = destino.split(corte, 1)[0] or destino
    destino = destino.strip()
    if destino:
        return destino
    literal = str(getattr(llamada, "literal", "") or "").strip()
    return literal.split(".", 1)[0].split("(", 1)[0].strip() or "¿?"


def librerias(flujo) -> list[tuple[str, int]]:
    """(librería, llamadas) de las externas, de la más usada a la menos."""
    cuenta: dict[str, int] = {}
    for llamada in externas(flujo):
        lib = libreria_de(llamada)
        cuenta[lib] = cuenta.get(lib, 0) + 1
    return sorted(cuenta.items(), key=lambda par: (-par[1], par[0].lower()))


def _origen(llamada, pasos: dict) -> str:
    """Quién hace la llamada: su `origen` o, si no lo trae, el paso cuyas líneas la contienen."""
    origen = str(getattr(llamada, "origen", "") or "")
    if origen in pasos:
        return origen
    archivo, linea = getattr(llamada, "archivo", None), getattr(llamada, "linea", None)
    if archivo is None or linea is None:
        return ""
    for clave, paso in pasos.items():
        inicio = getattr(paso, "linea", None)
        fin = getattr(paso, "linea_fin", None) or inicio
        if str(paso.archivo) == str(archivo) and inicio is not None and inicio <= linea <= fin:
            return clave
    return ""


def _sitio(archivo: object, linea: object) -> str:
    return f"{archivo}:{linea}" if linea not in (None, "", 0) else str(archivo)


def _confirmadas(flujo, pasos: dict) -> list[tuple[str, str, str]]:
    """Las flechas que se dibujan: sólo llamadas demostradas entre dos pasos, una por (origen,
    destino, clase) y en el orden de sus líneas."""
    sueltas: list[tuple[str, str, str]] = []
    vistas: set[tuple[str, str, str]] = set()
    llamadas = getattr(flujo, "llamadas", None) or ()
    for llamada in sorted(llamadas, key=lambda l: (str(getattr(l, "archivo", "")),
                                                   getattr(l, "linea", 0) or 0)):
        destino = str(getattr(llamada, "destino", "") or "")
        if not bool(getattr(llamada, "resuelta", True)) or destino not in pasos:
            continue
        origen = _origen(llamada, pasos)
        firma = (origen, destino, clase_de(getattr(llamada, "clase", "")))
        if origen and firma not in vistas:
            vistas.add(firma)
            sueltas.append(firma)
    return sueltas


def _padres(filas: list[str], sueltas: list[tuple[str, str, str]]) -> dict[str, str]:
    """De cada paso, el que lo trae al recorrido: el último anterior que lo llama (el núcleo recorre
    en profundidad con una pila, así que es el que lo apiló el último). La entrada no tiene."""
    pos = {clave: i for i, clave in enumerate(filas)}
    padre: dict[str, str] = {}
    for origen, destino, _ in sueltas:
        i, j = pos.get(origen), pos.get(destino)
        if i is None or j is None or i >= j:
            continue
        if destino not in padre or i > pos[padre[destino]]:
            padre[destino] = origen
    return padre


def _fases(filas: list[str], padre: dict[str, str], pasos: dict) -> list[tuple[int, int, str]]:
    """Las fases del recorrido: (primera fila, fila tras la última, nombre); sin ramas, ninguna.

    El arranque baja mientras cada paso lleve a uno solo; donde se abre, cada rama es una fase (en
    profundidad salen seguidas) y las ramas de un solo paso que van juntas, una sola."""
    if len(filas) < FASE_MIN_PASOS:
        return []
    hijos: dict[str, list[str]] = {}
    for clave in filas:
        if clave in padre:
            hijos.setdefault(padre[clave], []).append(clave)
    corte = filas[0]
    while len(hijos.get(corte, ())) == 1:
        corte = hijos[corte][0]
    if len(hijos.get(corte, ())) < 2:
        return []
    pos = {clave: i for i, clave in enumerate(filas)}
    # Cada fila tras el corte, con la rama de la que cuelga; sin padre, la de la fila de arriba.
    rama: dict[str, str] = {}
    tramos: list[list] = []
    for i in range(pos[corte] + 1, len(filas)):
        clave = filas[i]
        p = padre.get(clave)
        r = clave if p == corte else rama.get(p or "")
        r = r or (tramos[-1][2] if tramos else clave)
        rama[clave] = r
        if tramos and tramos[-1][2] == r:
            tramos[-1][1] = i + 1
        else:
            tramos.append([i, i + 1, r])
    grupos: list[list] = []
    for inicio, fin, raiz in tramos:
        sola = fin - inicio == 1
        if sola and grupos and grupos[-1][3]:
            grupos[-1][1] = fin
            grupos[-1][2].append(raiz)
        else:
            grupos.append([inicio, fin, [raiz], sola])
    if len(grupos) < 2:
        return []

    def nombre(clave: str) -> str:
        return str(getattr(pasos[clave], "simbolo", "") or clave)

    fases = [(0, pos[corte] + 1, "Arranque" if pos[corte] else "Entrada")]
    for inicio, fin, raices, _ in grupos:
        fases.append((inicio, fin, nombre(raices[0]) if len(raices) == 1
                      else f"{nombre(raices[0])} y {len(raices) - 1} más"))
    return fases


# ── dibujo ───────────────────────────────────────────────────────────────────
def _calle(scene: Scene, i: int, x: float, archivo: str, titulo: str, color: str, alto: float,
           pasos: int) -> None:
    """Una calle: franja de fondo (una sí y otra no, más clara), raya de su color arriba y cabecera
    con el archivo en grande, la carpeta atenuada debajo y cuántos pasos pone."""
    scene.frames.append(Frame(x=x, y=-HEAD, width=LANE_W, height=HEAD + alto + 24.0,
                              color=THEME.palette.ink, label=archivo,
                              fill=0.05 if i % 2 == 0 else 0.022, borde=False))
    scene.frames.append(Frame(x=x, y=-HEAD, width=LANE_W, height=3.0, color=color, fill=0.9, borde=False))
    scene.frames.append(Frame(x=x + 14.0, y=-16.0, width=LANE_W - 28.0, height=1.0,
                              color=THEME.palette.ink_faint, fill=0.35, borde=False))
    centro = x + LANE_W / 2
    carpeta = archivo.rsplit("/", 1)[0] + "/" if "/" in archivo else "en la raíz del proyecto"
    scene.labels.append(Label(
        text=titulo, x=centro, y=-HEAD + 30.0, color=THEME.palette.ink, size=THEME.typography.large,
        bold=True, align="center", max_width=LANE_W - 24.0, max_size=17.0,
        pantalla=True, prioridad=1000.0 + pasos, marca=color))
    scene.labels.append(Label(
        text=carpeta, x=centro, y=-HEAD + 52.0, color=THEME.palette.ink_faint,
        size=THEME.typography.tiny, align="center", max_width=LANE_W - 24.0, max_size=12.0))
    scene.labels.append(Label(
        text=f"{pasos} paso{'s' if pasos != 1 else ''}" if pasos else "sin pasos propios",
        x=centro, y=-HEAD + 70.0, color=THEME.palette.ink_dim, size=THEME.typography.small,
        align="center", max_width=LANE_W - 24.0, max_size=12.0))


def _fases_dibujo(scene: Scene, fases: list[tuple[int, int, str]], ys: list[float],
                  izquierda: float, ancho: float) -> None:
    """Cada fase con una raya que la abarca y su nombre a la izquierda de las calles; entre dos
    fases, una raya fina de lado a lado por el hueco de más que las separa."""
    for n, (inicio, fin, titulo) in enumerate(fases):
        arriba, abajo = ys[inicio] - STEP_H / 2, ys[fin - 1] + STEP_H / 2
        scene.frames.append(Frame(x=-14.0, y=arriba, width=2.0, height=abajo - arriba,
                                  color=THEME.palette.ink_faint, fill=0.6, borde=False))
        if n:
            scene.frames.append(Frame(x=izquierda + 8.0, y=arriba - 13.0, width=ancho - izquierda - 8.0,
                                      height=1.0, color=THEME.palette.ink_faint, fill=0.4, borde=False))
        scene.labels.append(Label(
            text=titulo, x=-26.0, y=ys[inicio] - 6.0, color=THEME.palette.ink, size=THEME.typography.small,
            bold=True, align="right", max_width=FASE_W - 40.0, max_size=13.0,
            pantalla=True, prioridad=500.0 + fin - inicio))
        cuantos = fin - inicio
        scene.labels.append(Label(
            text=f"Fase {n + 1} · {cuantos} paso{'s' if cuantos != 1 else ''}", x=-26.0,
            y=ys[inicio] + 14.0, color=THEME.palette.ink_faint, size=THEME.typography.tiny,
            align="right", max_width=FASE_W - 40.0, max_size=11.0))


def _flechas(scene: Scene, sueltas: list[tuple[str, str, str]], fila_de: dict[str, int],
             camino: set[tuple[str, str]]) -> None:
    """Cada llamada como una flecha en ángulo recto que no cruza tarjetas.

    A la fila siguiente baja por el hueco entre filas; si no, sale por el costado, va por su propia
    fila (que sólo tiene su tarjeta) hasta el margen de la calle destino, baja o sube por su carril y
    entra. Las del `camino` (por donde se llega a cada paso) van intensas; las demás, tenues."""
    bajadas: dict[str, int] = {}
    rutas: list[dict] = []
    for origen, destino, clase in sueltas:
        a, b = scene.node(origen), scene.node(destino)
        if a is None or b is None:
            continue
        alfa = (ALFA_CAMINO if (origen, destino) in camino
                else ALFA_CORRIENTE if clase in ("llamada", "import") else ALFA_FLECHA)
        if fila_de[destino] == fila_de[origen] + 1:
            # Por el hueco entre las dos filas; si hay varias clases, cada una en su raya.
            n = bajadas[a.path] = bajadas.get(a.path, 0) + 1
            medio = a.y + STEP_H / 2 + (ROW - STEP_H) / 2 + (n - 1) * 5.0
            puntos = [(a.x, a.y + STEP_H / 2), (a.x, medio), (b.x, medio), (b.x, b.y - STEP_H / 2)]
            if abs(a.x - b.x) < 1.0:
                puntos = [puntos[0], puntos[3]]
            _ruta(scene, a.path, b.path, puntos, clase, alfa)
            continue
        # Hacia la calle destino; en la misma calle, por la derecha.
        lado = 1 if b.x >= a.x else -1
        entra = -lado if abs(b.x - a.x) > 1.0 else 1
        rutas.append({"a": a, "b": b, "clase": clase, "alfa": alfa, "lado": lado, "entra": entra})

    # Por cada costado, las salidas (y las entradas) ordenadas por la altura del otro extremo:
    # la que va hacia arriba sale por arriba y así no se cruzan al salir de la tarjeta.
    salidas: dict[tuple[str, int], list[dict]] = {}
    entradas: dict[tuple[str, int], list[dict]] = {}
    for r in rutas:
        salidas.setdefault((r["a"].path, r["lado"]), []).append(r)
        entradas.setdefault((r["b"].path, r["entra"]), []).append(r)
    for grupo in salidas.values():
        grupo.sort(key=lambda r: r["b"].y)
        for i, r in enumerate(grupo):
            r["ys"] = r["a"].y + _reparto(i, len(grupo))
    for grupo in entradas.values():
        grupo.sort(key=lambda r: r["a"].y)
        for i, r in enumerate(grupo):
            r["ye"] = r["b"].y + _reparto(i, len(grupo))

    # Los carriles de cada margen: las cortas pegadas a la tarjeta, las largas por fuera, y cada una
    # en el primero donde no pisa a otra; si no queda ninguno libre, en el menos cargado.
    margenes: dict[tuple[float, int], list[dict]] = {}
    for r in rutas:
        margenes.setdefault((r["b"].x, r["entra"]), []).append(r)
    for grupo in margenes.values():
        ocupados: list[list[tuple[float, float]]] = [[] for _ in range(CARRILES)]
        for r in sorted(grupo, key=lambda r: (abs(r["ye"] - r["ys"]), r["ys"])):
            lo, hi = sorted((r["ys"], r["ye"]))
            libre = next((k for k, tramos in enumerate(ocupados)
                          if all(hi + 4.0 < t0 or lo - 4.0 > t1 for t0, t1 in tramos)), None)
            if libre is None:
                libre = min(range(CARRILES), key=lambda k: len(ocupados[k]))
            ocupados[libre].append((lo, hi))
            r["carril"] = libre

    for r in rutas:
        a, b, lado, entra = r["a"], r["b"], r["lado"], r["entra"]
        xg = b.x + entra * (STEP_W / 2 + CARRIL_0 + r["carril"] * CARRIL_GAP)
        x0 = a.x + lado * STEP_W / 2
        x1 = b.x + entra * STEP_W / 2
        _ruta(scene, a.path, b.path, [(x0, r["ys"]), (xg, r["ys"]), (xg, r["ye"]), (x1, r["ye"])],
              r["clase"], r["alfa"])


def _reparto(i: int, n: int) -> float:
    """Dónde sale (o entra) la i-ésima de n flechas por un costado, repartidas en su alto."""
    if n <= 1:
        return 0.0
    paso = min(8.0, (STEP_H - 14.0) / (n - 1))
    return (i - (n - 1) / 2) * paso


def _ruta(scene: Scene, src: str, dst: str, puntos: list[tuple[float, float]], clase: str,
          alfa: float = ALFA_FLECHA) -> None:
    """Una flecha en tramos rectos; la punta, en el último, parada en el borde de la tarjeta."""
    color, grosor, patron, _ = ESTILOS[clase]
    tramos = list(zip(puntos, puntos[1:]))
    for n, ((x0, y0), (x1, y1)) in enumerate(tramos):
        scene.add_link(Link(
            src=src, dst=dst,
            points=(x0, y0, x0 + (x1 - x0) / 3, y0 + (y1 - y0) / 3,
                    x0 + (x1 - x0) * 2 / 3, y0 + (y1 - y0) * 2 / 3, x1, y1),
            color=color, width=grosor, arrow=n == len(tramos) - 1, arrow_inset=1.0,
            alfa=alfa, patron=patron))


def _leyenda(scene: Scene, libs: list[tuple[str, int]], izquierda: float) -> None:
    """A la izquierda de todo y en filas apretadas: qué dice cada flecha, intensa o tenue, y la raya
    de color de cada tarjeta. Debajo, las librerías de fuera a las que llama el recorrido."""
    x0 = izquierda - LEYENDA_AIRE - LEYENDA_W

    def titulo(texto: str, y: float) -> None:
        scene.labels.append(Label(
            text=texto, x=x0, y=y, color=THEME.palette.ink_dim, size=THEME.typography.small,
            bold=True, max_width=LEYENDA_W, max_size=13.0))

    def renglon(texto: str, x: float, y: float, ancho: float) -> None:
        scene.labels.append(Label(
            text=texto, x=x, y=y, color=THEME.palette.ink_dim, size=THEME.typography.small,
            max_width=ancho, max_size=12.0))

    y = 0.0
    titulo("Qué significa cada flecha", y)
    for clase, (_, _, _, texto) in ESTILOS.items():
        y += LEYENDA_FILA
        _ruta(scene, "", "", [(x0, y), (x0 + 30.0, y)], clase, ALFA_CAMINO)
        renglon(texto, x0 + 40.0, y, LEYENDA_W - 40.0)
    y += LEYENDA_FILA / 2
    for alfa, texto in ((ALFA_CAMINO, "Intensa: por donde se llega a cada paso"),
                        (ALFA_CORRIENTE, "Tenue: otra forma de llegar a un paso")):
        y += LEYENDA_FILA
        _ruta(scene, "", "", [(x0, y), (x0 + 30.0, y)], "llamada", alfa)
        renglon(texto, x0 + 40.0, y, LEYENDA_W - 40.0)

    # La raya de cada tarjeta, en dos columnas.
    y += LEYENDA_FILA * 1.5
    titulo("Raya de color de cada paso", y)
    columna = LEYENDA_W / 2
    for n, (tipo, texto) in enumerate(TIPOS_LEYENDA):
        x = x0 + (n % 2) * columna
        fila_y = y + (n // 2 + 1) * LEYENDA_FILA
        scene.frames.append(Frame(x=x, y=fila_y - 2.0, width=16.0, height=4.0,
                                  color=TIPO_COLOR.get(tipo, MARCA_CORRIENTE), fill=0.95, borde=False))
        renglon(texto, x + 22.0, fila_y, columna - 28.0)
    y += ((len(TIPOS_LEYENDA) + 1) // 2) * LEYENDA_FILA
    if not libs:
        return
    y += LEYENDA_FILA * 1.5
    titulo("Librerías de fuera que usa", y)
    filas = [f"{lib} · {n} llamada{'s' if n != 1 else ''}" for lib, n in libs[:LIBRERIAS_MAX]]
    if len(libs) > LIBRERIAS_MAX:
        resto = len(libs) - LIBRERIAS_MAX
        filas.append(f"y {resto} librería{'s' if resto != 1 else ''} más")
    for n, texto in enumerate(filas, start=1):
        renglon(texto, x0, y + n * LEYENDA_FILA, LEYENDA_W)


def _aviso(scene: Scene, texto: str) -> Scene:
    """Sin flujo que dibujar: el título y por qué, en vez de un lienzo vacío."""
    _title(scene, "Diagrama de flujo", texto,
           "una calle por archivo · de arriba abajo, en el orden en que se recorre", bottom=0.0)
    return scene.index()
