import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:vpn_project/core/network/api_exception.dart';
import 'package:vpn_project/core/providers.dart';
import 'package:vpn_project/features/vpn/application/vpn_controller.dart';
import 'package:vpn_project/features/vpn/data/vpn_models.dart';
import 'package:vpn_project/features/vpn/tunnel/vpn_tunnel_service.dart';

import '../helpers.dart';

ConnectResponse _res({DateTime? expires}) => ConnectResponse(
  peerId: 'peer-1',
  server: const ServerRef(id: 's1', name: 'Germany 1', countryCode: 'DE'),
  sessionExpiresAt: expires,
  config:
      '[Interface]\nPrivateKey = __CLIENT__\n\n[Peer]\nEndpoint = de1.example.com:51820\n',
);

void main() {
  late FakeTunnel tunnel;
  late FakeVpnRepository repo;
  late ProviderContainer c;

  Future<void> setUpContainer() async {
    tunnel = FakeTunnel();
    repo = FakeVpnRepository();
    c = ProviderContainer(
      overrides: await baseOverrides(tunnel: tunnel, repo: repo),
    );
    addTearDown(c.dispose);
  }

  test(
    'connect: client key injected, native state drives "connected", session saved',
    () async {
      await setUpContainer();
      repo.connectResult = _res();
      await c.read(vpnControllerProvider.notifier).connect();

      final st = c.read(vpnControllerProvider);
      expect(st.status, VpnStatus.connected);
      expect(st.session?.peerId, 'peer-1');
      expect(repo.connectCalls.single.$1, 'auto');
      expect(repo.connectCalls.single.$2, isNotNull);
      expect(tunnel.startedConfig, isNot(contains('__CLIENT__')));
      expect(c.read(sessionStoreProvider).load()?.peerId, 'peer-1');
    },
  );

  test('disconnect: tunnel first, then API, then session cleared', () async {
    await setUpContainer();
    repo.connectResult = _res();
    final vpn = c.read(vpnControllerProvider.notifier);
    await vpn.connect();
    await vpn.disconnect();
    await Future<void>.delayed(Duration.zero);

    expect(tunnel.stopCalls, 1);
    expect(repo.disconnectCalls, ['peer-1']);
    expect(c.read(vpnControllerProvider).status, VpnStatus.disconnected);
    expect(c.read(sessionStoreProvider).load(), isNull);
  });

  test('SERVER_FULL → serverFull event, no tunnel', () async {
    await setUpContainer();
    repo.connectResult = const ApiException(
      code: ErrorCode.serverFull,
      message: 'full',
      statusCode: 503,
    );
    await c.read(vpnControllerProvider.notifier).connect();
    final st = c.read(vpnControllerProvider);
    expect(st.event?.kind, VpnEventKind.serverFull);
    expect(st.status, VpnStatus.disconnected);
    expect(tunnel.startedConfig, isNull);
  });

  test('PREMIUM_REQUIRED → paywall event', () async {
    await setUpContainer();
    repo.connectResult = const ApiException(
      code: ErrorCode.premiumRequired,
      message: 'p',
      statusCode: 402,
    );
    await c.read(vpnControllerProvider.notifier).connect();
    expect(
      c.read(vpnControllerProvider).event?.kind,
      VpnEventKind.premiumRequired,
    );
  });

  test('RATE_LIMITED sets a cooldown from Retry-After', () async {
    await setUpContainer();
    repo.connectResult = const ApiException(
      code: ErrorCode.rateLimited,
      message: 'slow',
      statusCode: 429,
      retryAfter: Duration(seconds: 60),
    );
    final vpn = c.read(vpnControllerProvider.notifier);
    await vpn.connect();
    expect(c.read(vpnControllerProvider).cooldownUntil, isNotNull);
    await vpn.connect(); // blocked by cooldown: no second API call
    expect(repo.connectCalls, hasLength(1));
  });

  test('VPN permission refused → error, no API call', () async {
    await setUpContainer();
    tunnel.permission = false;
    await c.read(vpnControllerProvider.notifier).connect();
    expect(c.read(vpnControllerProvider).status, VpnStatus.error);
    expect(
      c.read(vpnControllerProvider).event?.kind,
      VpnEventKind.permissionDenied,
    );
    expect(repo.connectCalls, isEmpty);
  });

  test('tunnel falls back to disconnected → error and peer released', () async {
    await setUpContainer();
    repo.connectResult = _res();
    tunnel.onStart = [TunnelState.connecting, TunnelState.disconnected];
    await c.read(vpnControllerProvider.notifier).connect();
    await Future<void>.delayed(Duration.zero);
    expect(c.read(vpnControllerProvider).status, VpnStatus.error);
    expect(
      c.read(vpnControllerProvider).event?.kind,
      VpnEventKind.tunnelFailed,
    );
    expect(repo.disconnectCalls, ['peer-1']);
  });

  test(
    'free session already expired on resume → ended, sessionEnded event',
    () async {
      await setUpContainer();
      repo.connectResult = _res(
        expires: DateTime.now().add(const Duration(milliseconds: 300)),
      );
      final vpn = c.read(vpnControllerProvider.notifier);
      await vpn.connect();
      expect(c.read(vpnControllerProvider).status, VpnStatus.connected);
      await Future<void>.delayed(const Duration(milliseconds: 500));
      final st = c.read(vpnControllerProvider);
      expect(st.status, VpnStatus.disconnected);
      expect(st.event?.kind, VpnEventKind.sessionEnded);
      expect(repo.disconnectCalls, ['peer-1']);
    },
  );

  test('tunnel dropped outside the app → disconnect and clear', () async {
    await setUpContainer();
    repo.connectResult = _res();
    await c.read(vpnControllerProvider.notifier).connect();
    tunnel.emit(TunnelState.disconnected);
    await Future<void>.delayed(const Duration(milliseconds: 10));
    expect(c.read(vpnControllerProvider).status, VpnStatus.disconnected);
    expect(repo.disconnectCalls, ['peer-1']);
  });

  test('restore: relaunch while connected shows the saved session', () async {
    await setUpContainer();
    await c
        .read(sessionStoreProvider)
        .save(
          ActiveSession(
            peerId: 'peer-9',
            server: const ServerRef(id: 's', name: 'NL 1', countryCode: 'NL'),
            startedAt: DateTime.now(),
          ),
        );
    tunnel.current = TunnelState.connected;
    final up = await c.read(vpnControllerProvider.notifier).restore();
    expect(up, isTrue);
    expect(c.read(vpnControllerProvider).session?.peerId, 'peer-9');
  });

  test(
    'restore: stale session (tunnel down) is ended after bootstrap',
    () async {
      await setUpContainer();
      await c
          .read(sessionStoreProvider)
          .save(
            ActiveSession(
              peerId: 'peer-old',
              server: const ServerRef(id: 's', name: 'NL 1', countryCode: 'NL'),
              startedAt: DateTime.now(),
            ),
          );
      final vpn = c.read(vpnControllerProvider.notifier);
      expect(await vpn.restore(), isFalse);
      await vpn.afterBootstrap();
      await Future<void>.delayed(Duration.zero);
      expect(repo.disconnectCalls, ['peer-old']);
      expect(c.read(sessionStoreProvider).load(), isNull);
    },
  );
}
