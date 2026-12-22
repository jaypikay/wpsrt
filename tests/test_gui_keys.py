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
    io.set_ini_filename(None)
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


def test_enter_opens_viewer_on_selection(gui: Harness):
    gui.press(imgui.Key.enter)

    assert gui.state.viewing
    assert gui.state.selected.path.name == "0.jpg"


def test_space_and_backspace_step_through_images_in_viewer(gui: Harness):
    gui.press(imgui.Key.enter)

    gui.press(imgui.Key.space)
    gui.press(imgui.Key.space)
    assert gui.state.selected.path.name == "2.jpg"

    gui.press(imgui.Key.backspace)
    assert gui.state.selected.path.name == "1.jpg"
    assert gui.state.viewing


def test_viewer_stops_at_both_ends(gui: Harness):
    gui.press(imgui.Key.enter)

    gui.press(imgui.Key.backspace)
    assert gui.state.selected.path.name == "0.jpg"

    for _ in range(10):
        gui.press(imgui.Key.space)
    assert gui.state.selected.path.name == "5.jpg"


def test_escape_closes_viewer_and_keeps_selection(gui: Harness):
    gui.press(imgui.Key.enter)
    gui.press(imgui.Key.space)

    gui.press(imgui.Key.escape)

    assert not gui.state.viewing
    assert gui.state.selected.path.name == "1.jpg"


def test_escape_cancels_prefix_before_closing_viewer(gui: Harness):
    gui.press(imgui.Key.enter)
    gui.ctrl_x()

    gui.press(imgui.Key.escape)

    assert not gui.state.prefix_pending
    assert gui.state.viewing


def test_space_does_nothing_in_grid(gui: Harness):
    gui.press(imgui.Key.space)

    assert gui.state.selected.path.name == "0.jpg"
    assert not gui.state.viewing


def test_enter_closes_viewer(gui: Harness):
    gui.press(imgui.Key.enter)
    gui.press(imgui.Key.space)

    gui.press(imgui.Key.enter)

    assert not gui.state.viewing
    assert gui.state.selected.path.name == "1.jpg"


def test_q_requests_quit_in_gallery(gui: Harness):
    gui.press(imgui.Key.q)

    assert gui.state.quit_requested


def test_q_does_not_quit_in_viewer(gui: Harness):
    gui.press(imgui.Key.enter)

    gui.press(imgui.Key.q)

    assert not gui.state.quit_requested


def test_t_opens_add_tag_dialog(gui: Harness):
    gui.press(imgui.Key.t)

    assert gui.state.dialog is app.Dialog.ADD_TAG


def test_u_opens_remove_tag_dialog(gui: Harness):
    gui.press(imgui.Key.u)

    assert gui.state.dialog is app.Dialog.REMOVE_TAG


def test_dialog_blocks_navigation_and_quit(gui: Harness):
    gui.press(imgui.Key.t)

    gui.press(imgui.Key.j)
    gui.press(imgui.Key.q)

    assert gui.state.selected.path.name == "0.jpg"
    assert not gui.state.quit_requested


def test_shift_u_unmarks_all(gui: Harness):
    gui.state.marks = {Path("/r/SFW/1.jpg")}

    gui.frame((imgui.Key.mod_shift, True))
    gui.press(imgui.Key.u)
    gui.frame((imgui.Key.mod_shift, False))

    assert not gui.state.marks
    assert gui.state.dialog is app.Dialog.NONE


def test_t_without_selection_does_nothing(gui: Harness):
    gui.state.selected = None

    gui.press(imgui.Key.t)

    assert gui.state.dialog is app.Dialog.NONE


def _draw_dialog_frames(gui: Harness, count: int = 3, *events: Event) -> None:
    for index in range(count):
        gui.frame(
            *(events if index == 0 else ()),
            draw=lambda: app._draw_dialog(gui.state),
        )


@pytest.mark.parametrize("key", [imgui.Key.t, imgui.Key.u])
def test_dialogs_draw_and_escape_closes(gui: Harness, key: imgui.Key):
    gui.state.items[0] = GalleryItem(
        gui.state.items[0].path, Rating.SFW, (("sky", 0.9),)
    )
    gui.state.selected = gui.state.items[0]
    gui.press(key)

    _draw_dialog_frames(gui)
    assert gui.state.dialog is not app.Dialog.NONE

    _draw_dialog_frames(gui, 3, (imgui.Key.escape, True))
    _draw_dialog_frames(gui, 2, (imgui.Key.escape, False))

    assert gui.state.dialog is app.Dialog.NONE


def test_add_dialog_enter_adds_first_matching_tag(
    gui: Harness, monkeypatch: pytest.MonkeyPatch
):
    from wpsrt.tools import hashing

    stored: list = []
    monkeypatch.setattr(
        hashing, "store_image_tags", lambda path, tags: stored.append((path, tags))
    )
    items = gui.state.items
    items[1] = GalleryItem(items[1].path, Rating.SFW, (("seascape", 0.9),))
    gui.press(imgui.Key.t)
    _draw_dialog_frames(gui, 2)

    gui.io.add_input_characters_utf8("sea")
    _draw_dialog_frames(gui, 2)
    _draw_dialog_frames(gui, 2, (imgui.Key.enter, True))

    assert stored == [(items[0].path, [("seascape", 1.0)])]
    assert ("seascape", 1.0) in gui.state.selected.tags


def test_add_dialog_refocuses_empty_input_after_adding(
    gui: Harness, monkeypatch: pytest.MonkeyPatch
):
    from wpsrt.tools import hashing

    monkeypatch.setattr(hashing, "store_image_tags", lambda path, tags: None)
    items = gui.state.items
    items[1] = GalleryItem(items[1].path, Rating.SFW, (("seascape", 0.9),))
    gui.press(imgui.Key.t)
    _draw_dialog_frames(gui, 2)
    gui.io.add_input_characters_utf8("sea")
    _draw_dialog_frames(gui, 2)
    _draw_dialog_frames(gui, 2, (imgui.Key.enter, True))
    _draw_dialog_frames(gui, 2, (imgui.Key.enter, False))

    gui.io.add_input_characters_utf8("x")
    _draw_dialog_frames(gui, 2)

    assert gui.state.dialog_search == "x"


class _FakeTexture:
    texture_id = 1

    def size_im_vec2(self) -> imgui.ImVec2:
        return imgui.ImVec2(1920, 1080)


class _FakeThumbs:
    cached_count = 0

    def get(self, path: Path) -> _FakeTexture:
        return _FakeTexture()


@pytest.mark.parametrize("tag_count", [0, 3, 40])
def test_sidebar_preview_size_is_stable_at_every_window_height(
    gui: Harness, monkeypatch: pytest.MonkeyPatch, tag_count: int
):
    """A scrollbar appearing must not resize the preview and flip back."""
    sizes: list[float] = []
    original = imgui.image

    def record(ref, size, *args):
        sizes.append(size.x)
        return original(ref, size, *args)

    monkeypatch.setattr(imgui, "image", record)
    tags = tuple((f"tag{i}", 0.9) for i in range(tag_count))
    item = GalleryItem(Path("/r/SFW/a.jpg"), Rating.SFW, tags)
    state = app._State(items=[item], selected=item, thumbs=_FakeThumbs())

    unstable = []
    for height in range(300, 1100, 3):
        gui.io.display_size = imgui.ImVec2(1000, height)
        sizes.clear()
        for _ in range(6):
            imgui.new_frame()
            imgui.set_next_window_pos(imgui.ImVec2(0, 0))
            imgui.set_next_window_size(imgui.ImVec2(1000, height))
            imgui.begin("w", None, imgui.WindowFlags_.no_decoration.value)
            app._draw_sidebar_pane(state, -imgui.get_frame_height_with_spacing())
            imgui.end()
            imgui.end_frame()
        if len(set(sizes[1:])) > 1:
            unstable.append(height)

    assert unstable == []


def _type(gui: Harness, text: str) -> None:
    gui.io.add_input_characters_utf8(text)
    gui.frame()
    gui.frame()


def test_plus_enlarges_and_minus_shrinks_gallery_cells(gui: Harness):
    start = gui.state.cell_size

    _type(gui, "+")
    assert gui.state.cell_size == start + app.CELL_STEP

    _type(gui, "-")
    _type(gui, "-")
    assert gui.state.cell_size == start - app.CELL_STEP


def test_cell_size_is_clamped(gui: Harness):
    for _ in range(40):
        _type(gui, "-")
    assert gui.state.cell_size == app.MIN_CELL

    for _ in range(40):
        _type(gui, "+")
    assert gui.state.cell_size == app.MAX_CELL


def test_plus_minus_ignored_in_viewer_and_dialog(gui: Harness):
    start = gui.state.cell_size
    gui.press(imgui.Key.enter)

    _type(gui, "+")
    assert gui.state.cell_size == start

    gui.press(imgui.Key.enter)
    gui.press(imgui.Key.t)
    _type(gui, "-")
    assert gui.state.cell_size == start


def test_resizing_keeps_selection_in_view(gui: Harness):
    gui.state.scroll_to_selected = False

    _type(gui, "+")

    assert gui.state.scroll_to_selected


def _tagged(gui: Harness, index: int, *names: str) -> GalleryItem:
    item = GalleryItem(
        gui.state.items[index].path, Rating.SFW, tuple((n, 0.9) for n in names)
    )
    gui.state.items[index] = item
    if index == 0:
        gui.state.selected = item
    return item


def _tap(gui: Harness, key: imgui.Key) -> None:
    _draw_dialog_frames(gui, 2, (key, True))
    _draw_dialog_frames(gui, 2, (key, False))


def test_add_dialog_arrows_choose_tag_to_add(
    gui: Harness, monkeypatch: pytest.MonkeyPatch
):
    from wpsrt.tools import hashing

    stored: list = []
    monkeypatch.setattr(
        hashing, "store_image_tags", lambda path, tags: stored.append(tags)
    )
    _tagged(gui, 1, "alpha", "beta", "gamma")
    gui.press(imgui.Key.t)
    _draw_dialog_frames(gui, 2)

    _tap(gui, imgui.Key.down_arrow)
    _tap(gui, imgui.Key.down_arrow)
    _tap(gui, imgui.Key.up_arrow)
    _tap(gui, imgui.Key.enter)

    assert stored == [[("beta", 1.0)]]


def test_add_dialog_cursor_stops_at_list_ends(
    gui: Harness, monkeypatch: pytest.MonkeyPatch
):
    from wpsrt.tools import hashing

    stored: list = []
    monkeypatch.setattr(
        hashing, "store_image_tags", lambda path, tags: stored.append(tags)
    )
    _tagged(gui, 1, "alpha", "beta")
    gui.press(imgui.Key.t)
    _draw_dialog_frames(gui, 2)

    for _ in range(5):
        _tap(gui, imgui.Key.down_arrow)
    _tap(gui, imgui.Key.enter)

    assert stored == [[("beta", 1.0)]]


def test_remove_dialog_arrows_and_jk_choose_tag_to_remove(
    gui: Harness, monkeypatch: pytest.MonkeyPatch
):
    from wpsrt.tools import hashing

    removed: list = []
    monkeypatch.setattr(
        hashing, "remove_image_tag", lambda path, tag: removed.append(tag)
    )
    _tagged(gui, 0, "a", "b", "c", "d")
    gui.press(imgui.Key.u)
    _draw_dialog_frames(gui, 2)

    _tap(gui, imgui.Key.j)
    _tap(gui, imgui.Key.down_arrow)
    _tap(gui, imgui.Key.k)
    _tap(gui, imgui.Key.enter)
    assert removed == ["b"]
    assert gui.state.dialog is app.Dialog.REMOVE_TAG

    _tap(gui, imgui.Key.up_arrow)
    _tap(gui, imgui.Key.enter)
    assert removed == ["b", "a"]


def test_remove_dialog_cursor_clamps_after_removing_last(
    gui: Harness, monkeypatch: pytest.MonkeyPatch
):
    from wpsrt.tools import hashing

    removed: list = []
    monkeypatch.setattr(
        hashing, "remove_image_tag", lambda path, tag: removed.append(tag)
    )
    _tagged(gui, 0, "a", "b")
    gui.press(imgui.Key.u)
    _draw_dialog_frames(gui, 2)

    _tap(gui, imgui.Key.j)
    _tap(gui, imgui.Key.enter)
    _tap(gui, imgui.Key.enter)

    assert removed == ["b", "a"]


def test_remove_dialog_enter_closes_when_no_tags(gui: Harness):
    gui.press(imgui.Key.u)
    _draw_dialog_frames(gui, 2)

    _tap(gui, imgui.Key.enter)

    assert gui.state.dialog is app.Dialog.NONE


def _type_in_dialog(gui: Harness, text: str) -> None:
    gui.io.add_input_characters_utf8(text)
    _draw_dialog_frames(gui, 3)


def test_remove_dialog_slash_focuses_search_and_filters(
    gui: Harness, monkeypatch: pytest.MonkeyPatch
):
    from wpsrt.tools import hashing

    removed: list = []
    monkeypatch.setattr(
        hashing, "remove_image_tag", lambda path, tag: removed.append(tag)
    )
    _tagged(gui, 0, "cat", "dog", "dolphin")
    gui.press(imgui.Key.u)
    _draw_dialog_frames(gui, 2)

    _type_in_dialog(gui, "/")
    assert gui.state.dialog_search == ""

    _type_in_dialog(gui, "dol")
    assert gui.state.dialog_search == "dol"
    _tap(gui, imgui.Key.enter)

    assert removed == ["dolphin"]


def test_remove_dialog_jk_are_typed_while_searching(gui: Harness):
    _tagged(gui, 0, "jack", "kate")
    gui.press(imgui.Key.u)
    _draw_dialog_frames(gui, 2)
    _type_in_dialog(gui, "/")

    _type_in_dialog(gui, "jk")

    assert gui.state.dialog_search == "jk"


def test_remove_dialog_escape_clears_search_before_closing(gui: Harness):
    _tagged(gui, 0, "cat", "dog")
    gui.press(imgui.Key.u)
    _draw_dialog_frames(gui, 2)
    _type_in_dialog(gui, "/")
    _type_in_dialog(gui, "do")

    _tap(gui, imgui.Key.escape)
    assert gui.state.dialog is app.Dialog.REMOVE_TAG
    assert gui.state.dialog_search == ""
    assert not gui.io.want_text_input

    _tap(gui, imgui.Key.escape)
    assert gui.state.dialog is app.Dialog.NONE


def test_slash_character_focuses_gallery_search_on_any_layout(gui: Harness):
    _type(gui, "/")

    assert gui.state.focus_search


def _two_tabs() -> app._State:
    sfw = [GalleryItem(Path(f"/r/SFW/{i}.jpg"), Rating.SFW, ()) for i in range(5)]
    nsfw = [GalleryItem(Path(f"/r/NSFW/{i}.jpg"), Rating.NSFW, ()) for i in range(3)]
    return app._State(items=sfw + nsfw, selected=sfw[3])


def test_tab_switch_keeps_selection_position():
    state = _two_tabs()

    app._change_rating(state, Rating.NSFW)

    assert state.selected is state.view()[3 - 1]


def test_tab_switch_keeps_position_when_it_exists():
    state = _two_tabs()
    state.selected = state.view()[1]

    app._change_rating(state, Rating.NSFW)

    assert state.selected is state.view()[1]


def test_delete_selected_removes_item_and_selects_neighbour(
    monkeypatch: pytest.MonkeyPatch,
):
    state = _two_tabs()
    deleted: list[GalleryItem] = []
    monkeypatch.setattr(app, "delete_item", deleted.append)
    target = state.selected
    following = state.view()[4]

    app._delete_selected(state, target)

    assert deleted == [target]
    assert target not in state.items
    assert state.selected is following


def test_delete_selected_keeps_item_when_file_cannot_be_removed(
    monkeypatch: pytest.MonkeyPatch,
):
    state = _two_tabs()

    def fail(item: GalleryItem) -> None:
        raise PermissionError

    monkeypatch.setattr(app, "delete_item", fail)
    target = state.selected

    app._delete_selected(state, target)

    assert target in state.items
    assert state.selected is target


def test_f8_opens_delete_dialog(gui: Harness):
    gui.press(imgui.Key.f8)

    assert gui.state.dialog is app.Dialog.DELETE
