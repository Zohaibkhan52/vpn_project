import 'dart:io';

import 'package:device_info_plus/device_info_plus.dart';
import 'package:package_info_plus/package_info_plus.dart';

import '../utils/version.dart';

/// Static facts about this install, loaded once at startup.
class AppInfo {
  const AppInfo({
    required this.appVersion,
    required this.buildNumber,
    required this.platform,
    required this.osVersion,
  });

  /// e.g. `1.0.0`, sent as `X-App-Version`.
  final String appVersion;
  final String buildNumber;

  /// `android` or `ios` (backend enum).
  final String platform;

  /// Sanitised to the backend pattern.
  final String osVersion;

  bool get isIos => platform == 'ios';
  bool get isAndroid => platform == 'android';

  static Future<AppInfo> load() async {
    final pkg = await PackageInfo.fromPlatform();
    final device = DeviceInfoPlugin();
    String platform;
    String os;
    if (Platform.isIOS) {
      platform = 'ios';
      final i = await device.iosInfo;
      os = 'iOS ${i.systemVersion}';
    } else {
      platform = 'android';
      if (Platform.isAndroid) {
        final a = await device.androidInfo;
        os = 'Android ${a.version.release} (SDK ${a.version.sdkInt})';
      } else {
        os = Platform.operatingSystemVersion;
      }
    }
    return AppInfo(
      appVersion: sanitizeVersionField(pkg.version),
      buildNumber: pkg.buildNumber,
      platform: platform,
      osVersion: sanitizeVersionField(os),
    );
  }
}
