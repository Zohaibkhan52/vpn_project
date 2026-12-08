import 'package:dio/dio.dart';

import 'api_exception.dart';

/// Maps any error thrown by dio to an [ApiException].
///
/// Backend error shape:
/// `{"error": {"code": "...", "message": "...", "request_id": "...", "details": {}}}`
ApiException mapDioException(DioException e) {
  final inner = e.error;
  if (inner is ApiException) return inner;

  switch (e.type) {
    case DioExceptionType.connectionTimeout:
    case DioExceptionType.sendTimeout:
    case DioExceptionType.receiveTimeout:
    case DioExceptionType.transformTimeout:
      return const ApiException(
        code: ErrorCode.timeout,
        message: 'The server did not answer in time',
      );
    case DioExceptionType.connectionError:
      return const ApiException(
        code: ErrorCode.network,
        message: 'No internet or server unreachable',
      );
    case DioExceptionType.badCertificate:
      return const ApiException(
        code: ErrorCode.network,
        message: 'Secure connection failed',
      );
    case DioExceptionType.cancel:
    case DioExceptionType.unknown:
      if (e.response == null) {
        return ApiException(
          code: ErrorCode.network,
          message: e.message ?? 'Network error',
        );
      }
    case DioExceptionType.badResponse:
      break;
  }

  final response = e.response;
  if (response == null) {
    return const ApiException(
      code: ErrorCode.unknown,
      message: 'Request failed',
    );
  }
  return mapErrorResponse(
    statusCode: response.statusCode,
    data: response.data,
    retryAfterHeader: response.headers.value('retry-after'),
    requestIdHeader: response.headers.value('x-request-id'),
  );
}

/// Maps an HTTP error body to an [ApiException]. Separated for unit tests.
ApiException mapErrorResponse({
  required int? statusCode,
  required Object? data,
  String? retryAfterHeader,
  String? requestIdHeader,
}) {
  String? codeWire;
  String? message;
  String? requestId = requestIdHeader;
  Map<String, dynamic>? details;

  if (data is Map && data['error'] is Map) {
    final err = Map<String, dynamic>.from(data['error'] as Map);
    codeWire = err['code'] as String?;
    message = err['message'] as String?;
    requestId = (err['request_id'] as String?) ?? requestId;
    if (err['details'] is Map) {
      details = Map<String, dynamic>.from(err['details'] as Map);
    }
  }

  var code = ErrorCode.fromWire(codeWire);
  if (code == ErrorCode.unknown) {
    code = switch (statusCode) {
      401 => ErrorCode.unauthorized,
      403 => ErrorCode.forbidden,
      404 => ErrorCode.notFound,
      409 => ErrorCode.conflict,
      422 => ErrorCode.validationError,
      426 => ErrorCode.appUpdateRequired,
      429 => ErrorCode.rateLimited,
      502 || 503 || 504 => ErrorCode.serviceUnavailable,
      _ when statusCode != null && statusCode >= 500 => ErrorCode.internalError,
      _ => ErrorCode.unknown,
    };
  }

  Duration? retryAfter;
  final seconds = int.tryParse(retryAfterHeader?.trim() ?? '');
  if (seconds != null && seconds >= 0) retryAfter = Duration(seconds: seconds);

  return ApiException(
    code: code,
    message: message ?? 'Request failed ($statusCode)',
    statusCode: statusCode,
    details: details,
    requestId: requestId,
    retryAfter: retryAfter,
  );
}
