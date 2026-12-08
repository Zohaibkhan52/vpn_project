import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:vpn_project/features/vpn/application/vpn_controller.dart';
import 'package:vpn_project/features/vpn/data/vpn_models.dart';
import 'package:vpn_project/features/vpn/presentation/home_screen.dart';

import '../helpers.dart';

class FixedVpnController extends VpnController {
  FixedVpnController(this.initial);
  final VpnUiState initial;
  int connectCalls = 0;
  int disconnectCalls = 0;

  @override
  VpnUiState build() => initial;
  @override
  Future<void> connect() async => connectCalls++;
  @override
  Future<void> disconnect({bool sessionEnded = false}) async =>
      disconnectCalls++;
  @override
  Future<void> onAppResumed() async {}
}

void main() {
  Future<FixedVpnController> pumpHome(
    WidgetTester tester,
    VpnUiState state,
  ) async {
    final ctrl = FixedVpnController(state);
    tester.view.physicalSize = const Size(1080, 2400);
    tester.view.devicePixelRatio = 2.5;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          ...await baseOverrides(me: freeDevice(dailyMb: 500)),
          vpnControllerProvider.overrideWith(() => ctrl),
          // No periodic timer in tests.
          tickerProvider.overrideWith((ref) => Stream.value(DateTime.now())),
        ],
        child: testApp(const HomeScreen()),
      ),
    );
    await tester.pump();
    return ctrl;
  }

  Future<void> unmount(WidgetTester tester) async {
    await tester.pumpWidget(const SizedBox());
  }

  testWidgets('disconnected: "Tap to connect", tap calls connect', (
    tester,
  ) async {
    final ctrl = await pumpHome(tester, const VpnUiState());
    expect(find.text('Tap to connect'), findsOneWidget);
    expect(find.text('Fastest server'), findsOneWidget);
    expect(find.textContaining('Free plan: 60 min'), findsOneWidget);
    expect(find.text('Data today: 12 of 500 MB'), findsOneWidget);
    await tester.tap(find.bySemanticsLabel('Connect'));
    expect(ctrl.connectCalls, 1);
    await unmount(tester);
  });

  testWidgets('connecting: progress, button disabled', (tester) async {
    final ctrl = await pumpHome(
      tester,
      const VpnUiState(status: VpnStatus.connecting),
    );
    expect(find.text('Connecting…'), findsOneWidget);
    expect(find.byType(CircularProgressIndicator), findsOneWidget);
    await tester.tap(find.bySemanticsLabel('Connect'), warnIfMissed: false);
    expect(ctrl.connectCalls, 0);
    await unmount(tester);
  });

  testWidgets('connected: server, timer, free countdown; tap disconnects', (
    tester,
  ) async {
    final now = DateTime.now();
    final ctrl = await pumpHome(
      tester,
      VpnUiState(
        status: VpnStatus.connected,
        connectedAt: now.subtract(const Duration(minutes: 5)),
        session: ActiveSession(
          peerId: 'p',
          server: const ServerRef(
            id: 's',
            name: 'Germany 1',
            countryCode: 'DE',
          ),
          sessionExpiresAt: now.add(const Duration(minutes: 55)),
          startedAt: now,
        ),
      ),
    );
    expect(find.text('Connected'), findsOneWidget);
    expect(find.text('Germany 1'), findsOneWidget);
    expect(find.textContaining('Connected for 05:0'), findsOneWidget);
    expect(find.textContaining('Free session: 5'), findsOneWidget);
    await tester.tap(find.bySemanticsLabel('Disconnect'));
    expect(ctrl.disconnectCalls, 1);
    await unmount(tester);
  });

  testWidgets('error: "Error, tap to retry"', (tester) async {
    final ctrl = await pumpHome(
      tester,
      const VpnUiState(status: VpnStatus.error),
    );
    expect(find.text('Error, tap to retry'), findsOneWidget);
    await tester.tap(find.bySemanticsLabel('Connect'));
    expect(ctrl.connectCalls, 1);
    await unmount(tester);
  });
}
