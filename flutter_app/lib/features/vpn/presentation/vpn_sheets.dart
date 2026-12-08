import 'package:flutter/material.dart';

import '../../../l10n/app_localizations.dart';

/// Bottom sheet with a title, body and up to two actions.
Future<T?> showActionSheet<T>(
  BuildContext context, {
  required IconData icon,
  required String title,
  required String body,
  required List<(String label, T value, bool primary)> actions,
}) {
  return showModalBottomSheet<T>(
    context: context,
    showDragHandle: true,
    isScrollControlled: true,
    builder: (context) => SafeArea(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(24, 0, 24, 24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(icon, size: 48, color: Theme.of(context).colorScheme.primary),
            const SizedBox(height: 12),
            Semantics(
              header: true,
              child: Text(
                title,
                style: Theme.of(context).textTheme.titleLarge,
                textAlign: TextAlign.center,
              ),
            ),
            const SizedBox(height: 8),
            Text(body, textAlign: TextAlign.center),
            const SizedBox(height: 24),
            for (final (label, value, primary) in actions)
              Padding(
                padding: const EdgeInsets.only(bottom: 8),
                child: SizedBox(
                  width: double.infinity,
                  child: primary
                      ? FilledButton(
                          onPressed: () => Navigator.pop(context, value),
                          child: Text(label),
                        )
                      : OutlinedButton(
                          onPressed: () => Navigator.pop(context, value),
                          child: Text(label),
                        ),
                ),
              ),
          ],
        ),
      ),
    ),
  );
}

enum ServerFullChoice { fastest, list }

Future<ServerFullChoice?> showServerFullSheet(BuildContext context) {
  final l = AppLocalizations.of(context);
  return showActionSheet(
    context,
    icon: Icons.groups_rounded,
    title: l.serverFullTitle,
    body: l.serverFullBody,
    actions: [
      (l.useFastest, ServerFullChoice.fastest, true),
      (l.openServerList, ServerFullChoice.list, false),
    ],
  );
}

enum SessionEndedChoice { reconnect, premium }

Future<SessionEndedChoice?> showSessionEndedSheet(BuildContext context) {
  final l = AppLocalizations.of(context);
  return showActionSheet(
    context,
    icon: Icons.timer_off_rounded,
    title: l.sessionEndedTitle,
    body: l.sessionEndedBody,
    actions: [
      (l.reconnect, SessionEndedChoice.reconnect, false),
      (l.goPremium, SessionEndedChoice.premium, true),
    ],
  );
}

Future<bool?> showDailyLimitSheet(BuildContext context) {
  final l = AppLocalizations.of(context);
  return showActionSheet<bool>(
    context,
    icon: Icons.data_usage_rounded,
    title: l.dailyLimitTitle,
    body: l.dailyLimitBody,
    actions: [(l.upgrade, true, true), (l.close, false, false)],
  );
}
