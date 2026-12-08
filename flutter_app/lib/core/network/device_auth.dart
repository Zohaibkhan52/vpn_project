import 'dart:async';

import 'package:dio/dio.dart';
import 'package:uuid/uuid.dart';

import '../device/app_info.dart';
import '../device/attestation.dart';
import '../logging/app_log.dart';
import '../storage/secure_store.dart';
import 'api_exception.dart';
import 'error_mapper.dart';

/// Owns the device token: silent registration, re-registration after
/// `DEVICE_NOT_REGISTERED`, and token rotation.
///
/// Only one registration runs at a time; concurrent callers await the same
/// future (the "lock" from section 8 of the build prompt).
class DeviceAuth {
  DeviceAuth({
    required SecureStore store,
    required Dio registrationDio,
    required AppInfo appInfo,
    AttestationProvider attestation = const NoAttestation(),
    Uuid uuid = const Uuid(),
  }) : _store = store,
       _dio = registrationDio,
       _appInfo = appInfo,
       _attestation = attestation,
       _uuid = uuid;

  final SecureStore _store;
  final Dio _dio;
  final AppInfo _appInfo;
  final AttestationProvider _attestation;
  final Uuid _uuid;

  String? _token;
  bool _tokenLoaded = false;
  Future<String>? _inflight;

  /// Token in memory or secure storage, without registering.
  Future<String?> currentToken() async {
    if (!_tokenLoaded) {
      _token = await _store.readDeviceToken();
      _tokenLoaded = true;
    }
    return _token;
  }

  /// Returns a valid-looking token, registering first if there is none.
  Future<String> ensureRegistered() async {
    final t = await currentToken();
    if (t != null) return t;
    return register();
  }

  /// Registers (or joins an in-flight registration).
  Future<String> register() {
    return _inflight ??= _doRegister().whenComplete(() => _inflight = null);
  }

  /// Called after a 401 `DEVICE_NOT_REGISTERED` for a request sent with
  /// [staleToken]. If another request already re-registered, reuse its token.
  Future<String> reRegister({required String? staleToken}) async {
    if (_inflight != null) return _inflight!;
    final current = await currentToken();
    if (current != null && current != staleToken) return current;
    await _store.deleteDeviceToken();
    _token = null;
    return register();
  }

  /// After `POST /devices/rotate-token`.
  Future<void> replaceToken(String token) async {
    await _store.writeDeviceToken(token);
    _token = token;
    _tokenLoaded = true;
  }

  /// After "Delete my data": forget everything in memory.
  void reset() {
    _token = null;
    _tokenLoaded = false;
    _inflight = null;
  }

  Future<String> _doRegister() async {
    var installId = await _store.readInstallId();
    if (installId == null) {
      installId = _uuid.v4();
      await _store.writeInstallId(installId);
    }
    Map<String, dynamic> res;
    try {
      res = await _post(installId);
    } on ApiException catch (e) {
      if (e.code != ErrorCode.deviceExists) rethrow;
      // The keychain/keystore survived a reinstall without valid attestation:
      // start over with a new install id.
      AppLog.d('DEVICE_EXISTS: registering with a new install id');
      installId = _uuid.v4();
      await _store.writeInstallId(installId);
      res = await _post(installId);
    }
    final token = res['device_token'] as String;
    await _store.writeDeviceToken(token);
    await _store.writeDeviceId(res['device_id'] as String);
    _token = token;
    _tokenLoaded = true;
    AppLog.d('device registered');
    return token;
  }

  Future<Map<String, dynamic>> _post(String installId) async {
    AttestationResult? att;
    try {
      att = await _attestation.attest(() async {
        final r = await _dio.post<Map<String, dynamic>>('/devices/challenge');
        return r.data!['challenge'] as String;
      });
    } catch (e) {
      AppLog.e('attestation failed, registering without it', e);
      att = null;
    }
    try {
      final r = await _dio.post<Map<String, dynamic>>(
        '/devices/register',
        data: {
          'install_id': installId,
          'platform': _appInfo.platform,
          'app_version': _appInfo.appVersion,
          'os_version': _appInfo.osVersion,
          'attestation_token': att?.token,
          'attestation_key_id': att?.keyId,
          'challenge': att?.challenge,
        },
      );
      return r.data!;
    } on DioException catch (e) {
      throw mapDioException(e);
    }
  }
}
