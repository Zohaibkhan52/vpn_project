import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/intl.dart';

import '../../../core/config/env.dart';
import '../../../core/network/api_exception.dart';
import '../../../core/providers.dart';
import '../../../core/router/app_router.dart';
import '../../../core/theme/app_theme.dart';
import '../../../core/utils/formatters.dart';
import '../../../l10n/app_localizations.dart';
import '../../bootstrap/application/bootstrap_controller.dart';
import '../../system_screens/presentation/system_screens.dart';
import '../application/settings_actions.dart';

class SettingsScreen extends ConsumerStatefulWidget {
  const SettingsScreen({super.key});

  @override
  ConsumerState<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends ConsumerState<SettingsScreen> {
  bool _busy = false;

  void _showError(Object e) {
    final l = AppLocalizations.of(context);
    final text = e is ApiException
        ? (e.isConnectivity ? l.networkErrorMessage : l.genericError) +
              (e.requestId == null ? '' : '\n${l.requestIdLabel(e.requestId!)}')
        : l.genericError;
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(text)));
  }

  Future<void> _delete() async {
    final l = AppLocalizations.of(context);
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: Text(l.deleteConfirmTitle),
        content: Text(l.deleteConfirmBody),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(c, false),
            child: Text(l.cancel),
          ),
          FilledButton(
            style: FilledButton.styleFrom(
              backgroundColor: Theme.of(c).colorScheme.error,
            ),
            onPressed: () => Navigator.pop(c, true),
            child: Text(l.delete),
          ),
        ],
      ),
    );
    if (ok != true) return;
    setState(() => _busy = true);
    try {
      await ref.read(settingsActionsProvider).deleteMyData();
    } catch (e) {
      if (mounted) _showError(e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _rotate() async {
    final l = AppLocalizations.of(context);
    setState(() => _busy = true);
    try {
      await ref.read(settingsActionsProvider).rotateToken();
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(l.rotateTokenDone)));
      }
    } catch (e) {
      if (mounted) _showError(e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l = AppLocalizations.of(context);
    final me = ref.watch(deviceMeProvider);
    final info = ref.watch(appInfoProvider);
    final config = ref.watch(appConfigProvider);
    final themeMode = ref.watch(themeModeProvider);
    final dateFmt = DateFormat.yMMMd();

    final limits = me?.limits;
    final limitLines = <String>[
      if (limits?.sessionMinutes != null)
        l.limitSession(limits!.sessionMinutes!),
      if (limits?.dailyDataMb != null) l.limitData(limits!.dailyDataMb!),
      if (limits?.speedLimitMbps != null) l.limitSpeed(limits!.speedLimitMbps!),
    ];

    return Scaffold(
      appBar: AppBar(title: Text(l.settingsTitle)),
      body: AbsorbPointer(
        absorbing: _busy,
        child: ListView(
          children: [
            if (_busy) const LinearProgressIndicator(),
            _Header(l.plan),
            ListTile(
              leading: const Icon(Icons.workspace_premium_rounded),
              title: Text(me?.isPremium == true ? l.planPremium : l.planFree),
              subtitle: me?.entitlementExpiresAt == null
                  ? null
                  : Text(
                      '${l.expires(dateFmt.format(me!.entitlementExpiresAt!.toLocal()))} · '
                      '${me.entitlementAutoRenew == true ? l.autoRenewOn : l.autoRenewOff}',
                    ),
              trailing: me?.isPremium == true
                  ? null
                  : FilledButton.tonal(
                      onPressed: () => context.push(Routes.paywall),
                      child: Text(l.upgrade),
                    ),
            ),
            if (me?.isPremium == true) ...[
              ListTile(
                leading: const Icon(Icons.devices_rounded),
                title: Text(l.linkedDevices(me!.linkedDeviceCount)),
              ),
              ListTile(
                leading: const Icon(Icons.open_in_new_rounded),
                title: Text(l.manageSubscription),
                onTap: () => openExternal(
                  Platform.isIOS
                      ? AppIds.appleSubscriptionsUrl
                      : AppIds.playSubscriptionsUrl,
                ),
              ),
            ],
            ListTile(
              leading: const Icon(Icons.speed_rounded),
              title: Text(l.limits),
              subtitle: Text(
                limitLines.isEmpty ? l.limitNone : limitLines.join('\n'),
              ),
            ),
            ListTile(
              leading: const Icon(Icons.restore_rounded),
              title: Text(l.restorePurchases),
              onTap: () => context.push(Routes.paywall),
            ),
            _Header(l.appearance),
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
              child: SegmentedButton<ThemeMode>(
                segments: [
                  ButtonSegment(
                    value: ThemeMode.dark,
                    label: Text(l.themeDark),
                  ),
                  ButtonSegment(
                    value: ThemeMode.light,
                    label: Text(l.themeLight),
                  ),
                  ButtonSegment(
                    value: ThemeMode.system,
                    label: Text(l.themeSystem),
                  ),
                ],
                selected: {themeMode},
                onSelectionChanged: (s) =>
                    ref.read(themeModeProvider.notifier).set(s.first),
              ),
            ),
            if (Platform.isAndroid) ...[
              _Header('VPN'),
              ListTile(
                leading: const Icon(Icons.vpn_lock_rounded),
                title: Text(l.killSwitch),
                subtitle: Text(l.killSwitchSubtitle),
                onTap: () =>
                    ref.read(tunnelServiceProvider).openSystemVpnSettings(),
              ),
            ],
            _Header(l.about),
            if (config != null)
              ListTile(
                leading: const Icon(Icons.privacy_tip_rounded),
                title: Text(l.privacyPolicy),
                onTap: () => openExternal(config.privacyPolicyUrl),
              ),
            ListTile(
              leading: const Icon(Icons.description_rounded),
              title: Text(l.terms),
              onTap: () => openExternal(Env.termsUrl),
            ),
            ListTile(
              leading: const Icon(Icons.info_outline_rounded),
              title: Text(l.version(info.appVersion, info.buildNumber)),
              subtitle: me == null
                  ? null
                  : SelectableText(l.deviceIdLabel(shortId(me.deviceId))),
            ),
            ListTile(
              leading: const Icon(Icons.key_rounded),
              title: Text(l.rotateToken),
              onTap: _rotate,
            ),
            ListTile(
              leading: Icon(
                Icons.delete_forever_rounded,
                color: Theme.of(context).colorScheme.error,
              ),
              title: Text(
                l.deleteMyData,
                style: TextStyle(color: Theme.of(context).colorScheme.error),
              ),
              subtitle: Text(l.deleteMyDataSubtitle),
              onTap: _delete,
            ),
            const SizedBox(height: 24),
          ],
        ),
      ),
    );
  }
}

class _Header extends StatelessWidget {
  const _Header(this.text);
  final String text;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.fromLTRB(16, 20, 16, 4),
    child: Semantics(
      header: true,
      child: Text(
        text,
        style: Theme.of(context).textTheme.titleSmall?.copyWith(
          color: Theme.of(context).colorScheme.primary,
        ),
      ),
    ),
  );
}
