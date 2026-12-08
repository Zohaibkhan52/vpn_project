/// `GET /plans` item.
class Plan {
  const Plan({
    required this.code,
    required this.name,
    required this.maxDevices,
    required this.allowsPremiumServers,
    this.freeSessionMinutes,
    this.freeDailyDataMb,
    this.storeProductIdAndroid,
    this.storeProductIdIos,
  });

  final String code;
  final String name;
  final int maxDevices;
  final bool allowsPremiumServers;
  final int? freeSessionMinutes;
  final int? freeDailyDataMb;
  final String? storeProductIdAndroid;
  final String? storeProductIdIos;

  String? productIdFor({required bool ios}) =>
      ios ? storeProductIdIos : storeProductIdAndroid;

  factory Plan.fromJson(Map<String, dynamic> j) => Plan(
    code: j['code'] as String,
    name: j['name'] as String,
    maxDevices: (j['max_devices'] as num).toInt(),
    allowsPremiumServers: j['allows_premium_servers'] as bool,
    freeSessionMinutes: (j['free_session_minutes'] as num?)?.toInt(),
    freeDailyDataMb: (j['free_daily_data_mb'] as num?)?.toInt(),
    storeProductIdAndroid: j['store_product_id_android'] as String?,
    storeProductIdIos: j['store_product_id_ios'] as String?,
  );
}

/// `EntitlementOut`.
class Entitlement {
  const Entitlement({
    required this.id,
    required this.store,
    required this.productId,
    required this.status,
    this.expiresAt,
    required this.autoRenew,
    required this.linkedDevices,
    required this.maxDevices,
    required this.tier,
  });

  final String id;
  final String store;
  final String productId;
  final String status;
  final DateTime? expiresAt;
  final bool autoRenew;
  final int linkedDevices;
  final int maxDevices;
  final String tier;

  bool get isActive => status == 'active' || status == 'grace';

  factory Entitlement.fromJson(Map<String, dynamic> j) => Entitlement(
    id: j['id'] as String,
    store: j['store'] as String,
    productId: j['product_id'] as String,
    status: j['status'] as String,
    expiresAt: j['expires_at'] == null
        ? null
        : DateTime.parse(j['expires_at'] as String),
    autoRenew: j['auto_renew'] as bool,
    linkedDevices: (j['linked_devices'] as num).toInt(),
    maxDevices: (j['max_devices'] as num).toInt(),
    tier: j['tier'] as String,
  );
}

/// One entry of `error.details.linked_devices` on `DEVICE_LIMIT_REACHED`.
class LinkedDevice {
  const LinkedDevice({
    required this.deviceId,
    required this.platform,
    this.lastSeenAt,
  });

  final String deviceId;
  final String platform;
  final DateTime? lastSeenAt;

  factory LinkedDevice.fromJson(Map<String, dynamic> j) => LinkedDevice(
    deviceId: j['device_id'] as String,
    platform: j['platform'] as String,
    lastSeenAt: j['last_seen_at'] == null
        ? null
        : DateTime.tryParse(j['last_seen_at'] as String),
  );

  static List<LinkedDevice> fromDetails(Map<String, dynamic>? details) {
    final list = details?['linked_devices'];
    if (list is! List) return const [];
    return list
        .whereType<Map>()
        .map((e) => LinkedDevice.fromJson(Map<String, dynamic>.from(e)))
        .toList();
  }
}
