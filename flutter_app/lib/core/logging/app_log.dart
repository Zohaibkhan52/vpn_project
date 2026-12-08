import 'package:flutter/foundation.dart';

/// Minimal logger. Silent in release builds.
///
/// Never pass secrets here: device tokens, keys, WireGuard configs or purchase
/// tokens must not be logged, not even in debug.
class AppLog {
  AppLog._();

  static void d(String message) {
    if (kDebugMode) debugPrint('[vpn] $message');
  }

  static void e(String message, [Object? error]) {
    if (kDebugMode) {
      debugPrint('[vpn][error] $message${error == null ? '' : ': $error'}');
    }
  }
}
