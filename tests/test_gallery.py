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


def test_add_tag_persists_and_returns_updated_item(monkeypatch: pytest.MonkeyPatch):
    stored: list = []
    monkeypatch.setattr(
        hashing, "store_image_tags", lambda path, tags: stored.append((path, tags))
    )
    item = GalleryItem(Path("/r/SFW/a.jpg"), Rating.SFW, (("sky", 0.7),))

    updated = gallery.add_tag(item, "sea")

    assert stored == [(item.path, [("sea", gallery.MANUAL_CONFIDENCE)])]
    assert updated.tags == (("sea", gallery.MANUAL_CONFIDENCE), ("sky", 0.7))


def test_add_tag_replaces_existing_confidence(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(hashing, "store_image_tags", lambda path, tags: None)
    item = GalleryItem(Path("/r/SFW/a.jpg"), Rating.SFW, (("sky", 0.7),))

    updated = gallery.add_tag(item, "sky")

    assert updated.tags == (("sky", gallery.MANUAL_CONFIDENCE),)


def test_remove_tag_persists_and_returns_updated_item(
    monkeypatch: pytest.MonkeyPatch,
):
    removed: list = []
    monkeypatch.setattr(
        hashing, "remove_image_tag", lambda path, tag: removed.append((path, tag))
    )
    item = GalleryItem(Path("/r/SFW/a.jpg"), Rating.SFW, (("sky", 0.7), ("sea", 0.6)))

    updated = gallery.remove_tag(item, "sky")

    assert removed == [(item.path, "sky")]
    assert updated.tags == (("sea", 0.6),)


def test_delete_item_removes_file_and_db_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    path = tmp_path / "a.jpg"
    path.write_bytes(b"x")
    forgotten: list[Path] = []
    monkeypatch.setattr(hashing, "delete_image", forgotten.append)

    gallery.delete_item(_item(str(path)))

    assert not path.exists()
    assert forgotten == [path]
