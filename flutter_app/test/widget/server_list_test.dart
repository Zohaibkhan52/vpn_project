import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:vpn_project/features/servers/application/servers_controller.dart';
import 'package:vpn_project/features/servers/data/server_models.dart';
import 'package:vpn_project/features/servers/presentation/server_list_screen.dart';
import 'package:vpn_project/l10n/app_localizations.dart';

import '../helpers.dart';

class FakeServers extends ServersController {
  @override
  Future<List<VpnServer>> build() async => const [
    VpnServer(
      id: 'de1',
      name: 'Germany 1',
      countryCode: 'DE',
      city: 'Frankfurt',
      load: 30,
      isPremium: false,
      locked: false,
    ),
    VpnServer(
      id: 'us1',
      name: 'USA 1',
      countryCode: 'US',
      city: 'New York',
      load: 85,
      isPremium: true,
      locked: true,
    ),
  ];

  @override
  Future<void> refresh() async {}
}

void main() {
  testWidgets(
    'groups by country, shows load, premium and lock; locked opens paywall',
    (tester) async {
      final router = GoRouter(
        initialLocation: '/servers',
        routes: [
          GoRoute(path: '/', builder: (_, _) => const Scaffold()),
          GoRoute(
            path: '/servers',
            builder: (_, _) => const ServerListScreen(),
          ),
          GoRoute(
            path: '/home/paywall',
            builder: (_, _) => const Scaffold(body: Text('PAYWALL')),
          ),
        ],
      );
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            ...await baseOverrides(),
            serversProvider.overrideWith(FakeServers.new),
          ],
          child: MaterialApp.router(
            routerConfig: router,
            localizationsDelegates: AppLocalizations.localizationsDelegates,
            supportedLocales: AppLocalizations.supportedLocales,
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Fastest server'), findsOneWidget);
      expect(find.text('Germany 1'), findsOneWidget);
      expect(find.text('USA 1'), findsOneWidget);
      expect(find.text('Load 30%'), findsOneWidget);
      expect(find.text('Load 85%'), findsOneWidget);
      expect(find.byIcon(Icons.lock_rounded), findsOneWidget);
      expect(find.byIcon(Icons.workspace_premium_rounded), findsOneWidget);
      // Fastest is the default selection.
      expect(find.byIcon(Icons.check_rounded), findsOneWidget);

      await tester.tap(find.text('USA 1'));
      await tester.pumpAndSettle();
      expect(find.text('PAYWALL'), findsOneWidget);
    },
  );
}
