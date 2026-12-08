/// `ServerPublic`.
class VpnServer {
  const VpnServer({
    required this.id,
    required this.name,
    required this.countryCode,
    required this.city,
    required this.load,
    required this.isPremium,
    required this.locked,
  });

  final String id;
  final String name;
  final String countryCode;
  final String city;

  /// 0-100.
  final int load;
  final bool isPremium;

  /// True when this device's tier cannot use the server.
  final bool locked;

  factory VpnServer.fromJson(Map<String, dynamic> j) => VpnServer(
    id: j['id'] as String,
    name: j['name'] as String,
    countryCode: (j['country_code'] as String).toUpperCase(),
    city: j['city'] as String,
    load: (j['load'] as num).toInt().clamp(0, 100),
    isPremium: j['is_premium'] as bool,
    locked: j['locked'] as bool,
  );
}

/// Servers of one country, for the grouped list.
class CountryGroup {
  const CountryGroup(this.countryCode, this.servers);
  final String countryCode;
  final List<VpnServer> servers;
}

List<CountryGroup> groupByCountry(List<VpnServer> servers) {
  final map = <String, List<VpnServer>>{};
  for (final s in servers) {
    map.putIfAbsent(s.countryCode, () => []).add(s);
  }
  final groups =
      map.entries
          .map(
            (e) => CountryGroup(
              e.key,
              e.value..sort((a, b) => a.load.compareTo(b.load)),
            ),
          )
          .toList()
        ..sort((a, b) => a.countryCode.compareTo(b.countryCode));
  return groups;
}
