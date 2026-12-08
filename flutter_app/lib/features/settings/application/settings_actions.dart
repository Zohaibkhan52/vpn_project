import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/providers.dart';
import '../../bootstrap/application/bootstrap_controller.dart';
import '../../servers/application/servers_controller.dart';
import '../../vpn/application/vpn_controller.dart';

class SettingsActions {
  SettingsActions(this._ref);
  final Ref _ref;

  /// Confirm (UI) → stop the tunnel → `DELETE /devices/me` → wipe storage →
  /// restart the bootstrap (registers a new device). If the DELETE fails the
  /// error is rethrown and nothing is wiped, so no orphan data is left.
  Future<void> deleteMyData() async {
    await _ref.read(vpnControllerProvider.notifier).disconnect();
    await _ref.read(deviceRepositoryProvider).deleteMe();
    await _ref.read(secureStoreProvider).wipe();
    await _ref.read(localStoreProvider).wipe();
    _ref.read(deviceAuthProvider).reset();
    _ref.invalidate(selectedServerIdProvider);
    _ref.invalidate(serversProvider);
    await _ref.read(bootstrapProvider.notifier).restart();
  }

  Future<void> rotateToken() async {
    final token = await _ref.read(deviceRepositoryProvider).rotateToken();
    await _ref.read(deviceAuthProvider).replaceToken(token);
  }
}

final settingsActionsProvider = Provider((ref) => SettingsActions(ref));
