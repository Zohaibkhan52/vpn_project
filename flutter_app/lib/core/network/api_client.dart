import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';

import '../logging/app_log.dart';
import 'api_exception.dart';
import 'device_auth.dart';
import 'error_mapper.dart';

/// `options.extra` keys.
const kAuthExtra = 'auth';
const kRetriedExtra = 'reregistered';
const kSentTokenExtra = 'sent_token';

/// Base options: timeouts from section 8 (connect 10 s, receive 20 s).
BaseOptions buildBaseOptions(String baseUrl, String appVersion) => BaseOptions(
  baseUrl: baseUrl,
  connectTimeout: const Duration(seconds: 10),
  receiveTimeout: const Duration(seconds: 20),
  sendTimeout: const Duration(seconds: 20),
  contentType: Headers.jsonContentType,
  responseType: ResponseType.json,
  headers: {'X-App-Version': appVersion, 'Accept': 'application/json'},
);

/// Debug-only access log: method, path, status. Never headers or bodies, so
/// tokens, keys, configs and purchase tokens cannot leak.
class SafeLogInterceptor extends Interceptor {
  @override
  void onResponse(Response response, ResponseInterceptorHandler handler) {
    AppLog.d(
      '${response.requestOptions.method} ${response.requestOptions.path} → ${response.statusCode}',
    );
    handler.next(response);
  }

  @override
  void onError(DioException err, ErrorInterceptorHandler handler) {
    AppLog.d(
      '${err.requestOptions.method} ${err.requestOptions.path} → '
      '${err.response?.statusCode ?? err.type.name}',
    );
    handler.next(err);
  }
}

/// Adds `Authorization: Device <token>` and, on 401 `DEVICE_NOT_REGISTERED`,
/// re-registers once (behind [DeviceAuth]'s lock) and retries the request once.
class AuthInterceptor extends Interceptor {
  AuthInterceptor(this._auth, this._dio);

  final DeviceAuth _auth;
  final Dio _dio;

  @override
  Future<void> onRequest(
    RequestOptions options,
    RequestInterceptorHandler handler,
  ) async {
    if (options.extra[kAuthExtra] == false) return handler.next(options);
    try {
      final token = await _auth.ensureRegistered();
      options.headers['Authorization'] = 'Device $token';
      options.extra[kSentTokenExtra] = token;
      handler.next(options);
    } on ApiException catch (e) {
      handler.reject(
        DioException(
          requestOptions: options,
          error: e,
          type: DioExceptionType.unknown,
        ),
      );
    } on DioException catch (e) {
      handler.reject(e);
    }
  }

  @override
  Future<void> onError(
    DioException err,
    ErrorInterceptorHandler handler,
  ) async {
    final opts = err.requestOptions;
    final res = err.response;
    final isAuthed = opts.extra[kAuthExtra] != false;
    final alreadyRetried = opts.extra[kRetriedExtra] == true;
    if (!isAuthed || alreadyRetried || res?.statusCode != 401) {
      return handler.next(err);
    }
    final mapped = mapDioException(err);
    if (mapped.code != ErrorCode.deviceNotRegistered) return handler.next(err);

    try {
      final newToken = await _auth.reRegister(
        staleToken: opts.extra[kSentTokenExtra] as String?,
      );
      final retry = opts.copyWith(
        headers: {...opts.headers, 'Authorization': 'Device $newToken'},
        extra: {
          ...opts.extra,
          kRetriedExtra: true,
          kSentTokenExtra: newToken,
          // The token is already set; skip onRequest's lookup.
          kAuthExtra: false,
        },
      );
      final response = await _dio.fetch<dynamic>(retry);
      handler.resolve(response);
    } on DioException catch (e) {
      handler.next(e);
    } on ApiException catch (e) {
      handler.next(DioException(requestOptions: opts, error: e, response: res));
    }
  }
}

/// Global errors that change the whole app (force update, banned).
class GlobalErrorBus {
  final _controller = StreamController<ApiException>.broadcast();
  Stream<ApiException> get stream => _controller.stream;
  void emit(ApiException e) => _controller.add(e);
}

/// Thin wrapper used by every repository. Widgets never touch dio.
class ApiClient {
  ApiClient({required this.dio, required this.bus});

  final Dio dio;
  final GlobalErrorBus bus;

  Future<dynamic> get(String path, {bool auth = true}) =>
      _send('GET', path, auth: auth);

  Future<dynamic> post(
    String path, {
    Object? data,
    bool auth = true,
    Duration? receiveTimeout,
  }) => _send(
    'POST',
    path,
    data: data,
    auth: auth,
    receiveTimeout: receiveTimeout,
  );

  Future<dynamic> delete(String path, {bool auth = true}) =>
      _send('DELETE', path, auth: auth);

  Future<dynamic> _send(
    String method,
    String path, {
    Object? data,
    required bool auth,
    Duration? receiveTimeout,
  }) async {
    try {
      final r = await dio.request<dynamic>(
        path,
        data: data,
        options: Options(
          method: method,
          receiveTimeout: receiveTimeout,
          extra: {kAuthExtra: auth},
        ),
      );
      return r.data;
    } on DioException catch (e) {
      final ex = mapDioException(e);
      if (ex.code == ErrorCode.appUpdateRequired ||
          ex.code == ErrorCode.deviceBanned) {
        bus.emit(ex);
      }
      throw ex;
    }
  }
}

/// Builds the two dio instances: one for registration (no auth) and the main
/// one with the auth interceptor.
({Dio main, Dio registration}) buildDios(String baseUrl, String appVersion) {
  final options = buildBaseOptions(baseUrl, appVersion);
  final registration = Dio(options);
  final main = Dio(options);
  if (kDebugMode) {
    registration.interceptors.add(SafeLogInterceptor());
    main.interceptors.add(SafeLogInterceptor());
  }
  return (main: main, registration: registration);
}
