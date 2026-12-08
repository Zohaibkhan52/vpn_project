import 'package:flutter_test/flutter_test.dart';
import 'package:vpn_project/features/vpn/application/session_countdown.dart';

void main() {
  final exp = DateTime.utc(2026, 1, 1, 12, 0, 0);
  final c = SessionCountdown(exp);

  test('remaining time, never negative', () {
    expect(
      c.remaining(exp.subtract(const Duration(minutes: 10))),
      const Duration(minutes: 10),
    );
    expect(c.remaining(exp.add(const Duration(seconds: 5))), Duration.zero);
  });

  test('expiry', () {
    expect(c.isExpired(exp.subtract(const Duration(seconds: 1))), isFalse);
    expect(c.isExpired(exp), isTrue);
  });

  test('warning window is the last 2 minutes', () {
    expect(
      c.isInWarningWindow(exp.subtract(const Duration(minutes: 3))),
      isFalse,
    );
    expect(
      c.isInWarningWindow(exp.subtract(const Duration(minutes: 2))),
      isTrue,
    );
    expect(
      c.isInWarningWindow(exp.subtract(const Duration(seconds: 1))),
      isTrue,
    );
    expect(c.isInWarningWindow(exp), isFalse);
  });

  test('time until the warning', () {
    expect(
      c.untilWarning(exp.subtract(const Duration(minutes: 60))),
      const Duration(minutes: 58),
    );
    expect(
      c.untilWarning(exp.subtract(const Duration(minutes: 1))),
      Duration.zero,
    );
  });
}
