import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:vpn_project/core/network/api_exception.dart';
import 'package:vpn_project/core/network/error_mapper.dart';

void main() {
  test('maps the backend error body', () {
    final e = mapErrorResponse(
      statusCode: 409,
      data: {
        'error': {
          'code': 'DEVICE_LIMIT_REACHED',
          'message': 'This subscription is already used on 3 of 3 devices',
          'request_id': 'abc123',
          'details': {
            'max_devices': 3,
            'linked_devices': [
              {'device_id': 'd1', 'platform': 'android', 'last_seen_at': null},
            ],
          },
        },
      },
    );
    expect(e.code, ErrorCode.deviceLimitReached);
    expect(e.statusCode, 409);
    expect(e.requestId, 'abc123');
    expect(e.details!['max_devices'], 3);
  });

  test('every backend code is recognised', () {
    for (final wire in [
      'DEVICE_NOT_REGISTERED',
      'DEVICE_BANNED',
      'PREMIUM_REQUIRED',
      'FREE_LIMIT_REACHED',
      'DEVICE_LIMIT_REACHED',
      'SERVER_FULL',
      'SERVER_UNAVAILABLE',
      'APP_UPDATE_REQUIRED',
      'RATE_LIMITED',
      'DEVICE_EXISTS',
      'ATTESTATION_FAILED',
      'PEER_LIMIT_REACHED',
      'INVALID_PURCHASE',
      'NOT_FOUND',
      'VALIDATION_ERROR',
      'UNAUTHORIZED',
      'FORBIDDEN',
      'ACCOUNT_LOCKED',
      'CONFLICT',
      'SERVICE_UNAVAILABLE',
      'INTERNAL_ERROR',
    ]) {
      expect(ErrorCode.fromWire(wire), isNot(ErrorCode.unknown), reason: wire);
    }
  });

  test('Retry-After is parsed for 429', () {
    final e = mapErrorResponse(
      statusCode: 429,
      data: {
        'error': {
          'code': 'RATE_LIMITED',
          'message': 'slow down',
          'request_id': 'r',
        },
      },
      retryAfterHeader: '60',
    );
    expect(e.code, ErrorCode.rateLimited);
    expect(e.retryAfter, const Duration(seconds: 60));
  });

  test(
    'falls back to the HTTP status when the body is not the error shape',
    () {
      expect(
        mapErrorResponse(statusCode: 426, data: 'nope').code,
        ErrorCode.appUpdateRequired,
      );
      expect(
        mapErrorResponse(statusCode: 503, data: null).code,
        ErrorCode.serviceUnavailable,
      );
      expect(
        mapErrorResponse(statusCode: 500, data: null).code,
        ErrorCode.internalError,
      );
    },
  );

  test('connection errors and timeouts', () {
    final ro = RequestOptions(path: '/x');
    expect(
      mapDioException(
        DioException(
          requestOptions: ro,
          type: DioExceptionType.connectionError,
        ),
      ).code,
      ErrorCode.network,
    );
    expect(
      mapDioException(
        DioException(requestOptions: ro, type: DioExceptionType.receiveTimeout),
      ).code,
      ErrorCode.timeout,
    );
  });

  test('an ApiException wrapped in a DioException is returned as is', () {
    const inner = ApiException(code: ErrorCode.deviceExists, message: 'x');
    final e = mapDioException(
      DioException(
        requestOptions: RequestOptions(path: '/x'),
        error: inner,
      ),
    );
    expect(identical(e, inner), isTrue);
  });
}
