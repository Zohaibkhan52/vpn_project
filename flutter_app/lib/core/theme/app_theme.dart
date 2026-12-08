import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../providers.dart';

/// The single accent colour. Change it here.
const kAccent = Color(0xFF14B8A6);

/// Status colours for the connect button and load bars. Chosen for WCAG AA
/// contrast against both the dark and light surfaces.
class StatusColors {
  static const connected = Color(0xFF22C55E);
  static const error = Color(0xFFEF4444);
  static const idle = Color(0xFF9CA3AF);
  static const loadLow = Color(0xFF22C55E);
  static const loadMid = Color(0xFFF59E0B);
  static const loadHigh = Color(0xFFEF4444);

  static Color forLoad(int load) =>
      load < 50 ? loadLow : (load < 80 ? loadMid : loadHigh);
}

ThemeData buildTheme(Brightness brightness) {
  final scheme = ColorScheme.fromSeed(
    seedColor: kAccent,
    brightness: brightness,
  );
  return ThemeData(
    useMaterial3: true,
    colorScheme: scheme,
    scaffoldBackgroundColor: brightness == Brightness.dark
        ? const Color(0xFF0B1220)
        : scheme.surface,
    appBarTheme: const AppBarTheme(centerTitle: true),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(minimumSize: const Size(48, 48)),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(minimumSize: const Size(48, 48)),
    ),
  );
}

/// Dark by default; the user can switch in Settings.
class ThemeModeNotifier extends Notifier<ThemeMode> {
  @override
  ThemeMode build() => switch (ref.read(localStoreProvider).themeMode) {
    'light' => ThemeMode.light,
    'system' => ThemeMode.system,
    _ => ThemeMode.dark,
  };

  Future<void> set(ThemeMode mode) async {
    state = mode;
    await ref.read(localStoreProvider).setThemeMode(mode.name);
  }
}

final themeModeProvider = NotifierProvider<ThemeModeNotifier, ThemeMode>(
  ThemeModeNotifier.new,
);
