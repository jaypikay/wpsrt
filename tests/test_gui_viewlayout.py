from __future__ import annotations

import pytest
from imgui_bundle import imgui

from wpsrt.gui.viewlayout import (
    ANCHOR_KEYS,
    ViewMode,
    anchor_pan,
    clamp_pan,
    next_mode,
    place,
    scaled_size,
    tile_origins,
)

SCREEN = (1000.0, 500.0)
BIG = (3000.0, 2000.0)


def test_actual_size_ignores_screen() -> None:
    assert scaled_size(BIG, SCREEN, ViewMode.ACTUAL, 1.0) == BIG


def test_fit_scales_down_without_stretching() -> None:
    assert scaled_size(BIG, SCREEN, ViewMode.FIT, 1.0) == (750, 500)
    assert scaled_size((200, 100), SCREEN, ViewMode.FIT, 1.0) == (200, 100)


def test_window_mode_fills_window() -> None:
    assert scaled_size((200, 100), SCREEN, ViewMode.WINDOW, 1.0) == (1000, 500)


def test_zoom_multiplies_actual_size() -> None:
    assert scaled_size((200, 100), SCREEN, ViewMode.ACTUAL, 2.0) == (400, 200)


def test_place_centers_then_pans() -> None:
    assert place((200, 100), SCREEN, (0, 0)) == (400, 200)
    assert place((200, 100), SCREEN, (10, -20)) == (410, 180)


def test_pan_ignored_when_image_fits() -> None:
    assert clamp_pan((200, 100), SCREEN, (50, 50)) == (0, 0)


def test_pan_stops_at_image_edge() -> None:
    assert clamp_pan(BIG, SCREEN, (9999, -9999)) == (1000, -750)


@pytest.mark.parametrize(
    ("key", "x", "y"),
    [
        (imgui.Key.q, 0, 0),
        (imgui.Key.w, -1000, 0),
        (imgui.Key.e, -2000, 0),
        (imgui.Key.a, 0, -750),
        (imgui.Key.s, -1000, -750),
        (imgui.Key.d, -2000, -750),
        (imgui.Key.y, 0, -1500),
        (imgui.Key.x, -1000, -1500),
        (imgui.Key.c, -2000, -1500),
    ],
)
def test_anchor_places_image_at_screen_edge(key: imgui.Key, x: float, y: float) -> None:
    pan = anchor_pan(BIG, SCREEN, ANCHOR_KEYS[key])
    assert place(BIG, SCREEN, pan) == (x, y)


def test_anchor_on_fitting_image_keeps_center() -> None:
    assert anchor_pan((200, 100), SCREEN, ANCHOR_KEYS[imgui.Key.q]) == (0, 0)


def test_f_goes_actual_then_toggles_fit() -> None:
    assert next_mode(ViewMode.WINDOW) is ViewMode.ACTUAL
    assert next_mode(ViewMode.ACTUAL) is ViewMode.FIT
    assert next_mode(ViewMode.FIT) is ViewMode.ACTUAL
    assert next_mode(ViewMode.TILE) is ViewMode.FIT


def test_tiles_cover_screen_aligned_to_origin() -> None:
    tiles = list(tile_origins((10, 20), (400, 300), SCREEN))
    assert (10, 20) in tiles
    assert min(x for x, _ in tiles) <= 0 and max(x for x, _ in tiles) + 400 >= 1000
    assert min(y for _, y in tiles) <= 0 and max(y for _, y in tiles) + 300 >= 500


def test_tiles_are_capped() -> None:
    assert len(list(tile_origins((0, 0), (1, 1), (5000, 5000)))) == 4096
