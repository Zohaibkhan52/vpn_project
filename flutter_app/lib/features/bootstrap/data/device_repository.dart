import 'dart:async';

import '../../../core/network/api_client.dart';
import '../../../core/network/api_exception.dart';
import 'models.dart';

class AppConfigRepository {
  AppConfigRepository(this._api);
  final ApiClient _api;

  Future<AppConfig> fetch() async {
    final Object? data;
    try {
      data = await _api
          .get('/app-config', auth: false)
          .timeout(const Duration(seconds: 10));
    } on TimeoutException {
      throw const ApiException(
        code: ErrorCode.timeout,
        message: 'The server did not answer in time',
      );
    }
    return AppConfig.fromJson(Map<String, dynamic>.from(data as Map));
  }
}

class DeviceRepository {
  DeviceRepository(this._api);
  final ApiClient _api;

  Future<DeviceMe> me() async {
    final data = await _api.get('/devices/me');
    return DeviceMe.fromJson(Map<String, dynamic>.from(data as Map));
  }

  /// Returns the new device token.
  Future<String> rotateToken() async {
    final data = await _api.post('/devices/rotate-token');
    return (data as Map)['device_token'] as String;
  }

  Future<void> deleteMe() => _api.delete('/devices/me');
}
