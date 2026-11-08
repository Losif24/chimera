"""
emblemas.py — los sellos de Chimera a partir de un grabado de dominio público.

Fuente: «Bellerophon on Pegasus kills the Chimera», grabado en madera de 1878
(dominio público, Wikimedia Commons), en fuentes/quimera_1878.jpg.

Cada sello es un medallón oscuro con el grabado en tinta color pergamino, un
doble anillo (bronce, brasa o pergamino, según la app) y una greca griega entre
los dos. En los tamaños chicos del .ico se quita la greca y se engruesa el
anillo: a 16 px sólo sería ruido. Cada app lleva otra figura del mismo grabado.

    python packaging/identidad/emblemas.py                 todos
    python packaging/identidad/emblemas.py chimera-db      sólo ése (no reescribe los demás)
    python packaging/identidad/emblemas.py icono           sólo el icono «quimera» de la interfaz
Escribe icon/<sello>.png y su .ico, y resources/icons/quimera.png (ver `icono_quimera`).
"""
from __future__ import annotations

import math
import os
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

AQUI = Path(__file__).resolve().parent
ICON = AQUI.parents[1] / "icon"
ICONO_QUIMERA = AQUI.parents[1] / "resources" / "icons" / "quimera.png"
FUENTE = AQUI / "fuentes" / "quimera_1878.jpg"

PERGAMINO = np.array([232, 220, 194], np.float32) / 255
TINTA_OSCURA = np.array([196, 176, 138], np.float32) / 255
FONDO_CENTRO = np.array([30, 25, 20], np.float32) / 255
FONDO_BORDE = np.array([12, 10, 8], np.float32) / 255

#: Recorte (x0, y0, lado) sobre el grabado y zonas a borrar (x0, y0, x1, y1):
#: lo que es de otra figura y se cuela en el círculo.
SELLOS = {
    "chimera-sello": dict(caja=(395, 395, 390), borrar=[(685, 340, 800, 485), (300, 460, 418, 575),
                                                        (420, 380, 545, 470), (545, 380, 690, 450)],
                          anillo=(200, 160, 96), ico="Chimera.ico", chico="letra"),
    "chimera-code": dict(caja=(95, 5, 690), borrar=[(405, 468, 800, 700), (0, 580, 142, 700), (228, 585, 405, 700)],
                         anillo=(214, 108, 70), ico="ChimeraCode.ico", chico="silueta"),
    "chimera-analisis": dict(caja=(25, 270, 800), borrar=[(0, 0, 853, 440), (138, 430, 245, 650), (340, 470, 420, 575),
                                                           (680, 360, 800, 485), (240, 430, 420, 580),
                                                           (250, 420, 430, 482)],
                             anillo=(214, 178, 96), ico="ChimeraAnalisis.ico", chico="silueta"),
    # La cabeza de Pegaso, sin el jinete ni el ala; anillo pergamino: DB no lleva color propio.
    "chimera-db": dict(caja=(458, 92, 215), borrar=[(0, 0, 483, 250), (0, 278, 900, 900), (662, 0, 900, 900)],
                       anillo=(226, 222, 214), ico="ChimeraDB.ico", chico="silueta"),
    # Belerofonte con el yelmo y la lanza en alto, sin el ala ni el cuello de Pegaso;
    # anillo pergamino, como DB.
    "chimera-r": dict(caja=(312, 28, 184), borrar=[(312, 188, 405, 212), (480, 135, 496, 212)],
                      anillo=(226, 222, 214), ico="ChimeraR.ico", chico="silueta"),
    # La cabeza del león de la Quimera, rugiendo hacia arriba; anillo pergamino, como DB y R.
    "chimera-terminal": dict(caja=(528, 445, 175), borrar=[(528, 445, 545, 470)],
                             anillo=(226, 222, 214), ico="ChimeraTerminal.ico", chico="silueta"),
}


def tinta(recorte_gris: np.ndarray, lado: int) -> np.ndarray:
    """Alfa de la tinta: el papel se va, el trazo queda, nítido tras escalar."""
    g = cv2.resize(recorte_gris, (lado, lado), interpolation=cv2.INTER_LANCZOS4).astype(np.float32)
    a = np.clip((212 - g) / 140.0, 0, 1)
    return np.clip((a - 0.12) / 0.88, 0, 1) ** 0.85


def greca(largo: int, alto: int, repeticiones: int, grosor: int) -> np.ndarray:
    """Una tira de greca griega (meandro) de `largo` x `alto`, en 0..1."""
    tira = np.zeros((alto, largo), np.uint8)
    paso = largo / repeticiones
    m = alto * 0.16
    for i in range(repeticiones):
        x = i * paso
        u = lambda f: int(round(x + f * paso))
        v = lambda f: int(round(m + f * (alto - 2 * m)))
        puntos = [(u(0.0), v(1.0)), (u(0.0), v(0.0)), (u(0.78), v(0.0)), (u(0.78), v(0.78)),
                  (u(0.28), v(0.78)), (u(0.28), v(0.38)), (u(0.52), v(0.38))]
        cv2.polylines(tira, [np.array(puntos, np.int32)], False, 255, grosor, cv2.LINE_AA)
        cv2.line(tira, (u(0.0), v(1.0)), (u(1.0), v(1.0)), 255, grosor, cv2.LINE_AA)
    return tira.astype(np.float32) / 255


def silueta(alfa: np.ndarray) -> np.ndarray:
    """El trazo convertido en figura rellena: a 32 px sólo se lee la forma."""
    S = alfa.shape[0]
    k = max(3, int(S * 0.011)) | 1
    solido = cv2.dilate((alfa > 0.25).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    relleno = solido.copy()
    mascara = np.zeros((S + 2, S + 2), np.uint8)
    cv2.floodFill(relleno, mascara, (0, 0), 1)
    solido = solido | (1 - relleno)
    solido = cv2.erode(solido, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    return cv2.GaussianBlur(solido.astype(np.float32), (0, 0), S / 700)


def letra_ji(lado: int) -> np.ndarray:
    """Χ (ji, la inicial de Χίμαιρα) en romana clásica, 0..1."""
    from PIL import ImageDraw, ImageFont
    img = Image.new("L", (lado, lado), 0)
    fuente = ImageFont.truetype(r"C:\Windows\Fonts\palab.ttf", int(lado * 0.78))
    dibujo = ImageDraw.Draw(img)
    caja = dibujo.textbbox((0, 0), "Χ", font=fuente)
    x = (lado - (caja[2] - caja[0])) / 2 - caja[0]
    y = (lado - (caja[3] - caja[1])) / 2 - caja[1]
    dibujo.text((x, y), "Χ", fill=255, font=fuente)
    return np.asarray(img, np.float32) / 255


def _grabado(nombre: str) -> np.ndarray:
    """El grabado en gris, con lo de otras figuras borrado (ver `SELLOS`)."""
    fuente = cv2.imread(str(FUENTE), cv2.IMREAD_GRAYSCALE)
    fuente = cv2.copyMakeBorder(fuente, 0, 400, 0, 200, cv2.BORDER_REPLICATE)
    for x0, y0, x1, y1 in SELLOS[nombre]["borrar"]:
        fuente[y0:y1, x0:x1] = 236
    return fuente


def icono_quimera(lado: int = 256) -> Image.Image:
    """El icono «quimera» de la interfaz (`render/icons.py`): el anillo del sello y su
    quimera, en blanco sobre transparente (la interfaz lo tiñe). Sin greca: a 12 px sólo
    se leen el círculo y la forma. La figura se cierra poco (con `silueta`, que la
    engorda para 32 px, las dos cabezas se fundían en una mancha)."""
    S = lado * 4
    x0, y0, s = SELLOS["chimera-sello"]["caja"]
    lado_arte = int(S * 0.76)
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
    c = (S - 1) / 2
    r = np.hypot(xx - c, yy - c) / (S / 2)
    # El círculo recorta ANTES de rellenar: si no, lo que toca el borde del recorte encierra
    # huecos y el relleno los vuelve manchas.
    trazo = np.zeros((S, S), np.uint8)
    o = (S - lado_arte) // 2
    trazo[o:o + lado_arte, o:o + lado_arte] = tinta(_grabado("chimera-sello")[y0:y0 + s, x0:x0 + s], lado_arte) > 0.5
    trazo *= (r < 0.74).astype(np.uint8)
    trazo = cv2.erode(cv2.dilate(trazo, np.ones((7, 7), np.uint8)), np.ones((5, 5), np.uint8))
    relleno = trazo.copy()
    cv2.floodFill(relleno, np.zeros((S + 2, S + 2), np.uint8), (0, 0), 1)
    lienzo = (trazo | (1 - relleno)).astype(np.float32)
    aro = np.clip(1 - np.abs(r - 0.9) / 0.045, 0, 1)
    alfa = np.clip(np.maximum(lienzo, aro), 0, 1)
    grande = Image.fromarray((np.dstack([np.ones_like(alfa)] * 3 + [alfa]) * 255 + 0.5).astype(np.uint8), "RGBA")
    return grande.resize((lado, lado), Image.LANCZOS)


def sello(nombre: str, lado: int, detalle: bool, chico: bool = False) -> Image.Image:
    if chico:
        # Se dibuja a 8x y se reduce: los bordes salen suaves a 16 px.
        grande = sello_chico(nombre, lado * 8)
        return grande.resize((lado, lado), Image.LANCZOS)
    return _sello(nombre, lado, detalle)


def sello_chico(nombre: str, S: int) -> Image.Image:
    cfg = SELLOS[nombre]
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
    c = (S - 1) / 2
    r = np.hypot(xx - c, yy - c) / (S / 2)
    disco = np.clip((0.97 - r) * S * 0.5, 0, 1)
    color = (FONDO_CENTRO * 0.6 + FONDO_BORDE * 0.4) * disco[..., None]
    aro = np.clip(1 - np.abs(r - 0.87) * S / (2 * S * 0.055), 0, 1)
    interior = 0.74
    lado_arte = int(S * interior)
    if cfg["chico"] == "letra":
        figura = letra_ji(lado_arte)
    else:
        fuente = _grabado(nombre)
        x0, y0, s = cfg["caja"]
        if nombre == "chimera-analisis":
            # La línea del suelo une las patas y el relleno las fundía en un bloque.
            fuente[842:, :] = 236
            fuente[828:842, :300] = 236
            fuente[828:842, 470:600] = 236
        figura = silueta(tinta(fuente[y0:y0 + s, x0:x0 + s], lado_arte))
    lienzo = np.zeros((S, S), np.float32)
    o = (S - lado_arte) // 2
    lienzo[o:o + lado_arte, o:o + lado_arte] = figura
    lienzo *= r < 0.8
    anillo_col = np.array(cfg["anillo"], np.float32) / 255
    color = color * (1 - lienzo[..., None]) + PERGAMINO * lienzo[..., None]
    color = color * (1 - aro[..., None]) + anillo_col * aro[..., None]
    alfa = np.maximum(disco, aro * (r < 0.99))
    rgba = np.dstack([np.clip(color, 0, 1), np.clip(alfa, 0, 1)])
    return Image.fromarray((rgba * 255 + 0.5).astype(np.uint8), "RGBA")


def _sello(nombre: str, lado: int, detalle: bool) -> Image.Image:
    cfg = SELLOS[nombre]
    x0, y0, s = cfg["caja"]
    recorte = _grabado(nombre)[y0:y0 + s, x0:x0 + s]

    S = lado
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
    c = (S - 1) / 2
    r = np.hypot(xx - c, yy - c) / (S / 2)            # 1 = borde del lienzo
    ang = np.arctan2(yy - c, xx - c)

    borde = 0.965
    disco = np.clip((borde - r) * S * 0.5, 0, 1)
    fondo = FONDO_CENTRO * (1 - r[..., None] ** 1.6) + FONDO_BORDE * r[..., None] ** 1.6
    color = fondo * disco[..., None]
    alfa = disco.copy()

    anillo_col = np.array(cfg["anillo"], np.float32) / 255
    if detalle:
        r_int, r_ext = 0.80, 0.93
        linea = lambda rr, g: np.clip(1 - np.abs(r - rr) * S / (2 * g), 0, 1)
        aro = np.maximum.reduce([linea(r_ext, 2.2), linea(r_int, 1.4), linea(0.955, 1.0)])
        # La greca se enrolla entre los dos anillos con un remapeo polar.
        banda_alto = int((r_ext - r_int) * S / 2) - 6
        reps = 36
        tira = greca(reps * 60, max(banda_alto, 8), reps, max(2, int(S / 256)))
        u = ((ang + math.pi) / (2 * math.pi) * tira.shape[1]).astype(np.float32)
        v = ((r - r_int) / (r_ext - r_int) * tira.shape[0] - 3).astype(np.float32)
        motivo = cv2.remap(tira, u, v, cv2.INTER_LINEAR, borderValue=0)
        motivo *= ((r > r_int) & (r < r_ext)).astype(np.float32)
        aro = np.maximum(aro, motivo * 0.9)
        interior = r_int - 0.04
    else:
        aro = np.clip(1 - np.abs(r - 0.88) * S / (2 * max(1.2, S * 0.035)), 0, 1)
        interior = 0.84

    # El grabado, dentro del círculo interior, en pergamino.
    lado_arte = int(S * interior)
    a = tinta(recorte, lado_arte)
    lienzo = np.zeros((S, S), np.float32)
    o = (S - lado_arte) // 2
    lienzo[o:o + lado_arte, o:o + lado_arte] = a
    lienzo *= np.clip((interior - 0.02 - r) * S * 0.25, 0, 1)
    tono = PERGAMINO * (1 - lienzo[..., None] * 0.25) + TINTA_OSCURA * (lienzo[..., None] * 0.25)
    color = color * (1 - lienzo[..., None]) + tono * lienzo[..., None]
    color = color * (1 - aro[..., None]) + anillo_col * aro[..., None]
    alfa = np.maximum(alfa, aro * (r < 0.99))

    rgba = np.dstack([np.clip(color, 0, 1), np.clip(alfa, 0, 1)])
    return Image.fromarray((rgba * 255 + 0.5).astype(np.uint8), "RGBA")


def main(nombres: list[str] | None = None) -> None:
    ICON.mkdir(exist_ok=True)
    if not nombres or "icono" in nombres:
        icono_quimera().save(ICONO_QUIMERA, optimize=True)
        print("icono quimera →", ICONO_QUIMERA.name)
    for nombre, cfg in SELLOS.items():
        if nombres and nombre not in nombres:
            continue
        grande = sello(nombre, 1024, detalle=True)
        grande.save(ICON / f"{nombre}.png", optimize=True)
        # 20 y 40: los del menú contextual y la barra con escalado al 125 % y 250 %.
        tamanos = [256, 128, 64, 48, 40, 32, 24, 20, 16]
        imagenes = [sello(nombre, t, detalle=t >= 256, chico=t <= 64) for t in tamanos]
        imagenes[0].save(ICON / cfg["ico"], sizes=[(t, t) for t in tamanos], append_images=imagenes[1:])
        print("sello", nombre, "→", cfg["ico"])


if __name__ == "__main__":
    import sys
    os.chdir(AQUI)
    desconocidos = [n for n in sys.argv[1:] if n not in SELLOS and n != "icono"]
    if desconocidos:
        raise SystemExit(f"No hay sello {', '.join(desconocidos)}. Hay: {', '.join(SELLOS)} (e «icono»)")
    main(sys.argv[1:])
