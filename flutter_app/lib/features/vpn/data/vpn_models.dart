class ServerRef {
  const ServerRef({
    required this.id,
    required this.name,
    required this.countryCode,
  });

  final String id;
  final String name;
  final String countryCode;

  factory ServerRef.fromJson(Map<String, dynamic> j) => ServerRef(
    id: j['id'] as String,
    name: j['name'] as String,
    countryCode: (j['country_code'] as String).toUpperCase(),
  );

  Map<String, dynamic> toJson() => {
    'id': id,
    'name': name,
    'country_code': countryCode,
  };
}

/// `POST /vpn/connect`.
class ConnectResponse {
  const ConnectResponse({
    required this.peerId,
    required this.server,
    this.sessionExpiresAt,
    required this.config,
  });

  final String peerId;
  final ServerRef server;

  /// Free tier only; null for premium.
  final DateTime? sessionExpiresAt;

  /// wg-quick config. Holds `PrivateKey = __CLIENT__` in client-keys mode.
  /// Never log this.
  final String config;

  factory ConnectResponse.fromJson(Map<String, dynamic> j) => ConnectResponse(
    peerId: j['peer_id'] as String,
    server: ServerRef.fromJson(Map<String, dynamic>.from(j['server'] as Map)),
    sessionExpiresAt: j['session_expires_at'] == null
        ? null
        : DateTime.parse(j['session_expires_at'] as String),
    config: j['config'] as String,
  );
}

/// The active session, saved locally so a relaunch can show it and
/// disconnect correctly. Holds no secrets.
class ActiveSession {
  const ActiveSession({
    required this.peerId,
    required this.server,
    this.sessionExpiresAt,
    required this.startedAt,
  });

  final String peerId;
  final ServerRef server;
  final DateTime? sessionExpiresAt;
  final DateTime startedAt;

  ActiveSession copyWith({DateTime? startedAt}) => ActiveSession(
    peerId: peerId,
    server: server,
    sessionExpiresAt: sessionExpiresAt,
    startedAt: startedAt ?? this.startedAt,
  );

  Map<String, dynamic> toJson() => {
    'peer_id': peerId,
    'server': server.toJson(),
    'session_expires_at': sessionExpiresAt?.toUtc().toIso8601String(),
    'started_at': startedAt.toUtc().toIso8601String(),
  };

  static ActiveSession? tryFromJson(Map<String, dynamic>? j) {
    if (j == null) return null;
    try {
      return ActiveSession(
        peerId: j['peer_id'] as String,
        server: ServerRef.fromJson(
          Map<String, dynamic>.from(j['server'] as Map),
        ),
        sessionExpiresAt: j['session_expires_at'] == null
            ? null
            : DateTime.parse(j['session_expires_at'] as String),
        startedAt: DateTime.parse(j['started_at'] as String),
      );
    } catch (_) {
      return null;
    }
  }
}
