"""Gallery data model: rated, tagged images and their filtering.

Sits between the hash database and the GUI so the GUI never touches SQL.
"""

from __future__ import annotations

import enum
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

from PIL import Image

from wpsrt.tools import hashing

BYTE_UNITS = ("B", "KB", "MB", "GB")
BYTES_PER_UNIT = 1024
INFO_CACHE_SIZE = 2048
MANUAL_CONFIDENCE = 1.0


class Rating(enum.Enum):
    """Content rating derived from the sorted folder an image lives in."""

    SFW = "SFW"
    NSFW = "NSFW"
    UNRATED = "Unrated"


@dataclass(frozen=True)
class GalleryItem:
    """An image with its rating and tags (descending by confidence)."""

    path: Path
    rating: Rating
    tags: tuple[tuple[str, float], ...]


def rating_of(path: Path) -> Rating:
    """Derives the rating from a ``NSFW`` or ``SFW`` path component.

    Example: ``.../rating/NSFW/a.jpg`` -> ``Rating.NSFW``.
    """
    parts = {part.upper() for part in path.parts[:-1]}
    if Rating.NSFW.value in parts:
        return Rating.NSFW
    if Rating.SFW.value in parts:
        return Rating.SFW
    return Rating.UNRATED


def load_items() -> list[GalleryItem]:
    """Loads all hashed images from the database, sorted by path."""
    return [
        GalleryItem(Path(name), rating_of(Path(name)), tuple(tags))
        for name, tags in sorted(hashing.fetch_image_tags().items())
    ]


def add_tag(item: GalleryItem, tag: str) -> GalleryItem:
    """Stores a manual tag (full confidence) and returns the updated item."""
    hashing.store_image_tags(item.path, [(tag, MANUAL_CONFIDENCE)])
    others = tuple(entry for entry in item.tags if entry[0] != tag)
    return replace(item, tags=((tag, MANUAL_CONFIDENCE), *others))


def remove_tag(item: GalleryItem, tag: str) -> GalleryItem:
    """Unlinks a tag from the image and returns the updated item."""
    hashing.remove_image_tag(item.path, tag)
    return replace(item, tags=tuple(entry for entry in item.tags if entry[0] != tag))


def delete_item(item: GalleryItem) -> None:
    """Deletes the image file, then drops it from the hash database.

    Raises:
        OSError: If the file cannot be removed; the database is untouched.
    """
    item.path.unlink(missing_ok=True)
    hashing.delete_image(item.path)


def filter_items(
    items: Iterable[GalleryItem], rating: Rating, required_tags: set[str]
) -> list[GalleryItem]:
    """Returns items of a rating that carry all ``required_tags``."""
    return [
        item
        for item in items
        if item.rating is rating and required_tags <= {tag for tag, _ in item.tags}
    ]


def tag_counts(items: Iterable[GalleryItem]) -> list[tuple[str, int]]:
    """Counts tag usage, descending by count then name."""
    counter = Counter(tag for item in items for tag, _ in item.tags)
    return sorted(counter.items(), key=lambda entry: (-entry[1], entry[0]))


@dataclass(frozen=True)
class ImageInfo:
    """File size and pixel resolution; None where unreadable."""

    size_bytes: int | None
    resolution: tuple[int, int] | None


@lru_cache(maxsize=INFO_CACHE_SIZE)
def image_info(path: Path) -> ImageInfo:
    """Reads size and resolution from disk; only the image header is parsed."""
    try:
        size_bytes = path.stat().st_size
    except OSError:
        return ImageInfo(None, None)

    try:
        with Image.open(path) as image:
            return ImageInfo(size_bytes, image.size)
    except (OSError, Image.DecompressionBombError):
        return ImageInfo(size_bytes, None)


def format_size(size_bytes: int) -> str:
    """Formats bytes for humans, e.g. ``2411724`` -> ``"2.3 MB"``."""
    size = float(size_bytes)
    for unit in BYTE_UNITS[:-1]:
        if size < BYTES_PER_UNIT:
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= BYTES_PER_UNIT
    return f"{size:.1f} {BYTE_UNITS[-1]}"
