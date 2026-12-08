/// Result of a platform attestation (Play Integrity / App Attest).
class AttestationResult {
  const AttestationResult({required this.token, this.keyId, this.challenge});

  final String token;
  final String? keyId;
  final String? challenge;
}

/// One Dart interface for device attestation (phase 2, see section 6.7 of the
/// build prompt).
///
/// Phase 1 ships [NoAttestation]: the backend runs with
/// `ATTESTATION_MODE=log`, so registration works and the device is marked
/// `unverified`. A phase-2 implementation calls `POST /devices/challenge`,
/// then Play Integrity (Android, nonce = challenge) or App Attest (iOS,
/// clientDataHash = SHA256(challenge)) through a platform channel, and returns
/// `null` on any failure so registration still goes through.
abstract class AttestationProvider {
  Future<AttestationResult?> attest(Future<String> Function() fetchChallenge);
}

class NoAttestation implements AttestationProvider {
  const NoAttestation();

  @override
  Future<AttestationResult?> attest(
    Future<String> Function() fetchChallenge,
  ) async => null;
}
