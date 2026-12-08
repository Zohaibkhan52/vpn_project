/// Same rules as the backend's `parse_version`:
/// `1.2.3+45` / `1.2.3 (45)` / `1.2.3-beta` → (1, 2, 3); non-numeric parts → 0.
List<int> parseVersion(String version) {
  final core = version.split('+').first.split(' ').first.split('-').first;
  final parts = <int>[];
  for (final piece in core.split('.')) {
    final digits = piece.replaceAll(RegExp(r'[^0-9]'), '');
    parts.add(digits.isEmpty ? 0 : int.parse(digits));
  }
  while (parts.length < 3) {
    parts.add(0);
  }
  return parts;
}

/// Negative if a < b, zero if equal, positive if a > b.
int compareVersions(String a, String b) {
  final pa = parseVersion(a);
  final pb = parseVersion(b);
  final n = pa.length > pb.length ? pa.length : pb.length;
  for (var i = 0; i < n; i++) {
    final x = i < pa.length ? pa[i] : 0;
    final y = i < pb.length ? pb[i] : 0;
    if (x != y) return x.compareTo(y);
  }
  return 0;
}

bool isVersionSupported(String current, String minimum) =>
    compareVersions(current, minimum) >= 0;

/// Backend pattern for `app_version` / `os_version`: `^[0-9A-Za-z.\-+ ()]{1,32}$`.
String sanitizeVersionField(String raw) {
  var s = raw.replaceAll(RegExp(r'[^0-9A-Za-z.\-+ ()]'), ' ');
  s = s.replaceAll(RegExp(r'\s+'), ' ').trim();
  if (s.length > 32) s = s.substring(0, 32).trim();
  return s.isEmpty ? 'unknown' : s;
}
