import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../features/bootstrap/application/bootstrap_controller.dart';
import '../../features/servers/presentation/server_list_screen.dart';
import '../../features/settings/presentation/settings_screen.dart';
import '../../features/subscription/presentation/paywall_screen.dart';
import '../../features/system_screens/presentation/system_screens.dart';
import '../../features/vpn/presentation/home_screen.dart';

class Routes {
  static const splash = '/';
  static const home = '/home';
  static const servers = '/home/servers';
  static const paywall = '/home/paywall';
  static const settings = '/home/settings';
  static const forceUpdate = '/force-update';
  static const maintenance = '/maintenance';
  static const banned = '/banned';
  static const unverified = '/unverified';
  static const noConnection = '/no-connection';
  static const error = '/error';
}

/// Where the boot phase says the app must be, or null when free to navigate.
String? gateFor(BootPhase phase) => switch (phase) {
  BootPhase.loading => Routes.splash,
  BootPhase.forceUpdate => Routes.forceUpdate,
  BootPhase.maintenance => Routes.maintenance,
  BootPhase.banned => Routes.banned,
  BootPhase.unverified => Routes.unverified,
  BootPhase.noConnection => Routes.noConnection,
  BootPhase.error => Routes.error,
  BootPhase.ready => null,
};

/// Bridges the bootstrap state to go_router's refreshListenable.
class _BootListenable extends ChangeNotifier {
  _BootListenable(Ref ref) {
    ref.listen(
      bootstrapProvider.select((s) => s.phase),
      (_, _) => notifyListeners(),
    );
  }
}

final routerProvider = Provider<GoRouter>((ref) {
  final refresh = _BootListenable(ref);
  ref.onDispose(refresh.dispose);

  return GoRouter(
    initialLocation: Routes.splash,
    refreshListenable: refresh,
    redirect: (context, state) {
      final phase = ref.read(bootstrapProvider).phase;
      final gate = gateFor(phase);
      final loc = state.matchedLocation;
      if (gate != null) {
        // While retrying from a system screen, stay on it.
        if (phase == BootPhase.loading &&
            loc != Routes.splash &&
            !loc.startsWith(Routes.home)) {
          return null;
        }
        return loc == gate ? null : gate;
      }
      // Ready: leave splash and system screens.
      return loc.startsWith(Routes.home) ? null : Routes.home;
    },
    routes: [
      GoRoute(path: Routes.splash, builder: (_, _) => const SplashScreen()),
      GoRoute(
        path: Routes.home,
        builder: (_, _) => const HomeScreen(),
        routes: [
          GoRoute(path: 'servers', builder: (_, _) => const ServerListScreen()),
          GoRoute(path: 'paywall', builder: (_, _) => const PaywallScreen()),
          GoRoute(path: 'settings', builder: (_, _) => const SettingsScreen()),
        ],
      ),
      GoRoute(
        path: Routes.forceUpdate,
        builder: (_, _) => const ForceUpdateScreen(),
      ),
      GoRoute(
        path: Routes.maintenance,
        builder: (_, _) => const MaintenanceScreen(),
      ),
      GoRoute(path: Routes.banned, builder: (_, _) => const BannedScreen()),
      GoRoute(
        path: Routes.unverified,
        builder: (_, _) => const UnverifiedScreen(),
      ),
      GoRoute(
        path: Routes.noConnection,
        builder: (_, _) => const NoConnectionScreen(),
      ),
      GoRoute(path: Routes.error, builder: (_, _) => const BootErrorScreen()),
    ],
  );
});
