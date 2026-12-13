# VEXTRO Deployment and Demo Reliability

## Docker startup

1. Copy `.env.docker.example` to `.env.docker` and replace every secret.
2. Build and start the stack:

   ```powershell
   docker compose --env-file .env.docker up --build -d
   ```

3. Open `http://localhost:8080` and verify:

   ```powershell
   Invoke-RestMethod http://localhost:8080/api/v1/platforms
   ```

   An answer, even an empty list, means that the API is running and can read the database. If it fails, run `docker compose --env-file .env.docker logs backend`.

The backend image is built from the project root, because it needs both `backend/` and `ml/`. The root `.dockerignore` decides which files Docker receives. It keeps out `.env` files, database files and backups. The saved demand models make the image more than 1 GB larger.

The image does not include PyTorch or transformers, so review sentiment shows as unavailable. Everything else starts without them.

The backend container applies Alembic migrations before starting. PostgreSQL data is stored in the named `vextro_postgres_data` volume.

## Safe shutdown and backup

Stop services without deleting database data:

```powershell
docker compose --env-file .env.docker down
```

Create a logical backup:

```powershell
docker compose --env-file .env.docker exec -T db pg_dump -U vextro_app -d vextro_db > vextro-backup.sql
```

Do not use `down -v` unless the named database volume is intentionally being deleted and a verified backup exists.

## Scheduled database backups

`scripts/db_backup.py` backs up the database the API uses (read from `backend/.env`) to `backups/`:

```powershell
python scripts\db_backup.py
```

What one run does:

1. Writes a `pg_dump` custom-format archive under a temporary name.
2. Asks `pg_restore` to list the archive. An archive that cannot be read back, or that holds no table data, is deleted and the run fails.
3. Gives the archive its final name, `<database>_<date>_<time>.dump`.
4. Removes this database's older backups beyond the newest 14 (`--keep`, or `BACKUP_KEEP`). Files it did not write are never touched.
5. Appends one line to `backups/backup_history.log`.

The exit code is 0 only when a verified backup exists, so a scheduler can tell a failure from a success. The password is passed in the process environment, never on the command line.

Schedule it once per machine.

Windows (Task Scheduler, daily, and as soon as the machine is next on if it was off at that time):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install-backup-schedule.ps1 -At 13:00 -Keep 14
```

`-Remove` deletes the schedule and leaves the backups. `-WhatIf` shows what would be registered.

Linux (cron, 02:00 daily):

```bash
0 2 * * * cd /path/to/vextro && backend/.venv/bin/python scripts/db_backup.py >> backups/cron.log 2>&1
```

Optional settings, in `backend/.env` or the environment:

| Setting | Meaning | Default |
|---|---|---|
| `PG_BIN_DIR` | Directory holding `pg_dump` and `pg_restore` | `PATH`, then `Program Files\PostgreSQL\*\bin` |
| `BACKUP_DIR` | Where backups are kept | `backups/` |
| `BACKUP_KEEP` | How many backups to keep | 14 |

### Restoring

```powershell
python scripts\db_restore.py            # says which backup and which database, changes nothing
python scripts\db_restore.py --yes      # restores the newest backup
```

A restore replaces everything in the database. It first saves the current state as `..._before_restore.dump`, runs in one transaction so a failure leaves the database as it was, and reminds you to run `alembic upgrade head` afterwards. Stop the API before restoring.

A restore drill is the only proof a backup works. `python scripts\restore_drill.py` restores the newest backup into `vextro_test_db` (the test suite rebuilds it on every run), compares every table's row count with the live database, prints how long the restore took, and drops the restored tables again. The live database is only read. Result on 3 Dec 2026: a 6.3 MB backup, all 42 tables restored in 5.9 s, schema version equal to live.

## Bringing the demo laptop up to date (December 2026)

Run in this order after pulling the `fake-review-classifier` work. Every
repair script below is a dry run unless `--apply` is given; read its output
first. Take a backup before the first `--apply`.

```powershell
git pull
cd backend
pip install -r requirements.txt
alembic upgrade head
python ..\scripts\db_backup.py
python -m scripts.strip_store_replies --apply
python -m scripts.merge_repeated_reviews --apply
python -m scripts.clean_specifications --apply
python -m scripts.retire_implausible_prices --apply
python -m scripts.refresh_priceoye_reviews --apply
python -m scripts.reanalyze_reviews --apply
python ..\scripts\restore_drill.py
```

- `refresh_priceoye_reviews` re-reads PriceOye review pages to correct star
  ratings stored before 3 Dec (about 40 minutes). The scheduler's normal
  crawls correct them too, more slowly.
- Start the API with `--workers 2` for the demo (see `docs/performance.md`).
- Install the daily backup task once: `scripts\install-backup-schedule.ps1 -WhatIf`,
  then without `-WhatIf`.
- Proxy rotation (required, R04): copy the proxy list file to the laptop
  (outside git), create `vextro_scraper\.env` with `PROXY_ENABLED=true` and
  `PROXY_LIST_FILE=<full path>`, then run
  `..\backend\.venv\Scripts\python.exe -m vextro_scraper.proxy_check` from
  `vextro_scraper` on the network used for the demo. Expect
  `N of N working`. Details and troubleshooting: `docs/proxy-rotation.md`.
- `SCRAPER_AUTOSTART_WITH_API=true` in `backend\.env` makes every backend
  start launch the scheduler, which resumes or starts a full crawl at once.
  To start the API without it for one session, set
  `$env:SCRAPER_AUTOSTART_WITH_API = "false"` in that terminal first.
- Let the scheduler run a full crawl of every store before the demo, through
  the proxies; the warehouse health score counts listings not seen for 3
  days. Admin > Data Warehouse > Proxy Pool then shows the last proxied run.
- PriceOye listing ratings stored before 3 Dec show 5.0 (the old spider read
  the whole-star structured rating). The first full PriceOye crawl by the
  scheduler replaces them with the rating the store shows (for example 4.8),
  so make sure it has finished before the demo.
- Review sentiment (Module 6.5, Kashif's) works only when all three hold:
  (a) the fine-tuned weights
  `ml/artifacts/sentiment_bert/fine_tuned/model.safetensors` are copied from
  Kashif (the file is gitignored, so `git pull` does not bring it);
  (b) `torch` (CPU build) and `transformers==4.46.3` are installed in
  `backend\.venv`; (c) the laptop has internet the first time, because the
  summariser downloads `sshleifer/distilbart-cnn-12-6` (about 1.2 GB).
  Without these the product page shows "The sentiment packages are not
  installed".

## Demo fallback modes

- Marketplace unavailable: use saved fixtures and seeded catalog data.
- Internet unavailable: run the Docker stack locally.
- AI dependency unavailable: the assistant returns deterministic database-grounded catalog, comparison, price-history and rule-based buy/wait responses.
- Limited price history: the UI shows low confidence and observation coverage instead of claiming a reliable forecast.
- Deployment unavailable: use local backend and frontend startup documented in the root README.

## Final demo sequence

1. Search and filter products by platform, price, rating and availability.
2. Compare two products and show normalized specifications and offers.
3. Open buy/wait guidance and explain confidence/data coverage.
4. Create a price alert and demonstrate an in-app notification.
5. Ask the assistant for a grounded comparison and follow-up price history.
6. Open the SME workspace, competitor risk metrics and PDF/Excel exports.
7. Run dynamic pricing scenarios and explain that they are advisory only.
