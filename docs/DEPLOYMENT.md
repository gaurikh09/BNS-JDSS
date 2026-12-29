# Deployment guide

BNS-JDSS is an educational research prototype. A deployment is for demos
and evaluation with synthetic data. It is not cleared for real case files
or for judicial use.

Two setups are described: the single-machine development setup that the
project was built and measured on, and a single-server demo setup with
PostgreSQL behind a reverse proxy.

## 1. Development machine (Windows, as used)

Hardware: RTX 4070 Laptop GPU (8 GB), Python 3.12.

```powershell
cd e:\sem5\bns-jdss
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
# torch with CUDA, then the optional AI packages (see docs/MODEL_CONFIGURATION.md)
.venv\Scripts\python.exe -m pip install torch==2.14.1 torchvision==0.29.1 --index-url https://download.pytorch.org/whl/cu130
.venv\Scripts\python.exe -m pip install sentence-transformers faiss-cpu easyocr
copy .env.example .env        # then edit .env
.venv\Scripts\python.exe manage.py migrate
.venv\Scripts\python.exe manage.py build_legal_index --granularity window
.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

Open http://127.0.0.1:8000/app/login/. API docs: `/api/docs/` (Swagger) and
`/api/redoc/`. Views written as plain `APIView` without a serializer are
missing from the generated schema (drf-spectacular warning W002).

Ollama must be running for `LLM_BACKEND=api` with the local model.

Tests (use the test settings and the mock LLM, no models needed):

```powershell
.venv\Scripts\python.exe -m pytest -q
```

## 2. Single-server demo (Linux, PostgreSQL, nginx)

### 2.1 Packages

```bash
sudo apt install python3.12-venv postgresql nginx
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt gunicorn
```

### 2.2 Database

```bash
sudo -u postgres createuser --pwprompt bns_jdss
sudo -u postgres createdb -O bns_jdss bns_jdss
```

### 2.3 Environment

Put secrets in the service environment or a root-readable file, never in git.

```
DJANGO_SETTINGS_MODULE=config.settings.prod
SECRET_KEY=<50+ random characters>
ALLOWED_HOSTS=demo.example.org
POSTGRES_DB=bns_jdss
POSTGRES_USER=bns_jdss
POSTGRES_PASSWORD=<password>
POSTGRES_HOST=127.0.0.1
CORS_ALLOWED_ORIGINS=https://demo.example.org
LLM_BACKEND=api
LLM_API_URL=http://127.0.0.1:11434/v1
LLM_MODEL_NAME=bns-qwen25-7b
EMBEDDING_MODEL=BAAI/bge-m3
RETRIEVAL_WARMUP=True
```

`config/settings/prod.py` turns off `DEBUG`, refuses to start without a real
`SECRET_KEY`, uses PostgreSQL, sets secure cookies and HTTPS redirect, and
writes a rotating log to `data/server.log`. `SECURE_HSTS_SECONDS` defaults to
0; raise it only after HTTPS works for the whole domain.

Check the settings:

```bash
.venv/bin/python manage.py check --deploy
```

On the development machine this check reports only the HSTS warning and the
schema warnings above.

### 2.4 Data, static files, index

```bash
.venv/bin/python manage.py migrate
.venv/bin/python manage.py collectstatic --noinput
.venv/bin/python scripts/ingest_legal_sources.py      # or copy the database
.venv/bin/python manage.py build_legal_index --granularity window
```

To move the development data instead: `python manage.py dumpdata --natural-foreign
--exclude contenttypes --exclude auth.permission > data.json` on the old
machine and `loaddata data.json` on the new one, then copy `media/` and
`data/faiss_index/`.

### 2.5 Application server

Run one gunicorn worker with several threads. Background analyses run in a
thread of the worker process (`start_case_analysis_background`), and the
retrieval models are loaded once per process, so more worker processes
multiply memory use.

```ini
# /etc/systemd/system/bns-jdss.service
[Unit]
After=network.target postgresql.service

[Service]
User=bns
WorkingDirectory=/srv/bns-jdss
EnvironmentFile=/etc/bns-jdss.env
ExecStart=/srv/bns-jdss/.venv/bin/gunicorn config.wsgi:application \
    --bind 127.0.0.1:8001 --workers 1 --threads 8 --timeout 900
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

`--timeout 900` leaves room for a synchronous analysis call. The web page
uses background runs, so its requests return at once.

If the service restarts during an analysis, that analysis stays RUNNING
until the next call to the analysis list, which marks runs older than
60 minutes as FAILED with an "Interrupted" message.

### 2.6 nginx

```nginx
server {
    listen 443 ssl;
    server_name demo.example.org;
    # ssl_certificate ...; ssl_certificate_key ...;

    client_max_body_size 50m;          # upload limit in the app is 50 MB

    location /static/ { alias /srv/bns-jdss/staticfiles/; }
    # media/ holds uploaded case files: do not serve it directly
    location / {
        proxy_pass http://127.0.0.1:8001;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 900;
    }
}
```

## 3. Operations

- **Backups.** Back up PostgreSQL (`pg_dump`), `media/` and `data/`
  (indexes, `data/backups/`). Data-repair scripts in `scripts/` write their
  own backup files and support `--restore`.
- **Accounts.** Create users in `/admin/` or with `createsuperuser`. Change
  the demo passwords before any shared use.
- **Access rules.** ADMIN and REVIEWER see every case. Other users see the
  cases they registered or filed a document or submission in. Research
  accounts cannot edit NER or contradiction labels.
- **Logs.** `data/server.log`. Prompt-injection warnings and pipeline
  failures are logged at WARNING level.
- **Updating models.** See `docs/MODEL_CONFIGURATION.md`. Rebuild the index
  after changing the embedding model.

## 4. Known limits of a deployment

- Background analyses use threads, not a task queue. Use Celery or RQ if
  several users run analyses at once.
- PDF export does not shape Devanagari text; use the HTML export for Hindi.
- All 1,059 legal sections are machine-extracted (status EXTRACTED). Four
  (BNS 255, BNSS 79, BSA 169, BSA 170) still need a manual check.
