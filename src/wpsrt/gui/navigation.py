"""Vim-style cursor movement over a grid of ``count`` items.

Pure index math, free of any GUI code:

    columns = 4, count = 10      j: down one row    k: up one row
     0  1  2  3                  h/l: left/right    0/$: row start/end
     4  5  6  7                  gg/G: first/last   ^d/^u: half page
                                 J/K: full page
     8  9
"""

from __future__ import annotations

import enum


class Motion(enum.Enum):
    LEFT = enum.auto()
    RIGHT = enum.auto()
    UP = enum.auto()
    DOWN = enum.auto()
    FIRST = enum.auto()
    LAST = enum.auto()
    ROW_START = enum.auto()
    ROW_END = enum.auto()
    HALF_PAGE_UP = enum.auto()
    HALF_PAGE_DOWN = enum.auto()
    PAGE_UP = enum.auto()
    PAGE_DOWN = enum.auto()


def move_index(
    current: int | None,
    count: int,
    columns: int,
    motion: Motion,
    page_rows: int = 1,
) -> int:
    """Returns the new cursor index after ``motion``.

    Args:
        current: Cursor index, or None when nothing is selected.
        count: Number of items; must be positive.
        columns: Items per row.
        motion: The movement to apply.
        page_rows: Visible rows, used by the page motions.

    Returns:
        An index in ``0..count-1``. Moves past an edge stay put; moving
        down into a short last row lands on its last item.
    """
    last = count - 1
    if current is None:
        return last if motion is Motion.LAST else 0

    row_start = current - current % columns
    half_page = max(page_rows // 2, 1) * columns
    page = max(page_rows, 1) * columns

    match motion:
        case Motion.LEFT:
            return max(current - 1, 0)
        case Motion.RIGHT:
            return min(current + 1, last)
        case Motion.UP:
            return current - columns if current >= columns else current
        case Motion.DOWN:
            if current + columns <= last:
                return current + columns
            return last if row_start + columns <= last else current
        case Motion.FIRST:
            return 0
        case Motion.LAST:
            return last
        case Motion.ROW_START:
            return row_start
        case Motion.ROW_END:
            return min(row_start + columns - 1, last)
        case Motion.HALF_PAGE_UP:
            return current - half_page if current >= half_page else current % columns
        case Motion.HALF_PAGE_DOWN:
            return min(current + half_page, last)
        case Motion.PAGE_UP:
            return current - page if current >= page else current % columns
        case Motion.PAGE_DOWN:
            return min(current + page, last)
