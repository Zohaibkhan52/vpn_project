import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/network/api_exception.dart';
import '../../../core/router/app_router.dart';
import '../../../core/theme/app_theme.dart';
import '../../../core/utils/formatters.dart';
import '../../../l10n/app_localizations.dart';
import '../../system_screens/presentation/status_screen.dart';
import '../application/servers_controller.dart';
import '../data/server_models.dart';

class ServerListScreen extends ConsumerStatefulWidget {
  const ServerListScreen({super.key});

  @override
  ConsumerState<ServerListScreen> createState() => _ServerListScreenState();
}

class _ServerListScreenState extends ConsumerState<ServerListScreen> {
  @override
  void initState() {
    super.initState();
    // Refresh every time the screen opens.
    Future.microtask(() => ref.read(serversProvider.notifier).refresh());
  }

  Future<void> _select(VpnServer? s) async {
    if (s != null && s.locked) {
      context.push(Routes.paywall);
      return;
    }
    await ref
        .read(selectedServerIdProvider.notifier)
        .select(s?.id ?? kAutoServerId);
    if (mounted) context.pop();
  }

  @override
  Widget build(BuildContext context) {
    final l = AppLocalizations.of(context);
    final servers = ref.watch(serversProvider);
    final selectedId = ref.watch(selectedServerIdProvider);

    Widget body;
    if (servers.hasValue) {
      final groups = groupByCountry(servers.value!);
      body = ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        children: [
          if (servers.isLoading) const LinearProgressIndicator(),
          ListTile(
            leading: const ExcludeSemantics(
              child: Text('⚡', style: TextStyle(fontSize: 28)),
            ),
            title: Text(l.fastestServer),
            subtitle: Text(l.fastestServerSubtitle),
            trailing: selectedId == kAutoServerId
                ? const Icon(Icons.check_rounded)
                : null,
            selected: selectedId == kAutoServerId,
            onTap: () => _select(null),
          ),
          const Divider(),
          if (groups.isEmpty)
            Padding(
              padding: const EdgeInsets.all(32),
              child: Text(l.serverListEmpty, textAlign: TextAlign.center),
            ),
          for (final g in groups) ...[
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 16, 16, 4),
              child: Semantics(
                header: true,
                child: Text(
                  '${countryFlag(g.countryCode)}  ${g.countryCode}',
                  style: Theme.of(context).textTheme.titleSmall,
                ),
              ),
            ),
            for (final s in g.servers)
              ServerTile(
                server: s,
                selected: s.id == selectedId,
                onTap: () => _select(s),
              ),
          ],
        ],
      );
    } else if (servers.hasError) {
      final e = servers.error;
      body = ListView(
        children: [
          const SizedBox(height: 48),
          Icon(
            Icons.cloud_off_rounded,
            size: 56,
            color: Theme.of(context).colorScheme.error,
          ),
          const SizedBox(height: 16),
          Text(
            e is ApiException && e.isConnectivity
                ? l.networkErrorMessage
                : l.genericError,
            textAlign: TextAlign.center,
          ),
          if (e is ApiException && e.requestId != null)
            RequestIdText(l.requestIdLabel(e.requestId!)),
          const SizedBox(height: 16),
          Center(
            child: FilledButton(
              onPressed: () => ref.read(serversProvider.notifier).refresh(),
              child: Text(l.retry),
            ),
          ),
        ],
      );
    } else {
      body = const Center(child: CircularProgressIndicator());
    }

    return Scaffold(
      appBar: AppBar(title: Text(l.serversTitle)),
      body: RefreshIndicator(
        onRefresh: () => ref.read(serversProvider.notifier).refresh(),
        child: body,
      ),
    );
  }
}

class ServerTile extends StatelessWidget {
  const ServerTile({
    super.key,
    required this.server,
    required this.selected,
    required this.onTap,
  });

  final VpnServer server;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final l = AppLocalizations.of(context);
    final s = server;
    return Semantics(
      label: s.locked ? l.serverLockedLabel(s.name) : null,
      child: ListTile(
        selected: selected,
        leading: ExcludeSemantics(
          child: Text(
            countryFlag(s.countryCode),
            style: const TextStyle(fontSize: 28),
          ),
        ),
        title: Row(
          children: [
            Flexible(child: Text(s.name, overflow: TextOverflow.ellipsis)),
            if (s.isPremium) ...[
              const SizedBox(width: 6),
              Tooltip(
                message: l.premium,
                child: const Icon(
                  Icons.workspace_premium_rounded,
                  size: 18,
                  color: Color(0xFFF5B301),
                ),
              ),
            ],
          ],
        ),
        subtitle: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(s.city),
            const SizedBox(height: 4),
            Row(
              children: [
                Expanded(
                  child: ClipRRect(
                    borderRadius: BorderRadius.circular(4),
                    child: LinearProgressIndicator(
                      value: s.load / 100,
                      minHeight: 6,
                      color: StatusColors.forLoad(s.load),
                      backgroundColor: Theme.of(
                        context,
                      ).colorScheme.surfaceContainerHighest,
                    ),
                  ),
                ),
                const SizedBox(width: 8),
                Text(
                  l.loadPercent(s.load),
                  style: Theme.of(context).textTheme.labelSmall,
                ),
              ],
            ),
          ],
        ),
        trailing: s.locked
            ? Tooltip(message: l.locked, child: const Icon(Icons.lock_rounded))
            : (selected ? const Icon(Icons.check_rounded) : null),
        onTap: onTap,
      ),
    );
  }
}
