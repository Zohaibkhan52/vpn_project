import 'dart:async';
import 'dart:io';

import 'package:connectivity_plus/connectivity_plus.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../../core/config/env.dart';
import '../../../core/theme/app_theme.dart';
import '../../../l10n/app_localizations.dart';
import '../../bootstrap/application/bootstrap_controller.dart';
import 'status_screen.dart';

Future<void> openExternal(String url) async {
  final uri = Uri.tryParse(url);
  if (uri != null) await launchUrl(uri, mode: LaunchMode.externalApplication);
}

String get storeUrl =>
    Platform.isIOS ? AppIds.appStoreUrl : AppIds.playStoreUrl;

/// Non-dismissible: back does nothing, the only action opens the store.
class ForceUpdateScreen extends StatelessWidget {
  const ForceUpdateScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final l = AppLocalizations.of(context);
    return PopScope(
      canPop: false,
      child: StatusScreen(
        icon: Icons.system_update_rounded,
        title: l.forceUpdateTitle,
        body: l.forceUpdateBody,
        actions: [
          FilledButton(
            onPressed: () => openExternal(storeUrl),
            child: Text(l.update),
          ),
        ],
      ),
    );
  }
}

class MaintenanceScreen extends ConsumerWidget {
  const MaintenanceScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l = AppLocalizations.of(context);
    final msg = ref.watch(bootstrapProvider).message;
    return StatusScreen(
      icon: Icons.construction_rounded,
      title: l.maintenanceTitle,
      body: (msg == null || msg.isEmpty) ? l.maintenanceBody : msg,
      actions: [
        FilledButton(
          onPressed: () => ref.read(bootstrapProvider.notifier).start(),
          child: Text(l.retry),
        ),
      ],
    );
  }
}

class BannedScreen extends StatelessWidget {
  const BannedScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final l = AppLocalizations.of(context);
    return PopScope(
      canPop: false,
      child: StatusScreen(
        icon: Icons.block_rounded,
        iconColor: StatusColors.error,
        title: l.bannedTitle,
        body: l.bannedBody,
        actions: [
          OutlinedButton(
            onPressed: () => SystemNavigator.pop(),
            child: Text(l.close),
          ),
        ],
      ),
    );
  }
}

class UnverifiedScreen extends ConsumerWidget {
  const UnverifiedScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l = AppLocalizations.of(context);
    return StatusScreen(
      icon: Icons.gpp_maybe_rounded,
      title: l.unverifiedTitle,
      body: l.unverifiedBody,
      actions: [
        FilledButton(
          onPressed: () => ref.read(bootstrapProvider.notifier).start(),
          child: Text(l.retry),
        ),
      ],
    );
  }
}

/// Retries by itself when connectivity comes back.
class NoConnectionScreen extends ConsumerStatefulWidget {
  const NoConnectionScreen({super.key});

  @override
  ConsumerState<NoConnectionScreen> createState() => _NoConnectionScreenState();
}

class _NoConnectionScreenState extends ConsumerState<NoConnectionScreen> {
  StreamSubscription<List<ConnectivityResult>>? _sub;

  @override
  void initState() {
    super.initState();
    _sub = Connectivity().onConnectivityChanged.listen((r) {
      if (!r.contains(ConnectivityResult.none)) {
        ref.read(bootstrapProvider.notifier).start();
      }
    });
  }

  @override
  void dispose() {
    _sub?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l = AppLocalizations.of(context);
    final loading = ref.watch(bootstrapProvider).phase == BootPhase.loading;
    return StatusScreen(
      icon: Icons.wifi_off_rounded,
      title: l.noConnectionTitle,
      body: l.noConnectionBody,
      actions: [
        FilledButton(
          onPressed: loading
              ? null
              : () => ref.read(bootstrapProvider.notifier).start(),
          child: Text(l.retry),
        ),
      ],
    );
  }
}

class BootErrorScreen extends ConsumerWidget {
  const BootErrorScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l = AppLocalizations.of(context);
    final err = ref.watch(bootstrapProvider).error;
    return StatusScreen(
      icon: Icons.error_outline_rounded,
      iconColor: StatusColors.error,
      title: l.errorTitle,
      body: l.genericError,
      actions: [
        FilledButton(
          onPressed: () => ref.read(bootstrapProvider.notifier).start(),
          child: Text(l.retry),
        ),
      ],
      footer: err?.requestId == null
          ? null
          : RequestIdText(l.requestIdLabel(err!.requestId!)),
    );
  }
}

class SplashScreen extends StatelessWidget {
  const SplashScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final l = AppLocalizations.of(context);
    return Scaffold(
      body: Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(
              Icons.shield_rounded,
              size: 88,
              color: Theme.of(context).colorScheme.primary,
            ),
            const SizedBox(height: 24),
            const CircularProgressIndicator(),
            const SizedBox(height: 16),
            Text(l.splashStarting),
          ],
        ),
      ),
    );
  }
}
