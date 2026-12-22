"""On-disk thumbnail cache in the style of sxiv.

Previews mirror the original path below the cache directory:

    ~/.cache/wpsrt/thumbnails/<size>/<original path>.png
    e.g. /home/jpk/Pictures/a.jpg
      -> ~/.cache/wpsrt/thumbnails/384/home/jpk/Pictures/a.jpg.png

A preview is fresh while it is not older than its original. Mirroring the
path lets :func:`clean_cache` find previews whose original is gone.
"""

from __future__ import annotations

import logging
import os
import shutil
from pathlib import Path
from uuid import uuid4

from PIL import Image
from xdg_base_dirs import xdg_cache_home

logger = logging.getLogger(__name__)

CACHE_DIR = xdg_cache_home() / "wpsrt"
THUMB_DIR = CACHE_DIR / "thumbnails"
PREVIEW_SUFFIX = ".png"
TEMP_SUFFIX = ".tmp"


def cache_path(source: Path, max_side: int) -> Path:
    """Returns where the preview of ``source`` is stored."""
    relative = Path(*source.absolute().parts[1:])
    return THUMB_DIR / str(max_side) / f"{relative}{PREVIEW_SUFFIX}"


def _read_fresh(cached: Path, source_mtime_ns: int) -> Image.Image | None:
    """Returns the cached preview, or None if missing, stale or corrupt."""
    try:
        if cached.stat().st_mtime_ns < source_mtime_ns:
            return None
        with Image.open(cached) as image:
            return image.convert("RGBA")
    except OSError:
        return None


def is_fresh(source: Path, max_side: int) -> bool:
    """Reports whether an up-to-date preview of ``source`` is cached."""
    try:
        cached_mtime = cache_path(source, max_side).stat().st_mtime_ns
        return cached_mtime >= source.stat().st_mtime_ns
    except OSError:
        return False


def _store(cached: Path, thumb: Image.Image) -> None:
    """Writes a preview atomically so readers never see a partial file."""
    temp = cached.with_name(f"{cached.name}.{uuid4().hex}{TEMP_SUFFIX}")
    try:
        cached.parent.mkdir(parents=True, exist_ok=True)
        thumb.save(temp, format="PNG")
        os.replace(temp, cached)
    except OSError:
        logger.warning("Cannot cache preview: %s", cached)
        temp.unlink(missing_ok=True)


def load_thumbnail(source: Path, max_side: int) -> Image.Image:
    """Returns an RGBA preview of ``source``, using the disk cache.

    Args:
        source: Path of the original image.
        max_side: Longest edge of the preview in pixels.

    Returns:
        The preview image.

    Raises:
        OSError: If the original cannot be read as an image.
    """
    cached = cache_path(source, max_side)
    source_mtime_ns = source.stat().st_mtime_ns
    thumb = _read_fresh(cached, source_mtime_ns)
    if thumb is not None:
        return thumb

    with Image.open(source) as image:
        image.draft("RGB", (max_side, max_side))
        image.thumbnail((max_side, max_side))
        thumb = image.convert("RGBA")
    _store(cached, thumb)
    return thumb


def _original_of(cached: Path) -> Path:
    """Maps a preview back to its original: strips size dir and suffix."""
    relative = cached.relative_to(THUMB_DIR)
    original = Path("/", *relative.parts[1:])
    return original.with_name(original.name.removesuffix(PREVIEW_SUFFIX))


def _prune_empty_dirs(root: Path) -> None:
    for directory in sorted(root.rglob("*"), reverse=True):
        if directory.is_dir() and not any(directory.iterdir()):
            directory.rmdir()


def clean_cache() -> int:
    """Deletes previews whose original image no longer exists.

    Returns:
        The number of previews removed.
    """
    if not THUMB_DIR.is_dir():
        return 0

    removed = 0
    for cached in THUMB_DIR.rglob(f"*{PREVIEW_SUFFIX}"):
        if _original_of(cached).exists():
            continue
        cached.unlink(missing_ok=True)
        removed += 1

    _prune_empty_dirs(THUMB_DIR)
    return removed


def purge_cache() -> int:
    """Empties the wpsrt cache directory, keeping the directory itself.

    Returns:
        The number of files removed.
    """
    if not CACHE_DIR.is_dir():
        return 0

    removed = sum(1 for entry in CACHE_DIR.rglob("*") if entry.is_file())
    for entry in CACHE_DIR.iterdir():
        if entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry)
            continue
        entry.unlink()
    return removed
