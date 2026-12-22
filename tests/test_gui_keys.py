from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from imgui_bundle import imgui

from wpsrt.gui import app
from wpsrt.tools.gallery import GalleryItem, Rating

Event = tuple[imgui.Key, bool]


class Harness:
    """Drives ``_handle_keys`` through real ImGui frames, without a window."""

    def __init__(self) -> None:
        self.io = imgui.get_io()
        items = [GalleryItem(Path(f"/r/SFW/{i}.jpg"), Rating.SFW, ()) for i in range(6)]
        self.state = app._State(items=items, selected=items[0], columns=2)

    def frame(self, *events: Event, draw: Callable[[], None] | None = None) -> None:
        for key, down in events:
            self.io.add_key_event(key, down)
        imgui.new_frame()
        app._handle_keys(self.state)
        if draw is not None:
            imgui.begin("test")
            draw()
            imgui.end()
        imgui.end_frame()

    def press(self, key: imgui.Key) -> None:
        self.frame((key, True))
        self.frame((key, False))

    def ctrl_x(self) -> None:
        self.frame((imgui.Key.mod_ctrl, True))
        self.frame((imgui.Key.x, True))
        self.frame((imgui.Key.x, False))
        self.frame((imgui.Key.mod_ctrl, False))


@pytest.fixture
def gui() -> Iterator[Harness]:
    context = imgui.create_context()
    io = imgui.get_io()
    io.display_size = imgui.ImVec2(800, 600)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    yield Harness()
    imgui.destroy_context(context)


def test_ctrl_x_arms_prefix(gui: Harness):
    gui.ctrl_x()

    assert gui.state.prefix_pending


def test_escape_cancels_prefix_and_navigation_resumes(gui: Harness):
    gui.ctrl_x()

    gui.press(imgui.Key.escape)
    gui.press(imgui.Key.j)

    assert not gui.state.prefix_pending
    assert gui.state.status == ""
    assert gui.state.selected.path.name == "2.jpg"


def test_non_handler_key_cancels_prefix(gui: Harness):
    gui.ctrl_x()

    gui.press(imgui.Key.enter)

    assert not gui.state.prefix_pending


def test_text_focus_cancels_prefix(gui: Harness):
    gui.ctrl_x()
    text = ""

    def field() -> None:
        nonlocal text
        imgui.set_keyboard_focus_here()
        _, text = imgui.input_text("##t", text)

    gui.frame(draw=field)
    gui.frame(draw=field)
    gui.frame(draw=field)

    assert not gui.state.prefix_pending
