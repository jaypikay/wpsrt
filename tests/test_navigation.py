from __future__ import annotations

import pytest

from wpsrt.gui.navigation import Motion, move_index

COUNT = 10
COLUMNS = 4


@pytest.mark.parametrize(
    ("current", "motion", "expected"),
    [
        (None, Motion.DOWN, 0),
        (None, Motion.LAST, 9),
        (5, Motion.LEFT, 4),
        (0, Motion.LEFT, 0),
        (9, Motion.RIGHT, 9),
        (5, Motion.UP, 1),
        (1, Motion.UP, 1),
        (5, Motion.DOWN, 9),
        (7, Motion.DOWN, 9),
        (9, Motion.DOWN, 9),
        (6, Motion.ROW_START, 4),
        (5, Motion.ROW_END, 7),
        (9, Motion.ROW_END, 9),
        (6, Motion.FIRST, 0),
        (6, Motion.LAST, 9),
    ],
)
def test_move_index_moves_like_vim(current: int | None, motion: Motion, expected: int):
    assert move_index(current, COUNT, COLUMNS, motion) == expected


def test_move_index_half_page_keeps_column_and_clamps():
    assert move_index(1, COUNT, COLUMNS, Motion.HALF_PAGE_DOWN, page_rows=2) == 5
    assert move_index(9, COUNT, COLUMNS, Motion.HALF_PAGE_DOWN, page_rows=8) == 9
    assert move_index(5, COUNT, COLUMNS, Motion.HALF_PAGE_UP, page_rows=8) == 1


def test_page_down_moves_a_full_page() -> None:
    assert move_index(1, COUNT, COLUMNS, Motion.PAGE_DOWN, page_rows=2) == 9
    assert move_index(9, COUNT, COLUMNS, Motion.PAGE_DOWN, page_rows=8) == 9


def test_page_up_moves_a_full_page() -> None:
    assert move_index(9, COUNT, COLUMNS, Motion.PAGE_UP, page_rows=2) == 1
    assert move_index(5, COUNT, COLUMNS, Motion.PAGE_UP, page_rows=8) == 1
