import 'package:flutter/material.dart';

/// Full-screen message with an icon and actions (force update, maintenance,
/// banned, no connection, error).
class StatusScreen extends StatelessWidget {
  const StatusScreen({
    super.key,
    required this.icon,
    required this.title,
    required this.body,
    this.actions = const [],
    this.footer,
    this.iconColor,
  });

  final IconData icon;
  final String title;
  final String body;
  final List<Widget> actions;
  final Widget? footer;
  final Color? iconColor;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Scaffold(
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(32),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 420),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Icon(
                    icon,
                    size: 72,
                    color: iconColor ?? theme.colorScheme.primary,
                  ),
                  const SizedBox(height: 24),
                  Semantics(
                    header: true,
                    child: Text(
                      title,
                      style: theme.textTheme.headlineSmall,
                      textAlign: TextAlign.center,
                    ),
                  ),
                  const SizedBox(height: 12),
                  Text(
                    body,
                    style: theme.textTheme.bodyLarge,
                    textAlign: TextAlign.center,
                  ),
                  const SizedBox(height: 32),
                  for (final a in actions)
                    Padding(
                      padding: const EdgeInsets.only(bottom: 12),
                      child: SizedBox(width: double.infinity, child: a),
                    ),
                  ?footer,
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// Small "Request ID: …" line for support.
class RequestIdText extends StatelessWidget {
  const RequestIdText(this.text, {super.key});
  final String text;

  @override
  Widget build(BuildContext context) => SelectableText(
    text,
    textAlign: TextAlign.center,
    style: Theme.of(context).textTheme.bodySmall?.copyWith(
      color: Theme.of(context).colorScheme.onSurfaceVariant,
    ),
  );
}
