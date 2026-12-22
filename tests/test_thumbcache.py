from __future__ import annotations

import os
from pathlib import Path

import pytest
from click.testing import CliRunner
from PIL import Image

from wpsrt.gui import app
from wpsrt.tools import thumbcache

SIZE = 64


@pytest.fixture
def cache(temp_dir: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = temp_dir / "cache" / "wpsrt"
    monkeypatch.setattr(thumbcache, "CACHE_DIR", root)
    monkeypatch.setattr(thumbcache, "THUMB_DIR", root / "thumbnails")
    return root


def _image(path: Path, size: tuple[int, int] = (400, 200)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, "red").save(path)
    return path


def test_load_thumbnail_downsizes_and_writes_cache(cache: Path, temp_dir: Path):
    source = _image(temp_dir / "pics" / "a.png")

    thumb = thumbcache.load_thumbnail(source, SIZE)

    assert thumb.size == (SIZE, SIZE // 2)
    cached = thumbcache.cache_path(source, SIZE)
    assert cached.is_file()
    assert cached.is_relative_to(cache)


def test_load_thumbnail_reuses_fresh_cache(cache: Path, temp_dir: Path):
    source = _image(temp_dir / "a.png")
    thumbcache.load_thumbnail(source, SIZE)
    cached = thumbcache.cache_path(source, SIZE)
    marker = cached.stat().st_mtime_ns

    thumbcache.load_thumbnail(source, SIZE)

    assert cached.stat().st_mtime_ns == marker


def test_load_thumbnail_regenerates_when_source_is_newer(cache: Path, temp_dir: Path):
    source = _image(temp_dir / "a.png")
    thumbcache.load_thumbnail(source, SIZE)
    _image(source, (200, 400))
    future = thumbcache.cache_path(source, SIZE).stat().st_mtime + 10
    os.utime(source, (future, future))

    thumb = thumbcache.load_thumbnail(source, SIZE)

    assert thumb.size == (SIZE // 2, SIZE)


def test_load_thumbnail_survives_corrupt_cache(cache: Path, temp_dir: Path):
    source = _image(temp_dir / "a.png")
    thumbcache.load_thumbnail(source, SIZE)
    thumbcache.cache_path(source, SIZE).write_bytes(b"garbage")

    thumb = thumbcache.load_thumbnail(source, SIZE)

    assert thumb.size == (SIZE, SIZE // 2)


def test_load_thumbnail_unreadable_source_raises(cache: Path, temp_dir: Path):
    broken = temp_dir / "broken.png"
    broken.write_text("nope")

    with pytest.raises(OSError):
        thumbcache.load_thumbnail(broken, SIZE)


def test_clean_cache_removes_previews_of_missing_originals(cache: Path, temp_dir: Path):
    keep = _image(temp_dir / "keep" / "a.png")
    gone = _image(temp_dir / "gone" / "b.png")
    thumbcache.load_thumbnail(keep, SIZE)
    thumbcache.load_thumbnail(gone, SIZE)
    gone.unlink()

    removed = thumbcache.clean_cache()

    assert removed == 1
    assert thumbcache.cache_path(keep, SIZE).is_file()
    assert not thumbcache.cache_path(gone, SIZE).exists()
    assert not thumbcache.cache_path(gone, SIZE).parent.exists()


def test_clean_cache_without_cache_dir_is_noop(cache: Path):
    assert thumbcache.clean_cache() == 0


def test_purge_cache_empties_directory_but_keeps_it(cache: Path, temp_dir: Path):
    source = _image(temp_dir / "a.png")
    thumbcache.load_thumbnail(source, SIZE)
    (cache / "other.txt").write_text("x")

    removed = thumbcache.purge_cache()

    assert removed == 2
    assert cache.is_dir()
    assert list(cache.iterdir()) == []


def test_wpgui_clean_and_purge_exit_without_starting_gui(
    cache: Path, temp_dir: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(app, "load_items", lambda: pytest.fail("GUI must not start"))
    gone = _image(temp_dir / "gone.png")
    thumbcache.load_thumbnail(gone, SIZE)
    gone.unlink()
    runner = CliRunner()

    clean = runner.invoke(app.main, ["--clean"])
    purge = runner.invoke(app.main, ["--purge"])

    assert clean.exit_code == 0
    assert "1" in clean.output
    assert purge.exit_code == 0
    assert list(cache.iterdir()) == []


def _wait_for(condition, timeout: float = 5.0) -> bool:
    import time

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.01)
    return False


def test_is_fresh_tracks_cache_state(cache: Path, temp_dir: Path):
    source = _image(temp_dir / "a.png")
    assert not thumbcache.is_fresh(source, SIZE)

    thumbcache.load_thumbnail(source, SIZE)
    assert thumbcache.is_fresh(source, SIZE)

    future = thumbcache.cache_path(source, SIZE).stat().st_mtime + 10
    os.utime(source, (future, future))
    assert not thumbcache.is_fresh(source, SIZE)
    assert not thumbcache.is_fresh(temp_dir / "missing.png", SIZE)


def test_thumbnail_cache_counts_existing_previews_after_scan(
    cache: Path, temp_dir: Path
):
    from wpsrt.gui.thumbnails import ThumbnailCache

    done = _image(temp_dir / "done.png")
    todo = _image(temp_dir / "todo.png")
    thumbcache.load_thumbnail(done, SIZE)
    thumbs = ThumbnailCache(SIZE, use_disk_cache=True)

    thumbs.scan([done, todo])

    assert _wait_for(lambda: thumbs.cached_count == 1)
    thumbs.close()


def test_thumbnail_cache_counts_newly_cached_preview(cache: Path, temp_dir: Path):
    from wpsrt.gui.thumbnails import ThumbnailCache

    source = _image(temp_dir / "a.png")
    thumbs = ThumbnailCache(SIZE, use_disk_cache=True)

    thumbs.get(source)

    assert _wait_for(lambda: thumbs.cached_count == 1)
    assert thumbcache.is_fresh(source, SIZE)
    thumbs.close()


def test_cache_status_text_shows_count_and_percent():
    from wpsrt.gui import app

    assert app._cache_status(5, 20) == "Previews 5/20 (25%)"
    assert app._cache_status(0, 0) == ""


def test_precache_builds_all_previews_in_background(cache: Path, temp_dir: Path):
    from wpsrt.gui.thumbnails import ThumbnailCache

    sources = [_image(temp_dir / f"{name}.png") for name in "abc"]
    thumbs = ThumbnailCache(SIZE, use_disk_cache=True)

    thumbs.precache(sources)

    assert _wait_for(lambda: thumbs.cached_count == 3)
    assert all(thumbcache.is_fresh(source, SIZE) for source in sources)
    thumbs.close()


def test_precache_skips_unreadable_images_and_continues(cache: Path, temp_dir: Path):
    from wpsrt.gui.thumbnails import ThumbnailCache

    broken = temp_dir / "broken.png"
    broken.write_text("nope")
    good = _image(temp_dir / "good.png")
    thumbs = ThumbnailCache(SIZE, use_disk_cache=True)

    thumbs.precache([broken, temp_dir / "missing.png", good])

    assert _wait_for(lambda: thumbs.cached_count == 1)
    thumbs.close()


def test_precache_counts_fresh_previews_without_rewriting(cache: Path, temp_dir: Path):
    from wpsrt.gui.thumbnails import ThumbnailCache

    source = _image(temp_dir / "a.png")
    thumbcache.load_thumbnail(source, SIZE)
    marker = thumbcache.cache_path(source, SIZE).stat().st_mtime_ns
    thumbs = ThumbnailCache(SIZE, use_disk_cache=True)

    thumbs.precache([source, source])

    assert _wait_for(lambda: thumbs.cached_count == 1)
    assert thumbcache.cache_path(source, SIZE).stat().st_mtime_ns == marker
    thumbs.close()


def test_precache_is_disabled_without_disk_cache(cache: Path, temp_dir: Path):
    from wpsrt.gui.thumbnails import ThumbnailCache

    source = _image(temp_dir / "a.png")
    thumbs = ThumbnailCache(SIZE)

    thumbs.precache([source])

    assert thumbs.cached_count == 0
    assert not thumbcache.cache_path(source, SIZE).exists()
    thumbs.close()
