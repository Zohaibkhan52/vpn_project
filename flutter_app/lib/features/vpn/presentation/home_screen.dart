import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/router/app_router.dart';
import '../../../core/utils/formatters.dart';
import '../../../l10n/app_localizations.dart';
import '../../bootstrap/application/bootstrap_controller.dart';
import '../../servers/application/servers_controller.dart';
import '../application/session_countdown.dart';
import '../application/vpn_controller.dart';
import 'connect_button.dart';
import 'vpn_sheets.dart';

/// Ticks every second for timers.
final tickerProvider = StreamProvider.autoDispose<DateTime>(
  (ref) => Stream.periodic(const Duration(seconds: 1), (_) => DateTime.now()),
);

class HomeScreen extends ConsumerStatefulWidget {
  const HomeScreen({super.key});

  @override
  ConsumerState<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends ConsumerState<HomeScreen>
    with WidgetsBindingObserver {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    // Refresh tier and limits whenever Home opens.
    Future.microtask(() => ref.read(deviceMeProvider.notifier).refresh());
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) {
      ref.read(vpnControllerProvider.notifier).onAppResumed();
      ref.read(deviceMeProvider.notifier).refresh();
    }
  }

  void _toggle() {
    final vpn = ref.read(vpnControllerProvider.notifier);
    switch (ref.read(vpnControllerProvider).status) {
      case VpnStatus.connected:
        vpn.disconnect();
      case VpnStatus.disconnected:
      case VpnStatus.error:
        vpn.connect();
      case VpnStatus.connecting:
      case VpnStatus.disconnecting:
        break;
    }
  }

  Future<void> _onEvent(VpnEvent e) async {
    final l = AppLocalizations.of(context);
    final vpn = ref.read(vpnControllerProvider.notifier);
    void snack(String text) {
      final requestId = e.error?.requestId;
      ScaffoldMessenger.of(context)
        ..hideCurrentSnackBar()
        ..showSnackBar(
          SnackBar(
            content: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(text),
                if (requestId != null)
                  Text(
                    l.requestIdLabel(requestId),
                    style: const TextStyle(fontSize: 11),
                  ),
              ],
            ),
          ),
        );
    }

    switch (e.kind) {
      case VpnEventKind.premiumRequired:
        context.push(Routes.paywall);
      case VpnEventKind.freeLimitReached:
        if (await showDailyLimitSheet(context) == true && mounted) {
          context.push(Routes.paywall);
        }
      case VpnEventKind.serverFull:
        final choice = await showServerFullSheet(context);
        if (!mounted) return;
        if (choice == ServerFullChoice.fastest) {
          await ref
              .read(selectedServerIdProvider.notifier)
              .select(kAutoServerId);
          await vpn.connect();
        } else if (choice == ServerFullChoice.list) {
          context.push(Routes.servers);
        }
      case VpnEventKind.sessionEnded:
        final choice = await showSessionEndedSheet(context);
        if (!mounted) return;
        if (choice == SessionEndedChoice.reconnect) {
          await vpn.connect();
        } else if (choice == SessionEndedChoice.premium) {
          context.push(Routes.paywall);
        }
      case VpnEventKind.sessionEndingSoon:
        snack(l.sessionEndingSoon);
      case VpnEventKind.permissionDenied:
        snack(l.vpnPermissionDenied);
      case VpnEventKind.serverUnavailable:
        ScaffoldMessenger.of(context)
          ..hideCurrentSnackBar()
          ..showSnackBar(
            SnackBar(
              content: Text(l.serverUnavailableMessage),
              action: SnackBarAction(
                label: l.pickAnotherServer,
                onPressed: () => context.push(Routes.servers),
              ),
            ),
          );
      case VpnEventKind.rateLimited:
        snack(l.rateLimitedMessage);
      case VpnEventKind.network:
        snack(l.networkErrorMessage);
      case VpnEventKind.tunnelFailed:
        snack(l.tunnelFailedMessage);
      case VpnEventKind.generic:
        snack(l.genericError);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l = AppLocalizations.of(context);
    final vpn = ref.watch(vpnControllerProvider);
    final me = ref.watch(deviceMeProvider);
    final offline = ref.watch(bootstrapProvider.select((s) => s.offline));
    final now = ref.watch(tickerProvider).valueOrNull ?? DateTime.now();

    ref.listen(vpnControllerProvider.select((s) => s.event), (prev, next) {
      if (next != null && next.seq != prev?.seq) _onEvent(next);
    });

    final isPremium = me?.isPremium ?? false;
    final exp = vpn.session?.sessionExpiresAt;

    return Scaffold(
      appBar: AppBar(
        title: Text(l.appTitle),
        actions: [
          if (!isPremium)
            IconButton(
              tooltip: l.upgradeTooltip,
              icon: const Icon(Icons.workspace_premium_rounded),
              onPressed: () => context.push(Routes.paywall),
            ),
          IconButton(
            tooltip: l.settingsTooltip,
            icon: const Icon(Icons.settings_rounded),
            onPressed: () => context.push(Routes.settings),
          ),
        ],
      ),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(20),
          children: [
            if (offline)
              _Banner(icon: Icons.cloud_off_rounded, text: l.offlineBanner),
            const SizedBox(height: 16),
            Center(
              child: ConnectButton(status: vpn.status, onPressed: _toggle),
            ),
            const SizedBox(height: 12),
            if (vpn.status == VpnStatus.connected && vpn.connectedAt != null)
              Center(
                child: Text(
                  l.connectedFor(
                    formatDuration(now.difference(vpn.connectedAt!)),
                  ),
                  style: Theme.of(context).textTheme.titleMedium,
                ),
              ),
            if (vpn.status == VpnStatus.connected && exp != null)
              Padding(
                padding: const EdgeInsets.only(top: 6),
                child: Center(
                  child: Text(
                    l.freeSessionRemaining(
                      formatDuration(SessionCountdown(exp).remaining(now)),
                    ),
                    style: TextStyle(
                      color: SessionCountdown(exp).isInWarningWindow(now)
                          ? Theme.of(context).colorScheme.error
                          : null,
                    ),
                  ),
                ),
              ),
            if (vpn.status == VpnStatus.connected) ...[
              const SizedBox(height: 16),
              _TrafficRow(rx: vpn.traffic.rxBytes, tx: vpn.traffic.txBytes),
            ],
            const SizedBox(height: 24),
            const ServerRow(),
            const SizedBox(height: 16),
            if (me != null && !isPremium) ...[
              _FreeTierCard(
                sessionMinutes: me.limits.sessionMinutes,
                dailyDataMb: me.limits.dailyDataMb,
                usedMb: me.dataUsedTodayMb,
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _Banner extends StatelessWidget {
  const _Banner({required this.icon, required this.text});
  final IconData icon;
  final String text;

  @override
  Widget build(BuildContext context) => Card(
    color: Theme.of(context).colorScheme.surfaceContainerHighest,
    child: ListTile(leading: Icon(icon), title: Text(text)),
  );
}

class _TrafficRow extends StatelessWidget {
  const _TrafficRow({required this.rx, required this.tx});
  final int rx;
  final int tx;

  @override
  Widget build(BuildContext context) {
    final l = AppLocalizations.of(context);
    Widget cell(IconData icon, String label, int bytes) => Expanded(
      child: Semantics(
        label: '$label ${formatBytes(bytes)}',
        excludeSemantics: true,
        child: Column(
          children: [
            Icon(icon),
            Text(label, style: Theme.of(context).textTheme.labelMedium),
            Text(
              formatBytes(bytes),
              style: Theme.of(context).textTheme.titleMedium,
            ),
          ],
        ),
      ),
    );
    return Row(
      children: [
        cell(Icons.arrow_downward_rounded, l.download, rx),
        cell(Icons.arrow_upward_rounded, l.upload, tx),
      ],
    );
  }
}

/// Selected server (tap to change). Shows the connected server while up.
class ServerRow extends ConsumerWidget {
  const ServerRow({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l = AppLocalizations.of(context);
    final vpn = ref.watch(vpnControllerProvider);
    final selectedId = ref.watch(selectedServerIdProvider);
    final selected = ref.watch(selectedServerProvider);

    String flag;
    String title;
    String? subtitle;
    final active = vpn.status == VpnStatus.connected
        ? vpn.session?.server
        : null;
    if (active != null) {
      flag = countryFlag(active.countryCode);
      title = active.name;
    } else if (selectedId == kAutoServerId || selected == null) {
      flag = '⚡';
      title = l.fastestServer;
      subtitle = l.fastestServerSubtitle;
    } else {
      flag = countryFlag(selected.countryCode);
      title = selected.name;
      subtitle = selected.city;
    }

    return Card(
      child: ListTile(
        leading: ExcludeSemantics(
          child: Text(flag, style: const TextStyle(fontSize: 28)),
        ),
        title: Text(title),
        subtitle: subtitle == null ? Text(l.selectedServer) : Text(subtitle),
        trailing: const Icon(Icons.chevron_right_rounded),
        onTap: vpn.isBusy ? null : () => context.push(Routes.servers),
        // Read as "Server: Germany 1, Change server".
        contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
      ),
    );
  }
}

class _FreeTierCard extends StatelessWidget {
  const _FreeTierCard({
    this.sessionMinutes,
    this.dailyDataMb,
    required this.usedMb,
  });
  final int? sessionMinutes;
  final int? dailyDataMb;
  final double usedMb;

  @override
  Widget build(BuildContext context) {
    final l = AppLocalizations.of(context);
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              sessionMinutes == null
                  ? l.freeTierBannerNoLimit
                  : l.freeTierBanner(sessionMinutes!),
            ),
            if (dailyDataMb != null) ...[
              const SizedBox(height: 12),
              Text(l.dataUsedToday(usedMb.toStringAsFixed(0), dailyDataMb!)),
              const SizedBox(height: 6),
              LinearProgressIndicator(
                value: dailyDataMb! > 0
                    ? (usedMb / dailyDataMb!).clamp(0.0, 1.0)
                    : 0,
              ),
            ],
            const SizedBox(height: 12),
            Align(
              alignment: Alignment.centerRight,
              child: FilledButton.tonal(
                onPressed: () => context.push(Routes.paywall),
                child: Text(l.upgrade),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
