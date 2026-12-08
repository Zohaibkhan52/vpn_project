/// Pure free-session timing logic (unit tested).
class SessionCountdown {
  const SessionCountdown(
    this.expiresAt, {
    this.warnBefore = const Duration(minutes: 2),
  });

  final DateTime expiresAt;
  final Duration warnBefore;

  Duration remaining(DateTime now) {
    final r = expiresAt.difference(now);
    return r.isNegative ? Duration.zero : r;
  }

  bool isExpired(DateTime now) => !now.isBefore(expiresAt);

  bool isInWarningWindow(DateTime now) =>
      !isExpired(now) && remaining(now) <= warnBefore;

  /// Time until the "ends soon" notice; zero if already due.
  Duration untilWarning(DateTime now) {
    final d = expiresAt.subtract(warnBefore).difference(now);
    return d.isNegative ? Duration.zero : d;
  }
}
