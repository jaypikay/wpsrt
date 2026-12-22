"""Asynchronous thumbnail loading and GPU texture cache for the gallery.

Decoding runs on worker threads. Texture upload and release need the OpenGL
context, so they only happen in :meth:`ThumbnailCache.poll`, called from the
GUI thread once per frame:

    request(path) -> worker decodes -> queue -> poll() uploads -> get(path)
"""

from __future__ import annotations

import logging
import queue
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from imgui_bundle import immvision
from PIL import Image

from wpsrt.tools.thumbcache import is_fresh, load_thumbnail

logger = logging.getLogger(__name__)

THUMB_SIZE = 384
FULL_SIZE = 4096
WORKER_COUNT = 4
BACKGROUND_WORKERS = 2
MAX_TEXTURES = 600
MAX_FULL_TEXTURES = 5
UPLOADS_PER_FRAME = 8


class ThumbnailCache:
    """Loads images in the background and keeps an LRU of textures.

    Args:
        max_side: Longest edge images are downscaled to.
        max_textures: Textures kept before the least recently used is freed.
        use_disk_cache: Keep decoded previews in ``~/.cache/wpsrt``. Meant
            for small thumbnails; full-size images are not worth caching.
    """

    def __init__(
        self,
        max_side: int = THUMB_SIZE,
        max_textures: int = MAX_TEXTURES,
        use_disk_cache: bool = False,
    ) -> None:
        self._use_disk_cache = use_disk_cache
        self._max_side = max_side
        self._max_textures = max_textures
        self._pool = ThreadPoolExecutor(max_workers=WORKER_COUNT)
        # Separate pool: precaching must never queue ahead of visible rows.
        self._background = ThreadPoolExecutor(max_workers=BACKGROUND_WORKERS)
        self._queued: set[Path] = set()
        self._decoded: queue.Queue[tuple[Path, np.ndarray | None]] = queue.Queue()
        self._pending: set[Path] = set()
        self._textures: OrderedDict[Path, immvision.GlTexture] = OrderedDict()
        self._failed: set[Path] = set()
        self._cached: set[Path] = set()

    def get(self, path: Path) -> immvision.GlTexture | None:
        """Returns the texture for ``path``, requesting a load if missing."""
        texture = self._textures.get(path)
        if texture is not None:
            self._textures.move_to_end(path)
            return texture

        if path in self._pending or path in self._failed:
            return None

        self._pending.add(path)
        self._pool.submit(self._decode, path)
        return None

    def poll(self) -> None:
        """Uploads decoded thumbnails and evicts the least recently used."""
        for _ in range(UPLOADS_PER_FRAME):
            try:
                path, pixels = self._decoded.get_nowait()
            except queue.Empty:
                break

            self._pending.discard(path)
            if pixels is None:
                self._failed.add(path)
                continue
            self._textures[path] = immvision.GlTexture(pixels)

        while len(self._textures) > self._max_textures:
            self._textures.popitem(last=False)

    @property
    def cached_count(self) -> int:
        """Number of known images with a fresh preview on disk."""
        return len(self._cached)

    def scan(self, paths: list[Path]) -> None:
        """Counts previews already on disk, in the background."""
        if self._use_disk_cache:
            self._pool.submit(self._scan, list(paths))

    def precache(self, paths: list[Path]) -> None:
        """Builds missing disk previews in the background, in the given order."""
        if not self._use_disk_cache:
            return

        for path in paths:
            if path in self._queued:
                continue
            self._queued.add(path)
            self._background.submit(self._precache, path)

    def close(self) -> None:
        """Stops the workers without waiting for queued decodes."""
        self._pool.shutdown(wait=False, cancel_futures=True)
        self._background.shutdown(wait=False, cancel_futures=True)

    def _scan(self, paths: list[Path]) -> None:
        """Worker: marks every path that already has a fresh preview."""
        self._cached.update(path for path in paths if is_fresh(path, self._max_side))

    def _precache(self, path: Path) -> None:
        """Background worker: ensures ``path`` has a fresh disk preview."""
        if path in self._cached:
            return

        try:
            load_thumbnail(path, self._max_side)
        except (OSError, Image.DecompressionBombError):
            logger.debug("Cannot precache preview: %s", path)
            return
        self._cached.add(path)

    def _decode(self, path: Path) -> None:
        """Worker: decodes ``path`` into an RGBA array, ``None`` on failure."""
        try:
            if self._use_disk_cache:
                pixels = np.asarray(load_thumbnail(path, self._max_side))
                self._cached.add(path)
            else:
                with Image.open(path) as image:
                    image.draft("RGB", (self._max_side, self._max_side))
                    image.thumbnail((self._max_side, self._max_side))
                    pixels = np.asarray(image.convert("RGBA"))
        except (OSError, Image.DecompressionBombError):
            logger.warning("Cannot load thumbnail: %s", path)
            pixels = None
        self._decoded.put((path, pixels))
