"""Read ``vextro_scraper/.env`` into the environment.

The scraper is started in three ways: by hand, by the scheduler, and by the
API when ``SCRAPER_AUTOSTART_WITH_API`` is on. Only the first sees settings
typed into a terminal, so proxy rotation and other scraper settings live in
this one file instead. A variable already set in the environment wins over
the file. ``VEXTRO_SCRAPER_ENV_FILE`` names another file; set it empty to
read none (the tests do).
"""

from __future__ import annotations

import os
from pathlib import Path

DEFAULT_ENV_FILE = Path(__file__).resolve().parents[1] / '.env'


def load_local_env(path: str | Path | None = None) -> list[str]:
    """Set every KEY=VALUE from the file that is not already set; return their names."""

    if path is None:
        configured = os.environ.get('VEXTRO_SCRAPER_ENV_FILE')
        if configured == '':
            return []
        path = configured or DEFAULT_ENV_FILE
    path = Path(path)
    if not path.is_file():
        return []
    loaded = []
    for raw in path.read_text(encoding='utf-8-sig').splitlines():
        line = raw.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        key = key.strip()
        if key.startswith('export '):
            key = key[7:].strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in '"\'':
            value = value[1:-1]
        if key and key not in os.environ:
            os.environ[key] = value
            loaded.append(key)
    return loaded
