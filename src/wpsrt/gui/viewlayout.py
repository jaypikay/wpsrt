"""Image placement for the viewer."""

from __future__ import annotations

import enum
import math
from collections.abc import Iterator
from dataclasses import dataclass

from imgui_bundle import imgui


class ViewMode(enum.Enum):
    WINDOW = enum.auto()
    """Fit into the window, status bar visible."""
    ACTUAL = enum.auto()
    """Fullscreen at actual size, centered; may exceed the screen."""
    FIT = enum.auto()
    """Fullscreen, scaled down to fit without stretching."""
    TILE = enum.auto()
    """Fullscreen, image repeated over the screen."""


@dataclass(frozen=True)
class Anchor:
    """Fractions of the overflow kept before the image: 0 start, 1 end."""

    x: float
    y: float


ANCHOR_START = 0.0
ANCHOR_CENTER = 0.5
ANCHOR_END = 1.0
MAX_TILES = 4096

# Keys sit on a 3x3 block: q w e / a s d / y x c -> NW N NE / W . E / SW S SE.
ANCHOR_KEYS: dict[imgui.Key, Anchor] = {
    imgui.Key.q: Anchor(ANCHOR_START, ANCHOR_START),
    imgui.Key.w: Anchor(ANCHOR_CENTER, ANCHOR_START),
    imgui.Key.e: Anchor(ANCHOR_END, ANCHOR_START),
    imgui.Key.a: Anchor(ANCHOR_START, ANCHOR_CENTER),
    imgui.Key.s: Anchor(ANCHOR_CENTER, ANCHOR_CENTER),
    imgui.Key.d: Anchor(ANCHOR_END, ANCHOR_CENTER),
    imgui.Key.y: Anchor(ANCHOR_START, ANCHOR_END),
    imgui.Key.x: Anchor(ANCHOR_CENTER, ANCHOR_END),
    imgui.Key.c: Anchor(ANCHOR_END, ANCHOR_END),
}


def next_mode(mode: ViewMode) -> ViewMode:
    """Mode after pressing ``f``: fit, or back to actual size from fit."""
    if mode is ViewMode.WINDOW or mode is ViewMode.FIT:
        return ViewMode.ACTUAL
    return ViewMode.FIT


def scaled_size(
    image: tuple[float, float],
    avail: tuple[float, float],
    mode: ViewMode,
    zoom: float,
) -> tuple[float, float]:
    """Displayed image size; ``zoom`` multiplies the mode's base scale."""
    width, height = image
    fit = min(avail[0] / max(width, 1.0), avail[1] / max(height, 1.0))
    if mode is ViewMode.WINDOW:
        scale = fit
    elif mode is ViewMode.FIT:
        scale = min(fit, 1.0) * zoom
    else:
        scale = zoom
    return width * scale, height * scale


def clamp_pan(
    size: tuple[float, float],
    avail: tuple[float, float],
    pan: tuple[float, float],
) -> tuple[float, float]:
    """Limits the offset from center so the image never leaves the screen.

    An axis that fits has no pan.
    """
    return (
        _clamp_axis(size[0], avail[0], pan[0]),
        _clamp_axis(size[1], avail[1], pan[1]),
    )


def anchor_pan(
    size: tuple[float, float],
    avail: tuple[float, float],
    anchor: Anchor,
) -> tuple[float, float]:
    """Pan that puts the image's matching edges/corner on the screen's."""
    return (
        _anchor_axis(size[0], avail[0], anchor.x),
        _anchor_axis(size[1], avail[1], anchor.y),
    )


def place(
    size: tuple[float, float],
    avail: tuple[float, float],
    pan: tuple[float, float],
) -> tuple[float, float]:
    """Top-left of an image of ``size`` centered in the area, then panned."""
    return (
        (avail[0] - size[0]) / 2 + pan[0],
        (avail[1] - size[1]) / 2 + pan[1],
    )


def tile_origins(
    origin: tuple[float, float],
    size: tuple[float, float],
    avail: tuple[float, float],
) -> Iterator[tuple[float, float]]:
    """Top-lefts of the tiles covering the area, aligned to ``origin``."""
    width, height = size
    if width < 1 or height < 1:
        return

    start_x = origin[0] % width - width
    start_y = origin[1] % height - height
    columns = math.ceil((avail[0] - start_x) / width)
    rows = math.ceil((avail[1] - start_y) / height)
    for index in range(min(columns * rows, MAX_TILES)):
        row, column = divmod(index, columns)
        yield start_x + column * width, start_y + row * height


def _clamp_axis(size: float, avail: float, pan: float) -> float:
    limit = max(size - avail, 0.0) / 2
    return max(-limit, min(limit, pan))


def _anchor_axis(size: float, avail: float, fraction: float) -> float:
    if size <= avail:
        return 0.0
    return (avail - size) * (fraction - ANCHOR_CENTER)
