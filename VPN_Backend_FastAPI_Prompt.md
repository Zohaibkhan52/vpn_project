# Prompt: Build a Production-Ready VPN Backend with Python FastAPI

## Role
You are a senior Python backend engineer. Build a **production-grade VPN control-plane backend** using **FastAPI**. The backend manages anonymous devices, subscriptions, VPN servers (nodes) and WireGuard peer configs. A **Flutter mobile app** (Android + iOS) consumes this API. The backend does **not** carry VPN traffic itself — WireGuard on Linux servers does that; the backend controls it.

Write complete, working code (no placeholders like `# TODO implement`), with type hints, docstrings on public functions, and tests.

---

## 0. Key Product Rule: No User Authentication in the Mobile App

- The app user must **never** sign up, log in, enter an email, or create a password. The user opens the app, picks a server (or "Fastest"), and taps **Connect**.
- Identity is an **anonymous device identity**, created silently on first launch:
  1. App generates a random `install_id` (UUID v4) and stores it in secure storage (Keychain / Android Keystore-backed storage).
  2. App calls `POST /api/v1/devices/register` once → backend returns an opaque **`device_token`** (random 256-bit, shown once, stored only as a SHA-256 hash in DB).
  3. Every later request sends `Authorization: Device <device_token>`. This is not a user login — it is invisible to the user and only identifies the installation.
- No email, phone number, name, or advertising ID is collected.
- **Paid access** is tied to the **App Store / Google Play purchase**, not to an account. "Restore Purchases" in the app re-links an existing subscription to a new install using the store receipt.
- **Abuse protection** replaces login: app attestation (Google Play Integrity API, Apple App Attest / DeviceCheck), per-IP and per-device rate limits, and free-tier limits.
- **Admin panel** is separate and **does** require secure login (email + password + TOTP 2FA). Only admins have accounts.

---

## 1. Tech Stack (use exactly this)

| Area | Choice |
|---|---|
| Language | Python 3.12 |
| Framework | FastAPI (latest stable), Uvicorn + Gunicorn workers |
| Validation | Pydantic v2, `pydantic-settings` for config |
| Database | PostgreSQL 16 |
| ORM / migrations | SQLAlchemy 2.0 (async, `asyncpg`) + Alembic |
| Cache / rate limit / queues | Redis 7 |
| Background jobs | ARQ (async Redis queue) |
| Device auth | Opaque random tokens (`secrets.token_urlsafe(32)`), stored hashed (SHA-256) |
| Admin auth | JWT (`pyjwt`), Argon2id (`argon2-cffi`), TOTP 2FA (`pyotp`) |
| App attestation | Google Play Integrity API, Apple App Attest (behind an interface, mockable) |
| Rate limiting | `slowapi` (Redis backend) |
| HTTP client (node calls) | `httpx` async with timeouts + retries |
| Encryption at rest | `cryptography` (Fernet) for secrets; X25519 for WireGuard keys |
| Logging | `structlog` JSON logs, request ID middleware |
| Monitoring | `prometheus-fastapi-instrumentator`, Sentry SDK |
| Testing | `pytest`, `pytest-asyncio`, `httpx.AsyncClient`, `respx`, `factory-boy` |
| Linting | `ruff`, `mypy`, `pre-commit` |
| Packaging | `uv` with `pyproject.toml` |
| Deployment | Docker, docker-compose, Nginx reverse proxy with TLS (Let's Encrypt) |

---

## 2. System Architecture

```
Flutter App ──HTTPS + Device token──► Nginx ──► FastAPI (Control API) ──► PostgreSQL
                                                     │        └────────► Redis (cache, rate-limit, jobs)
Admin Panel ──HTTPS + JWT + 2FA──────────────────────┤
                                                     └──HTTPS + API key / mTLS──► Node Agent (on each VPN server)
                                                                                     └──► WireGuard (wg0)
Flutter App ════════ encrypted WireGuard tunnel (UDP 51820) ════════► VPN server
```

Two deployable services in one monorepo:

1. **`control-api`** — main backend (devices, servers, entitlements, configs, admin).
2. **`node-agent`** — small FastAPI service installed on every VPN server. It is the **only** thing that runs `wg` commands. The control API never SSHes into servers.

---

## 3. Project Structure

```
vpn-backend/
├── control_api/
│   ├── app/
│   │   ├── main.py                 # app factory, middleware, routers
│   │   ├── core/
│   │   │   ├── config.py           # Settings (pydantic-settings)
│   │   │   ├── security.py         # token hashing, admin JWT, Fernet
│   │   │   ├── logging.py          # structlog + secret redaction
│   │   │   ├── exceptions.py       # error codes + handlers
│   │   │   └── rate_limit.py
│   │   ├── db/
│   │   ├── models/
│   │   ├── schemas/
│   │   ├── repositories/
│   │   ├── services/
│   │   │   ├── device_service.py       # register, token rotate, ban
│   │   │   ├── attestation_service.py  # Play Integrity / App Attest
│   │   │   ├── entitlement_service.py  # free vs premium, limits
│   │   │   ├── peer_service.py
│   │   │   ├── server_service.py
│   │   │   ├── ip_allocator.py
│   │   │   ├── store_billing/          # google.py, apple.py
│   │   │   ├── admin_auth_service.py
│   │   │   └── node_client.py
│   │   ├── api/
│   │   │   ├── deps.py             # get_db, get_current_device, require_admin
│   │   │   └── v1/
│   │   │       ├── devices.py
│   │   │       ├── servers.py
│   │   │       ├── vpn.py
│   │   │       ├── purchases.py
│   │   │       ├── webhooks.py
│   │   │       ├── app_config.py
│   │   │       └── admin/          # auth.py, servers.py, devices.py, stats.py
│   │   └── workers/
│   ├── alembic/
│   ├── tests/
│   └── Dockerfile
├── node_agent/
│   ├── app/ (main.py, config.py, wireguard.py, routes.py)
│   ├── tests/
│   └── install.sh
├── deploy/
│   ├── docker-compose.yml
│   ├── docker-compose.dev.yml
│   └── nginx/
├── .env.example
├── pyproject.toml
├── Makefile
└── README.md
```

Layering rule: **routers → services → repositories → models**. Routers contain no business logic and no raw DB queries.

---

## 4. Database Models

All tables: `id` (UUID v4 PK), `created_at`, `updated_at` (timezone-aware UTC).

**devices** (replaces "users" — anonymous)
- `install_id` (unique, from app), `token_hash` (unique, SHA-256 of device_token), `platform` (`android` | `ios`), `app_version`, `os_version`, `attestation_status` (`verified` | `unverified` | `failed`), `attested_at`, `tier` (`free` | `premium`, derived/cached), `is_banned`, `ban_reason`, `last_seen_at`, `last_ip_hash` (hashed with daily-rotating salt, for abuse limits only)

**entitlements** (premium access from store purchases)
- `store` (`google_play` | `app_store`), `product_id`, `original_transaction_id` / `purchase_token_hash` (unique), `status` (`active` | `grace` | `expired` | `revoked` | `refunded`), `expires_at`, `auto_renew`
- An entitlement can be linked to **up to N devices** (`entitlement_devices` join table: `entitlement_id`, `device_id`, `linked_at`). N = plan `max_devices`.

**servers** (VPN nodes)
- `name`, `country_code`, `city`, `hostname`, `public_ip`, `wg_port` (51820), `wg_public_key`, `subnet` (e.g. `10.8.0.0/22`), `dns`, `agent_url`, `agent_api_key_encrypted`, `is_active`, `is_premium`, `capacity`, `current_load`, `last_health_at`, `status` (`online` | `offline` | `maintenance`)

**peers**
- `device_id` FK, `server_id` FK, `public_key` (unique), `private_key_encrypted` (nullable — null when client-generated keys mode), `assigned_ip`, `is_active`, `last_handshake_at`, `rx_bytes`, `tx_bytes`, `revoked_at`
- Unique (`server_id`, `assigned_ip`); one active peer per (`device_id`, `server_id`)

**plans**
- `code` (`free`, `monthly`, `yearly`), `name`, `max_devices`, `allows_premium_servers`, `free_session_minutes` (nullable), `free_daily_data_mb` (nullable), `store_product_id_android`, `store_product_id_ios`

**admins**
- `email` (unique), `password_hash`, `totp_secret_encrypted`, `is_active`, `last_login_at`, `failed_login_count`, `locked_until`

**admin_refresh_tokens** — `admin_id`, `token_hash`, `expires_at`, `revoked_at`

**audit_logs** — `actor_admin_id` (nullable), `action`, `target_type`, `target_id`, `metadata` (JSONB)

**Privacy rule:** no PII. Never store browsing history, DNS queries, destination IPs, or raw client IPs. Only store what is needed for connection limits, billing, and abuse prevention.

---

## 5. API Endpoints (prefix `/api/v1`)

### Devices (no user login)
| Method | Path | Auth | Notes |
|---|---|---|---|
| POST | `/devices/register` | none (attestation + rate limit) | Body: `install_id`, `platform`, `app_version`, `os_version`, `attestation_token` (optional but recommended). Returns `device_token` once. If `install_id` already exists, return `409 DEVICE_EXISTS` unless attestation verifies → then rotate token and return a new one (handles app reinstall with restored Keychain). |
| POST | `/devices/rotate-token` | Device | Returns a new token, invalidates old. |
| GET | `/devices/me` | Device | Tier, entitlement expiry, limits, linked device count. |
| DELETE | `/devices/me` | Device | Revoke all peers on nodes, delete device data. |

### App Config
| Method | Path | Auth | Notes |
|---|---|---|---|
| GET | `/app-config` | none | Min supported app version, force-update flag, free-tier limits, maintenance message, privacy policy URL. Cache 5 min. |

### Servers
| Method | Path | Auth | Notes |
|---|---|---|---|
| GET | `/servers` | Device | Active servers with country, city, load %, `is_premium`, `locked` for free tier. Cache 30s. |
| GET | `/servers/recommended` | Device | Lowest-load allowed server. |

### VPN
| Method | Path | Auth | Notes |
|---|---|---|---|
| POST | `/vpn/connect` | Device | Body: `server_id` (or `"auto"`), optional `client_public_key`. Checks ban, tier, premium access, server capacity, free-tier limits. Reuses existing active peer for same device+server, else creates one. Returns config. |
| POST | `/vpn/disconnect` | Device | Marks session end (for free-tier time limit). Peer is kept for fast reconnect. |
| DELETE | `/vpn/peers/{peer_id}` | Device (owner) | Revoke peer on node + DB. |

`/vpn/connect` response:
```json
{
  "peer_id": "uuid",
  "server": {"id": "uuid", "name": "Germany 1", "country_code": "DE"},
  "session_expires_at": "2026-12-06T10:00:00Z",
  "config": "[Interface]\nPrivateKey = ...\nAddress = 10.8.0.15/32, fd42:42:42::15/128\nDNS = 1.1.1.1, 2606:4700:4700::1111\nMTU = 1280\n\n[Peer]\nPublicKey = ...\nEndpoint = 1.2.3.4:51820\nAllowedIPs = 0.0.0.0/0, ::/0\nPersistentKeepalive = 25\n"
}
```
`session_expires_at` is null for premium.

Config rules:
- **IPv6:** each peer gets an IPv4 address and an IPv6 ULA address (`fd42:42:42::/64`, NAT66 on the node). If a server has no IPv6, still keep `::/0` in `AllowedIPs` so IPv6 traffic is blocked inside the tunnel instead of leaking outside it.
- **MTU:** default `1280` (safe on mobile networks); configurable per server.

**Keys:** preferred mode is **client-generated keys** — the app sends only `client_public_key`, so the server never sees the private key, and the response config contains a `PrivateKey = __CLIENT__` placeholder that the app replaces locally. Fallback mode (configurable): server generates an X25519 keypair in Python with `cryptography` (base64 raw 32 bytes), stores the private key Fernet-encrypted.

### Purchases (replaces account-based subscriptions)
| Method | Path | Auth | Notes |
|---|---|---|---|
| GET | `/plans` | none | |
| POST | `/purchases/google/verify` | Device | Body: `product_id`, `purchase_token`. Verify with Google Play Developer API, create/update entitlement, link to this device, acknowledge purchase. |
| POST | `/purchases/apple/verify` | Device | Body: signed transaction (JWS) from StoreKit 2. Verify with App Store Server API. |
| POST | `/purchases/restore` | Device | Same payloads as above; links an existing entitlement to this device if under `max_devices`, else `409 DEVICE_LIMIT_REACHED` with list of linked devices (by platform + last_seen only). |
| POST | `/purchases/unlink-device/{device_id}` | Device (must share entitlement) | Frees a slot. |
| POST | `/webhooks/google` | Pub/Sub push auth | Real-time developer notifications. |
| POST | `/webhooks/apple` | JWS signature | App Store Server Notifications v2. |

Billing must be idempotent and verify all signatures. Store integrations sit behind interfaces so tests can mock them.

### Admin (separate auth: email + password + TOTP)
- `POST /admin/auth/login` (step 1: password → step 2: TOTP), `POST /admin/auth/refresh`, `POST /admin/auth/logout`
- CRUD `/admin/servers` (on create: call node-agent `/info` to fetch public key)
- `GET /admin/devices` (search by install_id / platform / tier), `PATCH /admin/devices/{id}` (ban/unban, grant premium manually)
- `GET /admin/stats` (active devices, premium count, peers per server, connections today)
- `POST /admin/servers/{id}/sync`
- `PATCH /admin/app-config`

### System
- `GET /health`, `GET /ready` (DB + Redis), `GET /metrics` (internal only)

---

## 6. Node Agent (runs on each VPN server)

FastAPI app reachable only from the control API (firewall allow-list) and protected by `X-Agent-Key` (constant-time compare); mTLS optional.

- `GET /health` → WireGuard up, peer count, CPU/RAM, uptime
- `GET /info` → server public key, listen port, subnet
- `POST /peers` → `{public_key, allowed_ip}` → `wg set wg0 peer <key> allowed-ips <ip>/32` + persist
- `DELETE /peers/{public_key}` → `wg set wg0 peer <key> remove` + persist
- `GET /peers` → parse `wg show wg0 dump`

Rules:
- `subprocess.run([...], shell=False, timeout=5)` only — never `shell=True`.
- Strictly validate public keys (base64, 32 bytes) and IPs (`ipaddress`) before calling `wg`.
- Idempotent operations.
- `install.sh`: installs WireGuard, enables IPv4/IPv6 forwarding, NAT (IPv4 masquerade + NAT66) via nftables, opens UDP 51820, creates `wg0` with both IPv4 and IPv6 subnets, installs agent as systemd service with `CAP_NET_ADMIN` only.
- Peer persistence: write peers to `/etc/wireguard/wg0.conf` atomically (temp file + rename) with a file lock, so restarts don't lose peers.
- Optional per-peer bandwidth shaping for free tier using `tc` (configurable speed cap, e.g. 10 Mbps).

---

## 7. Core Business Logic

- **Device auth dependency:** `get_current_device` reads `Authorization: Device <token>`, hashes it, looks it up (Redis cache 60s), rejects banned devices (`403 DEVICE_BANNED`), updates `last_seen_at` asynchronously.
- **Attestation:** on register, verify Play Integrity / App Attest token. Configurable policy: `ATTESTATION_MODE=enforce|log|off`. Unverified devices may be limited to fewer free servers or stricter rate limits.
- **Tier resolution:** premium if the device is linked to an entitlement with status `active` or `grace` and `expires_at > now`; otherwise free.
- **Free tier (configurable):** free servers only, optional session length (e.g. 60 min, then reconnect allowed), optional daily data cap (enforced from node rx/tx stats), optional speed cap.
- **Connect flow:** device check → tier → server allowed & under capacity → free-tier limits → find or create peer → node-agent `POST /peers` → on node failure roll back DB and return `503 SERVER_UNAVAILABLE` → return config.
- **IP allocation:** lowest free host IP in server subnet (skip network, `.1` gateway, broadcast); use a Postgres advisory lock per server to prevent races; release on revoke.
- **Scheduled jobs (ARQ cron):**
  - every 60s: node health → update status/load; offline after 3 failures.
  - every 5 min: pull node peer stats → `last_handshake_at`, rx/tx; enforce free data caps.
  - every 5 min: revoke free-tier peers past `session_expires_at`.
  - every 10 min: expire entitlements; downgrade devices; revoke peers on premium-only servers.
  - daily: revoke peers with no handshake for 7 days; delete devices inactive for 180 days (and their peers).
  - on demand / hourly: reconcile DB peers vs node peers.

---

## 8. Security Requirements (mandatory)

- HTTPS only via Nginx; HSTS; secure headers middleware.
- Device tokens: 256-bit random, stored hashed only, never logged; rotation endpoint.
- Rate limits (all configurable; mobile carriers use CGNAT, so many real users can share one IP — keep per-IP limits loose and rely more on per-device limits and attestation): `/devices/register` 30/hour/IP; `/vpn/connect` 30/min/device; purchases verify 10/min/device; global 120/min/IP; admin login 5/min/IP.
- Cap active peers per device (e.g. 3 servers) to stop resource exhaustion.
- Admin: Argon2id, TOTP 2FA mandatory, short-lived JWT (15 min) + rotating refresh tokens, lockout after 5 failures, admin routes optionally restricted by IP allow-list.
- Disable `/docs` and `/redoc` in production (or protect behind admin auth).
- Secrets (agent keys, server-side private keys, TOTP secrets) encrypted with Fernet; key from env.
- structlog processor redacts `token`, `device_token`, `private_key`, `config`, `password`, `purchase_token`.
- Uniform error format:
  ```json
  {"error": {"code": "PREMIUM_REQUIRED", "message": "Human readable", "request_id": "..."}}
  ```
- Error codes the app must handle: `DEVICE_NOT_REGISTERED`, `DEVICE_BANNED`, `PREMIUM_REQUIRED`, `FREE_LIMIT_REACHED`, `DEVICE_LIMIT_REACHED`, `SERVER_FULL`, `SERVER_UNAVAILABLE`, `APP_UPDATE_REQUIRED`, `RATE_LIMITED`.
- `pip-audit` in CI; pinned dependencies.

---

## 9. Configuration (`.env.example`)

```
ENV=production
APP_NAME=VPN API
API_V1_PREFIX=/api/v1
DATABASE_URL=postgresql+asyncpg://vpn:password@postgres:5432/vpn
REDIS_URL=redis://redis:6379/0
FERNET_KEY=generate-with-Fernet.generate_key()
ADMIN_JWT_SECRET=change-me-64-chars-min
ADMIN_JWT_ACCESS_TTL_MIN=15
ADMIN_REFRESH_TTL_DAYS=7
ADMIN_IP_ALLOWLIST=
CLIENT_GENERATED_KEYS=true
ATTESTATION_MODE=log
GOOGLE_PLAY_PACKAGE_NAME=com.example.vpn
GOOGLE_SERVICE_ACCOUNT_JSON_PATH=/run/secrets/google.json
APPLE_BUNDLE_ID=com.example.vpn
APPLE_TEAM_ID=
APPLE_ISSUER_ID=
APPLE_KEY_ID=
APPLE_PRIVATE_KEY_PATH=/run/secrets/apple.p8
FREE_TIER_ENABLED=true
FREE_SESSION_MINUTES=60
FREE_DAILY_DATA_MB=0
FREE_SPEED_LIMIT_MBPS=0
MAX_ACTIVE_PEERS_PER_DEVICE=3
INACTIVE_DEVICE_DELETE_DAYS=180
CORS_ORIGINS=https://admin.example.com
SENTRY_DSN=
DEPLOY_TARGET=docker   # or "vercel" for demo
CRON_SECRET=change-me
WG_DEFAULT_MTU=1280
```

App fails fast on startup if required production settings are missing or default.

---

## 10. Testing

- Unit: token generation/hashing, IP allocator (incl. concurrent allocation), key validation, config rendering, tier resolution, free-tier limits.
- Integration: device register (new, duplicate, reinstall), connect flow (node agent mocked with `respx`), premium checks, purchase verify + restore + device limit, webhook idempotency, admin login with 2FA, ban flow, rate limits.
- Node agent: mock `subprocess.run`, assert exact argument lists and validation.
- Coverage ≥ 85%. `make test` uses disposable Postgres + Redis.

---

## 11. DevOps

- Multi-stage `Dockerfile`, non-root user, slim image, healthcheck.
- `docker-compose.yml`: `control-api`, `worker`, `postgres` (volume), `redis`, `nginx` (TLS via certbot).
- Alembic migrations on deploy (`make migrate`); never auto-create tables in production.
- GitHub Actions: ruff, mypy, pytest, pip-audit, image build.
- `Makefile`: `dev`, `test`, `lint`, `migrate`, `seed` (plans + sample server), `create-admin` (prints TOTP QR URI).
- Daily `pg_dump` backups documented in README.

### 11.1 Demo Mode on Vercel (for client demo)

Support a `DEPLOY_TARGET=vercel` setting so the control API can run on Vercel for demos:
- Provide `api/index.py` exposing the FastAPI `app`, plus `vercel.json`.
- Database: external Postgres (Neon or Supabase) with a pooled connection string; use `NullPool` in SQLAlchemy on serverless.
- Redis: Upstash (optional). If `REDIS_URL` is empty, fall back to in-memory caching and turn off rate limiting.
- No ARQ worker on Vercel: expose the scheduled jobs as protected endpoints (`POST /internal/cron/{job}` with `CRON_SECRET` header) called by Vercel Cron Jobs, and keep each job fast.
- Migrations run from a local machine or CI, not at startup.
- The **node agent and WireGuard always run on a Linux VPS** (Vercel cannot run them).
- Production uses the Docker/VPS setup above, not Vercel.

### 11.2 Admin Panel

This spec covers the admin **API** only. The admin web UI is a separate project (or use the auto docs behind admin auth during the demo).

---

## 12. Documentation (README)

1. Architecture overview and diagram.
2. Local development setup.
3. Provisioning a VPN server with `node_agent/install.sh` and registering it in admin.
4. Production deployment.
5. **Flutter integration guide:**
   - First launch: generate `install_id`, call `/devices/register`, store `device_token` in `flutter_secure_storage`.
   - Send `Authorization: Device <token>` on every call; on `401`, re-register.
   - Call `/app-config` at startup (force update / maintenance).
   - Connect: (client-keys mode) generate X25519 keypair on device, send public key to `/vpn/connect`, insert private key into returned config, pass to `wireguard_flutter`.
   - Purchases: use `in_app_purchase` plugin, send result to `/purchases/{store}/verify`; "Restore Purchases" button calls `/purchases/restore`.
   - Handle all error codes in section 8.
6. Privacy statement: what is and is not stored (for the store listing and privacy policy).

---

## 13. Acceptance Criteria

- [ ] `docker compose up` starts the full stack; `/ready` returns 200.
- [ ] A fresh app install can register silently and connect to a free server **with no login, email or password**.
- [ ] Buying a plan in the app unlocks premium servers on that device; "Restore Purchases" unlocks it on a new install up to `max_devices`.
- [ ] Free-tier limits, premium server lock, device limit, and bans are enforced with correct error codes.
- [ ] Expired/refunded purchases downgrade the device and remove premium peers within 10 minutes.
- [ ] Offline servers disappear from the server list automatically.
- [ ] Admin panel requires password + TOTP.
- [ ] No PII collected; no tokens, keys or configs in logs.
- [ ] All tests, lint and type checks pass in CI.

---

## 14. Build Order

1. Skeleton, config, logging, DB, Alembic, health endpoints.
2. Device registration + device token auth + app-config.
3. Admin auth (password + TOTP) and admin server CRUD.
4. Node agent + install script.
5. Peers, IP allocator, `/vpn/connect` end-to-end (client-generated keys).
6. Free-tier rules and background jobs.
7. Store purchases, restore, webhooks.
8. Attestation, rate limiting, hardening, audit logs.
9. Tests, Docker, CI, README.

Deliver each step as complete files. After each step, list the files created and how to run/test them.
