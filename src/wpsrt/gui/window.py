"""Native window control that hello_imgui does not expose at runtime.

Talks to the GLFW library bundled with imgui_bundle through ctypes.
"""

from __future__ import annotations

import ctypes
import logging
from dataclasses import dataclass
from pathlib import Path

import imgui_bundle
from imgui_bundle import hello_imgui

logger = logging.getLogger(__name__)

GLFW_LIBRARY = "libglfw.so.3"
DONT_CARE = -1


class _VideoMode(ctypes.Structure):
    _fields_ = [
        ("width", ctypes.c_int),
        ("height", ctypes.c_int),
        ("red_bits", ctypes.c_int),
        ("green_bits", ctypes.c_int),
        ("blue_bits", ctypes.c_int),
        ("refresh_rate", ctypes.c_int),
    ]


@dataclass
class _Geometry:
    x: int
    y: int
    width: int
    height: int


class FullscreenWindow:
    """Toggles the main window between windowed and monitor-filling."""

    def __init__(self) -> None:
        self._lib: ctypes.CDLL | None = None
        self._saved: _Geometry | None = None

    def _glfw(self) -> ctypes.CDLL:
        if self._lib is not None:
            return self._lib

        lib = ctypes.CDLL(str(Path(imgui_bundle.__file__).parent / GLFW_LIBRARY))
        lib.glfwGetPrimaryMonitor.restype = ctypes.c_void_p
        lib.glfwGetWindowMonitor.restype = ctypes.c_void_p
        lib.glfwGetVideoMode.restype = ctypes.POINTER(_VideoMode)
        lib.glfwGetVideoMode.argtypes = [ctypes.c_void_p]
        lib.glfwGetWindowMonitor.argtypes = [ctypes.c_void_p]
        lib.glfwSetWindowMonitor.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            *[ctypes.c_int] * 5,
        ]
        self._lib = lib
        return lib

    def enter(self) -> None:
        """Fills the primary monitor; remembers the windowed geometry."""
        glfw = self._glfw()
        window = ctypes.c_void_p(hello_imgui.get_glfw_window_address())
        if glfw.glfwGetWindowMonitor(window):
            return

        x, y, w, h = (ctypes.c_int() for _ in range(4))
        glfw.glfwGetWindowPos(window, ctypes.byref(x), ctypes.byref(y))
        glfw.glfwGetWindowSize(window, ctypes.byref(w), ctypes.byref(h))
        self._saved = _Geometry(x.value, y.value, w.value, h.value)

        monitor = glfw.glfwGetPrimaryMonitor()
        mode = glfw.glfwGetVideoMode(monitor).contents
        glfw.glfwSetWindowMonitor(
            window, monitor, 0, 0, mode.width, mode.height, mode.refresh_rate
        )

    def leave(self) -> None:
        """Restores the geometry saved by :meth:`enter`."""
        glfw = self._glfw()
        window = ctypes.c_void_p(hello_imgui.get_glfw_window_address())
        if not glfw.glfwGetWindowMonitor(window) or self._saved is None:
            return

        saved = self._saved
        glfw.glfwSetWindowMonitor(
            window, None, saved.x, saved.y, saved.width, saved.height, DONT_CARE
        )
