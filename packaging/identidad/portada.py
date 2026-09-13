"""
portada.py — el bucle de 8 s de la portada del launcher.

Fuente: «Bellerofonte mata a la Quimera», Theodoor van Thulden según Rubens
(Pompa Introitus Ferdinandi, 1639-1641), Rijksmuseum RP-P-OB-70.279, CC0; en
fuentes/belerofonte_1641.jpg.

El grabado queda en positivo —tinta sepia sobre pergamino envejecido— y el
papel se desvanece hacia el fondo oscuro de la ventana, como una lámina bajo
una luz de vela. Se le da vida sin redibujarlo: la quimera exhala brasas, la
luz vacila y pasa despacio, flota polvo dorado y la lámina respira con un zoom
mínimo. Todo es periódico en T: el bucle cierra exacto. (En negativo, con
trazo claro sobre oscuro, las sombras se invertían y parecía una radiografía.)

Salida: vídeo 1280x704 = [color premultiplicado | alfa en gris], rango
completo (lo pinta ui/qml/shaders/alpha_video.frag) y un PNG fijo de reserva.

    python packaging/identidad/portada.py [--vista]
"""
from __future__ import annotations

import math
import os
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

AQUI = Path(__file__).resolve().parent
ICON = AQUI.parents[1] / "icon"
FUENTE = AQUI / "fuentes" / "belerofonte_1641.jpg"

W, H, FPS, T = 640, 704, 24, 8.0
N = int(FPS * T)
rng = np.random.default_rng(1641)

try:
    import imageio_ffmpeg
    FF = imageio_ffmpeg.get_ffmpeg_exe()
except ImportError:                                   # o un ffmpeg en el PATH
    FF = "ffmpeg"

PAPEL = np.array([196, 180, 146], np.float32) / 255
PAPEL_QUEMADO = np.array([120, 92, 60], np.float32) / 255
SEPIA = np.array([42, 29, 19], np.float32) / 255
BRONCE = np.array([205, 168, 104], np.float32) / 255
BRASA = np.array([255, 128, 52], np.float32) / 255
FUEGO = np.array([255, 196, 96], np.float32) / 255

# ── el grabado como tinta ────────────────────────────────────────────────────
CAJA = (170, 250, 1780, 1990)                         # x0, y0, x1, y1 en la fuente
gris = cv2.imread(str(FUENTE), cv2.IMREAD_GRAYSCALE).astype(np.float32)
x0, y0, x1, y1 = CAJA
recorte = gris[y0:y1, x0:x1]
escala = min(W / (x1 - x0), H / (y1 - y0)) * 0.98
tw, th = int((x1 - x0) * escala), int((y1 - y0) * escala)
g = cv2.resize(recorte, (tw, th), interpolation=cv2.INTER_AREA)
tinta = np.clip((200 - g) / 150.0, 0, 1) ** 0.9

# Sólo las figuras: el paisaje, el cielo y el marco se funden. Elipses a mano
# sobre las coordenadas del grabado original.
mascara = np.zeros((y1 - y0, x1 - x0), np.float32)


def elipse(cx, cy, rx, ry, ang=0):
    cv2.ellipse(mascara, (int(cx - x0), int(cy - y0)), (int(rx), int(ry)), ang, 0, 360, 1.0, -1)


# Un óvalo que abarca las figuras: con elipses sueltas el borde del papel
# salía abollado.
elipse(975, 1110, 700, 800, -4)
mascara = cv2.GaussianBlur(mascara, (0, 0), 120)
mascara = cv2.resize(np.clip((mascara - 0.08) * 1.6, 0, 1), (tw, th), interpolation=cv2.INTER_AREA)


def a_lienzo(img):
    out = np.zeros((H, W) + img.shape[2:], np.float32)
    ox, oy = (W - tw) // 2, (H - th) // 2
    out[oy:oy + th, ox:ox + tw] = img
    return out


TINTA = a_lienzo(tinta)
LAMINA = a_lienzo(mascara)                            # dónde hay papel (y cuánto)
# Textura de fibra en el papel: ruido suave, fijo en todos los fotogramas.
_fibra = cv2.GaussianBlur(np.random.default_rng(7).normal(0, 1, (H, W)).astype(np.float32), (0, 0), 2.0)
_manchas = cv2.GaussianBlur(np.random.default_rng(8).normal(0, 1, (H, W)).astype(np.float32), (0, 0), 40)
FIBRA = 1 + 0.02 * _fibra / (_fibra.std() + 1e-6) + 0.05 * _manchas / (_manchas.std() + 1e-6)


def src_a_lienzo(x, y):
    ox, oy = (W - tw) // 2, (H - th) // 2
    return (x - x0) * escala + ox, (y - y0) * escala + oy


BOCA = src_a_lienzo(1375, 1120)                       # la boca abierta del león
yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)


def bump(p, centro, ancho):
    d = (p - centro + 0.5) % 1.0 - 0.5
    return math.exp(-(d / ancho) ** 2)


def respira(p):
    """Zoom mínimo y deriva: la plancha «respira» dos veces por vuelta."""
    s = 1 + 0.006 * math.sin(2 * math.pi * 2 * p)
    tx, ty = 2.5 * math.sin(2 * math.pi * p), 1.8 * math.cos(2 * math.pi * p)
    cx, cy = W / 2, H / 2
    return np.float32([[s, 0, cx - s * cx + tx], [0, s, cy - s * cy + ty]])


def brillo(p):
    """Una franja de luz diagonal cruza el grabado una vez por vuelta."""
    q = (p - 0.15) % 1.0
    if q > 0.55:
        return np.zeros((H, W), np.float32)
    pos = -0.25 + q / 0.55 * 1.5                      # de fuera a fuera
    d = (xx / W * 0.75 + yy / H * 0.55) - pos * 1.3
    return np.exp(-(d / 0.07) ** 2).astype(np.float32)


brasas = [dict(fase=rng.uniform(0, 1), vel=int(rng.choice([1, 2, 2, 3])), dx=rng.uniform(-0.95, -0.25),
               dy=rng.uniform(-1.0, -0.55), largo=rng.uniform(90, 230), tam=rng.uniform(1.2, 3.2),
               ondula=rng.uniform(4, 14), k=int(rng.integers(1, 4)))
          for _ in range(46)]
polvo = [dict(x=rng.uniform(0, W), y=rng.uniform(0, H), vel=int(rng.choice([1, 1, 2])), tam=rng.uniform(0.8, 1.8),
              fase=rng.uniform(0, 1), deriva=rng.uniform(10, 30))
         for _ in range(60)]


def parpadeo(p):
    """El aliento de la quimera: frecuencias enteras (bucle exacto) y un golpe."""
    return 0.55 + 0.22 * math.sin(2 * math.pi * 3 * p) + 0.10 * math.sin(2 * math.pi * 7 * p + 1.3) \
        + 0.45 * bump(p, 0.62, 0.05)


def halo_boca(p):
    bx, by = BOCA
    r = np.hypot(xx - bx, yy - by)
    return (np.exp(-(r / 34) ** 2) * 0.75 + np.exp(-(r / 95) ** 2) * 0.30) * parpadeo(p)


def capa_fuego(p):
    lienzo = np.zeros((H, W, 4), np.float32)
    bx, by = BOCA
    for b in brasas:
        edad = (b["fase"] + b["vel"] * p) % 1.0
        x = bx + b["dx"] * b["largo"] * edad + b["ondula"] * math.sin(2 * math.pi * (b["k"] * p + b["fase"]))
        y = by + b["dy"] * b["largo"] * edad
        vida = math.sin(math.pi * edad) ** 1.5
        col = FUEGO * (1 - edad) + BRASA * edad
        cv2.circle(lienzo, (int(x * 4), int(y * 4)), max(1, int(b["tam"] * (1 - 0.5 * edad) * 4)),
                   tuple(float(c) for c in (*(col * vida), vida)), -1, cv2.LINE_AA, shift=2)
    for m in polvo:
        # Deriva en un lazo cerrado: al final de la vuelta cada mota está donde empezó.
        ang = 2 * math.pi * (m["vel"] * p + m["fase"])
        yv = m["y"] + m["deriva"] * 1.6 * math.sin(ang)
        xv = m["x"] + m["deriva"] * math.cos(ang)
        tw_ = 0.3 + 0.7 * math.sin(math.pi * (2 * p + m["fase"])) ** 2
        cv2.circle(lienzo, (int(xv * 4), int(yv * 4)), max(1, int(m["tam"] * 4)),
                   tuple(float(c) for c in (*(BRONCE * tw_ * 0.8), tw_ * 0.6)), -1, cv2.LINE_AA, shift=2)
    glow = cv2.GaussianBlur(lienzo, (0, 0), 3.0) * 1.4
    salida = lienzo + glow
    salida[..., 3] = np.clip(salida[..., 3], 0, 1)
    return salida


borde = np.clip(np.minimum.reduce([xx, W - 1 - xx, yy, H - 1 - yy]) / 50.0, 0, 1)


def fotograma(i):
    p = i / N
    M = respira(p)
    tinta_t = cv2.warpAffine(TINTA, M, (W, H), flags=cv2.INTER_LINEAR)
    lamina = cv2.warpAffine(LAMINA, M, (W, H), flags=cv2.INTER_LINEAR)
    # Luz de vela: toda la lámina vacila un poco, y una franja cálida la cruza.
    vela = 0.93 + 0.04 * math.sin(2 * math.pi * 2 * p + 0.4) + 0.02 * math.sin(2 * math.pi * 5 * p)
    luz = brillo(p) * 0.10
    papel = PAPEL * FIBRA[..., None]
    # El borde del papel se oscurece y tuesta antes de desaparecer.
    tostado = np.clip(1 - lamina, 0, 1) ** 0.8
    papel = papel * (1 - tostado[..., None] * 0.55) + PAPEL_QUEMADO * (tostado[..., None] * 0.55)
    color = papel * (1 - tinta_t[..., None]) + SEPIA * tinta_t[..., None]
    color = color * (vela + luz[..., None])
    h = halo_boca(p)
    color = color * (1 - h[..., None] * 0.20) + BRASA * (h[..., None] * 0.45)
    a = np.clip(lamina ** 1.2, 0, 1)
    rgb = np.clip(color, 0, 1) * a[..., None]
    f = capa_fuego(p)
    rgb = rgb * (1 - f[..., 3:4] * 0.5) + f[..., :3]
    a = np.clip(a + f[..., 3] * (1 - a), 0, 1)
    rgb *= borde[..., None]
    a *= borde
    rgb = np.minimum(np.clip(rgb, 0, 1), a[..., None])
    return rgb, a


def main():
    if "--vista" in sys.argv:
        fondo = np.zeros((H, W, 3), np.float32)
        fondo[:] = np.array([0x16, 0x11, 0x0D]) / 255
        piezas = []
        for i in (0, 40, 80, 120, 150):
            rgb, a = fotograma(i)
            piezas.append(cv2.resize(((rgb + fondo * (1 - a[..., None]))[..., ::-1] * 255).astype(np.uint8), (400, 440)))
        cv2.imwrite(str(AQUI / "_vista_portada.png"), np.hstack(piezas))
        return
    rgb, a = fotograma(0)
    Image.fromarray((np.dstack([np.where(a[..., None] > 0, rgb / np.maximum(a[..., None], 1e-4), 0), a]) * 255)
                    .clip(0, 255).astype(np.uint8), "RGBA").save(ICON / "chimera-portada.png", optimize=True)
    destino = ICON / "chimera-portada.mp4"
    ff = subprocess.Popen([FF, "-hide_banner", "-loglevel", "error", "-y",
                           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W * 2}x{H}", "-r", str(FPS), "-i", "-",
                           # Rango completo y etiquetado: en rango limitado Qt lee
                           # el alfa a 235/255 y todo sale un 8 % transparente.
                           "-vf", "scale=out_range=full:out_color_matrix=bt709",
                           "-c:v", "libx264", "-preset", "slow", "-crf", "21", "-tune", "grain", "-pix_fmt", "yuv420p",
                           "-color_range", "pc", "-colorspace", "bt709",
                           "-g", "48", "-keyint_min", "48", "-sc_threshold", "0", "-movflags", "+faststart",
                           "-an", str(destino)], stdin=subprocess.PIPE)
    for i in range(N):
        rgb, a = fotograma(i)
        empaquetado = np.hstack([rgb, np.repeat(a[..., None], 3, axis=2)])
        ff.stdin.write((empaquetado * 255 + 0.5).astype(np.uint8).tobytes())
    ff.stdin.close()
    ff.wait()
    print("portada →", destino)


if __name__ == "__main__":
    os.chdir(AQUI)
    main()
