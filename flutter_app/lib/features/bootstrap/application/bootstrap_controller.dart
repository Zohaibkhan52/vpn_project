import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/logging/app_log.dart';
import '../../../core/network/api_exception.dart';
import '../../../core/providers.dart';
import '../../../core/utils/version.dart';
import '../../vpn/application/vpn_controller.dart';
import '../data/models.dart';

enum BootPhase {
  loading,
  ready,
  forceUpdate,
  maintenance,
  banned,
  unverified,
  noConnection,
  error,
}

class BootstrapState {
  const BootstrapState(
    this.phase, {
    this.message,
    this.error,
    this.offline = false,
  });

  final BootPhase phase;

  /// Maintenance message.
  final String? message;

  /// For [BootPhase.error]: shown with its request id.
  final ApiException? error;

  /// Ready, but the API was unreachable (tunnel was already up at launch).
  final bool offline;

  static const loading = BootstrapState(BootPhase.loading);
}

final appConfigProvider = StateProvider<AppConfig?>((ref) => null);

/// `GET /devices/me`: tier and limits.
class DeviceMeNotifier extends Notifier<DeviceMe?> {
  @override
  DeviceMe? build() => null;

  void set(DeviceMe? me) => state = me;

  /// Errors are swallowed: the last known value stays.
  Future<void> refresh() async {
    try {
      state = await ref.read(deviceRepositoryProvider).me();
    } on ApiException catch (e) {
      AppLog.e('refresh /devices/me', e);
    }
  }
}

final deviceMeProvider = NotifierProvider<DeviceMeNotifier, DeviceMe?>(
  DeviceMeNotifier.new,
);

/// Startup flow (section 6.1). Every step has a timeout and every failure
/// ends on a screen with a retry button.
class BootstrapController extends Notifier<BootstrapState> {
  StreamSubscription<ApiException>? _busSub;
  bool _running = false;

  @override
  BootstrapState build() {
    _busSub = ref.read(globalErrorBusProvider).stream.listen(_onGlobalError);
    ref.onDispose(() => _busSub?.cancel());
    return BootstrapState.loading;
  }

  void _onGlobalError(ApiException e) {
    if (e.code == ErrorCode.appUpdateRequired) {
      state = const BootstrapState(BootPhase.forceUpdate);
    } else if (e.code == ErrorCode.deviceBanned) {
      state = const BootstrapState(BootPhase.banned);
    }
  }

  Future<void> start() async {
    if (_running) return;
    _running = true;
    state = BootstrapState.loading;
    try {
      state = await _run();
    } catch (e) {
      AppLog.e('bootstrap', e);
      state = BootstrapState(
        BootPhase.error,
        error: e is ApiException
            ? e
            : ApiException(code: ErrorCode.unknown, message: e.toString()),
      );
    } finally {
      _running = false;
    }
  }

  Future<BootstrapState> _run() async {
    // Read the native tunnel first: it may already be up.
    final tunnelUp = await ref.read(vpnControllerProvider.notifier).restore();

    final AppConfig config;
    try {
      config = await ref.read(appConfigRepositoryProvider).fetch();
    } on ApiException catch (e) {
      return _failure(e, tunnelUp: tunnelUp);
    }
    ref.read(appConfigProvider.notifier).state = config;

    final current = ref.read(appInfoProvider).appVersion;
    if (config.forceUpdate ||
        !isVersionSupported(current, config.minSupportedVersion)) {
      return const BootstrapState(BootPhase.forceUpdate);
    }
    if (config.maintenance) {
      return BootstrapState(
        BootPhase.maintenance,
        message: config.maintenanceMessage,
      );
    }

    try {
      await ref.read(deviceAuthProvider).ensureRegistered();
      final me = await ref.read(deviceRepositoryProvider).me();
      ref.read(deviceMeProvider.notifier).set(me);
    } on ApiException catch (e) {
      return _failure(e, tunnelUp: tunnelUp);
    }

    // Stale session cleanup and timers need the API: run them now.
    unawaited(ref.read(vpnControllerProvider.notifier).afterBootstrap());
    return const BootstrapState(BootPhase.ready);
  }

  BootstrapState _failure(ApiException e, {required bool tunnelUp}) {
    switch (e.code) {
      case ErrorCode.appUpdateRequired:
        return const BootstrapState(BootPhase.forceUpdate);
      case ErrorCode.deviceBanned:
        return const BootstrapState(BootPhase.banned);
      case ErrorCode.attestationFailed:
        return const BootstrapState(BootPhase.unverified);
      default:
        if (e.isConnectivity || e.isRetryableServerError) {
          return tunnelUp
              ? const BootstrapState(BootPhase.ready, offline: true)
              : const BootstrapState(BootPhase.noConnection);
        }
        return BootstrapState(BootPhase.error, error: e);
    }
  }

  /// "Delete my data" / token problems: start from scratch.
  Future<void> restart() async {
    ref.read(deviceMeProvider.notifier).set(null);
    ref.read(appConfigProvider.notifier).state = null;
    await start();
  }
}

final bootstrapProvider = NotifierProvider<BootstrapController, BootstrapState>(
  BootstrapController.new,
);
