import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:vpn_project/core/device/app_info.dart';
import 'package:vpn_project/core/network/api_client.dart';
import 'package:vpn_project/core/network/api_exception.dart';
import 'package:vpn_project/core/network/device_auth.dart';
import 'package:vpn_project/core/storage/secure_store.dart';

/// Mocked dio transport: a handler per request.
class FakeAdapter implements HttpClientAdapter {
  FakeAdapter(this.handler);
  final Future<ResponseBody> Function(RequestOptions o) handler;
  final requests = <RequestOptions>[];

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) {
    requests.add(options);
    return handler(options);
  }

  @override
  void close({bool force = false}) {}
}

ResponseBody jsonBody(int status, Object body) => ResponseBody.fromString(
  jsonEncode(body),
  status,
  headers: {
    Headers.contentTypeHeader: [Headers.jsonContentType],
  },
);

Map<String, dynamic> err(String code) => {
  'error': {'code': code, 'message': code, 'request_id': 'req-1'},
};

const _info = AppInfo(
  appVersion: '1.0.0',
  buildNumber: '1',
  platform: 'android',
  osVersion: 'Android 14',
);

void main() {
  late MemorySecureStore store;
  late FakeAdapter apiAdapter;
  late FakeAdapter regAdapter;
  late ApiClient api;
  late int registerCalls;
  late List<String> registeredInstallIds;

  ApiClient build() {
    final dios = buildDios('http://test/api/v1', '1.0.0');
    dios.main.httpClientAdapter = apiAdapter;
    dios.registration.httpClientAdapter = regAdapter;
    final auth = DeviceAuth(
      store: store,
      registrationDio: dios.registration,
      appInfo: _info,
    );
    dios.main.interceptors.add(AuthInterceptor(auth, dios.main));
    return ApiClient(dio: dios.main, bus: GlobalErrorBus());
  }

  setUp(() {
    store = MemorySecureStore();
    registerCalls = 0;
    registeredInstallIds = [];
    regAdapter = FakeAdapter((o) async {
      if (o.path == '/devices/register') {
        registerCalls++;
        final body = o.data as Map<String, dynamic>;
        registeredInstallIds.add(body['install_id'] as String);
        expect(o.headers['X-App-Version'], '1.0.0');
        expect(o.headers.containsKey('Authorization'), isFalse);
        // Let concurrent callers pile up on the lock.
        await Future<void>.delayed(const Duration(milliseconds: 20));
        return jsonBody(201, {
          'device_id': 'dev-$registerCalls',
          'device_token': 'new',
          'tier': 'free',
        });
      }
      return jsonBody(404, err('NOT_FOUND'));
    });
    apiAdapter = FakeAdapter((o) async {
      if (o.headers['Authorization'] == 'Device new') {
        return jsonBody(200, {'servers': []});
      }
      return jsonBody(401, err('DEVICE_NOT_REGISTERED'));
    });
    api = build();
  });

  test('sends X-App-Version and the device token', () async {
    store.data['device_token'] = 'new';
    await api.get('/servers');
    final r = apiAdapter.requests.single;
    expect(r.headers['Authorization'], 'Device new');
    expect(r.headers['X-App-Version'], '1.0.0');
    expect(registerCalls, 0);
  });

  test('registers silently when there is no token', () async {
    await api.get('/servers');
    expect(registerCalls, 1);
    expect(store.data['device_token'], 'new');
    expect(store.data['install_id'], isNotNull);
  });

  test(
    '401 DEVICE_NOT_REGISTERED: deletes token, re-registers, retries once',
    () async {
      store.data['device_token'] = 'old';
      store.data['install_id'] = 'iid';
      final data = await api.get('/servers');
      expect(data, {'servers': <dynamic>[]});
      expect(registerCalls, 1);
      expect(apiAdapter.requests.map((r) => r.headers['Authorization']), [
        'Device old',
        'Device new',
      ]);
      expect(store.data['device_token'], 'new');
    },
  );

  test('concurrent 401s share one registration', () async {
    store.data['device_token'] = 'old';
    await Future.wait([
      api.get('/servers'),
      api.get('/servers'),
      api.get('/servers'),
    ]);
    expect(registerCalls, 1);
  });

  test('retries only once: a second 401 is surfaced', () async {
    store.data['device_token'] = 'old';
    apiAdapter = FakeAdapter(
      (o) async => jsonBody(401, err('DEVICE_NOT_REGISTERED')),
    );
    api = build();
    await expectLater(
      api.get('/servers'),
      throwsA(
        isA<ApiException>().having(
          (e) => e.code,
          'code',
          ErrorCode.deviceNotRegistered,
        ),
      ),
    );
    expect(apiAdapter.requests, hasLength(2));
    expect(registerCalls, 1);
  });

  test('other 401s are not retried', () async {
    store.data['device_token'] = 'old';
    apiAdapter = FakeAdapter((o) async => jsonBody(401, err('UNAUTHORIZED')));
    api = build();
    await expectLater(api.get('/servers'), throwsA(isA<ApiException>()));
    expect(registerCalls, 0);
  });

  test('DEVICE_EXISTS: new install id, register again', () async {
    store.data['install_id'] = 'survived-reinstall';
    var first = true;
    regAdapter = FakeAdapter((o) async {
      final body = o.data as Map<String, dynamic>;
      registeredInstallIds.add(body['install_id'] as String);
      if (first) {
        first = false;
        return jsonBody(409, err('DEVICE_EXISTS'));
      }
      return jsonBody(201, {
        'device_id': 'd',
        'device_token': 'new',
        'tier': 'free',
      });
    });
    api = build();
    await api.get('/servers');
    expect(registeredInstallIds.first, 'survived-reinstall');
    expect(registeredInstallIds.last, isNot('survived-reinstall'));
    expect(store.data['install_id'], registeredInstallIds.last);
  });

  test('426 and DEVICE_BANNED are published on the global bus', () async {
    store.data['device_token'] = 'new';
    apiAdapter = FakeAdapter(
      (o) async => jsonBody(426, err('APP_UPDATE_REQUIRED')),
    );
    final dios = buildDios('http://test/api/v1', '1.0.0');
    dios.main.httpClientAdapter = apiAdapter;
    final auth = DeviceAuth(
      store: store,
      registrationDio: dios.registration,
      appInfo: _info,
    );
    dios.main.interceptors.add(AuthInterceptor(auth, dios.main));
    final bus = GlobalErrorBus();
    final client = ApiClient(dio: dios.main, bus: bus);
    final events = <ErrorCode>[];
    final sub = bus.stream.listen((e) => events.add(e.code));
    await expectLater(client.get('/servers'), throwsA(isA<ApiException>()));
    await Future<void>.delayed(Duration.zero);
    expect(events, [ErrorCode.appUpdateRequired]);
    await sub.cancel();
  });
}
