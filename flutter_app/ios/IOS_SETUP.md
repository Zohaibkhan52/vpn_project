# iOS setup (done on a Mac)

The Dart code, the Runner configuration and the tunnel extension sources are ready.
The steps below can only be done in Xcode on a Mac, with a **paid Apple Developer account**.
The Network Extension entitlement does not work with a free account, and the VPN tunnel
**does not run in the iOS Simulator**, so test on a real iPhone.

Already done in this repo:

| What | Where |
|---|---|
| Deployment target raised to iOS 15.0 | `Runner.xcodeproj` (all configs) and `Podfile` |
| Runner entitlements (Packet Tunnel + App Group) | `Runner/Runner.entitlements`, set as `CODE_SIGN_ENTITLEMENTS` |
| Display name | `Runner/Info.plist` → `VPN Project` |
| Packet Tunnel provider, Info.plist, entitlements | `WGExtension_template/` |
| StoreKit 2 | `in_app_purchase_storekit` 0.4.17 uses StoreKit 2 by default; the app sends the signed transaction (JWS) to `POST /purchases/apple/verify` |

Ids used below (change them everywhere at once if the real ones differ, see step 0):

- App: `com.example.vpnProject`
- Extension: `com.example.vpnProject.WGExtension`
- App Group: `group.com.example.vpnProject`

---

## 0. Decide the real ids (before anything else)

If the real bundle id is not `com.example.vpnProject`, change it in **all** of these:

1. `lib/core/config/env.dart` → `AppIds.iosBundleId` (the extension id and the App Group are derived from it), plus `AppIds.iosAppStoreId` once the app exists in App Store Connect.
2. `ios/Runner/Runner.entitlements` → the App Group.
3. `ios/WGExtension_template/WGExtension.entitlements` → the App Group.
4. `ios/WGExtension_template/PacketTunnelProvider.swift` → `appGroupId`.
5. Xcode → Runner target → General → Bundle Identifier.
6. Backend `.env` → `APPLE_BUNDLE_ID`.

## 1. Apple Developer portal

1. **Identifiers → App IDs → +**: register `com.example.vpnProject` with these capabilities:
   **Network Extensions**, **App Groups**, **In-App Purchase**.
2. Register `com.example.vpnProject.WGExtension` with **Network Extensions** and **App Groups**.
3. **Identifiers → App Groups → +**: `group.com.example.vpnProject`. Assign it to both App IDs
   (edit each App ID → App Groups → Configure).
4. If you use manual signing, create or refresh development and distribution provisioning profiles for
   **both** App IDs now. With automatic signing Xcode does this for you in step 3.

Write down your **Team ID** (Membership page). Both targets must use the same team.

## 2. Open the workspace

```bash
cd flutter_app
flutter pub get
cd ios && pod install && cd ..
open ios/Runner.xcworkspace        # the .xcworkspace, not the .xcodeproj
```

## 3. Runner target: signing and capabilities

Runner → **Signing & Capabilities**:

1. Team: your team. Bundle Identifier: `com.example.vpnProject`.
2. `Runner.entitlements` is already referenced. Xcode shows **Network Extensions (Packet Tunnel)**
   and **App Groups (group.com.example.vpnProject)**. If not, click **+ Capability** and add both.
   Tick *Packet Tunnel* and the group.
3. **+ Capability → In-App Purchase**.

## 4. Add the Packet Tunnel extension target

1. **File → New → Target… → iOS → Network Extension → Next**.
2. Product Name **`WGExtension`**, Team = same team, Language **Swift**, Provider Type **Packet Tunnel Provider**,
   Embed in Application **Runner**. Finish. When asked to activate the scheme, choose **Cancel**,
   so the Runner scheme stays selected.
3. Check that the bundle id is `com.example.vpnProject.WGExtension`. It must equal
   `AppIds.iosTunnelExtensionId`.
4. WGExtension → General → **Minimum Deployments: iOS 15.0**.
5. Replace the files Xcode generated in `ios/WGExtension/` with the ones from `ios/WGExtension_template/`:
   - `PacketTunnelProvider.swift` (replace the contents)
   - `Info.plist` (replace, or make sure `NSExtension` matches)
   - `WGExtension.entitlements` (replace the contents)
6. WGExtension → **Signing & Capabilities**: Team = same team. Add **Network Extensions → Packet Tunnel** and
   **App Groups → group.com.example.vpnProject**. These must match the entitlements file.
7. WGExtension → Build Settings: set **Code Signing Entitlements** to `WGExtension/WGExtension.entitlements`.

## 5. Add WireGuardKit (Swift Package) to the extension

This follows the official wireguard-apple instructions.

1. Install the Go toolchain on the Mac: `brew install go`. The bridge is written in Go.
2. **File → Add Package Dependencies…** → URL `https://git.zx2c4.com/wireguard-apple`, rule *Branch: master*
   (or the latest tag) → **Add Package**. Add the product **WireGuardKit** to the **WGExtension** target only,
   **not** Runner.
3. Add the Go bridge as an External Build System target:
   1. **File → New → Target… → Other → External Build System → Next**.
   2. Product Name **`WireGuardGoBridgeiOS`**, Build Tool **`/usr/bin/make`**. Finish.
   3. Select the new target → **Info** tab → Directory:
      `${BUILD_DIR%Build/*}SourcePackages/checkouts/wireguard-apple/Sources/WireGuardKitGo`
      and tick **Pass build settings in environment**.
   4. Build Settings of `WireGuardGoBridgeiOS`: **Base SDK = iOS** (`SDKROOT = iphoneos`). If `go` is not found, add a
      user-defined setting `PATH = ${PATH}:/opt/homebrew/bin:/usr/local/go/bin`.
4. WGExtension → **Build Phases → Target Dependencies → +** → `WireGuardGoBridgeiOS`.
5. Build Settings of WGExtension, Runner and WireGuardGoBridgeiOS: **User Script Sandboxing
   (`ENABLE_USER_SCRIPT_SANDBOXING`) = No**.
6. Runner → **Build Phases**: drag **Embed Foundation Extensions** below **Copy Bundle Resources**.
   Otherwise Xcode can report a dependency cycle with Flutter's "Thin Binary" script.

> The plugin's own guide (`wireguard_flutter_plus/ios_setup_readme.md`) uses a copied `WireGuardKitGo`
> folder and a `libwg-go.a` link step instead of the SPM checkout. Either approach works. Use one of them, not both.

## 6. In-App Purchase

1. App Store Connect: create the app, then two **auto-renewable subscriptions** in one group, with the
   product ids from the backend seed (`vpn.premium.monthly`, `vpn.premium.yearly`). The app reads the ids
   from `GET /plans` at runtime.
2. For local testing: **File → New → File… → StoreKit Configuration File** (`Products.storekit`, synced with
   App Store Connect, or local with the same ids). Then **Product → Scheme → Edit Scheme → Run → Options →
   StoreKit Configuration**: select it.
   Note that transactions from a local StoreKit configuration are **not** signed by Apple, so
   `/purchases/apple/verify` rejects them. Test the real flow with a **Sandbox** tester
   (App Store Connect → Users and Access → Sandbox), with the StoreKit configuration set to *None*.
3. Backend `.env`: set the App Store Server API key values described in `backend/README.md`.

## 7. App Transport Security

Release builds talk to `https://…` only and need no ATS exception.

For a debug build against a backend on your Mac over plain HTTP, add this **temporarily** to
`Runner/Info.plist`, and **remove it before archiving**:

```xml
<key>NSAppTransportSecurity</key>
<dict>
    <key>NSExceptionDomains</key>
    <dict>
        <key>192.168.1.10</key>   <!-- your Mac's LAN IP -->
        <dict>
            <key>NSExceptionAllowsInsecureHTTPLoads</key><true/>
        </dict>
    </dict>
</dict>
```

ATS exceptions do not work with bare IP addresses on every iOS version. If loads still fail, give the Mac a
hostname (for example `mymac.local`) and use that hostname. An easier way is to expose the dev backend over HTTPS
(ngrok, Cloudflare tunnel) and run:

```bash
flutter run --dart-define=API_BASE_URL=https://<tunnel-host>/api/v1
```

Release builds refuse a non-HTTPS `API_BASE_URL` at startup.

## 8. Run on a real iPhone

```bash
flutter run --release --dart-define=API_BASE_URL=https://<your-domain>/api/v1
```

On the first connect, iOS asks *"VPN Project Would Like to Add VPN Configurations"*. Tap Allow and
enter the passcode. The profile then appears under Settings → VPN.

Debugging the extension: Console.app → select the device → filter on subsystem
`com.example.vpnProject.WGExtension`, or in Xcode use **Debug → Attach to Process → WGExtension**.

## 9. Checklist

- [ ] Both App IDs are registered with Network Extensions and App Groups, and both use the same group.
- [ ] Runner and WGExtension are signed with the same team, and both provisioning profiles include the capabilities.
- [ ] WGExtension bundle id = `AppIds.iosTunnelExtensionId`.
- [ ] The App Group is the same in both entitlements files, in `PacketTunnelProvider.swift` and in `AppIds.iosAppGroup`.
- [ ] WireGuardKit is linked to WGExtension only, and the Go bridge target builds.
- [ ] Connect/disconnect works on a device, the tunnel keeps running in the background, and Settings → VPN shows it.
- [ ] A Sandbox purchase is verified by the backend, and the restore and device-limit flows work.
- [ ] The ATS exception is removed before archiving.

## Known limits (wireguard_flutter_plus 1.0.9)

- The plugin stores the full wg-quick config, private key included, in the VPN profile's
  `providerConfiguration`. That storage belongs to the system and other apps cannot read it, but it is not the
  Keychain. The official WireGuard app stores a Keychain reference instead. Changing this means forking the plugin.
- The plugin has no API for `NEOnDemandRule` ("connect on demand") or `includeAllNetworks` (kill switch).
  Both were optional in the brief, so the app does not offer them on iOS.
