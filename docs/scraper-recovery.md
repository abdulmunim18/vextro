# Local scraper recovery

The project database uses the existing `.local-postgres-data` cluster on port
55432. The API `/health` response alone does not verify database connectivity.
If PostgreSQL is stopped, start it with:

```powershell
& E:\postgre\bin\pg_ctl.exe -D E:\Vextro\.local-postgres-data -l E:\Vextro\.runtime\postgres-recovery.log -o '-p 55432' -w start
```

With the backend already running on port 8000, run all configured spiders once:

```powershell
cd E:\Vextro
.\scripts\run-scrapers-once.ps1
```

The launcher checks the database before starting, reads the ingestion key without
printing it, and uses the scheduler's OS lock. Each spider runs sequentially with
live stdout/stderr. `SCRAPER_SPIDER_TIMEOUT_SECONDS` defaults to 14400 (four hours)
per spider and must be at least 60. On timeout its process tree is terminated on
Windows and the next spider is attempted. Interrupted runs may remain marked
running in acquisition history; do not interpret them as complete catalogues.
Spider process exit success alone also does not prove every item was ingested;
check acquisition run counters and errors.
