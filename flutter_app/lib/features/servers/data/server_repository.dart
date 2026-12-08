import '../../../core/network/api_client.dart';
import 'server_models.dart';

class ServerRepository {
  ServerRepository(this._api);
  final ApiClient _api;

  Future<List<VpnServer>> list() async {
    final data = await _api.get('/servers');
    final list = (data as Map)['servers'] as List;
    return list
        .map((e) => VpnServer.fromJson(Map<String, dynamic>.from(e as Map)))
        .toList();
  }

  Future<VpnServer> recommended() async {
    final data = await _api.get('/servers/recommended');
    return VpnServer.fromJson(Map<String, dynamic>.from(data as Map));
  }
}
