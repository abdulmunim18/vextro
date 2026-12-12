# VEXTRO

VEXTRO is an AI-powered e-commerce intelligence platform for comparing product listings across **Daraz** and **PriceOye**. It provides product search, price comparison, historical price charts, price alerts, consumer tools, and administrator monitoring.

## Current Status

Working modules:

- React frontend connected with FastAPI
- PostgreSQL database with Alembic migrations
- Verified email-OTP signup, password reset links, Google/Facebook OAuth, JWT sessions, and role-based access
- Consumer, SME, and Admin roles
- Product catalog, search, filters, and pagination
- Product details and Daraz/PriceOye listing comparison
- Price history and price alerts
- Consumer dashboard
- Admin dashboard
- Admin user, product, and marketplace-listing management
- Backend API tests and frontend production build
- Advanced catalog filters and side-by-side product comparison
- Best-time-to-buy guidance with confidence, data coverage, and authenticated target-price personalization
- Versioned ML price-forecast ingestion, persistence, evaluation metrics, and historical-vs-predicted product chart
- In-app consumer price-drop and SME competitor-risk notifications
- SME competitor price-gap intelligence and PDF/Excel reports
- SME dynamic pricing scenario advisor
- Persistent, database-grounded shopping assistant
- Docker Compose deployment for PostgreSQL, FastAPI and React/Nginx

Team-dependent modules still in development:

- Daraz and PriceOye data acquisition
- Data normalization and product matching
- Trust verification

AI price forecasting, review sentiment, recommendations and demand forecasting (modules 6.4, 6.5, 6.6 and 6.9) are integrated; see [Trained models](#trained-models-modules-64-65-66-and-69).

## Technology Stack

- **Frontend:** React, Vite, Tailwind CSS, Axios, React Router, Recharts
- **Backend:** FastAPI, Python
- **Database:** PostgreSQL
- **ORM:** SQLAlchemy
- **Migrations:** Alembic
- **Testing:** Pytest and FastAPI TestClient
- **Version Control:** Git and GitHub

## Project Structure

```text
vextro/
├── backend/
│   ├── app/
│   ├── migrations/
│   ├── tests/
│   ├── requirements.txt
│   └── alembic.ini
├── frontend/
│   ├── src/
│   ├── package.json
│   └── package-lock.json
├── docs/
│   └── notification-and-reporting-engine.md
├── scraper/
├── ml/
└── README.md
```

# Run the Project on a New PC

## 1. Install Requirements

Install:

- Git
- Python 3.12 (NumPy and SciPy in `backend/requirements.txt` do not support 3.11)
- Node.js LTS
- PostgreSQL
- pgAdmin

Verify:

```powershell
git --version
python --version
node --version
npm --version
psql --version
```

## 2. Clone the Repository

```powershell
git clone https://github.com/abdulmunim18/vextro.git
cd vextro
```

## Trained models and datasets

The saved models, the Amazon review CSVs and the sentiment metrics are project files. The section below, **Trained models (modules 6.4, 6.5, 6.6 and 6.9)**, lists them.

Three originals are larger than GitHub allows in one file: the fine-tuned sentiment weights, the sentiment training checkpoint, and the retail parquet. Their bytes are the pieces in `ml/github_parts/`. From the repository root, join them once:

```powershell
python ml/restore_github_models.py
```

That command only puts the saved files back. It does not train a model.

The API imports the code in `ml/` when it starts, so keep `ml/` next to `backend/`. `backend/requirements.txt` installs the packages it needs. PyTorch and transformers are optional; without them the API still starts and uses the lighter models.

## Trained models (modules 6.4, 6.5, 6.6 and 6.9)

Everything needed to run the saved models is in this repository. Nothing has to be retrained.

| Module | Saved files | How it arrives |
|---|---|---|
| 6.4 Price forecasting | `ml/artifacts/price_forecasting/lstm/` (LSTM weights, scaler, configuration), `ml/artifacts/price_arima/` | normal Git |
| 6.5 Review sentiment | `ml/artifacts/sentiment_multilingual/tfidf/`, `selection.json` | normal Git |
| 6.5 Review sentiment | `ml/artifacts/sentiment_multilingual/xlmr/model.safetensors` (about 1.1 GB) and its tokenizer | **Git LFS** (weights), normal Git (tokenizer) |
| 6.5 English fallback | `ml/artifacts/sentiment_bert/fine_tuned/` | pieces in `ml/github_parts/` |
| 6.6 Personalization | `ml/artifacts/personalization/` (the app ranker has no weights: it scores from stored activity) | normal Git |
| 6.9 Inventory and demand | `ml/artifacts/demand_forecasting/` (policy file and the fifty SARIMA models; the app forecasts from each product's own sales) | normal Git |

### Get the large files

Install [Git LFS](https://git-lfs.com) once (Git for Windows already includes it). Then, from the repository root:

```powershell
git lfs install
git lfs pull
```

```powershell
python ml/restore_github_models.py
```

The first pair downloads the XLM-RoBERTa weights. The second command joins the files that were split into pieces. Neither trains anything.

If you skip `git lfs pull`, the app still runs and uses the smaller TF-IDF sentiment model.

### Install the model packages

`backend/requirements.txt` (installed in step 4) is enough to run the API with the TF-IDF sentiment model and the statistical price forecasts. For the LSTM and XLM-RoBERTa models, also install PyTorch and transformers into the same virtual environment, from the repository root.

**CPU (any computer, no GPU needed):**

```powershell
pip install torch --index-url https://download.pytorch.org/whl/cpu
```

```powershell
pip install -r ml/requirements.txt
```

**NVIDIA GPU:** install the CUDA build of PyTorch that matches your driver, using the command from <https://pytorch.org/get-started/locally/>, then run `pip install -r ml/requirements.txt`.

### Choosing CPU or GPU

The device is picked automatically: an NVIDIA GPU if PyTorch can use one, otherwise the CPU. To force one:

```powershell
$env:VEXTRO_DEVICE = "cpu"
```

`auto` (default), `cpu` and `cuda` are accepted. Asking for `cuda` without a usable GPU falls back to the CPU. The scikit-learn, statsmodels and NumPy models always run on the CPU.

The CPU path is tested. The GPU path has **not** been run on a real GPU yet.

On a CPU, the first review analysis of a product with about 100 reviews takes several seconds; later views are cached.

### Check that the models load

From the repository root:

```powershell
python ml/check_models.py
```

It loads the saved models of all four modules, runs one small prediction with each, and prints the device used.

`transformers` 4.57 may print a warning that suggests `fix_mistral_regex=True` for this tokenizer. Leave the tokenizer as it is: the model was trained and measured with it.

## 3. Create the PostgreSQL Database

Open pgAdmin Query Tool and run:

```sql
CREATE ROLE vextro_app
WITH LOGIN
PASSWORD 'your_local_password';

CREATE DATABASE vextro_db
OWNER vextro_app;
```

## 4. Backend Setup

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

When PowerShell blocks virtual-environment activation:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\.venv\Scripts\Activate.ps1
```

For macOS/Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## 5. Backend Environment File

Copy the example file:

```powershell
Copy-Item .env.example .env
```

Open `backend/.env` and update the local values.

Main settings:

```env
DB_HOST=127.0.0.1
DB_PORT=5432
DB_NAME=vextro_db
DB_USER=vextro_app
DB_PASSWORD=your_local_password
JWT_SECRET_KEY=replace_with_a_long_random_secret
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
```

Generate a JWT secret:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(64))"
```

Never commit `.env`.

### Authentication email and social login

Signup verification and password recovery require working SMTP settings.
Google and Facebook login also require OAuth applications. Add these values
to `backend/.env`:

```env
FRONTEND_BASE_URL=http://localhost:5173
API_PUBLIC_BASE_URL=http://localhost:8000

SMTP_HOST=smtp.example.com
SMTP_PORT=587
SMTP_USERNAME=your_smtp_username
SMTP_PASSWORD=your_smtp_password
SMTP_FROM_EMAIL=no-reply@example.com
SMTP_USE_TLS=true

GOOGLE_OAUTH_CLIENT_ID=
GOOGLE_OAUTH_CLIENT_SECRET=
FACEBOOK_OAUTH_CLIENT_ID=
FACEBOOK_OAUTH_CLIENT_SECRET=
```

Register these callback URLs in the corresponding provider dashboards:

```text
http://localhost:8000/api/v1/auth/oauth/google/callback
http://localhost:8000/api/v1/auth/oauth/facebook/callback
```

Use the public HTTPS API origin instead of `localhost` in deployment.

### Optional Gemini understanding for the shopping assistant

The assistant works without an external model. To improve informal English and
Roman-Urdu intent recognition, create a Gemini API key in Google AI Studio and
add the following to `backend/.env` (or the ignored `backend/gemini.env` local
override):

```env
ASSISTANT_AI_ENABLED=true
GEMINI_API_KEY=your_private_api_key
GEMINI_MODEL=gemini-3.5-flash-lite
```

Gemini only extracts intent, filters and conversational references. Prices,
availability and specifications remain grounded in the PostgreSQL catalog. If
the provider is unavailable or rate-limited, the local deterministic parser is
used automatically. Never commit or share `GEMINI_API_KEY`.

### Notifications (optional, module 6.14)

Notification delivery channels stay switched off until you configure them.
Without VAPID, browser push is recorded as `skipped`; the SMTP settings above
are still required for verified signup and password recovery.

```env
FRONTEND_BASE_URL=http://localhost:5173

SMTP_HOST=
SMTP_PORT=587
SMTP_USERNAME=
SMTP_PASSWORD=
SMTP_FROM_EMAIL=
SMTP_USE_TLS=true

VAPID_PUBLIC_KEY=
VAPID_PRIVATE_KEY=
VAPID_SUBJECT=

DIGEST_SCHEDULER_ENABLED=false
```

Generate a VAPID key pair (printed to the terminal, never written to disk):

```powershell
python -m scripts.generate_vapid_keys
```

Never commit `VAPID_PRIVATE_KEY` or `SMTP_PASSWORD`. For SMTP and push
setup, digest scheduling and the delivery architecture, see
`docs/notification-and-reporting-engine.md`.

## 6. Apply Database Migrations

Run inside the `backend` folder:

```powershell
alembic upgrade head
```

Verify:

```powershell
alembic current
```

## 7. Run Backend Tests

```powershell
python -m pytest -q
```

## 8. Start the Backend

```powershell
uvicorn app.main:app --reload
```

Backend URLs:

- Health: `http://127.0.0.1:8000/health`
- Database health: `http://127.0.0.1:8000/database/health`
- Swagger: `http://127.0.0.1:8000/docs`

Keep the backend terminal running.

## 9. Frontend Setup

Open a second terminal:

```powershell
cd path\to\vextro\frontend
npm install
npm run build
npm run dev
```

Open:

```text
http://localhost:5173
```

When the frontend branch uses an environment variable, create `frontend/.env.local`:

```env
VITE_API_BASE_URL=http://127.0.0.1:8000/api/v1
```

Never commit `.env.local`.

# Daily Startup

Backend terminal:

```powershell
cd path\to\vextro\backend
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload
```

Frontend terminal:

```powershell
cd path\to\vextro\frontend
npm run dev
```

Scraper scheduler terminal (crawls now if a crawl is due, then every 12 hours):

```powershell
cd path\to\vextro\vextro_scraper
$env:INGESTION_API_KEY = "<same value as backend\.env>"
..\backend\.venv\Scripts\python.exe -m vextro_scraper.scheduler
```

Only one scheduler can run at a time; a second copy exits on its own file
lock. To keep it running without a terminal, use
`scripts\install-scheduler-task.ps1` (add `-WhatIf` to see what it would do
first, or `-Remove` to undo it). PostgreSQL must be started separately. To have the backend start it for you instead, set
`SCRAPER_AUTOSTART_WITH_API=true` in `backend\.env`; it then starts (or
resumes) a crawl every time the backend starts. See
`docs/smartphone-price-sync.md` for the full configuration, the optional
Windows startup task, and how marketplace prices, history and reviews flow
through the system.

## Proxy rotation for the scrapers

Store requests can go through a rotating proxy pool. Put the settings in
`vextro_scraper\.env` (gitignored; template: `vextro_scraper\.env.example`):

```env
PROXY_ENABLED=true
PROXY_LIST_FILE=D:/path/to/proxies.txt
```

Check every proxy and its exit IP before crawling:

```powershell
cd vextro_scraper
..\backend\.venv\Scripts\python.exe -m vextro_scraper.proxy_check
```

Each crawl's per-proxy results appear under Admin > Data Warehouse > Proxy
Pool. robots.txt is read only when `ROBOTSTXT_OBEY=true`. Full description:
`docs/proxy-rotation.md`.

# Docker Startup

From the repository root:

```powershell
Copy-Item .env.docker.example .env.docker
# Replace every secret in .env.docker.
docker compose --env-file .env.docker up --build -d
```

Open `http://localhost:8080`. See `docs/deployment-and-demo.md` for health checks, backup and demo fallbacks.

# Fresh Database Note

Alembic migrations create the schema and repository-controlled reference data.

When the product catalog is empty on a new PC, import the latest team-approved demo seed or database dump before testing product comparison and admin listings.

Public registration supports Consumer and SME accounts. Administrator access should be created through the approved project seed/setup process, not public registration.

## Restoring from a team `pg_dump` (important)

Team dumps in `backups/` (and the ones shared out-of-band) are in `pg_dump` **custom** format, not plain SQL. Use `pg_restore`, not `psql -f`, and always re-run migrations afterward — the dump reflects the schema at the moment it was taken, and any migrations added since then will be missing until you re-apply them. Skipping this step causes the acquisition endpoints to return `500 UndefinedTable` on every scraped item.

Create the databases as `vextro_app` (not `postgres`) so every restored table lands with the correct owner. `REASSIGN OWNED BY postgres TO vextro_app` is not enough on its own because a superuser also owns system catalog rows that cannot be reassigned, and the whole statement aborts before it touches your tables.

```powershell
# 1. Let vextro_app create databases just for this operation.
psql -h 127.0.0.1 -U postgres -d postgres -c "ALTER ROLE vextro_app CREATEDB;"

# 2. Drop and recreate the target DBs as vextro_app so it owns them from the start.
psql -h 127.0.0.1 -U postgres    -d postgres -c "DROP DATABASE IF EXISTS vextro_db WITH (FORCE);"
psql -h 127.0.0.1 -U postgres    -d postgres -c "DROP DATABASE IF EXISTS vextro_test_db WITH (FORCE);"
psql -h 127.0.0.1 -U vextro_app  -d postgres -c "CREATE DATABASE vextro_db;"
psql -h 127.0.0.1 -U vextro_app  -d postgres -c "CREATE DATABASE vextro_test_db;"

# 3. Restore each dump AS vextro_app, dropping the dump's baked-in ownership/privilege grants.
pg_restore -h 127.0.0.1 -U vextro_app -d vextro_db      --no-owner --no-privileges "path\to\vextro_db.sql"
pg_restore -h 127.0.0.1 -U vextro_app -d vextro_test_db --no-owner --no-privileges "path\to\vextro_test_db.sql"

# 4. Apply any migrations added since the dump was taken.
cd backend
alembic upgrade heads

# 5. Revoke the temporary CREATEDB privilege.
psql -h 127.0.0.1 -U postgres -d postgres -c "ALTER ROLE vextro_app NOCREATEDB;"
```

Set `PGPASSWORD` for whichever role you invoke, or supply the password interactively. After step 4, `alembic current` should print the same revision as `alembic heads`, and `curl http://127.0.0.1:8000/database/health` should report `"connected_user":"vextro_app"`.

# Development Checks

Backend:

```powershell
cd backend
python -m pytest -q
```

Scraper:

```powershell
cd vextro_scraper
..\backend\.venv\Scripts\python.exe -m pytest -q
```

Frontend:

```powershell
cd frontend
npm run build
npm run lint
```

Git:

```powershell
git status --short
git diff --check
```

# Team Workflow

Do not push unfinished work directly to `main`.

```text
feature branch
    ↓
tests and build
    ↓
commit
    ↓
push
    ↓
pull request
    ↓
review
    ↓
merge into main
```

Example:

```powershell
git switch -c feature/module-name
git add .
git commit -m "Complete module checkpoint"
git push -u origin feature/module-name
```

## Module Ownership

| Member | Responsibility |
|---|---|
| Abdul Munim | Full-stack integration, consumer support, BI, chatbot, pricing advisor |
| Member 2 | Data acquisition, normalization, warehouse operations, trust verification |
| Member 3 | Price forecasting, sentiment analysis, recommendations, demand forecasting |

# Common Problems

### Backend cannot connect to PostgreSQL

Check the database name, username, password, port `5432`, and `DATABASE_URL` in `backend/.env`.

### Backend stops with `No module named 'pandas'` or `No module named 'sentiment'`

For `pandas`, or another missing package, activate the virtual environment and run `pip install -r requirements.txt` again in `backend`. For `sentiment`, check that the `ml/` folder is next to `backend/`.

### Alembic configuration error

Run Alembic from the `backend` folder where `alembic.ini` exists.

### Frontend cannot connect to backend

Confirm that:

- Backend is running on port `8000`
- Frontend is running on port `5173`
- `FRONTEND_ORIGIN` is correct
- The API base URL ends with `/api/v1`

### Port already in use

Backend alternative:

```powershell
uvicorn app.main:app --reload --port 8001
```

Update the frontend API URL when changing the backend port.

---

**VEXTRO — Smarter Shopping. Better Decisions.**
