import 'package:flutter/foundation.dart';

/// Build-time configuration (`--dart-define`).
///
/// Example:
/// `flutter run --dart-define=API_BASE_URL=http://10.0.2.2:8000/api/v1`
class Env {
  Env._();

  /// Base URL of the control API. Already ends in `/api/v1`.
  /// Default: Android emulator → host machine (`make dev` in backend/).
  static const String apiBaseUrl = String.fromEnvironment(
    'API_BASE_URL',
    defaultValue: 'https://rudder-applicant-good.ngrok-free.dev/api/v1',
  );

  /// Terms of use page (required on the paywall by Apple and Google).
  static const String termsUrl = String.fromEnvironment(
    'TERMS_URL',
    defaultValue: 'https://example.com/terms', // TODO(release): real terms URL.
  );

  /// Release builds must talk to the backend over HTTPS only.
  static bool get isApiUrlAllowed =>
      !kReleaseMode || apiBaseUrl.startsWith('https://');
}

/// App identity, kept in one place.
///
/// TODO(release): replace the example ids with the real ones. They must match
/// the backend `.env` values `GOOGLE_PLAY_PACKAGE_NAME` and `APPLE_BUNDLE_ID`,
/// `android/app/build.gradle.kts` (applicationId) and the Xcode project
/// (bundle id of Runner + `.WGExtension`). See ios/IOS_SETUP.md.
class AppIds {
  AppIds._();

  static const String appName = 'Zoa';

  static const String androidApplicationId = 'com.example.vpn_project';
  static const String iosBundleId = 'com.example.vpnProject';

  /// Packet Tunnel extension target (iOS).
  static const String iosTunnelExtensionId = '$iosBundleId.WGExtension';

  /// App Group shared by Runner and the extension (iOS).
  static const String iosAppGroup = 'group.$iosBundleId';

  /// Numeric App Store id, used for the "Update" button. Empty until the app
  /// is created in App Store Connect.
  static const String iosAppStoreId = '';

  static const String playStoreUrl =
      'https://play.google.com/store/apps/details?id=$androidApplicationId';
  static const String appStoreUrl = iosAppStoreId == ''
      ? 'https://apps.apple.com/'
      : 'https://apps.apple.com/app/id$iosAppStoreId';

  static const String playSubscriptionsUrl =
      'https://play.google.com/store/account/subscriptions?package=$androidApplicationId';
  static const String appleSubscriptionsUrl =
      'https://apps.apple.com/account/subscriptions';
}
