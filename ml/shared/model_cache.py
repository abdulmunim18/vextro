"""Remember a loaded model until the files it came from change.

The cache lives in this process. A missing file is not stored, so an artifact
that is added later can still be loaded. Callers must not change a cached object.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

_CACHE: dict[tuple[object, ...], object] = {}


def file_stamp(path: Path) -> tuple[str, int, int] | None:
    """Return a stable identity for one file, or None when the file is absent."""

    if not path.is_file():
        return None
    stat = path.stat()
    return (str(path.resolve()), stat.st_mtime_ns, stat.st_size)


def cached(key: tuple[object, ...], loader: Callable[[], object]) -> object:
    """Return the stored value for key, loading it once."""

    found = _CACHE.get(key)
    if found is not None:
        return found
    value = loader()
    _CACHE[key] = value
    return value


def drop_cached(key: tuple[object, ...] | None = None) -> None:
    """Forget one cached model, or every cached model when key is omitted."""

    if key is None:
        _CACHE.clear()
        return
    _CACHE.pop(key, None)
