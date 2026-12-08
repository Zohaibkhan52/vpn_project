import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/providers.dart';
import '../data/server_models.dart';

/// `"auto"` = Fastest server.
const kAutoServerId = 'auto';

class ServersController extends AsyncNotifier<List<VpnServer>> {
  @override
  Future<List<VpnServer>> build() => ref.read(serverRepositoryProvider).list();

  /// Pull-to-refresh and screen open. Keeps the old list visible while
  /// loading.
  Future<void> refresh() async {
    state = const AsyncLoading<List<VpnServer>>().copyWithPrevious(state);
    state = await AsyncValue.guard(
      () => ref.read(serverRepositoryProvider).list(),
    );
  }
}

final serversProvider =
    AsyncNotifierProvider<ServersController, List<VpnServer>>(
      ServersController.new,
    );

/// The selected server id, or [kAutoServerId]. Persisted locally.
class SelectedServerNotifier extends Notifier<String> {
  @override
  String build() =>
      ref.read(localStoreProvider).selectedServerId ?? kAutoServerId;

  Future<void> select(String id) async {
    state = id;
    await ref.read(localStoreProvider).setSelectedServerId(id);
  }
}

final selectedServerIdProvider =
    NotifierProvider<SelectedServerNotifier, String>(
      SelectedServerNotifier.new,
    );

/// The selected server's details, when the list is loaded.
final selectedServerProvider = Provider<VpnServer?>((ref) {
  final id = ref.watch(selectedServerIdProvider);
  if (id == kAutoServerId) return null;
  final list = ref.watch(serversProvider).valueOrNull;
  if (list == null) return null;
  for (final s in list) {
    if (s.id == id) return s;
  }
  return null;
});
