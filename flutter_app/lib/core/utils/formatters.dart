/// Human-readable byte count: 0 B, 512 B, 1.2 KB, 3.4 MB, 1.05 GB.
String formatBytes(num bytes) {
  if (bytes < 1024) return '${bytes.toInt()} B';
  const units = ['KB', 'MB', 'GB', 'TB'];
  var value = bytes / 1024;
  var i = 0;
  while (value >= 1024 && i < units.length - 1) {
    value /= 1024;
    i++;
  }
  final digits = value >= 100 ? 0 : (value >= 10 ? 1 : 2);
  return '${value.toStringAsFixed(digits)} ${units[i]}';
}

/// `HH:MM:SS` for long durations, `MM:SS` under an hour.
String formatDuration(Duration d) {
  if (d.isNegative) d = Duration.zero;
  final h = d.inHours;
  final m = d.inMinutes.remainder(60).toString().padLeft(2, '0');
  final s = d.inSeconds.remainder(60).toString().padLeft(2, '0');
  return h > 0 ? '${h.toString().padLeft(2, '0')}:$m:$s' : '$m:$s';
}

/// ISO-3166 alpha-2 → flag emoji (regional indicator symbols).
String countryFlag(String countryCode) {
  final cc = countryCode.toUpperCase();
  if (cc.length != 2 || !RegExp(r'^[A-Z]{2}$').hasMatch(cc)) return '🏳️';
  const base = 0x1F1E6 - 0x41;
  return String.fromCharCodes([
    base + cc.codeUnitAt(0),
    base + cc.codeUnitAt(1),
  ]);
}

/// First 8 characters of a UUID, for support.
String shortId(String id) => id.length <= 8 ? id : id.substring(0, 8);
