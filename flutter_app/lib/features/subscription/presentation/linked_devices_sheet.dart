import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart';

import '../../../core/utils/formatters.dart';
import '../../../l10n/app_localizations.dart';
import '../application/purchase_controller.dart';
import '../data/purchase_models.dart';

/// `DEVICE_LIMIT_REACHED`: list linked devices, unlink one, retry.
Future<void> showLinkedDevicesSheet(BuildContext context, WidgetRef ref) async {
  final unlinked = await showModalBottomSheet<bool>(
    context: context,
    showDragHandle: true,
    isScrollControlled: true,
    builder: (_) => const _LinkedDevicesSheet(),
  );
  if (unlinked != true) {
    await ref.read(purchaseControllerProvider.notifier).dismissDeviceLimit();
  }
}

class _LinkedDevicesSheet extends ConsumerWidget {
  const _LinkedDevicesSheet();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l = AppLocalizations.of(context);
    final st = ref.watch(purchaseControllerProvider);
    final devices = st.linkedDevices;
    final count = st.maxDevices ?? devices.length;

    return SafeArea(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Semantics(
              header: true,
              child: Text(
                l.linkedDevicesTitle,
                style: Theme.of(context).textTheme.titleLarge,
                textAlign: TextAlign.center,
              ),
            ),
            const SizedBox(height: 8),
            Text(l.linkedDevicesBody(count), textAlign: TextAlign.center),
            const SizedBox(height: 16),
            for (final d in devices) _DeviceTile(device: d),
            const SizedBox(height: 8),
            OutlinedButton(
              onPressed: () => Navigator.pop(context, false),
              child: Text(l.cancel),
            ),
          ],
        ),
      ),
    );
  }
}

class _DeviceTile extends ConsumerWidget {
  const _DeviceTile({required this.device});
  final LinkedDevice device;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l = AppLocalizations.of(context);
    final seen = device.lastSeenAt;
    final busy = ref.watch(purchaseControllerProvider).isBusy;
    return Card(
      child: ListTile(
        leading: Icon(
          device.platform == 'ios'
              ? Icons.phone_iphone_rounded
              : Icons.phone_android_rounded,
        ),
        title: Text(
          '${device.platform == 'ios' ? 'iOS' : 'Android'} · ${shortId(device.deviceId)}',
        ),
        subtitle: Text(
          seen == null
              ? l.lastSeenUnknown
              : l.lastSeen(DateFormat.yMMMd().add_jm().format(seen.toLocal())),
        ),
        trailing: TextButton(
          onPressed: busy
              ? null
              : () async {
                  Navigator.pop(context, true);
                  await ref
                      .read(purchaseControllerProvider.notifier)
                      .unlinkAndRetry(device.deviceId);
                },
          child: Text(l.unlink),
        ),
      ),
    );
  }
}
