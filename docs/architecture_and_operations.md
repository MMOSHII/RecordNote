# Architecture and Operations Guide

## Recommended project structure

```text
RecordNote/
├── app/
│   ├── api/                 # HTTP routers/controllers
│   ├── core/                # config, logging, dependencies, cors, cross-cutting concerns
│   ├── schemas/             # request/response models grouped by domain
│   └── services/            # focused business services (transcription pipeline, etc.)
├── main.py                  # FastAPI app composition + endpoint wiring
├── utils/                   # business workflows (transcribe, summarize, translate, etc)
├── tools/                   # export/utility modules
├── tests/
│   ├── unit/
│   └── integration/
├── deploy/
│   ├── systemd/
│   └── nginx/
├── requirements.txt
├── requirements-dev.txt
└── .env
```

## Environment management (.env)

- Base and runtime settings are loaded from environment variables.
- Runtime overrides persist to `CONFIG_STORE_PATH` (default: `config/runtime_config.json`).
- Sensitive values must be injected by environment/secret manager in production.

## Dynamic configuration API

- `GET /api/v1/config` (secure, token required)
- `PUT /api/v1/config` (secure update + schema validation + persistence)
- `POST /api/v1/config/reload` (secure reload from persisted config)

Use header:
- `Authorization: Bearer <CONFIG_ADMIN_TOKEN>` or
- `X-Config-Token: <CONFIG_ADMIN_TOKEN>`

## Production uvicorn startup (Linux/WSL)

```bash
uvicorn main:app --host 0.0.0.0 --port 8000 --workers 2 --proxy-headers --forwarded-allow-ips='*'
```

## Example systemd service

See: `deploy/systemd/recordnote.service`

## Example nginx reverse proxy

See: `deploy/nginx/recordnote.conf`

Includes:
- reverse proxy routing
- websocket upgrade headers
- HTTPS-ready server block structure
- security headers

## Ngrok setup

```bash
ngrok http http://localhost:8000
```

## WSL Ubuntu deploy/restart workflow

1. Pull latest branch and activate virtualenv.
2. Install dependencies: `pip install -r requirements.txt`.
3. Run tests: `pytest`.
4. Restart app:
   - systemd: `sudo systemctl restart recordnote`
   - manual: stop old uvicorn and re-run startup command.
5. Verify health: `curl http://localhost:8000/api/v1/health`.

## Security best practices

- Enable API rate limiting (`RATE_LIMIT_ENABLED=true`).
- Configure strict CORS (`CORS_ALLOW_ORIGINS` without wildcard in production).
- Set strong secrets (`JWT_SECRET`, `CONFIG_ADMIN_TOKEN`, `WEBHOOK_SECRET`).
- Use TLS termination at Nginx.
- Validate all inputs with Pydantic schemas.
- Keep exception messages generic at API boundaries.
- Use least-privilege filesystem and service account permissions.

## Error handling strategy

- Raise explicit `HTTPException` for expected client/domain errors.
- Catch unknown exceptions at endpoint boundaries and return HTTP 500.
- Log exception traces in structured logs for incident triage.
- Keep persisted state consistent with transactional updates and lock usage.

## Scalability and maintenance recommendations

- Move heavy processing endpoints into dedicated service modules under `app/services`.
- Introduce repository layer for metadata persistence (SQLite/Postgres abstraction).
- Add background job queue (RQ/Celery/Arq) for long-running tasks.
- Add distributed rate limiting for multi-instance deployments.
- Add OpenTelemetry tracing and centralized log shipping.

## Test and coverage commands

```bash
pip install -r requirements-dev.txt
pytest
coverage run -m pytest && coverage report -m
```
