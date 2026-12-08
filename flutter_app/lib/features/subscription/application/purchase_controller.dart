import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:in_app_purchase/in_app_purchase.dart';
import 'package:in_app_purchase_android/in_app_purchase_android.dart';

import '../../../core/logging/app_log.dart';
import '../../../core/network/api_exception.dart';
import '../../../core/providers.dart';
import '../../bootstrap/application/bootstrap_controller.dart';
import '../../servers/application/servers_controller.dart';
import '../data/purchase_models.dart';

final inAppPurchaseProvider = Provider<InAppPurchase>(
  (ref) => InAppPurchase.instance,
);

/// A plan with its store product (localized price), if the store has it.
class PlanOffer {
  const PlanOffer(this.plan, this.product);
  final Plan plan;
  final ProductDetails? product;
}

/// Why the store returned no products for the paywall.
enum StoreIssue {
  /// Billing is not reachable (no Play Store / not signed in / emulator
  /// without Google Play / StoreKit disabled).
  storeUnavailable,

  /// The store answered but does not know these product IDs (products not
  /// created or not active, app not uploaded to a test track, package /
  /// bundle ID differs from the store listing, tester not added).
  productsNotFound,

  /// The store returned an error while querying products.
  queryFailed,
}

/// Paywall data: offers plus, when nothing can be bought, the reason.
class PaywallOffers {
  const PaywallOffers(this.offers, {this.issue, this.missingIds = const []});
  final List<PlanOffer> offers;
  final StoreIssue? issue;

  /// Product IDs the store did not return.
  final List<String> missingIds;
}

/// Plans from the API joined with store products (section 6.6).
final paywallOffersProvider = FutureProvider.autoDispose<PaywallOffers>((
  ref,
) async {
  final plans = await ref.read(purchaseRepositoryProvider).plans();
  final isIos = ref.read(appInfoProvider).isIos;
  final iap = ref.read(inAppPurchaseProvider);
  final ids = {for (final p in plans) ?p.productIdFor(ios: isIos)};
  final products = <String, ProductDetails>{};
  StoreIssue? issue;
  var missing = <String>[];
  if (ids.isNotEmpty) {
    if (!await iap.isAvailable()) {
      issue = StoreIssue.storeUnavailable;
      AppLog.e('paywall', 'Store billing is not available on this device');
    } else {
      final res = await iap.queryProductDetails(ids);
      if (res.error != null) {
        AppLog.e('queryProductDetails', res.error!.message);
      }
      missing = res.notFoundIDs;
      if (missing.isNotEmpty) {
        AppLog.e('queryProductDetails', 'Products not found: $missing');
      }
      if (res.productDetails.isEmpty) {
        issue = res.error != null
            ? StoreIssue.queryFailed
            : StoreIssue.productsNotFound;
      }
      _collect(res.productDetails, products);
    }
  }
  final offers = [
    for (final p in plans)
      if (p.productIdFor(ios: isIos) != null)
        PlanOffer(p, products[p.productIdFor(ios: isIos)]),
  ];
  return PaywallOffers(offers, issue: issue, missingIds: missing);
});

void _collect(
  List<ProductDetails> details,
  Map<String, ProductDetails> products,
) {
  for (final p in details) {
    // Android returns one entry per subscription offer: prefer the base plan.
    final existing = products[p.id];
    if (existing == null || (!_isBasePlan(existing) && _isBasePlan(p))) {
      products[p.id] = p;
    }
  }
}

bool _isBasePlan(ProductDetails p) {
  if (p is GooglePlayProductDetails) {
    final i = p.subscriptionIndex;
    final offers = p.productDetails.subscriptionOfferDetails;
    if (i != null && offers != null && i < offers.length) {
      return offers[i].offerId == null;
    }
  }
  return true;
}

enum PurchaseFlow {
  idle,
  purchasing,
  verifying,
  restoring,
  success,
  nothingToRestore,
  deviceLimit,
  error,
}

class PurchaseUiState {
  const PurchaseUiState(
    this.flow, {
    this.error,
    this.storeMessage,
    this.linkedDevices = const [],
    this.maxDevices,
  });

  final PurchaseFlow flow;
  final ApiException? error;

  /// Error text from the store itself.
  final String? storeMessage;

  /// For [PurchaseFlow.deviceLimit].
  final List<LinkedDevice> linkedDevices;
  final int? maxDevices;

  bool get isBusy =>
      flow == PurchaseFlow.purchasing ||
      flow == PurchaseFlow.verifying ||
      flow == PurchaseFlow.restoring;

  static const idle = PurchaseUiState(PurchaseFlow.idle);
}

/// Listens to the store's purchase stream for the whole app lifetime (it is
/// read once in `main`), verifies every purchase with the backend, then
/// completes it.
class PurchaseController extends Notifier<PurchaseUiState> {
  StreamSubscription<List<PurchaseDetails>>? _sub;
  PurchaseDetails? _pending;
  bool _restoreFound = false;
  Timer? _restoreTimer;

  InAppPurchase get _iap => ref.read(inAppPurchaseProvider);
  bool get _isIos => ref.read(appInfoProvider).isIos;

  @override
  PurchaseUiState build() {
    _sub = _iap.purchaseStream.listen((list) async {
      for (final pd in list) {
        await _handle(pd);
      }
    }, onError: (Object e) => AppLog.e('purchaseStream', e));
    ref.onDispose(() {
      _sub?.cancel();
      _restoreTimer?.cancel();
    });
    return PurchaseUiState.idle;
  }

  void reset() => state = PurchaseUiState.idle;

  Future<void> buy(PlanOffer offer) async {
    final product = offer.product;
    if (product == null || state.isBusy) return;
    state = const PurchaseUiState(PurchaseFlow.purchasing);
    try {
      final started = await _iap.buyNonConsumable(
        purchaseParam: PurchaseParam(productDetails: product),
      );
      if (!started) state = const PurchaseUiState(PurchaseFlow.error);
    } catch (e) {
      AppLog.e('buyNonConsumable', e);
      state = PurchaseUiState(PurchaseFlow.error, storeMessage: e.toString());
    }
  }

  Future<void> restore() async {
    if (state.isBusy) return;
    state = const PurchaseUiState(PurchaseFlow.restoring);
    _restoreFound = false;
    try {
      await _iap.restorePurchases();
    } catch (e) {
      state = PurchaseUiState(PurchaseFlow.error, storeMessage: e.toString());
      return;
    }
    // Restored items arrive on the purchase stream. If none come, say so.
    _restoreTimer?.cancel();
    _restoreTimer = Timer(const Duration(seconds: 8), () {
      if (state.flow == PurchaseFlow.restoring && !_restoreFound) {
        state = const PurchaseUiState(PurchaseFlow.nothingToRestore);
      }
    });
  }

  /// Linked-devices sheet: free a slot, then verify the held purchase again.
  Future<void> unlinkAndRetry(String deviceId) async {
    final pd = _pending;
    state = const PurchaseUiState(PurchaseFlow.verifying);
    try {
      await ref.read(purchaseRepositoryProvider).unlinkDevice(deviceId);
    } on ApiException catch (e) {
      state = PurchaseUiState(PurchaseFlow.error, error: e);
      return;
    }
    if (pd != null) {
      await _verify(pd);
    } else {
      state = PurchaseUiState.idle;
    }
  }

  /// User closed the linked-devices sheet without unlinking.
  Future<void> dismissDeviceLimit() async {
    final pd = _pending;
    _pending = null;
    if (pd != null) await _complete(pd);
    state = PurchaseUiState.idle;
  }

  Future<void> _handle(PurchaseDetails pd) async {
    switch (pd.status) {
      case PurchaseStatus.pending:
        state = const PurchaseUiState(PurchaseFlow.purchasing);
      case PurchaseStatus.canceled:
        await _complete(pd);
        state = PurchaseUiState.idle;
      case PurchaseStatus.error:
        await _complete(pd);
        state = PurchaseUiState(
          PurchaseFlow.error,
          storeMessage: pd.error?.message,
        );
      case PurchaseStatus.purchased:
      case PurchaseStatus.restored:
        if (pd.status == PurchaseStatus.restored) _restoreFound = true;
        state = const PurchaseUiState(PurchaseFlow.verifying);
        await _verify(pd);
    }
  }

  Future<void> _verify(PurchaseDetails pd) async {
    final repo = ref.read(purchaseRepositoryProvider);
    // Android: purchase token. iOS (StoreKit 2): the signed transaction JWS.
    final token = pd.verificationData.serverVerificationData;
    final restored = pd.status == PurchaseStatus.restored;
    try {
      if (_isIos) {
        restored
            ? await repo.restoreApple(token)
            : await repo.verifyApple(token);
      } else {
        restored
            ? await repo.restoreGoogle(
                productId: pd.productID,
                purchaseToken: token,
              )
            : await repo.verifyGoogle(
                productId: pd.productID,
                purchaseToken: token,
              );
      }
      _pending = null;
      await _complete(pd);
      state = const PurchaseUiState(PurchaseFlow.success);
      await ref.read(deviceMeProvider.notifier).refresh();
      ref.invalidate(serversProvider);
    } on ApiException catch (e) {
      switch (e.code) {
        case ErrorCode.deviceLimitReached:
          _pending = pd;
          state = PurchaseUiState(
            PurchaseFlow.deviceLimit,
            error: e,
            linkedDevices: LinkedDevice.fromDetails(e.details),
            maxDevices: (e.details?['max_devices'] as num?)?.toInt(),
          );
        case ErrorCode.network:
        case ErrorCode.timeout:
        case ErrorCode.serviceUnavailable:
        case ErrorCode.internalError:
          // Not completed: the store delivers it again on the next launch.
          state = PurchaseUiState(PurchaseFlow.error, error: e);
        default:
          // INVALID_PURCHASE and the rest: do not grant premium.
          await _complete(pd);
          state = PurchaseUiState(PurchaseFlow.error, error: e);
      }
    }
  }

  Future<void> _complete(PurchaseDetails pd) async {
    if (!pd.pendingCompletePurchase) return;
    try {
      await _iap.completePurchase(pd);
    } catch (e) {
      AppLog.e('completePurchase', e);
    }
  }
}

final purchaseControllerProvider =
    NotifierProvider<PurchaseController, PurchaseUiState>(
      PurchaseController.new,
    );
