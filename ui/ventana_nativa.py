"""
ventana_nativa.py — lo que Windows pide a una ventana sin marco para acoplarla.

Win+flecha, arrastrar a un borde, las esquinas y el selector de diseños de
Windows 11 sólo funcionan con una ventana que Windows ve como «redimensionable
con título»: estilos `WS_THICKFRAME | WS_CAPTION | WS_MAXIMIZEBOX`. Qt no los
pone a una ventana `FramelessWindowHint`. Aquí se añaden, y como con ellos
Windows dibujaría el marco y la barra de siempre, se contesta a
`WM_NCCALCSIZE` que el área de cliente es la ventana entera: el marco no se ve y
`VentanaSinMarco.qml` sigue pintando el suyo. Maximizada por Windows (Win+Arriba)
la ventana sale del monitor lo que mide el marco: se mete otra vez.

Va en el contexto de todas las ventanas como `ventanaNativa`; `VentanaSinMarco`
la llama una vez al hacerse visible. Fuera de Windows no hace nada.
"""
from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, Slot
from PySide6.QtGui import QGuiApplication

_WINDOWS = sys.platform == "win32"

_WM_NCCALCSIZE = 0x0083
_GWL_STYLE = -16
_WS_CAPTION = 0x00C00000
_WS_SYSMENU = 0x00080000
_WS_THICKFRAME = 0x00040000
_WS_MINIMIZEBOX = 0x00020000
_WS_MAXIMIZEBOX = 0x00010000
_SWP_FLAGS = 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020   # NOSIZE|NOMOVE|NOZORDER|NOACTIVATE|FRAMECHANGED
_SW_RESTORE = 9
_SM_CXSIZEFRAME, _SM_CYSIZEFRAME, _SM_CXPADDEDBORDER = 32, 33, 92


class _NcCalcSizeParams(ctypes.Structure):
    _fields_ = [("rgrc", wintypes.RECT * 3), ("lppos", ctypes.c_void_p)]


def _marco(hwnd: int) -> tuple[int, int]:
    """Lo que mide el marco invisible de Windows (ancho, alto) a la escala de esa ventana."""
    user32 = ctypes.windll.user32
    try:
        dpi = user32.GetDpiForWindow(wintypes.HWND(hwnd)) or 96
        medida = lambda indice: user32.GetSystemMetricsForDpi(indice, dpi)
    except (AttributeError, OSError):
        medida = user32.GetSystemMetrics
    relleno = medida(_SM_CXPADDEDBORDER)
    return medida(_SM_CXSIZEFRAME) + relleno, medida(_SM_CYSIZEFRAME) + relleno


class _Filtro(QAbstractNativeEventFilter):
    def __init__(self) -> None:
        super().__init__()
        self.ventanas: set[int] = set()

    def nativeEventFilter(self, tipo, mensaje):
        # Barato: se llama con TODOS los mensajes de Windows de la aplicación.
        if not self.ventanas:
            return False, 0
        try:
            msg = wintypes.MSG.from_address(int(mensaje))
        except (TypeError, ValueError):
            return False, 0
        if msg.message != _WM_NCCALCSIZE or msg.hWnd not in self.ventanas:
            return False, 0
        if msg.wParam and ctypes.windll.user32.IsZoomed(wintypes.HWND(msg.hWnd)):
            ancho, alto = _marco(msg.hWnd)
            r = ctypes.cast(msg.lParam, ctypes.POINTER(_NcCalcSizeParams)).contents.rgrc[0]
            r.left += ancho
            r.top += alto
            r.right -= ancho
            r.bottom -= alto
        return True, 0


class VentanaNativa(QObject):
    def __init__(self) -> None:
        super().__init__()
        self._filtro = _Filtro()
        self._puesto = False

    @Slot(QObject)
    def preparar(self, ventana) -> None:
        """Da a la ventana los estilos con los que Windows la acopla."""
        if not _WINDOWS or ventana is None:
            return
        app = QGuiApplication.instance()
        if app is None:
            return
        if not self._puesto:
            app.installNativeEventFilter(self._filtro)
            self._puesto = True
        hwnd = int(ventana.winId())
        if not hwnd:
            return
        user32 = ctypes.windll.user32
        get = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
        poner = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
        get.restype = ctypes.c_ssize_t
        poner.restype = ctypes.c_ssize_t
        poner.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
        estilo = get(wintypes.HWND(hwnd), _GWL_STYLE)
        self._filtro.ventanas.add(hwnd)
        # Idempotente: se repite si Qt rehace los estilos al cambiar las banderas.
        poner(wintypes.HWND(hwnd), _GWL_STYLE,
              estilo | _WS_CAPTION | _WS_SYSMENU | _WS_THICKFRAME | _WS_MINIMIZEBOX | _WS_MAXIMIZEBOX)
        # Que Windows relea el marco ya con el área de cliente entera.
        user32.SetWindowPos(wintypes.HWND(hwnd), None, 0, 0, 0, 0, _SWP_FLAGS)

    @Slot(QObject, int, int, int, int)
    def geometria(self, ventana, x: int, y: int, ancho: int, alto: int) -> None:
        """Posición y tamaño de UNA vez. Desde QML eran cuatro cambios (x, y, ancho y alto), y
        con cada ancho y cada alto la ventana entera se volvía a maquetar. En todas partes."""
        if ventana is not None:
            ventana.setGeometry(x, y, ancho, alto)

    @Slot(QObject, result=bool)
    def desminimizar(self, ventana) -> bool:
        """Sacarla de la barra de tareas como estaba: maximizada por Windows (Win+↑, acoplada
        arriba) vuelve maximizada; `showNormal()` la dejaba en su tamaño normal."""
        if not _WINDOWS or ventana is None:
            return False
        hwnd = int(ventana.winId())
        if not hwnd:
            return False
        ctypes.windll.user32.ShowWindow(wintypes.HWND(hwnd), _SW_RESTORE)
        return True


_UNICA: list[VentanaNativa] = []


def ventana_nativa() -> VentanaNativa:
    """Una para todo el proceso (el contexto de QML no se queda con la referencia)."""
    if not _UNICA:
        _UNICA.append(VentanaNativa())
    return _UNICA[0]
