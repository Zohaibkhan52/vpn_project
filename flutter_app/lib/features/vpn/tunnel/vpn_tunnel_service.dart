/// Tunnel states the UI cares about.
enum TunnelState { disconnected, connecting, connected, disconnecting }

class TunnelTraffic {
  const TunnelTraffic({this.rxBytes = 0, this.txBytes = 0});
  final int rxBytes;
  final int txBytes;

  static const zero = TunnelTraffic();
}

/// Thrown by [VpnTunnelService.start] when the OS tunnel cannot be started.
class TunnelException implements Exception {
  const TunnelException(this.reason, {this.permissionDenied = false});
  final String reason;
  final bool permissionDenied;

  @override
  String toString() => 'TunnelException($reason)';
}

/// Native WireGuard tunnel, behind an interface so the plugin can be replaced
/// without touching the UI or the controllers.
abstract class VpnTunnelService {
  /// Native status stream. This, not the API result, drives the UI.
  Stream<TunnelState> get states;

  /// Cumulative bytes for the running tunnel (may never emit).
  Stream<TunnelTraffic> get traffic;

  /// The tunnel may already be up (the app was relaunched while connected).
  Future<TunnelState> currentState();

  /// Android: asks for VPN permission (`VpnService.prepare`) if needed and
  /// returns whether it is granted. iOS: always true (the system asks on the
  /// first `start`).
  Future<bool> ensurePermission();

  /// Starts the tunnel with a complete wg-quick config (private key included).
  Future<void> start({required String config, required String serverName});

  Future<void> stop();

  /// Android: opens Settings → VPN (Always-on / Block connections without VPN).
  Future<void> openSystemVpnSettings();
}
