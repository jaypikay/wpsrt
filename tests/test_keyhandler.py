from __future__ import annotations

from pathlib import Path

from imgui_bundle import imgui

from wpsrt.gui.keys import key_name
from wpsrt.tools.keyhandler import run_handler


def _script(directory: Path, body: str, mode: int = 0o755) -> Path:
    path = directory / "key-handler"
    path.write_text(f"#!/bin/sh\n{body}\n")
    path.chmod(mode)
    return path


def test_run_handler_passes_key_and_files(temp_dir: Path):
    out = temp_dir / "out.txt"
    handler = _script(temp_dir, f'echo "$1" > {out}; cat >> {out}; echo ok')

    result = run_handler("w", [Path("/a b.jpg"), Path("/c.png")], handler)

    assert result.ok
    assert out.read_text() == "w\n/a b.jpg\n/c.png\n"


def test_run_handler_reports_nonzero_exit(temp_dir: Path):
    handler = _script(temp_dir, "echo bad; exit 3")

    result = run_handler("x", [Path("/a.jpg")], handler)

    assert not result.ok
    assert "3" in result.message
    assert "bad" in result.message


def test_run_handler_missing_or_not_executable(temp_dir: Path):
    missing = temp_dir / "nope"
    plain = _script(temp_dir, "true", mode=0o644)

    assert not run_handler("w", [], missing).ok
    assert not run_handler("w", [], plain).ok


def test_key_name_follows_sxiv_naming():
    assert key_name(imgui.Key.a, ctrl=False, shift=False) == "a"
    assert key_name(imgui.Key.a, ctrl=False, shift=True) == "A"
    assert key_name(imgui.Key.c, ctrl=True, shift=False) == "C-c"
    assert key_name(imgui.Key._5, ctrl=False, shift=False) == "5"
    assert key_name(imgui.Key.escape, ctrl=False, shift=False) is None


def _items() -> list:
    from wpsrt.tools.gallery import GalleryItem, Rating

    return [GalleryItem(Path(f"/r/SFW/{n}.jpg"), Rating.SFW, ()) for n in "abc"]


def test_handler_files_prefers_marks_in_gallery_order():
    from wpsrt.gui import app

    items = _items()
    state = app._State(items=items, selected=items[0])
    state.marks = {items[2].path, items[1].path}

    assert app._handler_files(state) == [items[1].path, items[2].path]


def test_handler_files_falls_back_to_selection():
    from wpsrt.gui import app

    items = _items()

    assert app._handler_files(app._State(items=items, selected=items[1])) == [
        items[1].path
    ]
    assert app._handler_files(app._State(items=items)) == []


def test_ensure_selection_picks_first_item_of_view():
    from wpsrt.gui import app

    items = _items()
    state = app._State(items=items)

    app._ensure_selection(state)

    assert state.selected is items[0]
    assert app._status_line(state).startswith("1/3")


def test_ensure_selection_keeps_valid_selection():
    from wpsrt.gui import app

    items = _items()
    state = app._State(items=items, selected=items[1])

    app._ensure_selection(state)

    assert state.selected is items[1]


def test_empty_view_shows_dashes():
    from wpsrt.gui import app

    state = app._State()

    app._ensure_selection(state)

    assert state.selected is None
    assert app._status_line(state) == "-/-"
