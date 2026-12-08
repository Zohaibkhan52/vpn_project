import 'dart:async';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:in_app_purchase_storekit/in_app_purchase_storekit.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'app.dart';
import 'core/config/env.dart';
import 'core/device/app_info.dart';
import 'core/logging/app_log.dart';
import 'core/providers.dart';
import 'features/bootstrap/application/bootstrap_controller.dart';
import 'features/subscription/application/purchase_controller.dart';

Future<void> main() async {
  await runZonedGuarded(() async {
    WidgetsFlutterBinding.ensureInitialized();
    FlutterError.onError = (details) {
      AppLog.e('FlutterError', details.exceptionAsString());
      if (kDebugMode) FlutterError.presentError(details);
    };

    if (!Env.isApiUrlAllowed) {
      runApp(const MisconfiguredApp());
      return;
    }

    // iOS: the backend verifies the StoreKit 2 signed transaction (JWS).
    // in_app_purchase_storekit >= 0.4.17 uses StoreKit 2 by default.
    assert(!Platform.isIOS || InAppPurchaseStoreKitPlatform.isStoreKit2Enabled);

    final results = await Future.wait([
      AppInfo.load(),
      SharedPreferences.getInstance(),
    ]);

    final container = ProviderContainer(
      overrides: [
        appInfoProvider.overrideWithValue(results[0] as AppInfo),
        sharedPreferencesProvider.overrideWithValue(
          results[1] as SharedPreferences,
        ),
      ],
    );

    // Listen to the store's purchase stream from app start (section 6.6).
    container.read(purchaseControllerProvider);
    unawaited(container.read(bootstrapProvider.notifier).start());

    runApp(
      UncontrolledProviderScope(container: container, child: const VpnApp()),
    );
  }, (error, stack) => AppLog.e('Uncaught', error));
}
