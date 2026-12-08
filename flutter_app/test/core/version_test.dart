import 'package:flutter_test/flutter_test.dart';
import 'package:vpn_project/core/utils/version.dart';

void main() {
  group('compareVersions (same rules as backend parse_version)', () {
    test('numeric comparison, not lexical', () {
      expect(compareVersions('1.10.0', '1.9.0'), greaterThan(0));
      expect(compareVersions('1.2.0', '1.10.0'), lessThan(0));
    });

    test('missing parts are zero', () {
      expect(compareVersions('1.2', '1.2.0'), 0);
      expect(compareVersions('2', '1.99.99'), greaterThan(0));
    });

    test('build metadata and suffixes are ignored', () {
      expect(compareVersions('1.2.3+45', '1.2.3'), 0);
      expect(compareVersions('1.2.3 (45)', '1.2.3'), 0);
      expect(compareVersions('1.2.3-beta', '1.2.3'), 0);
    });

    test('isVersionSupported', () {
      expect(isVersionSupported('1.0.0', '1.0.0'), isTrue);
      expect(isVersionSupported('1.0.1', '1.0.0'), isTrue);
      expect(isVersionSupported('0.9.9', '1.0.0'), isFalse);
    });
  });

  group('sanitizeVersionField', () {
    final pattern = RegExp(r'^[0-9A-Za-z.\-+ ()]{1,32}$');

    test('keeps valid strings', () {
      expect(
        sanitizeVersionField('Android 14 (SDK 34)'),
        'Android 14 (SDK 34)',
      );
    });

    test('removes invalid characters and trims to 32', () {
      final s = sanitizeVersionField('iOS 17.2_beta/β "x" ${'9' * 40}');
      expect(pattern.hasMatch(s), isTrue);
      expect(s.length, lessThanOrEqualTo(32));
    });

    test('never empty', () {
      expect(sanitizeVersionField('***'), 'unknown');
    });
  });
}
