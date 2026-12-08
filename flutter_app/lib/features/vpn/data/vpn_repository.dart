import '../../../core/network/api_client.dart';
import 'vpn_models.dart';

class VpnRepository {
  VpnRepository(this._api);
  final ApiClient _api;

  /// [serverId] is a server uuid or `"auto"`. [clientPublicKey] is null when
  /// the backend generates keys (`client_generated_keys == false`).
  Future<ConnectResponse> connect({
    required String serverId,
    required String? clientPublicKey,
  }) async {
    final data = await _api.post(
      '/vpn/connect',
      data: {'server_id': serverId, 'client_public_key': clientPublicKey},
      // The server calls the node: allow more time (section 8).
      receiveTimeout: const Duration(seconds: 30),
    );
    return ConnectResponse.fromJson(Map<String, dynamic>.from(data as Map));
  }

  /// Without [peerId], all sessions of this device end.
  Future<void> disconnect({String? peerId}) => _api.post(
    '/vpn/disconnect',
    data: peerId == null ? <String, dynamic>{} : {'peer_id': peerId},
  );

  Future<void> revokePeer(String peerId) => _api.delete('/vpn/peers/$peerId');
}

class SessionStoreAdapter {
  SessionStoreAdapter({required this.read, required this.write});
  final Map<String, dynamic>? Function() read;
  final Future<void> Function(Map<String, dynamic>?) write;

  ActiveSession? load() => ActiveSession.tryFromJson(read());
  Future<void> save(ActiveSession s) => write(s.toJson());
  Future<void> clear() => write(null);
}
