"""Run missing categories first; prevent automatic sleep for this process only."""
import ctypes
import os
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[1]
os.chdir(root / 'backend')
sys.path.insert(0, str(root / 'backend'))
from app.core.config import settings
from app.core.database import engine
from sqlalchemy import text

with engine.connect() as connection:
    connection.execute(text('select 1'))
engine.dispose()
if not settings.ingestion_api_key:
    raise RuntimeError('Missing ingestion key')
os.environ['INGESTION_API_KEY'] = settings.ingestion_api_key
os.environ['VEXTRO_API_URL'] = 'http://127.0.0.1:8000'
os.environ['VEXTRO_SCRAPE_TRIGGER'] = 'manual'
os.chdir(root / 'vextro_scraper')
sys.path.insert(0, str(root / 'vextro_scraper'))
from vextro_scraper.scheduler import DEFAULT_SPIDERS, main

# First fill empty categories, then retry the interrupted/pending tablets.
selected = DEFAULT_SPIDERS if '--all' in sys.argv else DEFAULT_SPIDERS[6:] + DEFAULT_SPIDERS[4:6]
os.environ['SCRAPER_SPIDERS'] = ','.join(selected)
sys.argv = [sys.argv[0], '--once']
if not ctypes.windll.kernel32.SetThreadExecutionState(0x80000001):
    raise RuntimeError('Could not prevent automatic sleep')
print('Automatic sleep prevention active for this run; display may turn off.', flush=True)
try:
    raise SystemExit(main())
finally:
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
