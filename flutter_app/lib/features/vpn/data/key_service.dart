import 'dart:convert';

import 'package:cryptography/cryptography.dart';

/// Base64 X25519 keypair. The private key must never be logged or persisted
/// by the app.
class WgKeyPair {
  const WgKeyPair({required this.publicKey, required this.privateKey});
  final String publicKey;
  final String privateKey;
}

class KeyService {
  KeyService([X25519? algorithm]) : _x = algorithm ?? X25519();
  final X25519 _x;

  /// A fresh keypair for every connect.
  Future<WgKeyPair> generate() async {
    final kp = await _x.newKeyPair();
    final pub = await kp.extractPublicKey();
    final priv = await kp.extractPrivateKeyBytes();
    return WgKeyPair(
      publicKey: base64Encode(pub.bytes),
      privateKey: base64Encode(priv),
    );
  }
}

/// Placeholder the backend puts in client-keys mode.
const kClientKeyPlaceholder = '__CLIENT__';

/// Puts the device's private key into the server-built config.
///
/// Throws [FormatException] if the placeholder is missing, so a server-side
/// change cannot silently produce a config with no usable key.
String injectPrivateKey(String config, String privateKeyBase64) {
  if (!config.contains(kClientKeyPlaceholder)) {
    throw const FormatException('Config has no __CLIENT__ placeholder');
  }
  return config.replaceFirst(kClientKeyPlaceholder, privateKeyBase64);
}

/// `host:port` from the `Endpoint =` line (needed by the iOS tunnel).
String? endpointFromConfig(String config) {
  final m = RegExp(
    r'^\s*Endpoint\s*=\s*(\S+)\s*$',
    multiLine: true,
    caseSensitive: false,
  ).firstMatch(config);
  return m?.group(1);
}
