import 'package:flutter/material.dart';

import '../../../core/theme/app_theme.dart';
import '../../../l10n/app_localizations.dart';
import '../application/vpn_controller.dart';

/// Large round connect button: grey idle, animated connecting, green
/// connected, red error.
class ConnectButton extends StatefulWidget {
  const ConnectButton({
    super.key,
    required this.status,
    required this.onPressed,
  });

  final VpnStatus status;
  final VoidCallback? onPressed;

  @override
  State<ConnectButton> createState() => _ConnectButtonState();
}

class _ConnectButtonState extends State<ConnectButton>
    with SingleTickerProviderStateMixin {
  late final AnimationController _pulse = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 1200),
  );

  bool get _busy =>
      widget.status == VpnStatus.connecting ||
      widget.status == VpnStatus.disconnecting;

  @override
  void initState() {
    super.initState();
    _sync();
  }

  @override
  void didUpdateWidget(ConnectButton old) {
    super.didUpdateWidget(old);
    _sync();
  }

  void _sync() {
    if (_busy) {
      if (!_pulse.isAnimating) _pulse.repeat(reverse: true);
    } else {
      _pulse.stop();
      _pulse.value = 0;
    }
  }

  @override
  void dispose() {
    _pulse.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l = AppLocalizations.of(context);
    final scheme = Theme.of(context).colorScheme;
    final (color, label, icon) = switch (widget.status) {
      VpnStatus.disconnected => (
        StatusColors.idle,
        l.connectTap,
        Icons.power_settings_new_rounded,
      ),
      VpnStatus.connecting => (
        scheme.primary,
        l.connecting,
        Icons.power_settings_new_rounded,
      ),
      VpnStatus.connected => (
        StatusColors.connected,
        l.connected,
        Icons.shield_rounded,
      ),
      VpnStatus.disconnecting => (
        scheme.primary,
        l.disconnecting,
        Icons.power_settings_new_rounded,
      ),
      VpnStatus.error => (
        StatusColors.error,
        l.errorTapRetry,
        Icons.refresh_rounded,
      ),
    };
    final semantic = widget.status == VpnStatus.connected
        ? l.disconnectButtonLabel
        : l.connectButtonLabel;

    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        Semantics(
          button: true,
          label: semantic,
          value: label,
          child: AnimatedBuilder(
            animation: _pulse,
            builder: (context, child) {
              final glow = 8 + 24 * _pulse.value;
              return Container(
                width: 180,
                height: 180,
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  boxShadow: [
                    BoxShadow(
                      color: color.withValues(alpha: 0.35),
                      blurRadius: glow,
                      spreadRadius: glow / 3,
                    ),
                  ],
                ),
                child: child,
              );
            },
            child: Material(
              shape: const CircleBorder(),
              color: color.withValues(alpha: 0.15),
              child: InkWell(
                customBorder: const CircleBorder(),
                onTap: _busy ? null : widget.onPressed,
                child: Container(
                  decoration: BoxDecoration(
                    shape: BoxShape.circle,
                    border: Border.all(color: color, width: 4),
                  ),
                  child: Center(
                    child: _busy
                        ? SizedBox(
                            width: 64,
                            height: 64,
                            child: CircularProgressIndicator(
                              color: color,
                              strokeWidth: 5,
                            ),
                          )
                        : Icon(icon, size: 72, color: color),
                  ),
                ),
              ),
            ),
          ),
        ),
        const SizedBox(height: 20),
        ExcludeSemantics(
          child: Text(
            label,
            style: Theme.of(
              context,
            ).textTheme.titleLarge?.copyWith(color: color),
            textAlign: TextAlign.center,
          ),
        ),
      ],
    );
  }
}
