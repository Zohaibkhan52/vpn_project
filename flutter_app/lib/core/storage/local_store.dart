import 'dart:convert';

import 'package:shared_preferences/shared_preferences.dart';

/// Non-secret local settings (selected server, active session metadata,
/// theme). Never holds tokens or keys.
class LocalStore {
  LocalStore(this._prefs);

  final SharedPreferences _prefs;

  static const _selectedServer = 'selected_server_id';
  static const _activeSession = 'active_session';
  static const _themeMode = 'theme_mode';

  /// `null` or `"auto"` means "Fastest server".
  String? get selectedServerId => _prefs.getString(_selectedServer);
  Future<void> setSelectedServerId(String? id) => id == null
      ? _prefs.remove(_selectedServer)
      : _prefs.setString(_selectedServer, id);

  Map<String, dynamic>? get activeSession {
    final raw = _prefs.getString(_activeSession);
    if (raw == null) return null;
    try {
      return Map<String, dynamic>.from(jsonDecode(raw) as Map);
    } catch (_) {
      return null;
    }
  }

  Future<void> setActiveSession(Map<String, dynamic>? json) => json == null
      ? _prefs.remove(_activeSession)
      : _prefs.setString(_activeSession, jsonEncode(json));

  String? get themeMode => _prefs.getString(_themeMode);
  Future<void> setThemeMode(String value) =>
      _prefs.setString(_themeMode, value);

  Future<void> wipe() => _prefs.clear();
}
