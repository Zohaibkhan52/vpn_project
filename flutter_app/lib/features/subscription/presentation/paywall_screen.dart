import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/config/env.dart';
import '../../../core/network/api_exception.dart';
import '../../../l10n/app_localizations.dart';
import '../../bootstrap/application/bootstrap_controller.dart';
import '../../system_screens/presentation/status_screen.dart';
import '../../system_screens/presentation/system_screens.dart';
import '../application/purchase_controller.dart';
import 'linked_devices_sheet.dart';

class PaywallScreen extends ConsumerStatefulWidget {
  const PaywallScreen({super.key});

  @override
  ConsumerState<PaywallScreen> createState() => _PaywallScreenState();
}

class _PaywallScreenState extends ConsumerState<PaywallScreen> {
  int _selected = 0;

  void _onPurchaseState(PurchaseUiState? prev, PurchaseUiState next) {
    if (prev?.flow == next.flow) return;
    final l = AppLocalizations.of(context);
    final messenger = ScaffoldMessenger.of(context);
    void snack(String t, {String? requestId}) => messenger
      ..hideCurrentSnackBar()
      ..showSnackBar(
        SnackBar(
          content: Text(
            requestId == null ? t : '$t\n${l.requestIdLabel(requestId)}',
          ),
        ),
      );

    switch (next.flow) {
      case PurchaseFlow.success:
        snack(l.purchaseSuccess);
        ref.read(purchaseControllerProvider.notifier).reset();
        if (context.canPop()) context.pop();
      case PurchaseFlow.deviceLimit:
        showLinkedDevicesSheet(context, ref);
      case PurchaseFlow.nothingToRestore:
        snack(l.nothingToRestore);
        ref.read(purchaseControllerProvider.notifier).reset();
      case PurchaseFlow.error:
        final e = next.error;
        final text = e == null
            ? (next.storeMessage ?? l.purchaseFailed)
            : (e.code == ErrorCode.invalidPurchase
                  ? l.purchaseInvalid
                  : (e.isConnectivity
                        ? l.networkErrorMessage
                        : l.purchaseFailed));
        snack(text, requestId: e?.requestId);
        ref.read(purchaseControllerProvider.notifier).reset();
      case PurchaseFlow.idle:
      case PurchaseFlow.purchasing:
      case PurchaseFlow.verifying:
      case PurchaseFlow.restoring:
        break;
    }
  }

  @override
  Widget build(BuildContext context) {
    final l = AppLocalizations.of(context);
    final offers = ref.watch(paywallOffersProvider);
    final purchase = ref.watch(purchaseControllerProvider);
    final privacyUrl = ref.watch(appConfigProvider)?.privacyPolicyUrl;
    ref.listen(purchaseControllerProvider, _onPurchaseState);

    return Scaffold(
      appBar: AppBar(title: Text(l.paywallTitle)),
      body: SafeArea(
        child: offers.when(
          loading: () => const Center(child: CircularProgressIndicator()),
          error: (e, _) => Center(
            child: Padding(
              padding: const EdgeInsets.all(24),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(l.plansLoadFailed, textAlign: TextAlign.center),
                  if (e is ApiException && e.requestId != null)
                    RequestIdText(l.requestIdLabel(e.requestId!)),
                  const SizedBox(height: 16),
                  FilledButton(
                    onPressed: () => ref.invalidate(paywallOffersProvider),
                    child: Text(l.retry),
                  ),
                ],
              ),
            ),
          ),
          data: (data) {
            final list = data.offers;
            final available = list.where((o) => o.product != null).toList();
            if (_selected >= list.length) _selected = 0;
            return ListView(
              padding: const EdgeInsets.all(20),
              children: [
                Icon(
                  Icons.workspace_premium_rounded,
                  size: 64,
                  color: Theme.of(context).colorScheme.primary,
                ),
                const SizedBox(height: 12),
                Semantics(
                  header: true,
                  child: Text(
                    l.paywallHeadline,
                    style: Theme.of(context).textTheme.headlineSmall,
                    textAlign: TextAlign.center,
                  ),
                ),
                const SizedBox(height: 16),
                for (final b in [
                  l.paywallBenefitServers,
                  l.paywallBenefitTime,
                  l.paywallBenefitData,
                ])
                  ListTile(
                    dense: true,
                    leading: const Icon(Icons.check_circle_rounded),
                    title: Text(b),
                  ),
                const SizedBox(height: 8),
                if (available.isEmpty)
                  _StoreIssueNotice(
                    issue: data.issue,
                    missingIds: data.missingIds,
                    onRetry: () => ref.invalidate(paywallOffersProvider),
                  ),
                for (var i = 0; i < list.length; i++)
                  _PlanCard(
                    offer: list[i],
                    selected: i == _selected,
                    onTap: list[i].product == null
                        ? null
                        : () => setState(() => _selected = i),
                  ),
                const SizedBox(height: 16),
                if (purchase.isBusy)
                  Column(
                    children: [
                      const CircularProgressIndicator(),
                      const SizedBox(height: 8),
                      Text(l.verifyingPurchase),
                    ],
                  )
                else
                  FilledButton(
                    onPressed: list.isEmpty || list[_selected].product == null
                        ? null
                        : () => ref
                              .read(purchaseControllerProvider.notifier)
                              .buy(list[_selected]),
                    child: Text(l.subscribe),
                  ),
                const SizedBox(height: 8),
                TextButton(
                  onPressed: purchase.isBusy
                      ? null
                      : () => ref
                            .read(purchaseControllerProvider.notifier)
                            .restore(),
                  child: Text(l.restorePurchases),
                ),
                const SizedBox(height: 8),
                Text(
                  l.paywallLegal,
                  style: Theme.of(context).textTheme.bodySmall,
                  textAlign: TextAlign.center,
                ),
                Wrap(
                  alignment: WrapAlignment.center,
                  children: [
                    if (privacyUrl != null)
                      TextButton(
                        onPressed: () => openExternal(privacyUrl),
                        child: Text(l.privacyPolicy),
                      ),
                    TextButton(
                      onPressed: () => openExternal(Env.termsUrl),
                      child: Text(l.terms),
                    ),
                  ],
                ),
              ],
            );
          },
        ),
      ),
    );
  }
}

/// Shown when no plan can be bought: says why and offers a retry.
class _StoreIssueNotice extends StatelessWidget {
  const _StoreIssueNotice({
    required this.issue,
    required this.missingIds,
    required this.onRetry,
  });
  final StoreIssue? issue;
  final List<String> missingIds;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) {
    final l = AppLocalizations.of(context);
    final text = switch (issue) {
      StoreIssue.storeUnavailable => l.storeUnavailable,
      StoreIssue.queryFailed => l.storeQueryFailed,
      StoreIssue.productsNotFound || null => l.storeProductsNotFound,
    };
    return Card(
      color: Theme.of(context).colorScheme.surfaceContainerHighest,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          children: [
            Text(text, textAlign: TextAlign.center),
            // Developer hint only: which store IDs are missing.
            if (kDebugMode && missingIds.isNotEmpty) ...[
              const SizedBox(height: 8),
              Text(
                'Missing store products: ${missingIds.join(', ')}',
                style: Theme.of(context).textTheme.bodySmall,
                textAlign: TextAlign.center,
              ),
            ],
            const SizedBox(height: 8),
            TextButton(onPressed: onRetry, child: Text(l.retry)),
          ],
        ),
      ),
    );
  }
}

class _PlanCard extends StatelessWidget {
  const _PlanCard({
    required this.offer,
    required this.selected,
    required this.onTap,
  });
  final PlanOffer offer;
  final bool selected;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final l = AppLocalizations.of(context);
    final scheme = Theme.of(context).colorScheme;
    final product = offer.product;
    return Card(
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(12),
        side: BorderSide(
          color: selected ? scheme.primary : scheme.outlineVariant,
          width: selected ? 2 : 1,
        ),
      ),
      child: ListTile(
        onTap: onTap,
        selected: selected,
        title: Text(offer.plan.name),
        subtitle: Text(
          [
            l.paywallDevices(offer.plan.maxDevices),
            if (offer.plan.allowsPremiumServers) l.paywallBenefitServers,
          ].join(' · '),
        ),
        trailing: Text(
          product?.price ?? l.priceUnavailable,
          style: Theme.of(context).textTheme.titleMedium,
        ),
      ),
    );
  }
}
