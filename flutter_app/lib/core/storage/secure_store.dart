import 'package:flutter_secure_storage/flutter_secure_storage.dart';

/// Secrets only: install id, device token, device id.
///
/// The WireGuard private key is never stored by the app: it lives in memory
/// for the duration of a connect call and is then held by the OS tunnel.
abstract class SecureStore {
  Future<String?> readInstallId();
  Future<void> writeInstallId(String value);
  Future<String?> readDeviceToken();
  Future<void> writeDeviceToken(String value);
  Future<void> deleteDeviceToken();
  Future<String?> readDeviceId();
  Future<void> writeDeviceId(String value);
  Future<void> wipe();
}

class FlutterSecureStore implements SecureStore {
  FlutterSecureStore([FlutterSecureStorage? storage])
    : _s =
          storage ??
          const FlutterSecureStorage(
            iOptions: IOSOptions(
              accessibility: KeychainAccessibility.first_unlock_this_device,
            ),
          );

  final FlutterSecureStorage _s;

  static const _installId = 'install_id';
  static const _deviceToken = 'device_token';
  static const _deviceId = 'device_id';

  @override
  Future<String?> readInstallId() => _s.read(key: _installId);
  @override
  Future<void> writeInstallId(String value) =>
      _s.write(key: _installId, value: value);
  @override
  Future<String?> readDeviceToken() => _s.read(key: _deviceToken);
  @override
  Future<void> writeDeviceToken(String value) =>
      _s.write(key: _deviceToken, value: value);
  @override
  Future<void> deleteDeviceToken() => _s.delete(key: _deviceToken);
  @override
  Future<String?> readDeviceId() => _s.read(key: _deviceId);
  @override
  Future<void> writeDeviceId(String value) =>
      _s.write(key: _deviceId, value: value);
  @override
  Future<void> wipe() => _s.deleteAll();
}

/// In-memory implementation for tests.
class MemorySecureStore implements SecureStore {
  final Map<String, String> data = {};

  @override
  Future<String?> readInstallId() async => data['install_id'];
  @override
  Future<void> writeInstallId(String value) async => data['install_id'] = value;
  @override
  Future<String?> readDeviceToken() async => data['device_token'];
  @override
  Future<void> writeDeviceToken(String value) async =>
      data['device_token'] = value;
  @override
  Future<void> deleteDeviceToken() async => data.remove('device_token');
  @override
  Future<String?> readDeviceId() async => data['device_id'];
  @override
  Future<void> writeDeviceId(String value) async => data['device_id'] = value;
  @override
  Future<void> wipe() async => data.clear();
}
