import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:vpn_project/features/vpn/data/key_service.dart';

const _config = '''
[Interface]
PrivateKey = __CLIENT__
Address = 10.8.0.5/32, fd42:42:42::5/128
DNS = 1.1.1.1, 2606:4700:4700::1111
MTU = 1280

[Peer]
PublicKey = c2VydmVyLXB1YmxpYy1rZXktMzItYnl0ZXMtbG9uZyE=
Endpoint = de1.example.com:51820
AllowedIPs = 0.0.0.0/0, ::/0
PersistentKeepalive = 25
''';

void main() {
  test('generates 32-byte X25519 keys, new each time', () async {
    final svc = KeyService();
    final a = await svc.generate();
    final b = await svc.generate();
    expect(base64Decode(a.publicKey), hasLength(32));
    expect(base64Decode(a.privateKey), hasLength(32));
    expect(a.privateKey, isNot(b.privateKey));
  });

  test('injects the private key in place of __CLIENT__', () {
    const priv = 'cHJpdmF0ZS1rZXktZm9yLXRlc3RpbmctMzItYnl0ZXM=';
    final out = injectPrivateKey(_config, priv);
    expect(out, contains('PrivateKey = $priv'));
    expect(out, isNot(contains('__CLIENT__')));
    // Nothing else changes.
    expect(out.replaceFirst(priv, '__CLIENT__'), _config);
  });

  test('refuses a config without the placeholder', () {
    expect(
      () => injectPrivateKey(_config.replaceFirst('__CLIENT__', 'abc'), 'k'),
      throwsFormatException,
    );
  });

  test('reads the endpoint', () {
    expect(endpointFromConfig(_config), 'de1.example.com:51820');
    expect(endpointFromConfig('[Interface]\n'), isNull);
  });
}
