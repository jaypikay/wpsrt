from __future__ import annotations

from pathlib import Path

import pytest

from wpsrt.tools import gallery, hashing
from wpsrt.tools.gallery import GalleryItem, Rating


def _item(path: str, *tags: str) -> GalleryItem:
    return GalleryItem(
        Path(path), gallery.rating_of(Path(path)), tuple((t, 0.9) for t in tags)
    )


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("/w/rating/NSFW/a.jpg", Rating.NSFW),
        ("/w/rating/SFW/a.jpg", Rating.SFW),
        ("/w/rating/nsfw/a.jpg", Rating.NSFW),
        ("/w/other/a.jpg", Rating.UNRATED),
        ("/w/NSFW.jpg", Rating.UNRATED),
    ],
)
def test_rating_of_uses_folder_name(path: str, expected: Rating):
    assert gallery.rating_of(Path(path)) is expected


def test_filter_items_requires_all_tags_within_rating():
    items = [
        _item("/r/SFW/a.jpg", "sky", "sea"),
        _item("/r/SFW/b.jpg", "sky"),
        _item("/r/NSFW/c.jpg", "sky", "sea"),
    ]

    result = gallery.filter_items(items, Rating.SFW, {"sky", "sea"})

    assert [item.path.name for item in result] == ["a.jpg"]


def test_tag_counts_sorted_by_count_then_name():
    items = [_item("/r/SFW/a.jpg", "b", "a"), _item("/r/SFW/b.jpg", "b")]

    assert gallery.tag_counts(items) == [("b", 2), ("a", 1)]


def test_load_items_reads_tags_from_database(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(
        hashing,
        "fetch_image_tags",
        lambda: {"/r/SFW/a.jpg": [("sky", 0.8)], "/r/NSFW/b.jpg": []},
    )

    items = gallery.load_items()

    assert [(i.path.name, i.rating, i.tags) for i in items] == [
        ("b.jpg", Rating.NSFW, ()),
        ("a.jpg", Rating.SFW, (("sky", 0.8),)),
    ]


@pytest.mark.parametrize(
    ("size", "expected"),
    [(0, "0 B"), (1023, "1023 B"), (1024, "1.0 KB"), (2411724, "2.3 MB")],
)
def test_format_size_uses_binary_units(size: int, expected: str):
    assert gallery.format_size(size) == expected


def test_image_info_reads_size_and_resolution(sample_image: Path):
    gallery.image_info.cache_clear()

    info = gallery.image_info(sample_image)

    assert info.size_bytes == sample_image.stat().st_size
    assert info.resolution is not None


def test_image_info_handles_missing_file(temp_dir: Path):
    info = gallery.image_info(temp_dir / "missing.jpg")

    assert info == gallery.ImageInfo(None, None)
