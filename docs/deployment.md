# Deployment Guide

Covers Docker deployment, HTTPS, monitoring, backups and rollback.

## 1. Prerequisites

- Docker Engine 24+ with Compose v2
- A domain name (for production HTTPS)
- Sarvam API key (real speech)
- Twilio credentials (real phone calls)

## 2. Configure

```bash
cp .env.example .env
```

Set at minimum:

```env
APP_ENV=production
SECRET_KEY=<64-char random string>
INTERNAL_API_KEY=<random string>
POSTGRES_PASSWORD=<strong password>
DATABASE_URL=postgresql+psycopg://voice2kseb:<password>@postgres:5432/voice2kseb
CORS_ORIGINS=https://your-domain.example
PUBLIC_BASE_URL=https://your-domain.example
SARVAM_API_KEY=<key>
TWILIO_ACCOUNT_SID=<sid>
TWILIO_AUTH_TOKEN=<token>
TWILIO_PHONE_NUMBER=+91...
TWILIO_VALIDATE_SIGNATURE=true
OTP_DELIVERY=sms          # dev_console is refused in production paths
OTP_DEBUG_LOG=false
```

Generate secrets:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
```

## 3. Bring the stack up

```bash
cd infrastructure
docker compose up -d --build
docker compose ps
docker compose logs -f backend
```

Startup order: postgres (healthy) → backend (alembic upgrade → idempotent seed →
uvicorn) → frontend → nginx.

| Port | Service |
|---|---|
| 8080 (default `HTTP_PORT`) | nginx → dashboard + API |
| 5432 | postgres (internal only) |
| 8000 / 3000 | internal only |

Verify:

```bash
curl -s http://localhost:8080/health | python3 -m json.tool
```

## 4. HTTPS

nginx serves plain HTTP behind the compose network. Put TLS in front with one of:

### Option A — Certbot on the host

```bash
sudo apt install certbot python3-certbot-nginx
sudo certbot --nginx -d your-domain.example
```

Then point the domain's nginx server block at `127.0.0.1:8080`.

### Option B — Terminate TLS in nginx

1. Obtain certificates (e.g. `certbot certonly --standalone -d your-domain.example`).
2. Mount them into the nginx container and add a `listen 443 ssl;` server block
   with `ssl_certificate` / `ssl_certificate_key`.
3. Add an HTTP→HTTPS redirect server block.

WebSocket paths (`/api/v1/telephony/stream`, `/api/v1/conversation/ws/`) must
keep the `Upgrade`/`Connection` headers — the supplied config already sets them.

### Twilio requirements

- `PUBLIC_BASE_URL` must be the **https** origin Twilio reaches.
- The voice webhook must be `https://your-domain/api/v1/telephony/incoming`.
- Media Streams require `wss://`; the app derives it from `PUBLIC_BASE_URL`.

## 5. Monitoring

**Health checks** — the backend image has a `HEALTHCHECK` hitting `/health`.
Use it in your orchestrator.

**Structured logs** — production emits one JSON object per line:

```json
{"ts":"2026-12-12T13:20:01+00:00","level":"INFO","logger":"app.conversation.registry","message":"Registered call session CALL-TW-…","..."}
```

Ship with the Docker json-file driver, Loki, or CloudWatch. Phone and consumer
numbers are redacted before logging.

**Latency** — `GET /api/v1/dashboard/latency` returns measured n/p50/p95 per
stage. Alert if `stt.p95_ms` or `tts.p95_ms` exceeds your SLA.

**Key metrics to watch**

| Metric | Source | Suggested alert |
|---|---|---|
| Active calls | `/dashboard/stats` | > expected concurrency |
| Abandoned call ratio | `call_sessions.call_status` | > 15% |
| STT p95 | `/dashboard/latency` | > 1500 ms |
| TTS p95 | `/dashboard/latency` | > 1200 ms |
| Duplicate-complaint rate | `audit_events` | sudden spike |
| Failed registrations | `audit_events.outcome = denied` | any sustained increase |

## 6. Backups

```bash
# nightly
docker compose exec -T postgres pg_dump -U voice2kseb voice2kseb \
  | gzip > "/backups/voice2kseb-$(date +%F).sql.gz"

# retention: keep 30 daily + 12 monthly
find /backups -name 'voice2kseb-*.sql.gz' -mtime +30 -delete
```

Restore:

```bash
gunzip -c /backups/voice2kseb-2026-12-12.sql.gz \
  | docker compose exec -T postgres psql -U voice2kseb voice2kseb
```

Test restores quarterly. A backup you have never restored is not a backup.

## 7. Rollback

**Application rollback**

```bash
git log --oneline -10                 # find the last good commit
git checkout <good-commit>
cd infrastructure && docker compose up -d --build
```

**Database rollback**

```bash
docker compose exec backend alembic downgrade -1
# or restore the last backup (destructive — stops the stack first)
docker compose stop backend
gunzip -c /backups/<file>.sql.gz | docker compose exec -T postgres psql -U voice2kseb voice2kseb
docker compose start backend
```

Every release should record: commit SHA, alembic revision, and a backup path.

## 8. Security checklist

- [ ] `SECRET_KEY` and `INTERNAL_API_KEY` replaced with random values
- [ ] `POSTGRES_PASSWORD` strong and not default
- [ ] `TWILIO_VALIDATE_SIGNATURE=true`
- [ ] `OTP_DELIVERY=sms` (never `dev_console`) and `OTP_DEBUG_LOG=false`
- [ ] `CORS_ORIGINS` restricted to your real dashboard origin
- [ ] HTTPS/WSS terminated before the app
- [ ] Database not reachable from the public internet
- [ ] Backups configured **and restore-tested**
- [ ] Log retention configured at the collector
- [ ] Rate limiting moved to Redis if running multiple backend replicas
- [ ] Retention purge job scheduled

## 9. Scaling notes

| Bottleneck | Approach |
|---|---|
| Backend CPU | Multiple uvicorn workers (default 2) or replicas behind nginx |
| Session registry | In-process today; move to Redis for multi-replica |
| Rate limiter | In-process token bucket; use Redis for multi-replica |
| Pipecat per-call cost | One pipeline task per call; size the box for peak concurrency |
| Database | Connection pooling is enabled (`pool_size`, `max_overflow`) |

## 10. Known deployment gaps

- No Kubernetes manifests (compose + nginx only).
- No managed-secrets integration (env file based).
- No automated restore verification.
- TLS configuration is left to the operator (documented above).
