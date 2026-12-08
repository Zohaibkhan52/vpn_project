import 'dart:async';
import 'dart:io';

import 'package:flutter/services.dart';
import 'package:wireguard_flutter_plus/wireguard_flutter_platform_interface.dart';
import 'package:wireguard_flutter_plus/wireguard_flutter_plus.dart';

import '../../../core/config/env.dart';
import '../../../core/logging/app_log.dart';
import '../data/key_service.dart';
import 'vpn_tunnel_service.dart';

/// [VpnTunnelService] on top of `wireguard_flutter_plus`.
///
/// Notes on the plugin (1.0.9), verified in its source:
/// * Android never registers its activity-result listener, so its own VPN
///   permission request never completes. Permission is therefore requested
///   by `MainActivity` through the `vpn_project/system` channel before the
///   plugin is used; the plugin then sees `VpnService.prepare() == null`.
/// * Android `initialize` immediately asks for VPN permission, so on Android
///   it is only called right before start/stop, once permission is granted.
///   Its `vpnName` is the title of the ongoing notification.
/// * iOS needs `initialize` before the status can be read.
/// * Traffic: Android reports KiB, iOS reports bytes.
/// * The event channels accept one listener each, so they are listened to
///   once here and re-broadcast.
class WireGuardTunnelService implements VpnTunnelService {
  WireGuardTunnelService({WireGuardFlutterInterface? plugin})
    : _wg = plugin ?? WireGuardFlutter.instance;

  final WireGuardFlutterInterface _wg;
  static const _system = MethodChannel('vpn_project/system');

  final _states = StreamController<TunnelState>.broadcast();
  final _traffic = StreamController<TunnelTraffic>.broadcast();
  StreamSubscription<VpnStage>? _stageSub;
  StreamSubscription<Map<String, dynamic>>? _trafficSub;
  bool _iosInitialized = false;

  bool get _isAndroid => Platform.isAndroid;

  void _listen() {
    _stageSub ??= _wg.vpnStageSnapshot.listen(
      (s) => _states.add(mapStage(s)),
      onError: (Object e) => AppLog.e('tunnel stage stream', e),
    );
    _trafficSub ??= _wg.trafficSnapshot.listen((m) {
      final factor = _isAndroid ? 1024 : 1;
      final rx = (m['totalDownload'] as num?)?.toDouble() ?? 0;
      final tx = (m['totalUpload'] as num?)?.toDouble() ?? 0;
      _traffic.add(
        TunnelTraffic(
          rxBytes: (rx * factor).round(),
          txBytes: (tx * factor).round(),
        ),
      );
    }, onError: (Object e) => AppLog.e('tunnel traffic stream', e));
  }

  /// Plugin stage → UI state.
  static TunnelState mapStage(VpnStage s) => switch (s) {
    VpnStage.connected => TunnelState.connected,
    VpnStage.connecting ||
    VpnStage.preparing ||
    VpnStage.waitingConnection ||
    VpnStage.authenticating ||
    VpnStage.reconnect => TunnelState.connecting,
    VpnStage.disconnecting || VpnStage.exiting => TunnelState.disconnecting,
    VpnStage.disconnected ||
    VpnStage.denied ||
    VpnStage.noConnection => TunnelState.disconnected,
  };

  Future<void> _initIos() async {
    if (_iosInitialized || _isAndroid) return;
    await _wg.initialize(
      interfaceName: AppIds.appName,
      vpnName: AppIds.appName,
      iosAppGroup: AppIds.iosAppGroup,
    );
    _iosInitialized = true;
  }

  @override
  Stream<TunnelState> get states {
    _listen();
    return _states.stream;
  }

  @override
  Stream<TunnelTraffic> get traffic {
    _listen();
    return _traffic.stream;
  }

  @override
  Future<TunnelState> currentState() async {
    _listen();
    try {
      await _initIos();
      var stage = await _wg.stage();
      // Android restores its state on a background thread right after the
      // engine attaches; give it a moment before trusting "no_connection".
      for (
        var i = 0;
        i < 6 && _isAndroid && stage == VpnStage.noConnection;
        i++
      ) {
        await Future<void>.delayed(const Duration(milliseconds: 250));
        stage = await _wg.stage();
      }
      return mapStage(stage);
    } catch (e) {
      AppLog.e('tunnel currentState', e);
      return TunnelState.disconnected;
    }
  }

  @override
  Future<bool> ensurePermission() async {
    if (!_isAndroid) return true;
    try {
      final granted = await _system.invokeMethod<bool>('requestVpnPermission');
      // The ongoing notification needs this on Android 13+; refusing it does
      // not block the VPN.
      unawaited(_system.invokeMethod<void>('requestNotificationPermission'));
      return granted ?? false;
    } on PlatformException catch (e) {
      AppLog.e('requestVpnPermission', e.code);
      return false;
    }
  }

  Future<bool> _androidPermissionGranted() async {
    try {
      return await _system.invokeMethod<bool>('isVpnPermissionGranted') ??
          false;
    } on PlatformException {
      return false;
    }
  }

  @override
  Future<void> start({
    required String config,
    required String serverName,
  }) async {
    _listen();
    final endpoint = endpointFromConfig(config) ?? '';
    try {
      if (_isAndroid) {
        if (!await _androidPermissionGranted()) {
          throw const TunnelException(
            'VPN permission not granted',
            permissionDenied: true,
          );
        }
        await _wg.initialize(
          interfaceName: 'wg0',
          vpnName: 'Connected to $serverName',
        );
      } else {
        await _initIos();
      }
      await _wg.startVpn(
        serverAddress: endpoint,
        wgQuickConfig: config,
        providerBundleIdentifier: AppIds.iosTunnelExtensionId,
      );
    } on PlatformException catch (e) {
      // Never include e.details/message verbatim in logs: keep it short.
      AppLog.e('startVpn failed', e.code);
      throw TunnelException(
        e.message ?? e.code,
        permissionDenied: e.code == 'PERMISSION_DENIED',
      );
    }
  }

  @override
  Future<void> stop() async {
    try {
      if (_isAndroid) {
        if (!await _androidPermissionGranted()) return;
        await _wg.initialize(interfaceName: 'wg0', vpnName: AppIds.appName);
      } else {
        await _initIos();
      }
      await _wg.stopVpn();
    } on PlatformException catch (e) {
      // "Tunnel is not running" and similar: already down.
      AppLog.d('stopVpn: ${e.code}');
    }
  }

  @override
  Future<void> openSystemVpnSettings() async {
    if (!_isAndroid) return;
    await _system.invokeMethod<void>('openVpnSettings');
  }
}
