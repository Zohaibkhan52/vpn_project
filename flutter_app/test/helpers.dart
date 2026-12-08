import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:vpn_project/core/device/app_info.dart';
import 'package:vpn_project/core/network/api_exception.dart';
import 'package:vpn_project/core/providers.dart';
import 'package:vpn_project/features/bootstrap/application/bootstrap_controller.dart';
import 'package:vpn_project/features/bootstrap/data/models.dart';
import 'package:vpn_project/features/vpn/data/vpn_models.dart';
import 'package:vpn_project/features/vpn/data/vpn_repository.dart';
import 'package:vpn_project/features/vpn/tunnel/vpn_tunnel_service.dart';
import 'package:vpn_project/l10n/app_localizations.dart';

const testAppInfo = AppInfo(
  appVersion: '1.0.0',
  buildNumber: '1',
  platform: 'android',
  osVersion: 'Android 14',
);

class FakeTunnel implements VpnTunnelService {
  final _states = StreamController<TunnelState>.broadcast();
  final _traffic = StreamController<TunnelTraffic>.broadcast();
  TunnelState current = TunnelState.disconnected;
  bool permission = true;
  String? startedConfig;
  int stopCalls = 0;

  /// What the native side does after start().
  List<TunnelState> onStart = [TunnelState.connecting, TunnelState.connected];

  void emit(TunnelState s) {
    current = s;
    _states.add(s);
  }

  @override
  Stream<TunnelState> get states => _states.stream;
  @override
  Stream<TunnelTraffic> get traffic => _traffic.stream;
  @override
  Future<TunnelState> currentState() async => current;
  @override
  Future<bool> ensurePermission() async => permission;
  @override
  Future<void> openSystemVpnSettings() async {}

  @override
  Future<void> start({
    required String config,
    required String serverName,
  }) async {
    startedConfig = config;
    for (final s in onStart) {
      scheduleMicrotask(() => emit(s));
    }
  }

  @override
  Future<void> stop() async {
    stopCalls++;
    emit(TunnelState.disconnected);
  }
}

class FakeVpnRepository implements VpnRepository {
  Object? connectResult; // ConnectResponse or ApiException
  final connectCalls = <(String, String?)>[];
  final disconnectCalls = <String?>[];

  @override
  Future<ConnectResponse> connect({
    required String serverId,
    required String? clientPublicKey,
  }) async {
    connectCalls.add((serverId, clientPublicKey));
    final r = connectResult;
    if (r is ApiException) throw r;
    return r! as ConnectResponse;
  }

  @override
  Future<void> disconnect({String? peerId}) async =>
      disconnectCalls.add(peerId);

  @override
  Future<void> revokePeer(String peerId) async {}
}

class FakeDeviceMe extends DeviceMeNotifier {
  FakeDeviceMe([this.initial]);
  final DeviceMe? initial;
  @override
  DeviceMe? build() => initial;
  @override
  Future<void> refresh() async {}
}

DeviceMe freeDevice({int? sessionMinutes = 60, int? dailyMb}) => DeviceMe(
  deviceId: '3f1c2a9e-0000-4000-8000-000000000001',
  platform: 'android',
  tier: 'free',
  linkedDeviceCount: 0,
  attestationStatus: 'unverified',
  limits: DeviceLimits(
    allowsPremiumServers: false,
    sessionMinutes: sessionMinutes,
    dailyDataMb: dailyMb,
    maxActivePeers: 1,
  ),
  dataUsedTodayMb: 12,
);

Future<List<Override>> baseOverrides({
  FakeTunnel? tunnel,
  FakeVpnRepository? repo,
  DeviceMe? me,
}) async {
  SharedPreferences.setMockInitialValues({});
  final prefs = await SharedPreferences.getInstance();
  return [
    appInfoProvider.overrideWithValue(testAppInfo),
    sharedPreferencesProvider.overrideWithValue(prefs),
    tunnelServiceProvider.overrideWithValue(tunnel ?? FakeTunnel()),
    vpnRepositoryProvider.overrideWithValue(repo ?? FakeVpnRepository()),
    deviceMeProvider.overrideWith(() => FakeDeviceMe(me)),
  ];
}

Widget testApp(Widget child) => MaterialApp(
  localizationsDelegates: AppLocalizations.localizationsDelegates,
  supportedLocales: AppLocalizations.supportedLocales,
  home: child,
);
