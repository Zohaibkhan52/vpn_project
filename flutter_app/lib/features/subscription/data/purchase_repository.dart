import '../../../core/network/api_client.dart';
import 'purchase_models.dart';

class PurchaseRepository {
  PurchaseRepository(this._api);
  final ApiClient _api;

  Future<List<Plan>> plans() async {
    final data = await _api.get('/plans', auth: false);
    return (data as List)
        .map((e) => Plan.fromJson(Map<String, dynamic>.from(e as Map)))
        .toList();
  }

  Future<Entitlement> verifyGoogle({
    required String productId,
    required String purchaseToken,
  }) async => _ent(
    await _api.post(
      '/purchases/google/verify',
      data: {'product_id': productId, 'purchase_token': purchaseToken},
    ),
  );

  /// [signedTransaction] is the StoreKit 2 JWS.
  Future<Entitlement> verifyApple(String signedTransaction) async => _ent(
    await _api.post(
      '/purchases/apple/verify',
      data: {'signed_transaction': signedTransaction},
    ),
  );

  Future<Entitlement> restoreGoogle({
    required String productId,
    required String purchaseToken,
  }) async => _ent(
    await _api.post(
      '/purchases/restore',
      data: {
        'store': 'google_play',
        'google': {'product_id': productId, 'purchase_token': purchaseToken},
      },
    ),
  );

  Future<Entitlement> restoreApple(String signedTransaction) async => _ent(
    await _api.post(
      '/purchases/restore',
      data: {
        'store': 'app_store',
        'apple': {'signed_transaction': signedTransaction},
      },
    ),
  );

  Future<void> unlinkDevice(String deviceId) =>
      _api.post('/purchases/unlink-device/$deviceId');

  Entitlement _ent(Object? data) =>
      Entitlement.fromJson(Map<String, dynamic>.from(data as Map));
}
