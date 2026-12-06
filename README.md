# VPN Control-Plane Backend

A FastAPI control plane for a WireGuard VPN that a Flutter app uses. Users never sign up or log in. Each install gets an anonymous **device token**. Premium access comes from App Store / Google Play purchases. VPN traffic goes straight from the phone to WireGuard on Linux nodes; this backend only manages it.

Two services live in this repository:

| Service | Path | Role |
|---|---|---|
| **control-api** | `control_api/` | Devices, servers, peers, entitlements, store billing, admin API, background jobs |
| **node-agent** | `node_agent/` | Small FastAPI service on each VPN server. It is the **only** component that runs `wg` / `tc`. |

---

## 1. Architecture

```
Flutter App ──HTTPS + Device token──► Nginx ──► FastAPI (control-api) ──► PostgreSQL 16
                                                     │        └─────────► Redis 7 (cache, rate limits, ARQ jobs)
Admin Panel ──HTTPS + JWT + TOTP─────────────────────┤
                                                     └──HTTPS + X-Agent-Key──► node-agent (each VPN server)
                                                                                   └──► WireGuard (wg0) + tc
Flutter App ═════════ encrypted WireGuard tunnel (UDP 51820) ═════════► VPN server
```

**Code layout** (routers → services → repositories → models; routers contain no business logic or queries):

```
control_api/app/
  core/          config (fail-fast), security (tokens, Fernet, Argon2id, JWT, X25519), logging (redaction),
                 exceptions (uniform errors), cache (Redis/memory), rate_limit (slowapi), middleware
  db/            async engine/session, base types (UTC datetimes, JSONB)
  models/        devices, entitlements, plans, servers, peers, admins, audit_logs, app_settings, webhook_events
  repositories/  all SQL
  services/      device, attestation, entitlement, purchase, store_billing/{google,apple}, peer, server,
                 ip_allocator, node_client, wg_config, admin_auth, app_config
  api/           deps.py, system.py (health/ready/cron), v1/{devices,servers,vpn,purchases,webhooks,app_config,admin/*}
  workers/       jobs.py (shared by ARQ and /internal/cron), arq_worker.py
control_api/alembic/   migrations (never auto-created at runtime)
node_agent/app/        config.py, wireguard.py (wg/tc wrapper), routes.py, main.py ; install.sh
deploy/                docker-compose.yml (prod), .dev.yml, .test.yml, nginx/, init-letsencrypt.sh
api/index.py, vercel.json   demo deployment on Vercel
```

### Connect flow

`POST /api/v1/vpn/connect` runs these steps in order:

1. Check the device and reject banned devices.
2. Resolve the tier (premium if a linked entitlement is `active`/`grace` and not expired).
3. Check free-tier limits (daily data cap).
4. Check that the server is allowed (premium lock, unverified-device restriction), online and under capacity.
5. Reuse the device's active peer on that server, or create one:
   - Take a Postgres advisory lock for the server, so concurrent connects never get the same IP.
   - Allocate the lowest free IP in the server subnet, skipping the network address, the `.1` gateway and the broadcast address.
   - Map the same host offset into `fd42:42:42::/64` for IPv6.
6. Call the node agent `POST /peers`. If that fails, roll back and return `503 SERVER_UNAVAILABLE`.
7. Return the config. `AllowedIPs = 0.0.0.0/0, ::/0` is always set, so IPv6 cannot leak outside the tunnel. MTU defaults to 1280.

**Keys.** By default the app generates its X25519 keypair and sends only the public key. The config then contains `PrivateKey = __CLIENT__`, which the app replaces locally. With `CLIENT_GENERATED_KEYS=false`, the server generates the keypair and stores the private key encrypted with Fernet.

### Background jobs (ARQ cron, or `/internal/cron/{job}` on Vercel)

| Job | Schedule | What it does |
|---|---|---|
| `node_health` | every 60 s | Probe nodes, update load. A node goes offline after 3 failures; offline servers disappear from `/servers`. |
| `node_stats` | every 5 min | Pull rx/tx and handshakes, add to daily usage, enforce the free daily data cap |
| `expire_sessions` | every 5 min | Revoke free-tier peers past `session_expires_at` |
| `expire_entitlements` | every 10 min | Expire lapsed purchases, downgrade devices, remove peers on premium servers |
| `daily_cleanup` | daily 03:15 | Revoke peers with no handshake for 7 days; delete devices inactive for 180 days |
| `reconcile_peers` | hourly (also `POST /admin/servers/{id}/sync`) | Make each node's peers match the DB |

---

## 2. Local development

Requirements: [uv](https://docs.astral.sh/uv/), Docker, GNU make.

```bash
uv sync                      # Python 3.12 venv with pinned deps from uv.lock
cp .env.example .env         # ENV=development is fine locally
make dev                     # starts Postgres+Redis (deploy/docker-compose.dev.yml), migrates, runs uvicorn --reload
# in another shell
cd control_api && ENV=development DATABASE_URL=postgresql+asyncpg://vpn:devpassword@localhost:5432/vpn \
  uv run python -m scripts.seed --sample-server
```

Swagger UI is at http://localhost:8000/docs. It is disabled when `ENV=production` unless `DOCS_ENABLED=true`.

| Command | What it does |
|---|---|
| `make test` | Full suite against **disposable** Postgres + Redis (`deploy/docker-compose.test.yml`), then node-agent tests |
| `make test-sqlite` | Same tests on SQLite + in-memory cache (no Docker needed) |
| `make lint` | ruff, ruff format --check, mypy (strict) for both services |
| `make audit` | `pip-audit` over the locked dependency set |
| `make requirements` | Regenerate `requirements.txt` from `uv.lock` (used by Vercel) |

Coverage is enforced at ≥ 85% (`fail_under` in `pyproject.toml`).

---

## 3. Provisioning a VPN server

Run this on a fresh Debian/Ubuntu VPS, as root:

```bash
git clone <this repo> && cd <repo>/node_agent
CONTROL_API_IP=<public IP of the control API> ./install.sh
# optional: WG_SUBNET=10.8.0.0/22 WG_SUBNET6=fd42:42:42::/64 WG_PORT=51820 AGENT_PORT=8443 SHAPING_ENABLED=true
```

The script does the following:

- Installs WireGuard and nftables.
- Enables IPv4/IPv6 forwarding.
- Creates `wg0` with an IPv4 and an IPv6 subnet.
- Sets up NAT (IPv4 masquerade plus NAT66), client isolation, and opens UDP 51820.
- Allows the agent port only from `CONTROL_API_IP`.
- Installs the agent as the `vpn-agent` systemd service with **only `CAP_NET_ADMIN`**, running as a dedicated user under strict systemd sandboxing.

At the end it prints the **agent URL**, the **agent API key** and the agent's **self-signed TLS certificate**. Then:

1. Append the certificate to the file `NODE_CA_BUNDLE` points to on the control API, so TLS to the agent is verified.
2. Register the server through the admin API. The control API calls the agent's `/info` to fetch the public key, port and subnet:

```bash
curl -X POST https://api.example.com/api/v1/admin/servers -H "Authorization: Bearer $ACCESS" \
  -H 'Content-Type: application/json' -d '{
    "name": "Germany 1", "country_code": "DE", "city": "Frankfurt",
    "hostname": "de1.example.com", "public_ip": "203.0.113.10",
    "agent_url": "https://203.0.113.10:8443", "agent_api_key": "<printed key>",
    "is_premium": false, "capacity": 250 }'
```

**Agent internals.**

- Every command runs as `subprocess.run([...], shell=False, timeout=5)`.
- Public keys are validated as canonical base64 of 32 bytes, and IPs must be host addresses inside the subnet, *before* any command runs.
- Adding and removing peers is idempotent.
- After each change, peers are written to `/etc/wireguard/wg0.conf` atomically: temp file, then fsync, then rename, under `flock`.
- With `AGENT_SHAPING_ENABLED=true`, free-tier peers get `tc` caps: an HTB class for download and an ingress police filter for upload. The caps are re-applied after a reboot.

---

## 4. Production deployment (Docker)

```bash
cp .env.example .env && $EDITOR .env      # set every secret; the app refuses to start with defaults
mkdir -p secrets                           # google.json, apple.p8, Apple root CAs (see .env.example)
DOMAIN=api.example.com EMAIL=ops@example.com deploy/init-letsencrypt.sh   # first TLS certificate
make up            # control-api, worker, postgres, redis, nginx, certbot
make migrate       # alembic upgrade head (run on every deploy)
make seed          # plans
make create-admin EMAIL=you@example.com   # prompts for the password, prints the TOTP otpauth:// URI
curl https://api.example.com/ready         # {"status":"ok", ...}
```

**Hardening already in place:**

- API containers are non-root, read-only, run with `cap_drop: ALL`, and have no direct internet exposure.
- Postgres and Redis sit on an internal network.
- Nginx terminates TLS (TLS 1.2/1.3, HSTS), blocks `/metrics` and `/internal/`, and logs neither IPs nor query strings.

**Monitoring:**

- Prometheus metrics at `/metrics`, reachable only on the internal network.
- Sentry via `SENTRY_DSN`, with request bodies and headers stripped.
- JSON logs from structlog, with tokens, keys and configs redacted.

### Backups

Run a daily `pg_dump`, for example from the host's crontab:

```cron
30 2 * * * cd /srv/vpn && make backup && find deploy/backups -name '*.dump' -mtime +14 -delete
```

Restore with `pg_restore -U vpn -d vpn --clean --if-exists <file>`. Copy the dumps off-host, for example to object storage with versioning. The dumps contain Fernet-encrypted secrets, so keep `FERNET_KEY` backed up **separately**.

### Demo on Vercel (not for production)

`api/index.py` and `vercel.json` deploy the control API as a single serverless function.

- Set `DEPLOY_TARGET=vercel` and a **pooled** Neon/Supabase `DATABASE_URL`. SQLAlchemy then uses `NullPool` and statement caching is turned off.
- `REDIS_URL` is optional (Upstash). Without it, caching falls back to memory and rate limiting is turned off.
- No ARQ worker runs on Vercel. Vercel Cron calls `GET /internal/cron/{job}` with `Authorization: Bearer $CRON_SECRET`. Set the same `CRON_SECRET` in the project environment.
- The Hobby plan allows only daily crons; per-minute schedules need Pro.
- Run migrations from your machine or CI: `cd control_api && DATABASE_URL=... uv run alembic upgrade head`.
- Node agents and WireGuard always run on Linux VPSes.

---

## 5. Flutter integration guide

**Base URL:** `https://api.example.com/api/v1`. Send `X-App-Version: <version>` on every call so the server can return `426 APP_UPDATE_REQUIRED`.

### First launch (no login, email or password)

```dart
final storage = FlutterSecureStorage();
var installId = await storage.read(key: 'install_id');
if (installId == null) { installId = const Uuid().v4(); await storage.write(key: 'install_id', value: installId); }

var token = await storage.read(key: 'device_token');
if (token == null) {
  // Optional but recommended: attestation bound to a server nonce
  final challenge = (await dio.post('/devices/challenge')).data['challenge'];
  // Android: Play Integrity standard/classic request with nonce = challenge
  // iOS: DCAppAttestService.generateKey + attestKey(keyId, clientDataHash: SHA256(challenge))
  final res = await dio.post('/devices/register', data: {
    'install_id': installId, 'platform': Platform.isIOS ? 'ios' : 'android',
    'app_version': appVersion, 'os_version': osVersion,
    'attestation_token': attestation,       // Play Integrity token, or base64 App Attest object
    'attestation_key_id': appAttestKeyId,   // iOS only
    'challenge': challenge,
  });
  token = res.data['device_token'];          // shown once; only its hash is stored server-side
  await storage.write(key: 'device_token', value: token);
}
dio.options.headers['Authorization'] = 'Device $token';
```

- On **`401 DEVICE_NOT_REGISTERED`**, delete the stored token and register again.
- On **`409 DEVICE_EXISTS`** (the Keychain survived a reinstall), register again with a fresh attestation; the server then issues a new token. If attestation is unavailable, generate a new `install_id`.
- Call **`GET /app-config`** at startup. If `force_update` is set or `min_supported_version` is higher than the app version, block the app with an update screen. If `maintenance` is set, show `maintenance_message`.

### Connecting (client-generated keys)

```dart
final kp = await X25519().newKeyPair();                       // package:cryptography
final pub = base64Encode((await kp.extractPublicKey()).bytes);
final priv = base64Encode(await kp.extractPrivateKeyBytes());
final res = await dio.post('/vpn/connect', data: {'server_id': selectedServerIdOrAuto, 'client_public_key': pub});
final config = (res.data['config'] as String).replaceFirst('__CLIENT__', priv);
await wireguard.startVpn(serverAddress: ..., wgQuickConfig: config, providerBundleIdentifier: ...); // wireguard_flutter
```

- Generate a **new keypair per connect**. A public key may be active on only one peer at a time.
- Keep the private key in memory, or in secure storage while the tunnel is up. It never leaves the device.
- For "Fastest", pass `"server_id": "auto"`, or call `GET /servers/recommended`.
- For free users, `session_expires_at` is when the session ends; after that the app may reconnect. On disconnect, call `POST /vpn/disconnect`.
- `GET /servers` returns `load` (0–100), `is_premium` and `locked`. Show locked servers with an upgrade prompt.

### Purchases (`in_app_purchase`)

- **Android:** after a successful purchase, call `POST /purchases/google/verify {product_id, purchase_token: purchaseDetails.verificationData.serverVerificationData}`. The server verifies and acknowledges it.
- **iOS (StoreKit 2):** call `POST /purchases/apple/verify {signed_transaction: <JWS>}`.
- **Restore Purchases:** call `POST /purchases/restore {store: "google_play", google: {...}}` or `{store: "app_store", apple: {...}}`.
  - On `409 DEVICE_LIMIT_REACHED`, `error.details.linked_devices` lists `{device_id, platform, last_seen_at}`.
  - Let the user choose a device to remove, call `POST /purchases/unlink-device/{device_id}`, then retry.
- After a purchase, refresh with `GET /devices/me` (tier, expiry, limits, linked device count).

### Errors

Every error has the shape `{"error": {"code": "...", "message": "...", "request_id": "..."}}`.

| Code | HTTP | App behaviour |
|---|---|---|
| `DEVICE_NOT_REGISTERED` | 401 | Re-register silently |
| `DEVICE_BANNED` | 403 | Show the blocked screen |
| `PREMIUM_REQUIRED` | 402 | Show the paywall |
| `FREE_LIMIT_REACHED` | 403 | Show the daily limit reached message and an upgrade prompt |
| `DEVICE_LIMIT_REACHED` | 409 | Show linked devices; offer to unlink one |
| `SERVER_FULL` | 503 | Suggest another server, or "auto" |
| `SERVER_UNAVAILABLE` | 503 | Retry with backoff, or pick another server |
| `APP_UPDATE_REQUIRED` | 426 | Force-update screen |
| `RATE_LIMITED` | 429 | Back off (see `Retry-After`) |

---

## 6. API overview

| Area | Endpoints |
|---|---|
| Devices | `POST /devices/challenge`, `POST /devices/register`, `POST /devices/rotate-token`, `GET/DELETE /devices/me` |
| App | `GET /app-config` (cached 5 min) |
| Servers | `GET /servers` (cached 30 s), `GET /servers/recommended` |
| VPN | `POST /vpn/connect`, `POST /vpn/disconnect`, `DELETE /vpn/peers/{id}` |
| Purchases | `GET /plans`, `POST /purchases/{google,apple}/verify`, `POST /purchases/restore`, `POST /purchases/unlink-device/{id}` |
| Webhooks | `POST /webhooks/google` (Pub/Sub OIDC push), `POST /webhooks/apple` (JWS); both idempotent |
| Admin | `POST /admin/auth/login` → `POST /admin/auth/login/totp`, `/refresh`, `/logout`; CRUD `/admin/servers`, `POST /admin/servers/{id}/sync`; `GET/PATCH /admin/devices`; `GET /admin/stats`; `PATCH /admin/app-config`; `GET /admin/audit-logs` |
| System | `GET /health`, `GET /ready`, `GET /metrics` (internal), `/internal/cron/{job}` (CRON_SECRET) |

**Admin security:**

- Passwords are hashed with Argon2id, and TOTP is mandatory, with replay protection.
- Access JWTs last 15 minutes. Refresh tokens rotate, and reusing an old one revokes all of that admin's sessions.
- An account locks after 5 failed attempts.
- `ADMIN_IP_ALLOWLIST` can restrict where admins log in from.
- Admin actions are written to `audit_logs`.

**Store setup.**

- **Google:**
  - Grant the service account in `GOOGLE_SERVICE_ACCOUNT_JSON_PATH` access in Play Console.
  - Create a Pub/Sub push subscription to `/api/v1/webhooks/google` with authentication enabled. Its audience must equal `GOOGLE_PUBSUB_AUDIENCE`, and set `GOOGLE_PUBSUB_SERVICE_ACCOUNT_EMAIL` to the pushing service account.
- **Apple:**
  - Set the App Store Server Notifications v2 URL to `/api/v1/webhooks/apple`.
  - Download *Apple Root CA – G3* (`APPLE_ROOT_CA_PATH`) and the *Apple App Attestation Root CA* (`APPLE_APP_ATTEST_ROOT_CA_PATH`).
  - Create an In-App Purchase API key (`APPLE_ISSUER_ID`, `APPLE_KEY_ID`, `APPLE_PRIVATE_KEY_PATH`).
- Product ids are mapped to plans in the `plans` table (`store_product_id_android` / `store_product_id_ios`); see `scripts/seed.py`.

---

## 7. Privacy statement (for the store listing and privacy policy)

**We do not collect:** names, email addresses, phone numbers, passwords, advertising IDs, browsing history, DNS queries, the websites or IPs you connect to, or traffic contents. The servers keep no connection logs.

**We store, and only for running the service:**

- A random installation ID generated by the app, and a *hash* of the device token.
- Platform, app version and OS version.
- The result of app-integrity attestation.
- A hash of the last client IP. The salt rotates daily, so it cannot be reversed or linked across days. It is used only for abuse limits.
- Purchase state from Apple or Google: product, status, expiry, and a hashed purchase token or the original transaction ID.
- For each VPN server: the WireGuard public key, the assigned private tunnel IP, the last handshake time, and byte counters. These enforce free-tier limits and capacity.
- Per-day aggregate traffic and connection counts per device.

**Retention:**

- Inactive tunnels are removed after 7 days.
- Devices inactive for 180 days are deleted together with all their data.
- Users can delete everything immediately from the app (`DELETE /devices/me`).

Server-generated private keys (only when client-side key generation is disabled), agent API keys and TOTP secrets are encrypted at rest.
