# Build the Flutter VPN App (Android + iOS) on the Existing FastAPI Backend

You are a senior Flutter engineer. Build a complete, production-ready **WireGuard VPN app for Android and iOS** in the existing Flutter project at `F:\vpn_project\flutter_app`. The backend is already built. **Do not change the backend.** Your job is the app: API integration, the WireGuard tunnel on both platforms, in-app purchases and all screens.

The backend source is at `F:\vpn_project\backend`. It is the source of truth. When this document and the backend disagree, follow the backend code and tell the user about the difference. Useful files:

- `backend/README.md`, section 5 "Flutter integration guide" and section 6 "API overview"
- `backend/control_api/app/schemas/*.py`: exact request and response shapes
- `backend/control_api/app/api/v1/*.py`: routes
- `backend/control_api/app/core/exceptions.py`: error codes
- Swagger, when the backend runs locally (`make dev` in `backend/`): `http://localhost:8000/docs`

---

## 1. Current state of the Flutter project

- It is the untouched `flutter create` template: only `lib/main.dart` (counter demo) and `test/widget_test.dart`.
- Package name `vpn_project`, Dart SDK `^3.11.0`, Flutter 3.41.1 stable.
- Android: `applicationId = com.example.vpn_project`, Kotlin DSL Gradle (`android/app/build.gradle.kts`), release builds signed with the debug key.
- iOS: bundle id `com.example.vpnProject`, deployment target 13.0, uses `SceneDelegate.swift`. There is no Podfile yet; it is generated on the first `pod install` or iOS build.
- The development machine runs **Windows**. Android can be built and tested here. **iOS needs a Mac with Xcode and a paid Apple Developer account** (the Network Extension entitlement does not work on a free account, and the VPN tunnel does not run in the iOS Simulator). Prepare all iOS code and configuration, and write down exactly which steps must be done in Xcode on a Mac.

---

## 2. What the product is

- **No accounts.** No sign-up, login, email or password. Each install is an anonymous device with a **device token**.
- **Free tier** and **Premium tier** (store subscriptions). Free users can use free servers only, with a session time limit (default 60 minutes) and optional daily data or speed caps. Premium users can use all servers.
- **Protocol: WireGuard**, full tunnel (`AllowedIPs = 0.0.0.0/0, ::/0`). The app generates its own X25519 keypair. The private key never leaves the device.
- Plans (from `backend/control_api/scripts/seed.py`):

| Plan code | Android product id | iOS product id | Max devices |
|---|---|---|---|
| `monthly` | `vpn_premium_monthly` | `vpn.premium.monthly` | 3 |
| `yearly` | `vpn_premium_yearly` | `vpn.premium.yearly` | 5 |

Load product ids from `GET /plans` at runtime. Do not hard-code them.

---

## 3. Decisions to confirm with the user before starting

Ask about these at the start. If there is no answer, use the default and keep it easy to change in one place:

1. **App name, Android applicationId and iOS bundle id.** The backend `.env.example` uses `com.example.vpn` for `GOOGLE_PLAY_PACKAGE_NAME` and `APPLE_BUNDLE_ID`; these must match the real app ids. Default: keep the current ids and put a TODO in one place.
2. **API base URL.** Read it from `--dart-define=API_BASE_URL=...`. Default for development: `http://10.0.2.2:8000/api/v1` (Android emulator to the host machine). Production: `https://<domain>/api/v1`.
3. **Apple Team ID** (needed for the App Group and the Network Extension).
4. **Brand colours or designs.** If there are none, use a clean dark theme (see section 9).

---

## 4. Tech stack

Check every package on pub.dev for the current version, null safety, and support for both Android and iOS before you add it. If a package is unmaintained or broken, choose an alternative and say why.

| Concern | Package |
|---|---|
| State management and DI | `flutter_riverpod` (with code generation optional) |
| Routing | `go_router` |
| HTTP | `dio` with interceptors |
| Secure storage | `flutter_secure_storage` |
| IDs | `uuid` |
| X25519 keys | `cryptography` (`X25519()`) |
| WireGuard tunnel | `wireguard_flutter` (see section 7). If it does not meet the requirements, write your own platform channels on top of the official WireGuard libraries: `com.wireguard.android:tunnel` on Android and WireGuardKit (`wireguard-apple`) in an iOS Packet Tunnel extension. |
| Purchases | `in_app_purchase`, with `in_app_purchase_storekit` in **StoreKit 2** mode on iOS (the backend needs the StoreKit 2 signed transaction JWS) |
| App and device info | `package_info_plus`, `device_info_plus` |
| Connectivity | `connectivity_plus` |
| Models | `freezed` + `json_serializable` (or hand-written models; be consistent) |
| Country flags | an emoji from `country_code`, or a small flag asset package |
| Optional, phase 2 | Play Integrity and App Attest (see section 6.7) |

### Folder layout (feature-first)

```
lib/
  main.dart                    bootstrap, ProviderScope, error zone
  app.dart                     MaterialApp.router, theme
  core/
    config/env.dart            API_BASE_URL and other --dart-define values
    network/                   dio client, auth interceptor, error mapping (ApiException with ErrorCode)
    storage/secure_store.dart
    router/app_router.dart
    theme/
    utils/                     version compare, formatters (bytes, durations)
  features/
    bootstrap/                 app-config check, device registration, splash
    servers/                   models, repository, list screen, recommended
    vpn/                       key generation, connect/disconnect, tunnel service, home screen
    subscription/              plans, paywall, purchase, restore, linked devices
    settings/                  privacy, delete my data, about, version
    system_screens/            force update, maintenance, banned, no internet
```

Rules: widgets do not call dio directly. Use screen → controller/notifier → repository → API client.

---

## 5. API contract

**Base URL:** `{API_BASE_URL}`, which already ends in `/api/v1`.

**Headers on every request:**

- `X-App-Version: <version from package_info_plus>` (for example `1.0.0`). The server answers `426 APP_UPDATE_REQUIRED` when it is too old.
- `Authorization: Device <device_token>` on every endpoint except `/devices/challenge`, `/devices/register`, `/app-config` and `/plans`.
- `Content-Type: application/json`.

**Error shape (every error):**

```json
{"error": {"code": "SERVER_FULL", "message": "...", "request_id": "...", "details": {}}}
```

`details` appears only on some errors. Map every error to a typed `ApiException(code, message, statusCode, details, requestId)`.

### 5.1 Endpoints the app uses

| Method and path | Auth | Request | Response |
|---|---|---|---|
| `GET /app-config` | none | | `AppConfig` |
| `POST /devices/challenge` | none | | `{challenge: string, expires_in: int}` |
| `POST /devices/register` | none | `RegisterRequest` | **201** `{device_id, device_token, tier}` |
| `POST /devices/rotate-token` | Device | | `{device_id, device_token, tier}` |
| `GET /devices/me` | Device | | `DeviceMe` |
| `DELETE /devices/me` | Device | | **204** |
| `GET /servers` | Device | | `{servers: [ServerPublic]}` |
| `GET /servers/recommended` | Device | | `ServerPublic` |
| `POST /vpn/connect` | Device | `{server_id: uuid \| "auto", client_public_key: base64}` | `ConnectResponse` |
| `POST /vpn/disconnect` | Device | `{peer_id?: uuid}` | **204** |
| `DELETE /vpn/peers/{peer_id}` | Device | | **204** |
| `GET /plans` | none | | `[Plan]` |
| `POST /purchases/google/verify` | Device | `{product_id, purchase_token}` | `Entitlement` |
| `POST /purchases/apple/verify` | Device | `{signed_transaction}` (StoreKit 2 JWS) | `Entitlement` |
| `POST /purchases/restore` | Device | `{store: "google_play", google: {product_id, purchase_token}}` or `{store: "app_store", apple: {signed_transaction}}` | `Entitlement` |
| `POST /purchases/unlink-device/{device_id}` | Device | | **204** |

Do not call `/admin/*`, `/webhooks/*` or `/internal/*` from the app.

### 5.2 Models (copied from the backend Pydantic schemas)

```text
AppConfig {
  min_supported_version: string
  latest_version: string
  force_update: bool
  maintenance: bool
  maintenance_message: string?
  privacy_policy_url: string
  free_tier: { enabled: bool, session_minutes: int?, daily_data_mb: int?, speed_limit_mbps: int? }
  client_generated_keys: bool
}

RegisterRequest {
  install_id: uuid v4           // generated once, kept in secure storage
  platform: "android" | "ios"
  app_version: string           // must match ^[0-9A-Za-z.\-+ ()]{1,32}$
  os_version: string            // same pattern; sanitise device_info output to fit
  attestation_token: string?    // Play Integrity token, or base64 App Attest object (phase 2)
  attestation_key_id: string?   // iOS App Attest key id (phase 2)
  challenge: string?            // from /devices/challenge (phase 2)
}

DeviceMe {
  device_id: uuid
  platform: "android" | "ios"
  tier: "free" | "premium"
  entitlement_expires_at: datetime?
  entitlement_auto_renew: bool?
  linked_device_count: int
  attestation_status: "verified" | "unverified" | "failed"
  limits: {
    allows_premium_servers: bool, session_minutes: int?, daily_data_mb: int?,
    speed_limit_mbps: int?, max_active_peers: int, max_devices: int?
  }
  data_used_today_mb: float
}

ServerPublic {
  id: uuid, name: string, country_code: string (ISO-2), city: string,
  load: int (0-100), is_premium: bool,
  locked: bool                  // true when this device's tier cannot use it
}

ConnectResponse {
  peer_id: uuid
  server: { id: uuid, name: string, country_code: string }
  session_expires_at: datetime? // free tier only; null for premium
  config: string                // wg-quick config; contains "PrivateKey = __CLIENT__"
}

Plan {
  code, name, max_devices, allows_premium_servers,
  free_session_minutes?, free_daily_data_mb?,
  store_product_id_android?, store_product_id_ios?
}

Entitlement {
  id: uuid, store: "google_play" | "app_store" | "manual", product_id: string,
  status: "active" | "grace" | "expired" | "revoked" | "refunded",
  expires_at: datetime?, auto_renew: bool, linked_devices: int, max_devices: int, tier: string
}
```

All datetimes are ISO-8601 UTC. Parse them with `DateTime.parse(...).toLocal()` for display.

Example `config` from `/vpn/connect`:

```ini
[Interface]
PrivateKey = __CLIENT__
Address = 10.8.0.5/32, fd42:42:42::5/128
DNS = 1.1.1.1, 2606:4700:4700::1111
MTU = 1280

[Peer]
PublicKey = <server key>
Endpoint = de1.example.com:51820
AllowedIPs = 0.0.0.0/0, ::/0
PersistentKeepalive = 25
```

### 5.3 Error codes and what the app must do

| Code | HTTP | App behaviour |
|---|---|---|
| `DEVICE_NOT_REGISTERED` | 401 | Delete the stored token, register again silently, then retry the original request **once** |
| `DEVICE_EXISTS` | 409 (on register) | Keychain/Keystore survived a reinstall without valid attestation. Generate a **new** `install_id`, save it, register again |
| `DEVICE_BANNED` | 403 | Show the blocked screen. No retry |
| `APP_UPDATE_REQUIRED` | 426 | Show the force-update screen (non-dismissible, opens the store page) |
| `PREMIUM_REQUIRED` | 402 | Open the paywall |
| `FREE_LIMIT_REACHED` | 403 | "Daily free limit reached" sheet with an upgrade button |
| `DEVICE_LIMIT_REACHED` | 409 (on purchase/restore) | `error.details.linked_devices` is `[{device_id, platform, last_seen_at}]`. Show the list, let the user unlink one (`POST /purchases/unlink-device/{id}`), then retry |
| `SERVER_FULL` | 503 | "Server is full". Offer "Fastest server" (`auto`) or the server list |
| `SERVER_UNAVAILABLE` / `SERVICE_UNAVAILABLE` | 503 | Retry with backoff (1 s, 2 s, 4 s, max 3), then suggest another server |
| `RATE_LIMITED` | 429 | Wait for the `Retry-After` header, then show "Too many attempts, try again shortly" |
| `ATTESTATION_FAILED` | 403 | Only when the server enforces attestation. Show a "device could not be verified" screen |
| `PEER_LIMIT_REACHED` | 4xx | Call `POST /vpn/disconnect` (no body) to end old sessions, then retry once |
| `INVALID_PURCHASE` | 4xx | "Purchase could not be verified". Do not grant premium |
| `VALIDATION_ERROR`, `INTERNAL_ERROR`, others | | Generic error with the `request_id` shown in small text, for support |
| Network error or timeout | | "No internet / server unreachable" state with a retry button |

---

## 6. Flows

### 6.1 Startup

1. Show the splash. Read `install_id` and `device_token` from secure storage.
2. `GET /app-config` with a 10 s timeout.
   - `force_update == true`, or `min_supported_version > current version` (semantic compare by numeric parts) → **Force update** screen.
   - `maintenance == true` → **Maintenance** screen with `maintenance_message` and a retry button.
   - Network failure → **No connection** screen with retry. If the tunnel is already up (the app was relaunched while connected), still show the home screen with the connected state.
3. No `install_id` → create a UUID v4 and store it.
4. No `device_token` → `POST /devices/register` → store `device_token`.
5. `GET /devices/me` → keep the tier and limits in a provider.
6. Read the native tunnel state (it may already be connected) → go to **Home**.

Never block startup forever: every network call has a timeout, and every failure leads to a screen with retry.

### 6.2 Server list

- `GET /servers` (cached on the server for 30 s). Refresh on pull-to-refresh and when the screen opens.
- Group by country. Show the flag, city, a load bar (green < 50, amber < 80, red otherwise) and a crown icon for premium.
- `locked == true` → show a lock. Tapping it opens the paywall.
- Pin a **"Fastest server"** item at the top. It uses `server_id: "auto"`.
- Remember the last selected server in local storage (normal storage is fine).

### 6.3 Connect (client-generated keys)

```dart
final kp = await X25519().newKeyPair();
final pub = base64Encode((await kp.extractPublicKey()).bytes);
final priv = base64Encode(await kp.extractPrivateKeyBytes());
final res = await api.connect(serverId: selectedIdOrAuto, clientPublicKey: pub);
final config = res.config.replaceFirst('__CLIENT__', priv);
await tunnel.start(config: config, serverName: res.server.name);
```

- Make a **new keypair for every connect**. Keep the private key only in memory, or in secure storage while the tunnel is up. Never log it. Never log the config.
- If `AppConfig.client_generated_keys == false`, send `client_public_key: null`. The returned config then already holds the private key; use it as is.
- On Android, ask for VPN permission (`VpnService.prepare`) before the first connect. If the user refuses, show an explanation and a retry button.
- Connection states for the UI: `disconnected → connecting → connected → disconnecting`, plus `error`. Drive them from the **native tunnel status stream**, not only from the API result.
- Save the `peer_id`, `server` and `session_expires_at` of the active session (local storage), so a relaunch can show it and disconnect correctly.

### 6.4 Connected state and free-session timer

- Home shows: connected server (flag, name), connection duration, and download/upload bytes if the plugin provides them.
- Free tier: count down to `session_expires_at`. Two minutes before the end, show a notice. At expiry the server revokes the peer and traffic stops: stop the tunnel, call `POST /vpn/disconnect`, show "Free session ended" with **Reconnect** and **Go Premium** buttons. Reconnect makes a new connect call.
- Show `data_used_today_mb` against `limits.daily_data_mb` when a daily cap exists. Refresh `GET /devices/me` when Home opens and after each connect or disconnect.

### 6.5 Disconnect

1. Stop the native tunnel first, so the user is disconnected even if the API call fails.
2. `POST /vpn/disconnect {peer_id}`. Errors here are ignored and logged.
3. Clear the saved session.

### 6.6 Purchases

- Load `GET /plans`, then query store products with the platform's product ids (`store_product_id_android` / `store_product_id_ios`).
- Paywall: plan cards with the localized store price, period, device count, "all servers", and a **Restore purchases** button. Add links to the privacy policy (`privacy_policy_url`) and terms, as Apple and Google require.
- Listen to `InAppPurchase.instance.purchaseStream` from app start (a singleton), not only on the paywall.
- **Android:** on `purchased` → `POST /purchases/google/verify {product_id, purchase_token: purchaseDetails.verificationData.serverVerificationData}`. The **server** acknowledges the purchase, but still call `completePurchase` when `pendingCompletePurchase` is true.
- **iOS (StoreKit 2):** enable StoreKit 2 in `in_app_purchase_storekit`. Send the signed transaction JWS (in SK2 mode, `serverVerificationData`; confirm this in the plugin source for the version you use) → `POST /purchases/apple/verify {signed_transaction}`. Then `completePurchase`.
- **Restore:** call `restorePurchases()`. For each restored item, call `POST /purchases/restore` with the right store payload.
- On `DEVICE_LIMIT_REACHED`, show the linked-devices sheet (platform and "last seen"), unlink, then retry.
- After success, call `GET /devices/me` and refresh the server list, so locks disappear.
- Settings shows the plan, expiry date, auto-renew status, and a "Manage subscription" link (Play subscriptions page / `https://apps.apple.com/account/subscriptions`).

### 6.7 Attestation (phase 2, optional)

The backend default is `ATTESTATION_MODE=log`: registration works without attestation, and the device becomes `unverified`. Ship phase 1 **without** attestation (send `null`s). In phase 2, add:

- `POST /devices/challenge` → `challenge`.
- **Android:** a Play Integrity request with `nonce = challenge` → `attestation_token`.
- **iOS:** `DCAppAttestService.generateKey` → `attestKey(keyId, clientDataHash: SHA256(challenge))` → base64 object as `attestation_token`, `keyId` as `attestation_key_id`.
- Write the platform channel code for both, behind one Dart interface. If attestation fails on the device, still register without it.

### 6.8 Settings

- Current plan and limits, the app version, and the device id (short form, for support).
- Privacy policy link.
- **Delete my data:** confirm → stop the tunnel → `DELETE /devices/me` → wipe secure storage and local storage → restart the bootstrap flow (it registers a new device).
- Optional: "Rotate device token" (`POST /devices/rotate-token`, then store the new token).

---

## 7. Native VPN setup

### 7.1 With `wireguard_flutter`

Its documented API (check against the current version):

```dart
final wg = WireGuardFlutter.instance;
await wg.initialize(interfaceName: 'wg0');
await wg.startVpn(serverAddress: 'host:port', wgQuickConfig: config,
                  providerBundleIdentifier: '<ios bundle id>.WGExtension');
await wg.stopVpn();
wg.vpnStageSnapshot.listen(...);   // connecting / connected / disconnected ...
```

Wrap it behind your own `VpnTunnelService` interface, so the plugin can be replaced without touching the UI.

### 7.2 Android

- `minSdk` must be at least what the plugin needs (usually 21+). Set it explicitly in `build.gradle.kts`.
- `AndroidManifest.xml`: `INTERNET`, `ACCESS_NETWORK_STATE`, `FOREGROUND_SERVICE`, `POST_NOTIFICATIONS` (Android 13+), plus the `VpnService` declaration with `android.permission.BIND_VPN_SERVICE` if the plugin does not merge it. On Android 14+, set the right `foregroundServiceType` for the VPN foreground service, as the plugin documents.
- Billing: `in_app_purchase` adds `com.android.vending.BILLING`.
- A release signing config that reads from `key.properties` (no keys in git), and R8/ProGuard rules for WireGuard and Play Billing if needed.
- A cleartext-HTTP exception **only for debug builds** (development backend over `http://10.0.2.2`). Release uses HTTPS only.
- The tunnel must keep running when the app is in the background or closed: a foreground service with an ongoing notification ("Connected to Germany 1").
- Users can turn on Always-on VPN and "Block connections without VPN" in system settings (this is the kill switch on Android). Add a Settings item that opens `Settings.ACTION_VPN_SETTINGS`.

### 7.3 iOS (done on a Mac; write a step-by-step `ios/IOS_SETUP.md`)

- Raise the deployment target to what WireGuardKit and the plugin need (usually iOS 15+) in the Xcode project and the Podfile.
- Add a **Network Extension target** (Packet Tunnel Provider), for example bundle id `<app bundle id>.WGExtension`, with the WireGuardKit-based `PacketTunnelProvider.swift` the plugin documents.
- On **both** targets: the *Network Extensions* capability (Packet Tunnel), *App Groups* (`group.<app bundle id>`), and *Keychain Sharing* if needed. Use the same Team ID.
- Signing: the app id and the extension id must both be registered in the Apple Developer portal with these capabilities, then the provisioning profiles regenerated.
- `Info.plist`: a display name. No ATS exception in release. For local development, an ATS exception only for the development host.
- Add an *In-App Purchase* capability, and a StoreKit configuration file for local testing.
- Optional: `NEOnDemandRule` for "Connect on demand" and `includeAllNetworks` for a kill switch. Both are toggles in Settings, off by default.
- It must be tested on a **real device**.

---

## 8. Networking details

- Dio timeouts: connect 10 s, receive 20 s. `/vpn/connect` may take longer, because the server calls the node: use receive 30 s there.
- Interceptor order: add headers → send → on 401 `DEVICE_NOT_REGISTERED` re-register once with a lock (one registration in flight, other requests wait for it) → map errors.
- Never log `Authorization`, `device_token`, keys, the WireGuard config, or purchase tokens. Turn on request logging only in debug, and redact these values.
- Certificate pinning is optional. If you add it, make it easy to switch off and rotate.

---

## 9. UI and UX

Screens: Splash, Home (big connect button), Server list, Paywall, Linked devices sheet, Settings, Force update, Maintenance, Banned, No connection, Free session ended, Daily limit reached.

- Home: a large round connect button with clear states (grey "Tap to connect", animated "Connecting…", green "Connected", red "Error, tap to retry"). Below it: the selected server row (tap to change), a timer, a free-tier banner with the remaining minutes and an "Upgrade" button.
- Dark theme by default, Material 3, one accent colour, which the user can change later. Support light mode too.
- Every network action shows progress, and every failure explains what happened and what to do.
- All user-facing strings go in one place (ARB files with `flutter_localizations`), English first.
- Accessibility: semantic labels on icon buttons, contrast that passes WCAG AA, and layouts that hold up at large font sizes.

---

## 10. Security and privacy rules

- Store the device token, install id and active private key only in `flutter_secure_storage`.
- No analytics SDKs, ad SDKs or crash reporters that collect personal data, unless the user approves them. The backend promises no logs and no personal data (see `backend/README.md` section 7).
- No `print` of secrets. Use a logger that is off in release.
- Release builds must use HTTPS only.

---

## 11. Testing

- Unit tests: version compare, error mapping, `__CLIENT__` key substitution, the 401 re-register interceptor (with a mocked dio), session countdown logic.
- Widget tests: Home states, the server list with locked items, the force-update screen. Replace the template `widget_test.dart`.
- Manual test against the local backend: run `make dev` in `backend/`, seed with `uv run python -m scripts.seed --sample-server`, and run the app on an Android emulator with `--dart-define=API_BASE_URL=http://10.0.2.2:8000/api/v1`. A real tunnel needs a real VPN node (see `backend/README.md` section 3). Without one, check that the API flow works and that the tunnel reports a clean error.
- `flutter analyze` must report no issues. Run `dart format`.

---

## 12. Definition of done

- [ ] A fresh install registers silently and lands on Home with no login.
- [ ] The server list shows load, premium and lock state; "Fastest" works.
- [ ] Connect and disconnect work on a real Android device with a real node; the tunnel survives backgrounding; the notification shows.
- [ ] iOS code, the extension target and the configuration are ready, with `ios/IOS_SETUP.md` listing every Xcode step.
- [ ] The free-session countdown and the end-of-session handling work.
- [ ] Purchase, restore and device-limit unlink work with test accounts (Play license testers / StoreKit sandbox).
- [ ] Every error code in section 5.3 is handled as described.
- [ ] Force-update, maintenance and banned screens work.
- [ ] Delete my data wipes everything and registers again.
- [ ] No secrets in logs; release uses HTTPS only; release signing reads from `key.properties`.
- [ ] `flutter analyze` is clean, and the tests pass.

At the end, give the user a short report: what was built, how to run it, what was tested and how, what is left (for example iOS steps on a Mac, store product setup, real ids), and any place where you found the backend different from this document.
