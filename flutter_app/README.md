# VPN Project: Flutter app (Android + iOS)

An anonymous WireGuard VPN client for the FastAPI backend in `../backend`. It has no accounts: each install
registers silently and gets a device token.

## Run (Android emulator against the local backend)

```bash
# backend/
make dev
uv run python -m scripts.seed --sample-server

# flutter_app/
flutter pub get
flutter run --dart-define=API_BASE_URL=http://10.0.2.2:8000/api/v1
```

`API_BASE_URL` defaults to `http://10.0.2.2:8000/api/v1`. Plain HTTP is allowed **only in debug builds** and
only to `10.0.2.2` / `localhost` (`android/app/src/debug/res/xml/network_security_config.xml`).
Release builds refuse a non-HTTPS URL.

A real tunnel needs a real VPN node (`backend/README.md` section 3). Without one, the API flow
(register → servers → connect) works, and the tunnel reports a clean "could not start" error after
30 s at most.

Other `--dart-define`s: `TERMS_URL`.

## Release (Android)

1. Create `android/key.properties` (git-ignored):
   ```
   storePassword=...
   keyPassword=...
   keyAlias=upload
   storeFile=C:/path/to/upload-keystore.jks
   ```
2. `flutter build appbundle --dart-define=API_BASE_URL=https://<domain>/api/v1`

Without `key.properties` the release build is signed with the debug key. Never upload that build.

## iOS

See [`ios/IOS_SETUP.md`](ios/IOS_SETUP.md). The Xcode steps need a Mac and a paid developer account.

## Ids and config, in one place

`lib/core/config/env.dart` holds the app name, the Android application id, the iOS bundle id, the extension id,
the App Group and the store URLs. Each of these must match the backend `.env`
(`GOOGLE_PLAY_PACKAGE_NAME`, `APPLE_BUNDLE_ID`) and the native projects. TODOs mark every place to change.

## Layout

```
lib/
  main.dart, app.dart
  core/        config, device info, attestation interface, network (dio, auth interceptor,
               error mapping), storage, router, theme, utils
  features/
    bootstrap/      app-config check, registration, /devices/me, splash
    servers/        list, grouping, selection (incl. "auto")
    vpn/            keys, connect/disconnect, tunnel service (wireguard_flutter_plus), home
    subscription/   plans, paywall, purchase stream, restore, linked devices
    settings/       plan, theme, kill switch (Android), delete my data, rotate token
    system_screens/ force update, maintenance, banned, unverified, no connection
  l10n/        app_en.arb (all user-facing strings)
```

Data flows screen → controller (Riverpod notifier) → repository → `ApiClient`. Widgets never call dio.

## Tests

```bash
flutter analyze
flutter test
```
