import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../features/bootstrap/data/device_repository.dart';
import '../features/servers/data/server_repository.dart';
import '../features/subscription/data/purchase_repository.dart';
import '../features/vpn/data/key_service.dart';
import '../features/vpn/data/vpn_repository.dart';
import '../features/vpn/tunnel/vpn_tunnel_service.dart';
import '../features/vpn/tunnel/wireguard_tunnel_service.dart';
import 'config/env.dart';
import 'device/app_info.dart';
import 'device/attestation.dart';
import 'network/api_client.dart';
import 'network/device_auth.dart';
import 'storage/local_store.dart';
import 'storage/secure_store.dart';

/// Overridden in `main()` once loaded.
final appInfoProvider = Provider<AppInfo>(
  (ref) => throw UnimplementedError('appInfoProvider must be overridden'),
);

/// Overridden in `main()` once loaded.
final sharedPreferencesProvider = Provider<SharedPreferences>(
  (ref) =>
      throw UnimplementedError('sharedPreferencesProvider must be overridden'),
);

final secureStoreProvider = Provider<SecureStore>(
  (ref) => FlutterSecureStore(),
);

final localStoreProvider = Provider<LocalStore>(
  (ref) => LocalStore(ref.watch(sharedPreferencesProvider)),
);

final attestationProvider = Provider<AttestationProvider>(
  (ref) => const NoAttestation(),
);

final globalErrorBusProvider = Provider<GlobalErrorBus>(
  (ref) => GlobalErrorBus(),
);

final _diosProvider = Provider((ref) {
  final info = ref.watch(appInfoProvider);
  return buildDios(Env.apiBaseUrl, info.appVersion);
});

final deviceAuthProvider = Provider<DeviceAuth>((ref) {
  return DeviceAuth(
    store: ref.watch(secureStoreProvider),
    registrationDio: ref.watch(_diosProvider).registration,
    appInfo: ref.watch(appInfoProvider),
    attestation: ref.watch(attestationProvider),
  );
});

final apiClientProvider = Provider<ApiClient>((ref) {
  final dio = ref.watch(_diosProvider).main;
  dio.interceptors.add(AuthInterceptor(ref.watch(deviceAuthProvider), dio));
  return ApiClient(dio: dio, bus: ref.watch(globalErrorBusProvider));
});

final appConfigRepositoryProvider = Provider(
  (ref) => AppConfigRepository(ref.watch(apiClientProvider)),
);
final deviceRepositoryProvider = Provider(
  (ref) => DeviceRepository(ref.watch(apiClientProvider)),
);
final serverRepositoryProvider = Provider(
  (ref) => ServerRepository(ref.watch(apiClientProvider)),
);
final vpnRepositoryProvider = Provider(
  (ref) => VpnRepository(ref.watch(apiClientProvider)),
);
final purchaseRepositoryProvider = Provider(
  (ref) => PurchaseRepository(ref.watch(apiClientProvider)),
);

final keyServiceProvider = Provider((ref) => KeyService());

final tunnelServiceProvider = Provider<VpnTunnelService>(
  (ref) => WireGuardTunnelService(),
);

final sessionStoreProvider = Provider((ref) {
  final local = ref.watch(localStoreProvider);
  return SessionStoreAdapter(
    read: () => local.activeSession,
    write: local.setActiveSession,
  );
});
