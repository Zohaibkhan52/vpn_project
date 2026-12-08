import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/logging/app_log.dart';
import '../../../core/network/api_exception.dart';
import '../../../core/providers.dart';
import '../../bootstrap/application/bootstrap_controller.dart';
import '../../servers/application/servers_controller.dart';
import '../data/key_service.dart';
import '../data/vpn_models.dart';
import '../tunnel/vpn_tunnel_service.dart';
import 'session_countdown.dart';

enum VpnStatus { disconnected, connecting, connected, disconnecting, error }

/// One-shot things the UI reacts to (sheets, paywall, snackbars).
enum VpnEventKind {
  permissionDenied,
  premiumRequired,
  freeLimitReached,
  serverFull,
  serverUnavailable,
  rateLimited,
  network,
  tunnelFailed,
  sessionEndingSoon,
  sessionEnded,
  generic,
}

class VpnEvent {
  VpnEvent(this.kind, {this.error}) : seq = _next++;
  static int _next = 0;

  final VpnEventKind kind;
  final ApiException? error;

  /// Unique per event, so the same kind twice still triggers the UI.
  final int seq;
}

class VpnUiState {
  const VpnUiState({
    this.status = VpnStatus.disconnected,
    this.session,
    this.connectedAt,
    this.traffic = TunnelTraffic.zero,
    this.event,
    this.cooldownUntil,
  });

  final VpnStatus status;
  final ActiveSession? session;
  final DateTime? connectedAt;
  final TunnelTraffic traffic;
  final VpnEvent? event;
  final DateTime? cooldownUntil;

  bool get isBusy =>
      status == VpnStatus.connecting || status == VpnStatus.disconnecting;

  VpnUiState copyWith({
    VpnStatus? status,
    ActiveSession? session,
    bool clearSession = false,
    DateTime? connectedAt,
    bool clearConnectedAt = false,
    TunnelTraffic? traffic,
    VpnEvent? event,
    DateTime? cooldownUntil,
  }) => VpnUiState(
    status: status ?? this.status,
    session: clearSession ? null : (session ?? this.session),
    connectedAt: clearConnectedAt ? null : (connectedAt ?? this.connectedAt),
    traffic: traffic ?? this.traffic,
    event: event ?? this.event,
    cooldownUntil: cooldownUntil ?? this.cooldownUntil,
  );
}

/// Injectable clock (tests).
final clockProvider = Provider<DateTime Function()>((ref) => DateTime.now);

class VpnController extends Notifier<VpnUiState> {
  StreamSubscription<TunnelState>? _stateSub;
  StreamSubscription<TunnelTraffic>? _trafficSub;
  Timer? _warnTimer;
  Timer? _expiryTimer;
  ActiveSession? _staleSession;
  bool _stopping = false;

  VpnTunnelService get _tunnel => ref.read(tunnelServiceProvider);
  DateTime _now() => ref.read(clockProvider)();

  @override
  VpnUiState build() {
    final tunnel = ref.read(tunnelServiceProvider);
    _stateSub = tunnel.states.listen(_onTunnelState);
    _trafficSub = tunnel.traffic.listen((t) {
      if (state.status == VpnStatus.connected) {
        state = state.copyWith(traffic: t);
      }
    });
    ref.onDispose(() {
      _stateSub?.cancel();
      _trafficSub?.cancel();
      _cancelTimers();
    });
    return const VpnUiState();
  }

  // ------------------------------------------------------------- startup

  /// Reads the native tunnel. Returns true if it is already up.
  Future<bool> restore() async {
    final ts = await _tunnel.currentState();
    final saved = ref.read(sessionStoreProvider).load();
    if (ts == TunnelState.connected) {
      state = state.copyWith(
        status: VpnStatus.connected,
        session: saved,
        connectedAt: saved?.startedAt ?? _now(),
      );
      return true;
    }
    _staleSession = saved;
    state = const VpnUiState();
    return false;
  }

  /// After the device is registered: end a session the tunnel no longer
  /// runs, and re-arm the free-session timers.
  Future<void> afterBootstrap() async {
    final stale = _staleSession;
    _staleSession = null;
    if (stale != null) {
      await ref.read(sessionStoreProvider).clear();
      _apiDisconnect(stale.peerId);
    }
    if (state.status == VpnStatus.connected) _scheduleTimers();
  }

  /// App came back to the foreground (timers may have been paused).
  Future<void> onAppResumed() async {
    final s = state.session;
    final exp = s?.sessionExpiresAt;
    if (state.status == VpnStatus.connected && exp != null) {
      if (SessionCountdown(exp).isExpired(_now())) {
        await _endFreeSession();
        return;
      }
      _scheduleTimers();
    }
    final ts = await _tunnel.currentState();
    _onTunnelState(ts);
  }

  // ------------------------------------------------------------- connect

  Future<void> connect() async {
    if (state.isBusy || state.status == VpnStatus.connected) return;
    final cooldown = state.cooldownUntil;
    if (cooldown != null && _now().isBefore(cooldown)) {
      _emit(VpnEventKind.rateLimited);
      return;
    }
    state = state.copyWith(
      status: VpnStatus.connecting,
      traffic: TunnelTraffic.zero,
    );

    if (!await _tunnel.ensurePermission()) {
      _fail(VpnEventKind.permissionDenied, status: VpnStatus.error);
      return;
    }

    final serverId = ref.read(selectedServerIdProvider);
    final clientKeys = ref.read(appConfigProvider)?.clientGeneratedKeys ?? true;

    WgKeyPair? keys;
    ConnectResponse res;
    try {
      keys = clientKeys ? await ref.read(keyServiceProvider).generate() : null;
      res = await _connectApi(serverId, keys?.publicKey);
    } on ApiException catch (e) {
      _failApi(e);
      return;
    }

    final String config;
    try {
      config = keys == null
          ? res.config
          : injectPrivateKey(res.config, keys.privateKey);
    } on FormatException {
      _apiDisconnect(res.peerId);
      _fail(VpnEventKind.tunnelFailed, status: VpnStatus.error);
      return;
    }
    keys = null; // drop the reference to the private key

    final session = ActiveSession(
      peerId: res.peerId,
      server: res.server,
      sessionExpiresAt: res.sessionExpiresAt,
      startedAt: _now(),
    );
    await ref.read(sessionStoreProvider).save(session);
    state = state.copyWith(session: session);

    try {
      final connected = _waitForConnected(const Duration(seconds: 30));
      await _tunnel.start(config: config, serverName: res.server.name);
      await connected;
    } on TunnelException catch (e) {
      await _rollback(session);
      _fail(
        e.permissionDenied
            ? VpnEventKind.permissionDenied
            : VpnEventKind.tunnelFailed,
        status: VpnStatus.error,
      );
      return;
    } on TimeoutException {
      await _tunnel.stop();
      await _rollback(session);
      _fail(VpnEventKind.tunnelFailed, status: VpnStatus.error);
      return;
    }

    final started = session.copyWith(startedAt: _now());
    await ref.read(sessionStoreProvider).save(started);
    state = state.copyWith(
      status: VpnStatus.connected,
      session: started,
      connectedAt: started.startedAt,
    );
    _scheduleTimers();
    unawaited(ref.read(deviceMeProvider.notifier).refresh());
  }

  /// `/vpn/connect` with the retry rules of section 5.3.
  Future<ConnectResponse> _connectApi(
    String serverId,
    String? publicKey,
  ) async {
    final repo = ref.read(vpnRepositoryProvider);
    var attempt = 0;
    var peerRetried = false;
    while (true) {
      try {
        return await repo.connect(
          serverId: serverId,
          clientPublicKey: publicKey,
        );
      } on ApiException catch (e) {
        if (e.isRetryableServerError && attempt < 3) {
          await Future<void>.delayed(
            Duration(seconds: 1 << attempt),
          ); // 1, 2, 4 s
          attempt++;
          continue;
        }
        if (e.code == ErrorCode.peerLimitReached && !peerRetried) {
          peerRetried = true;
          try {
            await repo.disconnect();
          } on ApiException catch (_) {}
          continue;
        }
        rethrow;
      }
    }
  }

  /// Completes when the native tunnel reports connected; fails if it falls
  /// back to disconnected after it started connecting, or on timeout.
  Future<void> _waitForConnected(Duration timeout) {
    final done = Completer<void>();
    var sawConnecting = false;
    late final StreamSubscription<TunnelState> sub;
    sub = _tunnel.states.listen((s) {
      if (done.isCompleted) return;
      if (s == TunnelState.connected) {
        done.complete();
      } else if (s == TunnelState.connecting) {
        sawConnecting = true;
      } else if (s == TunnelState.disconnected && sawConnecting) {
        done.completeError(
          const TunnelException('Tunnel stopped while connecting'),
        );
      }
    });
    return done.future.timeout(timeout).whenComplete(sub.cancel);
  }

  Future<void> _rollback(ActiveSession session) async {
    await ref.read(sessionStoreProvider).clear();
    _apiDisconnect(session.peerId);
    state = state.copyWith(clearSession: true, clearConnectedAt: true);
  }

  // ---------------------------------------------------------- disconnect

  /// Stops the tunnel first, so the user is disconnected even if the API
  /// call fails; then tells the API in the background.
  Future<void> disconnect({bool sessionEnded = false}) async {
    if (state.status == VpnStatus.disconnecting) return;
    _stopping = true;
    _cancelTimers();
    final session = state.session;
    state = state.copyWith(status: VpnStatus.disconnecting);
    try {
      await _tunnel.stop();
    } catch (e) {
      AppLog.e('tunnel stop', e);
    }
    await ref.read(sessionStoreProvider).clear();
    if (session != null) _apiDisconnect(session.peerId);
    state = VpnUiState(
      status: VpnStatus.disconnected,
      cooldownUntil: state.cooldownUntil,
      event: sessionEnded ? VpnEvent(VpnEventKind.sessionEnded) : state.event,
    );
    _stopping = false;
    unawaited(ref.read(deviceMeProvider.notifier).refresh());
  }

  void _apiDisconnect(String peerId) {
    unawaited(
      ref
          .read(vpnRepositoryProvider)
          .disconnect(peerId: peerId)
          .catchError(
            (Object e) => AppLog.e('POST /vpn/disconnect (ignored)', e),
          ),
    );
  }

  // ------------------------------------------------------- native events

  void _onTunnelState(TunnelState s) {
    if (_stopping) return;
    switch (state.status) {
      case VpnStatus.connected:
        if (s == TunnelState.disconnected) {
          // Stopped outside the app (system settings, notification, another
          // VPN app took over).
          AppLog.d('tunnel dropped externally');
          unawaited(disconnect());
        }
      case VpnStatus.disconnected:
      case VpnStatus.error:
        if (s == TunnelState.connected) {
          state = state.copyWith(
            status: VpnStatus.connected,
            session: ref.read(sessionStoreProvider).load(),
            connectedAt: _now(),
          );
        }
      case VpnStatus.connecting:
      case VpnStatus.disconnecting:
        break; // handled by connect()/disconnect()
    }
  }

  // ------------------------------------------------- free-session timers

  void _scheduleTimers() {
    _cancelTimers();
    final exp = state.session?.sessionExpiresAt;
    if (exp == null) return;
    final c = SessionCountdown(exp);
    final now = _now();
    if (c.isExpired(now)) {
      unawaited(_endFreeSession());
      return;
    }
    if (c.isInWarningWindow(now)) {
      _emit(VpnEventKind.sessionEndingSoon);
    } else {
      _warnTimer = Timer(
        c.untilWarning(now),
        () => _emit(VpnEventKind.sessionEndingSoon),
      );
    }
    _expiryTimer = Timer(c.remaining(now), () => unawaited(_endFreeSession()));
  }

  /// The server revokes the peer at expiry: stop the tunnel and tell the API.
  Future<void> _endFreeSession() => disconnect(sessionEnded: true);

  void _cancelTimers() {
    _warnTimer?.cancel();
    _expiryTimer?.cancel();
    _warnTimer = null;
    _expiryTimer = null;
  }

  // -------------------------------------------------------------- errors

  void _emit(VpnEventKind kind, {ApiException? error}) {
    state = state.copyWith(event: VpnEvent(kind, error: error));
  }

  void _fail(
    VpnEventKind kind, {
    required VpnStatus status,
    ApiException? error,
  }) {
    state = VpnUiState(
      status: status,
      event: VpnEvent(kind, error: error),
      cooldownUntil: state.cooldownUntil,
    );
  }

  void _failApi(ApiException e) {
    switch (e.code) {
      case ErrorCode.premiumRequired:
        _fail(
          VpnEventKind.premiumRequired,
          status: VpnStatus.disconnected,
          error: e,
        );
      case ErrorCode.freeLimitReached:
        _fail(
          VpnEventKind.freeLimitReached,
          status: VpnStatus.disconnected,
          error: e,
        );
      case ErrorCode.serverFull:
        _fail(
          VpnEventKind.serverFull,
          status: VpnStatus.disconnected,
          error: e,
        );
      case ErrorCode.serverUnavailable:
      case ErrorCode.serviceUnavailable:
        _fail(
          VpnEventKind.serverUnavailable,
          status: VpnStatus.error,
          error: e,
        );
      case ErrorCode.rateLimited:
        final wait = e.retryAfter ?? const Duration(seconds: 30);
        state = VpnUiState(
          status: VpnStatus.disconnected,
          cooldownUntil: _now().add(wait),
          event: VpnEvent(VpnEventKind.rateLimited, error: e),
        );
      case ErrorCode.network:
      case ErrorCode.timeout:
        _fail(VpnEventKind.network, status: VpnStatus.error, error: e);
      case ErrorCode.appUpdateRequired:
      case ErrorCode.deviceBanned:
        // The router moves to the matching full-screen state.
        _fail(VpnEventKind.generic, status: VpnStatus.disconnected, error: e);
      default:
        _fail(VpnEventKind.generic, status: VpnStatus.error, error: e);
    }
  }
}

final vpnControllerProvider = NotifierProvider<VpnController, VpnUiState>(
  VpnController.new,
);
