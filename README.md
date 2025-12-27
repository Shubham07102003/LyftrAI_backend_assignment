## Lyftr AI Backend (FastAPI + SQLite)

FastAPI service that ingests signed webhooks once, stores them in SQLite, and exposes health, metrics, listings, and stats. Runs in Docker with a persistent volume for the database.

### What it does
- Accepts WhatsApp-like messages at `/webhook`, validates HMAC signatures, and inserts each `message_id` once.
- Lists messages with pagination and filters at `/messages`.
- Serves analytics at `/stats` and Prometheus metrics at `/metrics`.
- Provides liveness/readiness probes at `/health/live` and `/health/ready`.
- Emits structured JSON logs per request.

### Quick start (Docker)
1) Set env vars (example):
```bash
export WEBHOOK_SECRET=localdevsecret
export DATABASE_URL=sqlite:////data/app.db
export LOG_LEVEL=INFO
```
2) Build and run:
```bash
make up
```
3) Check readiness:
```bash
curl -i http://localhost:8000/health/ready
```
4) Send a signed webhook:
```bash
body='{"message_id":"m1","from":"+10000000001","to":"+10000000002","ts":"2025-01-15T10:00:00Z","text":"Hello"}'
sig=$(python -c "import hmac,hashlib,os,sys; b=sys.argv[1].encode(); s=os.environ['WEBHOOK_SECRET'].encode(); print(hmac.new(s,b,hashlib.sha256).hexdigest())" "$body")
curl -i -H "Content-Type: application/json" -H "X-Signature: $sig" -d "$body" http://localhost:8000/webhook
```
5) Inspect data (optional) using the SQLite CLI image:
```bash
docker run --rm -v backendlyfter_api-data:/data --platform linux/amd64 \
  nouchka/sqlite3 /data/app.db 'SELECT COUNT(*) FROM messages;'
```
6) Stop and clean:
```bash
make down
```

### Local dev without Docker
```bash
python -m venv .venv
source .venv/bin/activate
pip install fastapi uvicorn[standard] pytest httpx
export DATABASE_URL=sqlite:///./dev.db
export WEBHOOK_SECRET=localdevsecret
uvicorn app.main:app --reload
```

### API rundown
- `/health/live` returns 200 when the app is running.
- `/health/ready` returns 200 when the DB schema is present and `WEBHOOK_SECRET` is set; otherwise 503.
- `/webhook` expects a JSON payload with `message_id`, `from`, `to`, `ts`, optional `text`, and an `X-Signature` HMAC-SHA256 of the raw body using `WEBHOOK_SECRET`. First valid call inserts; duplicates still return `{"status":"ok"}`.
- `/messages` supports `limit` (1-100), `offset`, `from`, `since` (ISO UTC with Z), and `q` substring search. Ordered by `ts ASC, message_id ASC`. Returns `{data, total, limit, offset}`.
- `/stats` returns `total_messages`, `senders_count`, `messages_per_sender` (top 10), `first_message_ts`, `last_message_ts`.
- `/metrics` exposes Prometheus text with `http_requests_total`, `webhook_requests_total`, and latency aggregates.

### Logging and metrics
- Per-request JSON logs include `ts`, `level`, `request_id`, `method`, `path`, `status`, `latency_ms`, plus webhook context (`message_id`, `dup`, `result`).
- Metrics are in-memory counters rendered at `/metrics`.

### Database
- SQLite file at `/data/app.db` stored on the `backendlyfter_api-data` Docker volume.
- Schema: `messages` table keyed by `message_id` with `from_msisdn`, `to_msisdn`, `ts`, `text`, `created_at`.

### Project layout
```
.
├─ Dockerfile
├─ docker-compose.yml
├─ Makefile
├─ README.md
├─ app/
│  ├─ main.py           # FastAPI app, routes, deps
│  ├─ config.py         # env settings (DATABASE_URL, WEBHOOK_SECRET, LOG_LEVEL)
│  ├─ storage.py        # SQLite access, queries, stats
│  ├─ models.py         # Pydantic model and validators
│  ├─ logging_utils.py  # JSON logging middleware
│  ├─ metrics.py        # in-memory Prometheus-like counters
├─ tests/
│  ├─ test_webhook.py
│  ├─ test_messages.py
│  ├─ test_stats.py
```

### Testing
```bash
make test
```

### Notes for recruiters
- Built with FastAPI and stdlib SQLite; no external DB required.
- Idempotent inserts enforced via primary key on `message_id`.
- Readiness gated on both DB schema and `WEBHOOK_SECRET` to avoid bad rollouts.
- Metrics, logging, and health endpoints included for operability.

### How to publish to your GitHub
```bash
git init
git add .
git commit -m "Initial commit"
git remote add origin <your_repo_url>
git push -u origin main
```


