/// Error codes from `backend/control_api/app/core/exceptions.py`, plus
/// client-side codes for network failures.
enum ErrorCode {
  deviceNotRegistered('DEVICE_NOT_REGISTERED'),
  deviceBanned('DEVICE_BANNED'),
  premiumRequired('PREMIUM_REQUIRED'),
  freeLimitReached('FREE_LIMIT_REACHED'),
  deviceLimitReached('DEVICE_LIMIT_REACHED'),
  serverFull('SERVER_FULL'),
  serverUnavailable('SERVER_UNAVAILABLE'),
  appUpdateRequired('APP_UPDATE_REQUIRED'),
  rateLimited('RATE_LIMITED'),
  deviceExists('DEVICE_EXISTS'),
  attestationFailed('ATTESTATION_FAILED'),
  peerLimitReached('PEER_LIMIT_REACHED'),
  invalidPurchase('INVALID_PURCHASE'),
  notFound('NOT_FOUND'),
  validationError('VALIDATION_ERROR'),
  unauthorized('UNAUTHORIZED'),
  forbidden('FORBIDDEN'),
  accountLocked('ACCOUNT_LOCKED'),
  conflict('CONFLICT'),
  serviceUnavailable('SERVICE_UNAVAILABLE'),
  internalError('INTERNAL_ERROR'),

  /// Client side: no route to the server (offline, DNS, refused…).
  network('NETWORK'),

  /// Client side: the request timed out.
  timeout('TIMEOUT'),

  /// Anything not recognised.
  unknown('UNKNOWN');

  const ErrorCode(this.wire);
  final String wire;

  static ErrorCode fromWire(String? value) {
    for (final c in ErrorCode.values) {
      if (c.wire == value) return c;
    }
    return ErrorCode.unknown;
  }
}

/// Typed API error. Every failure of the API client is mapped to this.
class ApiException implements Exception {
  const ApiException({
    required this.code,
    required this.message,
    this.statusCode,
    this.details,
    this.requestId,
    this.retryAfter,
  });

  final ErrorCode code;
  final String message;
  final int? statusCode;
  final Map<String, dynamic>? details;
  final String? requestId;

  /// From the `Retry-After` header (429).
  final Duration? retryAfter;

  bool get isConnectivity =>
      code == ErrorCode.network || code == ErrorCode.timeout;

  bool get isRetryableServerError =>
      code == ErrorCode.serverUnavailable ||
      code == ErrorCode.serviceUnavailable;

  @override
  String toString() =>
      'ApiException(${code.wire}, $statusCode, $message, request_id=$requestId)';
}
