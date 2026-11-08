"""
portadas.py — la lámina fija de cada app en el launcher.

CODE conserva el bucle animado de `portada.py`; ANÁLISIS, DB, R y TERMINAL llevan cada
una su grabado, con el mismo tratamiento (tinta sepia sobre pergamino que se
funde con el fondo) pero sin vídeo: una imagen quieta no gasta nada.

Fuentes (Rijksmuseum, CC0), en fuentes/:
  · quimera_1780.jpg — «Chimaera», RP-P-2018-3844, ca. 1777-1784 → ANÁLISIS
  · pegaso_1512.jpg  — «Pegasus», Jacopo de' Barbari, RP-P-OB-1870 → DB
  · pegaso_1677.jpg  — «Bellerophon op Pegasus», Charles de La Haye según
                       Pietro da Cortona, RP-P-H-OB-207.731 → R
  · belerofonte_1641.jpg — Belerofonte mata a la Quimera, según Rubens → TERMINAL

    python packaging/identidad/portadas.py [--vista]
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

AQUI = Path(__file__).resolve().parent
ICON = AQUI.parents[1] / "icon"

#: Mismo alto que la portada animada; el ancho, el de cada grabado (el launcher
#: lo lee de la imagen).
H = 704

PAPEL = np.array([196, 180, 146], np.float32) / 255
PAPEL_QUEMADO = np.array([120, 92, 60], np.float32) / 255
SEPIA = np.array([42, 29, 19], np.float32) / 255

#: rol → (fuente, recorte x0, y0, x1, y1 en la fuente). El papel se funde en un
#: óvalo DENTRO del recorte: ningún borde recto queda a la vista.
LAMINAS = {
    "analysis": ("quimera_1780.jpg", (40, 0, 2300, 1640)),
    "db": ("pegaso_1512.jpg", (0, 0, 2400, 1560)),
    "r": ("pegaso_1677.jpg", (380, 300, 2040, 1400)),
    "terminal": ("belerofonte_1641.jpg", (230, 230, 1780, 1780)),
}


def lamina(fuente: str, caja) -> tuple[np.ndarray, np.ndarray]:
    gris = cv2.imread(str(AQUI / "fuentes" / fuente), cv2.IMREAD_GRAYSCALE).astype(np.float32)
    x0, y0, x1, y1 = caja
    recorte = gris[y0:y1, x0:x1]
    W = tw = int(round((x1 - x0) * H / (y1 - y0)))
    th = H
    g = cv2.resize(recorte, (tw, th), interpolation=cv2.INTER_AREA)
    # El papel de cada fuente es de otro tono: la tinta se mide contra el suyo.
    fondo = float(np.percentile(g, 92))
    tinta = np.clip((fondo - 12 - g) / 150.0, 0, 1) ** 0.9

    papel_hay = np.zeros((H, W), np.float32)
    cv2.ellipse(papel_hay, (W // 2, H // 2), (int(W * 0.43), int(H * 0.41)), 0, 0, 360, 1.0, -1)
    papel_hay = cv2.GaussianBlur(papel_hay, (0, 0), H * 0.08)
    papel_hay = np.clip((papel_hay - 0.04) * 1.5, 0, 1)
    rng = np.random.default_rng(7)
    fibra = cv2.GaussianBlur(rng.normal(0, 1, (H, W)).astype(np.float32), (0, 0), 2.0)
    manchas = cv2.GaussianBlur(rng.normal(0, 1, (H, W)).astype(np.float32), (0, 0), 40)
    textura = 1 + 0.02 * fibra / (fibra.std() + 1e-6) + 0.05 * manchas / (manchas.std() + 1e-6)

    papel = PAPEL * textura[..., None]
    tostado = np.clip(1 - papel_hay, 0, 1) ** 0.8
    papel = papel * (1 - tostado[..., None] * 0.55) + PAPEL_QUEMADO * (tostado[..., None] * 0.55)
    color = (papel * (1 - tinta[..., None]) + SEPIA * tinta[..., None]) * 0.93
    a = np.clip(papel_hay ** 1.2, 0, 1)
    return np.clip(color, 0, 1), a


def main():
    vistas = []
    for rol, (fuente, caja) in LAMINAS.items():
        rgb, a = lamina(fuente, caja)
        if "--vista" in sys.argv:
            fondo = np.array([0x0B, 0x0A, 0x08], np.float32) / 255
            vistas.append(((rgb * a[..., None] + fondo * (1 - a[..., None]))[..., ::-1] * 255).astype(np.uint8))
            continue
        destino = ICON / f"chimera-portada-{rol}.png"
        Image.fromarray((np.dstack([rgb, a]) * 255 + 0.5).clip(0, 255).astype(np.uint8), "RGBA") \
            .save(destino, optimize=True)
        print(rol, "→", destino)
    if vistas:
        cv2.imwrite(str(AQUI / "_vista_portadas.png"), np.hstack(vistas))


if __name__ == "__main__":
    os.chdir(AQUI)
    main()
