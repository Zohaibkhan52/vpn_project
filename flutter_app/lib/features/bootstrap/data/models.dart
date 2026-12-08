DateTime? _date(Object? v) => v is String ? DateTime.parse(v) : null;
int? _int(Object? v) => (v as num?)?.toInt();

class FreeTierLimits {
  const FreeTierLimits({
    required this.enabled,
    this.sessionMinutes,
    this.dailyDataMb,
    this.speedLimitMbps,
  });

  final bool enabled;
  final int? sessionMinutes;
  final int? dailyDataMb;
  final int? speedLimitMbps;

  factory FreeTierLimits.fromJson(Map<String, dynamic> j) => FreeTierLimits(
    enabled: j['enabled'] as bool,
    sessionMinutes: _int(j['session_minutes']),
    dailyDataMb: _int(j['daily_data_mb']),
    speedLimitMbps: _int(j['speed_limit_mbps']),
  );
}

/// `GET /app-config`.
class AppConfig {
  const AppConfig({
    required this.minSupportedVersion,
    required this.latestVersion,
    required this.forceUpdate,
    required this.maintenance,
    this.maintenanceMessage,
    required this.privacyPolicyUrl,
    required this.freeTier,
    required this.clientGeneratedKeys,
  });

  final String minSupportedVersion;
  final String latestVersion;
  final bool forceUpdate;
  final bool maintenance;
  final String? maintenanceMessage;
  final String privacyPolicyUrl;
  final FreeTierLimits freeTier;
  final bool clientGeneratedKeys;

  factory AppConfig.fromJson(Map<String, dynamic> j) => AppConfig(
    minSupportedVersion: j['min_supported_version'] as String,
    latestVersion: j['latest_version'] as String,
    forceUpdate: j['force_update'] as bool,
    maintenance: j['maintenance'] as bool,
    maintenanceMessage: j['maintenance_message'] as String?,
    privacyPolicyUrl: j['privacy_policy_url'] as String,
    freeTier: FreeTierLimits.fromJson(
      Map<String, dynamic>.from(j['free_tier'] as Map),
    ),
    clientGeneratedKeys: j['client_generated_keys'] as bool,
  );
}

class DeviceLimits {
  const DeviceLimits({
    required this.allowsPremiumServers,
    this.sessionMinutes,
    this.dailyDataMb,
    this.speedLimitMbps,
    required this.maxActivePeers,
    this.maxDevices,
  });

  final bool allowsPremiumServers;
  final int? sessionMinutes;
  final int? dailyDataMb;
  final int? speedLimitMbps;
  final int maxActivePeers;
  final int? maxDevices;

  factory DeviceLimits.fromJson(Map<String, dynamic> j) => DeviceLimits(
    allowsPremiumServers: j['allows_premium_servers'] as bool,
    sessionMinutes: _int(j['session_minutes']),
    dailyDataMb: _int(j['daily_data_mb']),
    speedLimitMbps: _int(j['speed_limit_mbps']),
    maxActivePeers: _int(j['max_active_peers']) ?? 1,
    maxDevices: _int(j['max_devices']),
  );
}

/// `GET /devices/me`.
class DeviceMe {
  const DeviceMe({
    required this.deviceId,
    required this.platform,
    required this.tier,
    this.entitlementExpiresAt,
    this.entitlementAutoRenew,
    required this.linkedDeviceCount,
    required this.attestationStatus,
    required this.limits,
    required this.dataUsedTodayMb,
  });

  final String deviceId;
  final String platform;
  final String tier;
  final DateTime? entitlementExpiresAt;
  final bool? entitlementAutoRenew;
  final int linkedDeviceCount;
  final String attestationStatus;
  final DeviceLimits limits;
  final double dataUsedTodayMb;

  bool get isPremium => tier == 'premium';

  factory DeviceMe.fromJson(Map<String, dynamic> j) => DeviceMe(
    deviceId: j['device_id'] as String,
    platform: j['platform'] as String,
    tier: j['tier'] as String,
    entitlementExpiresAt: _date(j['entitlement_expires_at']),
    entitlementAutoRenew: j['entitlement_auto_renew'] as bool?,
    linkedDeviceCount: _int(j['linked_device_count']) ?? 0,
    attestationStatus: j['attestation_status'] as String,
    limits: DeviceLimits.fromJson(
      Map<String, dynamic>.from(j['limits'] as Map),
    ),
    dataUsedTodayMb: (j['data_used_today_mb'] as num).toDouble(),
  );
}
