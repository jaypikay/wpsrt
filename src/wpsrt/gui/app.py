"""Dear ImGui gallery for tagged wallpapers (``wpgui``).

Layout:

    +--------------+----------------------------------+
    | tag filter   | [SFW] [NSFW] [Unrated]           |
    |  search      |  +----+ +----+ +----+ +----+      |
    |  tag list    |  |    | |    | |    | |    |      |
    |--------------|  +----+ +----+ +----+ +----+      |
    | selected     |  ...                             |
    |  image tags  |                                  |
    +--------------+----------------------------------+
"""

from __future__ import annotations

import enum
import logging
import math
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import click
from imgui_bundle import hello_imgui, imgui, immapp, immvision
from xdg_base_dirs import xdg_config_home

from wpsrt.gui.keys import NAMEABLE_KEYS, key_name
from wpsrt.gui.navigation import Motion, move_index
from wpsrt.gui.thumbnails import FULL_SIZE, MAX_FULL_TEXTURES, ThumbnailCache
from wpsrt.gui.viewlayout import (
    ANCHOR_KEYS,
    Anchor,
    ViewMode,
    anchor_pan,
    clamp_pan,
    next_mode,
    place,
    scaled_size,
    tile_origins,
)
from wpsrt.gui.window import FullscreenWindow
from wpsrt.tools import thumbcache
from wpsrt.tools.gallery import (
    GalleryItem,
    Rating,
    add_tag,
    delete_item,
    filter_items,
    format_size,
    image_info,
    load_items,
    remove_tag,
    tag_counts,
)
from wpsrt.tools.keyhandler import HandlerResult, handler_path, run_handler

logger = logging.getLogger(__name__)

WINDOW_TITLE = "wpgui"
WINDOW_SIZE = (1400, 900)
INI_FILE = xdg_config_home() / "wpsrt" / "wpgui.ini"
SIDEBAR_WIDTH = 320
CELL_GAP = 8
CELL_STEP = 16
MIN_CELL = 96
MAX_CELL = 384
DEFAULT_CELL = 200
MAX_TAGS_SHOWN = 300
PREVIEW_MAX_HEIGHT = 0.4
"""Share of the details pane height the preview may take."""
SELECTED_COLOR = imgui.IM_COL32(80, 160, 255, 255)
PLACEHOLDER_COLOR = imgui.IM_COL32(50, 50, 55, 255)
BACKGROUND_COLOR = imgui.IM_COL32(30, 30, 34, 255)
ROUNDING = 4.0
SELECTED_THICKNESS = 3.0
HELP_TEXT = (
    "hjkl move  gg/G first/last  0/$ row  ^d/^u page\n"
    "H/L tab  J/K page  / search  x clear filters\n"
    "m mark  M invert  ^x <key> key-handler\n"
    "Enter view  Esc/Enter close  Space/Backspace next/prev\n"
    "f fullscreen/fit  v actual  t tile  hjkl pan  +/- zoom\n"
    "qweasdyxc snap oversized image to edge/corner\n"
    "F8 delete  t add tag  u remove tag  U unmark  q quit  +/- size"
)
MARK_COLOR = imgui.IM_COL32(255, 160, 40, 255)
MARK_SIZE = 14.0
CANCEL_KEYS: tuple[imgui.Key, ...] = (
    imgui.Key.escape,
    imgui.Key.enter,
    imgui.Key.space,
    imgui.Key.tab,
    imgui.Key.backspace,
)
"""Keys that leave ``Ctrl-x`` mode without calling the handler."""
DIALOG_SIZE = (360.0, 420.0)
MAX_DIALOG_TAGS = 200
PAN_STEP = 80.0
ZOOM_STEP = 1.25
MIN_ZOOM = 0.05
MAX_ZOOM = 32.0
PAN_KEYS: dict[imgui.Key, tuple[float, float]] = {
    imgui.Key.h: (PAN_STEP, 0.0),
    imgui.Key.l: (-PAN_STEP, 0.0),
    imgui.Key.k: (0.0, PAN_STEP),
    imgui.Key.j: (0.0, -PAN_STEP),
}
"""Image movement per key press: like scrolling, the view moves in the key's direction."""
CLOSE_VIEWER_KEYS = (imgui.Key.escape, imgui.Key.enter)
PREFIX_STATUS = "C-x ... (Esc cancels)"

# Single-key motions, applied when no modifier is held.
KEY_MOTIONS: dict[imgui.Key, Motion] = {
    imgui.Key.h: Motion.LEFT,
    imgui.Key.left_arrow: Motion.LEFT,
    imgui.Key.l: Motion.RIGHT,
    imgui.Key.right_arrow: Motion.RIGHT,
    imgui.Key.k: Motion.UP,
    imgui.Key.up_arrow: Motion.UP,
    imgui.Key.j: Motion.DOWN,
    imgui.Key.down_arrow: Motion.DOWN,
    imgui.Key._0: Motion.ROW_START,
    imgui.Key.home: Motion.FIRST,
    imgui.Key.end: Motion.LAST,
}


class Dialog(enum.Enum):
    NONE = enum.auto()
    ADD_TAG = enum.auto()
    REMOVE_TAG = enum.auto()
    DELETE = enum.auto()


DIALOG_TITLES = {
    Dialog.ADD_TAG: "Add tag",
    Dialog.REMOVE_TAG: "Remove tag",
    Dialog.DELETE: "Delete image",
}
YES_KEYS = (imgui.Key.y,)
NO_KEYS = (imgui.Key.n, imgui.Key.enter)
"""Escape also answers No; Enter takes the default, No."""


@dataclass
class _State:
    """Mutable GUI state."""

    items: list[GalleryItem] = field(default_factory=list)
    rating: Rating = Rating.SFW
    required_tags: set[str] = field(default_factory=set)
    tag_search: str = ""
    cell_size: int = DEFAULT_CELL
    selected: GalleryItem | None = None
    thumbs: ThumbnailCache | None = None
    full: ThumbnailCache | None = None
    viewing: bool = False
    view_mode: ViewMode = ViewMode.WINDOW
    window: FullscreenWindow = field(default_factory=FullscreenWindow)
    zoom: float = 1.0
    pan: tuple[float, float] = (0.0, 0.0)
    pending_anchor: Anchor | None = None
    dialog: Dialog = Dialog.NONE
    dialog_opening: bool = False
    dialog_search: str = ""
    dialog_generation: int = 0
    dialog_refocus: bool = False
    dialog_cursor: int = 0
    dialog_moved: bool = False
    quit_requested: bool = False
    columns: int = 1
    page_rows: int = 1
    scroll_to_selected: bool = False
    focus_search: bool = False
    search_generation: int = 0
    pending_g: bool = False
    force_rating: Rating | None = None
    marks: set[Path] = field(default_factory=set)
    prefix_pending: bool = False
    status: str = ""
    runner: ThreadPoolExecutor = field(
        default_factory=lambda: ThreadPoolExecutor(max_workers=1)
    )
    _view_key: tuple[Rating, frozenset[str]] | None = None
    _view: list[GalleryItem] = field(default_factory=list)

    def view(self) -> list[GalleryItem]:
        """Items of the active tab matching the tag filter (cached)."""
        key = (self.rating, frozenset(self.required_tags))
        if key != self._view_key:
            self._view = filter_items(self.items, self.rating, self.required_tags)
            self._view_key = key
        return self._view

    def invalidate(self) -> None:
        self._view_key = None


def _vec(x: float, y: float) -> imgui.ImVec2:
    return imgui.ImVec2(x, y)


def _flags(*flags: imgui.WindowFlags_) -> int:
    return sum(flag.value for flag in flags)


def _fit(texture: immvision.GlTexture, box: float) -> tuple[float, float]:
    """Scales a texture to fit a ``box`` x ``box`` square, keeping aspect."""
    size = texture.size_im_vec2()
    scale = box / max(size.x, size.y, 1.0)
    return size.x * scale, size.y * scale


def _fit_in(
    texture: immvision.GlTexture, max_width: float, max_height: float
) -> tuple[float, float]:
    """Scales a texture to fit a box, keeping aspect."""
    size = texture.size_im_vec2()
    scale = min(max_width / max(size.x, 1.0), max_height / max(size.y, 1.0))
    return size.x * scale, size.y * scale


def _draw_tag_filter(state: _State) -> None:
    imgui.text("Tag filter")
    imgui.set_next_item_width(-1)
    if state.focus_search:
        imgui.set_keyboard_focus_here()
        state.focus_search = False

    entered, state.tag_search = imgui.input_text_with_hint(
        f"##search{state.search_generation}",
        "search tags (Enter: add first match)",
        state.tag_search,
        imgui.InputTextFlags_.enter_returns_true.value,
    )

    if state.required_tags:
        if imgui.small_button("Clear all"):
            state.required_tags.clear()
        for tag in sorted(state.required_tags):
            if imgui.small_button(f"x {tag}##sel"):
                state.required_tags.discard(tag)
                break

        imgui.separator()

    counts = tag_counts(state.view())
    needle = state.tag_search.strip().lower()
    shown = [
        (tag, count)
        for tag, count in counts
        if tag not in state.required_tags and needle in tag.lower()
    ]

    if entered:
        if shown:
            state.required_tags.add(shown[0][0])
        state.tag_search = ""
        # A new widget id drops keyboard focus so vim keys work again.
        state.search_generation += 1

    # Counts reflect the current view, so picking a tag narrows the list
    # to tags that still co-occur with it.
    if imgui.begin_child(
        "##taglist", _vec(0, imgui.get_content_region_avail().y * 0.5)
    ):
        for tag, count in shown[:MAX_TAGS_SHOWN]:
            if imgui.selectable(f"{tag} ({count})", False)[0]:
                state.required_tags.add(tag)
    imgui.end_child()


def _draw_details(state: _State) -> None:
    """Draws the selected image's details in a scrollable pane.

    The pane always shows its scrollbar. Sizing the preview from the width
    left beside a scrollbar that only appears on overflow makes the layout
    flip every frame: overflow -> scrollbar -> narrower, shorter preview ->
    no overflow -> no scrollbar -> wider preview -> overflow ...
    """
    imgui.separator()
    always_scrollbar = imgui.WindowFlags_.always_vertical_scrollbar.value
    if imgui.begin_child("##details", _vec(0, 0), 0, always_scrollbar):
        _draw_details_body(state)
    imgui.end_child()


def _draw_details_body(state: _State) -> None:
    item = state.selected
    if item is None:
        imgui.text_disabled("Select an image")
        return

    imgui.text_wrapped(item.path.name)
    imgui.text_disabled(f"{item.rating.value} | {item.path.parent}")

    texture = state.thumbs.get(item.path) if state.thumbs else None
    if texture is not None:
        avail = imgui.get_content_region_avail()
        width, height = _fit_in(texture, avail.x, avail.y * PREVIEW_MAX_HEIGHT)
        imgui.image(imgui.ImTextureRef(texture.texture_id), _vec(width, height))

    if not item.tags:
        imgui.text_disabled("No tags")
        return

    # Tags are clickable: they add themselves to the filter.
    for tag, confidence in item.tags:
        imgui.progress_bar(confidence, _vec(60, 0), "")
        imgui.same_line()
        if imgui.selectable(f"{tag}  {confidence:.2f}", tag in state.required_tags)[0]:
            state.required_tags.add(tag)


def _draw_sidebar_pane(state: _State, height: float) -> None:
    """Draws the fixed-size sidebar; it never scrolls, its parts do."""
    no_scroll = (
        imgui.WindowFlags_.no_scrollbar.value
        | imgui.WindowFlags_.no_scroll_with_mouse.value
    )
    if imgui.begin_child("##sidebar", _vec(SIDEBAR_WIDTH, height), 0, no_scroll):
        _draw_sidebar(state)
    imgui.end_child()


def _draw_sidebar(state: _State) -> None:
    if imgui.button("Reload"):
        state.items = load_items()
        _start_caching(state)
        state.selected = None
        state.invalidate()

    imgui.same_line()
    imgui.set_next_item_width(-1)
    _, state.cell_size = imgui.slider_int("##size", state.cell_size, MIN_CELL, MAX_CELL)

    imgui.text_disabled(HELP_TEXT)
    if state.marks:
        imgui.text(f"{len(state.marks)} marked")
    if state.status:
        imgui.text_wrapped(state.status)
    _draw_tag_filter(state)
    _draw_details(state)


def _draw_cell(state: _State, item: GalleryItem, index: int) -> None:
    cell = float(state.cell_size)
    imgui.push_id(index)
    imgui.invisible_button("##cell", _vec(cell, cell))
    clicked = imgui.is_item_clicked()
    hovered = imgui.is_item_hovered()
    p_min, p_max = imgui.get_item_rect_min(), imgui.get_item_rect_max()
    imgui.pop_id()

    draw = imgui.get_window_draw_list()
    draw.add_rect_filled(p_min, p_max, BACKGROUND_COLOR, ROUNDING)

    texture = state.thumbs.get(item.path) if state.thumbs else None
    if texture is None:
        draw.add_rect_filled(p_min, p_max, PLACEHOLDER_COLOR, ROUNDING)
    else:
        width, height = _fit(texture, cell)
        offset_x, offset_y = (cell - width) / 2, (cell - height) / 2
        draw.add_image(
            imgui.ImTextureRef(texture.texture_id),
            _vec(p_min.x + offset_x, p_min.y + offset_y),
            _vec(p_min.x + offset_x + width, p_min.y + offset_y + height),
        )

    if item.path in state.marks:
        draw.add_rect_filled(
            _vec(p_min.x + 4, p_min.y + 4),
            _vec(p_min.x + 4 + MARK_SIZE, p_min.y + 4 + MARK_SIZE),
            MARK_COLOR,
            ROUNDING,
        )

    if state.selected is item:
        draw.add_rect(p_min, p_max, SELECTED_COLOR, ROUNDING, SELECTED_THICKNESS)

    if clicked:
        state.selected = item

    if hovered:
        tags = ", ".join(tag for tag, _ in item.tags) or "no tags"
        imgui.set_tooltip(f"{item.path.name}\n{tags}")


def _scroll_to_selected(
    state: _State, items: list[GalleryItem], columns: int, step: int
) -> None:
    """Scrolls the grid just enough to bring the selected row into view."""
    if not state.scroll_to_selected:
        return

    state.scroll_to_selected = False
    if state.selected not in items:
        return

    row_top = (items.index(state.selected) // columns) * step
    view_top = imgui.get_scroll_y()
    view_height = imgui.get_window_height()
    if row_top < view_top:
        imgui.set_scroll_y(row_top)
    elif row_top + step > view_top + view_height:
        imgui.set_scroll_y(row_top + step - view_height)


def _draw_grid(state: _State) -> None:
    items = state.view()
    if not items:
        imgui.text_disabled("No images")
        return

    cell = state.cell_size
    step = cell + CELL_GAP
    columns = max(1, int((imgui.get_content_region_avail().x + CELL_GAP) // step))
    rows = math.ceil(len(items) / columns)
    state.columns = columns
    state.page_rows = max(int(imgui.get_window_height() // step), 1)
    _scroll_to_selected(state, items, columns, step)

    clipper = imgui.ListClipper()
    clipper.begin(rows, step)
    while clipper.step():
        for row in range(clipper.display_start, clipper.display_end):
            for col in range(columns):
                index = row * columns + col
                if index >= len(items):
                    break
                if col > 0:
                    imgui.same_line(0, CELL_GAP)
                _draw_cell(state, items[index], index)
            imgui.dummy(_vec(0, CELL_GAP - imgui.get_style().item_spacing.y))


def _change_rating(state: _State, rating: Rating) -> None:
    """Switches tab, keeping the selection's grid position (clamped)."""
    position = next(
        (i for i, item in enumerate(state.view()) if item is state.selected), None
    )
    state.rating = rating
    state.invalidate()

    items = state.view()
    if position is None or not items:
        state.selected = None
        return

    state.selected = items[min(position, len(items) - 1)]
    state.scroll_to_selected = True


def _draw_tabs(state: _State) -> None:
    if not imgui.begin_tab_bar("##ratings"):
        return

    for rating in Rating:
        total = sum(1 for item in state.items if item.rating is rating)
        if rating is Rating.UNRATED and total == 0:
            continue
        tab_flags = (
            imgui.TabItemFlags_.set_selected.value
            if state.force_rating is rating
            else 0
        )
        opened, _ = imgui.begin_tab_item(
            f"{rating.value} ({total})###{rating.name}", None, tab_flags
        )
        if not opened:
            continue
        if state.rating is not rating:
            _change_rating(state, rating)
        if imgui.begin_child("##grid"):
            _draw_grid(state)
        imgui.end_child()
        imgui.end_tab_item()
    imgui.end_tab_bar()
    state.force_rating = None


def _move(state: _State, motion: Motion) -> None:
    """Moves the selection through the filtered grid."""
    items = state.view()
    if not items:
        return

    current = items.index(state.selected) if state.selected in items else None
    target = move_index(current, len(items), state.columns, motion, state.page_rows)
    state.selected = items[target]
    state.scroll_to_selected = True


def _switch_tab(state: _State, step: int) -> None:
    """Selects the next (``1``) or previous (``-1``) visible rating tab."""
    visible = [
        rating
        for rating in Rating
        if rating is not Rating.UNRATED
        or any(item.rating is rating for item in state.items)
    ]
    state.force_rating = visible[(visible.index(state.rating) + step) % len(visible)]


def _toggle_mark(state: _State) -> None:
    if state.selected is not None:
        state.marks ^= {state.selected.path}


def _invert_marks(state: _State) -> None:
    state.marks ^= {item.path for item in state.view()}


def _handler_files(state: _State) -> list[Path]:
    """Marked files in gallery order, else the selected file."""
    if state.marks:
        return [item.path for item in state.items if item.path in state.marks]
    return [state.selected.path] if state.selected else []


def _on_handler_done(state: _State, future: Future[HandlerResult]) -> None:
    state.status = future.result().message


def _invoke_handler(state: _State, key: str) -> None:
    """Runs the key handler in the background, like sxiv's ``Ctrl-x``."""
    files = _handler_files(state)
    if not files:
        state.status = "Nothing selected"
        return

    state.status = f"Running key-handler {key}..."
    future = state.runner.submit(run_handler, key, files)
    future.add_done_callback(lambda done: _on_handler_done(state, done))


def _cancel_prefix(state: _State) -> None:
    state.prefix_pending = False
    state.status = ""


def _handle_prefix(state: _State) -> None:
    """Waits for the key after ``Ctrl-x`` and forwards it to the handler."""
    cancelled = any(imgui.is_key_pressed(key, False) for key in CANCEL_KEYS)
    if cancelled or imgui.is_mouse_clicked(imgui.MouseButton_.left):
        _cancel_prefix(state)
        return

    io = imgui.get_io()
    for key in NAMEABLE_KEYS:
        if not imgui.is_key_pressed(key, False):
            continue
        name = key_name(key, io.key_ctrl, io.key_shift)
        state.prefix_pending = False
        if name is not None:
            _invoke_handler(state, name)
        return


def _shifted_key(state: _State, key: imgui.Key) -> bool:
    """Handles Shift+key commands. Returns True if one fired."""
    if key is imgui.Key.g:
        _move(state, Motion.LAST)
    elif key is imgui.Key.h:
        _switch_tab(state, -1)
    elif key is imgui.Key.l:
        _switch_tab(state, 1)
    elif key is imgui.Key.j:
        _move(state, Motion.PAGE_DOWN)
    elif key is imgui.Key.k:
        _move(state, Motion.PAGE_UP)
    elif key is imgui.Key._4:
        _move(state, Motion.ROW_END)
    elif key is imgui.Key.m:
        _invert_marks(state)
    elif key is imgui.Key.u:
        state.marks.clear()
    else:
        return False
    return True


def _open_dialog(state: _State, dialog: Dialog) -> None:
    if state.selected is None:
        return
    state.dialog = dialog
    state.dialog_opening = True


def _handle_tag_keys(state: _State) -> None:
    """``t`` adds and ``u`` removes tags of the selected image."""
    if imgui.is_key_pressed(imgui.Key.t, False):
        _open_dialog(state, Dialog.ADD_TAG)
    elif imgui.is_key_pressed(imgui.Key.u, False):
        _open_dialog(state, Dialog.REMOVE_TAG)


def _reset_view(state: _State) -> None:
    state.zoom = 1.0
    state.pan = (0.0, 0.0)
    state.pending_anchor = None


def _set_view_mode(state: _State, mode: ViewMode) -> None:
    """Switches viewer mode, entering/leaving real fullscreen as needed."""
    _reset_view(state)
    if mode is state.view_mode:
        return

    state.view_mode = mode
    if mode is ViewMode.WINDOW:
        state.window.leave()
    else:
        state.window.enter()


def _handle_zoom_view(state: _State) -> None:
    """``+`` / ``-`` zoom the fullscreen image."""
    typed = _typed_chars()
    steps = typed.count("+") + typed.count("=") - typed.count("-")
    if steps == 0:
        return

    zoom = state.zoom * ZOOM_STEP**steps
    state.zoom = max(MIN_ZOOM, min(MAX_ZOOM, zoom))


def _handle_pan_keys(state: _State) -> None:
    """hjkl move the image; qweasdyxc snap it to an edge or corner."""
    for key, (dx, dy) in PAN_KEYS.items():
        if imgui.is_key_pressed(key):
            state.pan = (state.pan[0] + dx, state.pan[1] + dy)
            state.pending_anchor = None

    for key, anchor in ANCHOR_KEYS.items():
        if imgui.is_key_pressed(key, False):
            state.pending_anchor = anchor


def _handle_view_mode_keys(state: _State) -> None:
    """``f`` enters fullscreen/toggles fit; ``v`` actual size; ``t`` tiles."""
    if imgui.is_key_pressed(imgui.Key.f, False):
        _set_view_mode(state, next_mode(state.view_mode))
        return

    if state.view_mode is ViewMode.WINDOW:
        return

    if imgui.is_key_pressed(imgui.Key.v, False):
        _set_view_mode(state, ViewMode.ACTUAL)
        return

    if imgui.is_key_pressed(imgui.Key.t, False):
        _set_view_mode(state, ViewMode.TILE)
        return

    _handle_zoom_view(state)
    _handle_pan_keys(state)


def _handle_viewer_keys(state: _State) -> None:
    """Esc/Enter close the viewer, Space/Backspace step to the next/previous image."""
    if any(imgui.is_key_pressed(key, False) for key in CLOSE_VIEWER_KEYS):
        state.viewing = False
        state.scroll_to_selected = True
        _set_view_mode(state, ViewMode.WINDOW)
    elif imgui.is_key_pressed(imgui.Key.space):
        _move(state, Motion.RIGHT)
        _reset_view(state)
    elif imgui.is_key_pressed(imgui.Key.backspace):
        _move(state, Motion.LEFT)
        _reset_view(state)
    else:
        _handle_view_mode_keys(state)
        if state.view_mode is ViewMode.WINDOW:
            _handle_tag_keys(state)


def _typed_chars() -> str:
    """Characters typed this frame, independent of keyboard layout."""
    return "".join(chr(char) for char in imgui.get_io().input_queue_characters)


def _handle_zoom_chars(state: _State) -> None:
    """``+`` / ``-`` resize the gallery cells.

    Reads typed characters rather than keys, so it works on any keyboard
    layout: ``+`` is Shift+= on US but its own key on German layouts.
    """
    typed = _typed_chars()
    step = typed.count("+") + typed.count("=") - typed.count("-")
    if step == 0:
        return

    size = state.cell_size + step * CELL_STEP
    state.cell_size = max(MIN_CELL, min(MAX_CELL, size))
    state.scroll_to_selected = True


def _handle_keys(state: _State) -> None:
    """Applies vim-style keys unless a text field has keyboard focus."""
    io = imgui.get_io()
    if io.want_text_input:
        # Typing must never leave a half-entered Ctrl-x armed.
        _cancel_prefix(state)
        return

    if state.dialog is not Dialog.NONE:
        return

    if state.prefix_pending:
        _handle_prefix(state)
        return

    if io.key_ctrl:
        if imgui.is_key_pressed(imgui.Key.x, False):
            state.prefix_pending = True
            state.status = PREFIX_STATUS
        if imgui.is_key_pressed(imgui.Key.d):
            _move(state, Motion.HALF_PAGE_DOWN)
        elif imgui.is_key_pressed(imgui.Key.u):
            _move(state, Motion.HALF_PAGE_UP)
        return

    if imgui.is_key_pressed(imgui.Key.f8, False):
        _open_dialog(state, Dialog.DELETE)
        return

    if state.viewing:
        _handle_viewer_keys(state)
        return

    _handle_zoom_chars(state)

    if io.key_shift:
        for key in (
            imgui.Key.g,
            imgui.Key.h,
            imgui.Key.j,
            imgui.Key.k,
            imgui.Key.l,
            imgui.Key._4,
            imgui.Key.m,
            imgui.Key.u,
        ):
            if imgui.is_key_pressed(key):
                state.pending_g = False
                _shifted_key(state, key)
        return

    if imgui.is_key_pressed(imgui.Key.g, False):
        # gg: the second press jumps to the first item.
        if state.pending_g:
            _move(state, Motion.FIRST)
        state.pending_g = not state.pending_g
        return

    for key, motion in KEY_MOTIONS.items():
        if imgui.is_key_pressed(key):
            state.pending_g = False
            _move(state, motion)

    if imgui.is_key_pressed(imgui.Key.enter, False) and state.selected is not None:
        state.viewing = True
    if "/" in _typed_chars():
        state.focus_search = True
    if imgui.is_key_pressed(imgui.Key.x, False):
        state.required_tags.clear()
    if imgui.is_key_pressed(imgui.Key.m, False):
        _toggle_mark(state)
    _handle_tag_keys(state)
    if imgui.is_key_pressed(imgui.Key.q, False):
        state.quit_requested = True


def _status_line(state: _State) -> str:
    """Builds ``3/230  /full/path.jpg  2.3 MB  3840x2160``."""
    items = state.view()
    if not items:
        return "-/-"

    item = state.selected
    position = next((i + 1 for i, it in enumerate(items) if it is item), None)
    counter = f"{position or '-'}/{len(items)}"
    if item is None:
        return counter

    info = image_info(item.path)
    size = format_size(info.size_bytes) if info.size_bytes is not None else "?"
    width, height = info.resolution or (0, 0)
    resolution = f"{width}x{height}" if info.resolution else "?"
    return f"{counter}  {item.path}  {size}  {resolution}"


def _ensure_selection(state: _State) -> None:
    """Selects the first image whenever the selection is not in the view.

    Covers startup, reload, tab switches and filter changes.
    """
    items = state.view()
    if any(item is state.selected for item in items):
        return

    state.selected = items[0] if items else None
    state.scroll_to_selected = True


def _update_item(state: _State, old: GalleryItem, new: GalleryItem) -> None:
    """Swaps an edited item into the gallery, keeping it selected."""
    state.items = [new if item is old else item for item in state.items]
    state.selected = new
    state.invalidate()


def _close_dialog(state: _State) -> None:
    imgui.close_current_popup()
    state.dialog = Dialog.NONE


def _add_and_refocus(state: _State, item: GalleryItem, tag: str) -> None:
    """Adds ``tag`` and readies an empty, focused input for the next one.

    ImGui ignores outside edits to a focused text field, so a new widget id
    (generation) is used to reset it.
    """
    _update_item(state, item, add_tag(item, tag))
    state.dialog_search = ""
    state.dialog_cursor = 0
    state.dialog_generation += 1
    state.dialog_refocus = True


def _step_cursor(cursor: int, delta: int, count: int) -> int:
    """Moves a list cursor by ``delta``, staying within ``0..count-1``."""
    if count == 0:
        return 0
    return max(0, min(cursor + delta, count - 1))


def _cursor_delta(down: tuple[imgui.Key, ...], up: tuple[imgui.Key, ...]) -> int:
    """Returns +1 / -1 when a down / up key was pressed this frame."""
    pressed_down = any(imgui.is_key_pressed(key) for key in down)
    pressed_up = any(imgui.is_key_pressed(key) for key in up)
    return int(pressed_down) - int(pressed_up)


def _draw_choices(
    state: _State, labels: list[str], on_pick: Callable[[int], None]
) -> None:
    """Draws a list with a keyboard cursor; a click picks that entry."""
    scroll = state.dialog_moved
    state.dialog_moved = False
    for index, label in enumerate(labels):
        highlighted = index == state.dialog_cursor
        if imgui.selectable(label, highlighted)[0]:
            on_pick(index)
            return
        if highlighted and scroll:
            imgui.set_scroll_here_y()


def _move_cursor(state: _State, delta: int, count: int) -> None:
    if delta == 0:
        return
    state.dialog_cursor = _step_cursor(state.dialog_cursor, delta, count)
    state.dialog_moved = True


def _draw_add_tags(state: _State, item: GalleryItem) -> None:
    """Lists existing tags the image lacks.

    Up/Down move the highlight, Enter or a click adds that tag.
    """
    if imgui.is_window_appearing() or state.dialog_refocus:
        imgui.set_keyboard_focus_here()
        state.dialog_refocus = False
    imgui.set_next_item_width(-1)
    previous = state.dialog_search
    entered, state.dialog_search = imgui.input_text_with_hint(
        f"##tagsearch{state.dialog_generation}",
        "search tags (Up/Down, Enter: add)",
        state.dialog_search,
        imgui.InputTextFlags_.enter_returns_true.value,
    )
    if state.dialog_search != previous:
        state.dialog_cursor = 0

    needle = state.dialog_search.strip().lower()
    have = {tag for tag, _ in item.tags}
    candidates = [
        tag
        for tag, _ in tag_counts(state.items)
        if tag not in have and needle in tag.lower()
    ][:MAX_DIALOG_TAGS]
    _move_cursor(
        state,
        _cursor_delta((imgui.Key.down_arrow,), (imgui.Key.up_arrow,)),
        len(candidates),
    )
    state.dialog_cursor = _step_cursor(state.dialog_cursor, 0, len(candidates))

    if entered:
        if candidates:
            _add_and_refocus(state, item, candidates[state.dialog_cursor])
        else:
            _close_dialog(state)
        return

    def pick(index: int) -> None:
        _add_and_refocus(state, item, candidates[index])

    if imgui.begin_child("##candidates"):
        _draw_choices(state, candidates, pick)
    imgui.end_child()


def _draw_remove_tags(state: _State, item: GalleryItem) -> None:
    """Lists the image's tags, filtered by an optional search.

    Up/Down or j/k move the highlight, Enter or a click removes that tag.
    ``/`` focuses the search; while typing, j/k are text and Esc clears it.
    """
    if not item.tags:
        imgui.text_disabled("No tags")
        if imgui.is_key_pressed(imgui.Key.enter, False):
            _close_dialog(state)
        return

    if state.dialog_refocus:
        imgui.set_keyboard_focus_here()
        state.dialog_refocus = False
    imgui.set_next_item_width(-1)
    previous = state.dialog_search
    _, state.dialog_search = imgui.input_text_with_hint(
        f"##untagsearch{state.dialog_generation}",
        "/ search  j/k move  Enter remove",
        state.dialog_search,
    )
    typing = imgui.is_item_active()
    if state.dialog_search != previous:
        state.dialog_cursor = 0
    if not typing and "/" in _typed_chars():
        # Focus next frame, so the "/" itself is not typed into the field.
        state.dialog_refocus = True

    needle = state.dialog_search.strip().lower()
    shown = [(tag, conf) for tag, conf in item.tags if needle in tag.lower()]
    down = (imgui.Key.down_arrow,) if typing else (imgui.Key.down_arrow, imgui.Key.j)
    up = (imgui.Key.up_arrow,) if typing else (imgui.Key.up_arrow, imgui.Key.k)
    _move_cursor(state, _cursor_delta(down, up), len(shown))
    state.dialog_cursor = _step_cursor(state.dialog_cursor, 0, len(shown))

    def pick(index: int) -> None:
        _update_item(state, item, remove_tag(item, shown[index][0]))

    labels = [f"{tag}  {confidence:.2f}" for tag, confidence in shown]
    if imgui.begin_child("##assigned"):
        _draw_choices(state, labels, pick)
    imgui.end_child()
    if shown and imgui.is_key_pressed(imgui.Key.enter, False):
        pick(state.dialog_cursor)


def _delete_selected(state: _State, item: GalleryItem) -> None:
    """Deletes the file, then selects its neighbour in the view."""
    items = state.view()
    index = next((i for i, it in enumerate(items) if it is item), 0)
    try:
        delete_item(item)
    except OSError:
        logger.exception("Cannot delete %s", item.path)
        state.status = f"Cannot delete {item.path.name}"
        return

    state.items = [it for it in state.items if it is not item]
    state.marks.discard(item.path)
    state.invalidate()

    remaining = state.view()
    state.selected = remaining[min(index, len(remaining) - 1)] if remaining else None
    state.scroll_to_selected = True
    if not remaining:
        state.viewing = False
        _set_view_mode(state, ViewMode.WINDOW)


def _draw_delete(state: _State, item: GalleryItem) -> None:
    """Asks to delete the file. y deletes; n, Enter and Esc keep it."""
    imgui.text("Delete this file permanently?")
    imgui.spacing()
    yes = imgui.button("Yes (y)") or any(
        imgui.is_key_pressed(k, False) for k in YES_KEYS
    )
    imgui.same_line()
    imgui.set_item_default_focus()
    no = (
        imgui.button("No (n)")
        or imgui.is_key_pressed(imgui.Key.escape, False)
        or any(imgui.is_key_pressed(k, False) for k in NO_KEYS)
    )
    if no:
        _close_dialog(state)
    elif yes:
        _delete_selected(state, item)
        _close_dialog(state)


def _escape_dialog(state: _State) -> None:
    """Esc clears an active untag search first, otherwise closes the dialog."""
    searching = state.dialog is Dialog.REMOVE_TAG and (
        state.dialog_search or imgui.get_io().want_text_input
    )
    if not searching:
        _close_dialog(state)
        return

    state.dialog_search = ""
    state.dialog_cursor = 0
    # A new widget id drops keyboard focus.
    state.dialog_generation += 1


def _draw_dialog(state: _State) -> None:
    """Draws the add/remove tag dialog for the selected image."""
    item = state.selected
    if state.dialog is Dialog.NONE:
        return
    if item is None:
        state.dialog = Dialog.NONE
        return

    title = f"{DIALOG_TITLES[state.dialog]}###tagdialog"
    if state.dialog_opening:
        imgui.open_popup(title)
        state.dialog_opening = False
        state.dialog_search = ""
        state.dialog_cursor = 0

    center = imgui.get_main_viewport().get_center()
    appearing = imgui.Cond_.appearing.value
    imgui.set_next_window_pos(center, appearing, _vec(0.5, 0.5))
    imgui.set_next_window_size(_vec(*DIALOG_SIZE), appearing)
    flags = imgui.WindowFlags_.no_saved_settings.value
    opened, _ = imgui.begin_popup_modal(title, None, flags)
    if not opened:
        state.dialog = Dialog.NONE
        return

    imgui.text_wrapped(item.path.name)
    imgui.separator()
    if state.dialog is Dialog.DELETE:
        _draw_delete(state, item)
    elif imgui.is_key_pressed(imgui.Key.escape, False):
        _escape_dialog(state)
    elif state.dialog is Dialog.ADD_TAG:
        _draw_add_tags(state, item)
    else:
        _draw_remove_tags(state, item)
    imgui.end_popup()


def _draw_viewer(state: _State) -> None:
    """Draws the selected image scaled to fill the window."""
    item = state.selected
    if item is None or state.full is None:
        return

    # Warm the neighbours so Space/Backspace show up instantly.
    items = state.view()
    index = next((i for i, it in enumerate(items) if it is item), None)
    if index is not None:
        for neighbour in items[max(index - 1, 0) : index + 2]:
            state.full.get(neighbour.path)

    # The thumbnail stands in until the full-size decode finishes.
    texture = state.full.get(item.path)
    if texture is None and state.thumbs is not None:
        texture = state.thumbs.get(item.path)
    if texture is None:
        imgui.text_disabled("Loading...")
        return

    _draw_image(state, texture)


def _draw_image(state: _State, texture: immvision.GlTexture) -> None:
    """Draws the texture per the view mode, zoom and pan."""
    avail_vec = imgui.get_content_region_avail()
    avail = (avail_vec.x, avail_vec.y)
    image = texture.size_im_vec2()
    size = scaled_size((image.x, image.y), avail, state.view_mode, state.zoom)

    # Tiles wrap around, so only a single image is kept on screen.
    if state.pending_anchor is not None:
        state.pan = anchor_pan(size, avail, state.pending_anchor)
        state.pending_anchor = None
    if state.view_mode is not ViewMode.TILE:
        state.pan = clamp_pan(size, avail, state.pan)

    # Drawn via the draw list so an oversized image adds no scroll extent.
    origin = imgui.get_cursor_screen_pos()
    corner = place(size, avail, state.pan)
    positions = [corner]
    if state.view_mode is ViewMode.TILE:
        positions = tile_origins(corner, size, avail)

    ref = imgui.ImTextureRef(texture.texture_id)
    draw_list = imgui.get_window_draw_list()
    for x, y in positions:
        top_left = _vec(origin.x + x, origin.y + y)
        draw_list.add_image(
            ref, top_left, _vec(top_left.x + size[0], top_left.y + size[1])
        )


def _start_caching(state: _State) -> None:
    """Counts cached previews, then builds the missing ones in the background.

    The active tab goes first so what is on screen is ready soonest.
    """
    if state.thumbs is None:
        return

    ordered = sorted(state.items, key=lambda item: item.rating is not state.rating)
    paths = [item.path for item in ordered]
    state.thumbs.scan(paths)
    state.thumbs.precache(paths)


def _cache_status(cached: int, total: int) -> str:
    """Builds ``Previews 5/20 (25%)``; empty when there is nothing to cache."""
    if total == 0:
        return ""
    return f"Previews {cached}/{total} ({cached * 100 // total}%)"


def _draw_status_bar(state: _State) -> None:
    """Details on the left, preview caching progress right-aligned."""
    imgui.separator()
    _ensure_selection(state)
    left = _status_line(state)
    imgui.text(left)

    cached = state.thumbs.cached_count if state.thumbs else 0
    right = _cache_status(min(cached, len(state.items)), len(state.items))
    if not right:
        return

    padding = imgui.get_style().window_padding.x
    left_end = imgui.calc_text_size(left).x + padding * 2
    right_start = imgui.get_window_width() - imgui.calc_text_size(right).x - padding
    imgui.same_line(max(left_end, right_start))
    imgui.text_disabled(right)


def _draw(state: _State) -> None:
    """Draws one frame: a full-viewport window with sidebar and tabbed grid."""
    if state.quit_requested:
        hello_imgui.get_runner_params().app_shall_exit = True

    for cache in (state.thumbs, state.full):
        if cache is not None:
            cache.poll()
    _handle_keys(state)

    viewport = imgui.get_main_viewport()
    imgui.set_next_window_pos(viewport.work_pos)
    imgui.set_next_window_size(viewport.work_size)
    flags = _flags(
        imgui.WindowFlags_.no_decoration,
        imgui.WindowFlags_.no_move,
        imgui.WindowFlags_.no_saved_settings,
    )
    imgui.begin("##wpgui", None, flags)

    fullscreen = state.viewing and state.view_mode is not ViewMode.WINDOW
    body_height = 0 if fullscreen else -imgui.get_frame_height_with_spacing()
    if state.viewing:
        if imgui.begin_child("##viewer", _vec(0, body_height)):
            _draw_viewer(state)
        imgui.end_child()
    else:
        _draw_sidebar_pane(state, body_height)

        imgui.same_line()
        if imgui.begin_child("##main", _vec(0, body_height)):
            _draw_tabs(state)
        imgui.end_child()

    if not fullscreen:
        _draw_status_bar(state)
    _draw_dialog(state)

    imgui.end()


@click.command()
@click.option(
    "--clean",
    is_flag=True,
    default=False,
    help="Delete cached previews of images that no longer exist, then exit.",
)
@click.option(
    "--purge",
    is_flag=True,
    default=False,
    help="Empty the wpsrt cache directory, then exit.",
)
def main(clean: bool, purge: bool) -> None:
    """Browse tagged wallpapers in a filterable SFW/NSFW gallery."""
    if purge:
        click.echo(f"Purged {thumbcache.purge_cache()} file(s) from the cache")
        return
    if clean:
        click.echo(f"Removed {thumbcache.clean_cache()} orphaned preview(s)")
        return

    thumbcache.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    state = _State(items=load_items())
    if not state.items:
        logger.warning("Hash database is empty; run `wphash` and `wphash -m tag`")
    logger.info("key-handler: %s", handler_path())

    def _init() -> None:
        # GL context exists only once the window is up.
        state.thumbs = ThumbnailCache(use_disk_cache=True)
        _start_caching(state)
        state.full = ThumbnailCache(FULL_SIZE, MAX_FULL_TEXTURES)

    def _shutdown() -> None:
        if state.thumbs is not None:
            state.thumbs.close()
        if state.full is not None:
            state.full.close()
        state.runner.shutdown(wait=False)

    params = hello_imgui.RunnerParams()
    params.app_window_params.window_title = WINDOW_TITLE
    params.app_window_params.window_geometry.size = WINDOW_SIZE
    INI_FILE.parent.mkdir(parents=True, exist_ok=True)
    params.ini_folder_type = hello_imgui.IniFolderType.absolute_path
    params.ini_filename = str(INI_FILE)
    params.callbacks.post_init = _init
    params.callbacks.before_exit = _shutdown
    params.callbacks.show_gui = lambda: _draw(state)
    immapp.run(params)
