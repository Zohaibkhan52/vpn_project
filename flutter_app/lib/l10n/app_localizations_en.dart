// ignore: unused_import
import 'package:intl/intl.dart' as intl;
import 'app_localizations.dart';

// ignore_for_file: type=lint

/// The translations for English (`en`).
class AppLocalizationsEn extends AppLocalizations {
  AppLocalizationsEn([String locale = 'en']) : super(locale);

  @override
  String get appTitle => 'Zoa';

  @override
  String get retry => 'Retry';

  @override
  String get cancel => 'Cancel';

  @override
  String get close => 'Close';

  @override
  String get ok => 'OK';

  @override
  String get loading => 'Loading…';

  @override
  String requestIdLabel(String id) {
    return 'Request ID: $id';
  }

  @override
  String get genericError => 'Something went wrong. Please try again.';

  @override
  String get splashStarting => 'Starting secure connection…';

  @override
  String get homeTitle => 'VPN';

  @override
  String get settingsTooltip => 'Settings';

  @override
  String get upgradeTooltip => 'Go Premium';

  @override
  String get connectTap => 'Tap to connect';

  @override
  String get connecting => 'Connecting…';

  @override
  String get connected => 'Connected';

  @override
  String get disconnecting => 'Disconnecting…';

  @override
  String get errorTapRetry => 'Error, tap to retry';

  @override
  String get connectButtonLabel => 'Connect';

  @override
  String get disconnectButtonLabel => 'Disconnect';

  @override
  String get selectedServer => 'Server';

  @override
  String get fastestServer => 'Fastest server';

  @override
  String get fastestServerSubtitle => 'Picks the least loaded server for you';

  @override
  String get changeServer => 'Change server';

  @override
  String connectedFor(String duration) {
    return 'Connected for $duration';
  }

  @override
  String get download => 'Download';

  @override
  String get upload => 'Upload';

  @override
  String freeSessionRemaining(String time) {
    return 'Free session: $time left';
  }

  @override
  String freeTierBanner(int minutes) {
    return 'Free plan: $minutes min sessions. Upgrade for unlimited time and all servers.';
  }

  @override
  String get freeTierBannerNoLimit => 'Free plan. Upgrade for all servers.';

  @override
  String get upgrade => 'Upgrade';

  @override
  String dataUsedToday(String used, int limit) {
    return 'Data today: $used of $limit MB';
  }

  @override
  String get offlineBanner =>
      'Can\'t reach the server. Your VPN connection is still running.';

  @override
  String get vpnPermissionDenied =>
      'VPN permission is needed to protect your connection. Allow it in the system dialog to continue.';

  @override
  String get networkErrorMessage =>
      'No internet or the server is unreachable. Check your connection and try again.';

  @override
  String get serverUnavailableMessage =>
      'This server is not available right now. Try another server.';

  @override
  String get tunnelFailedMessage =>
      'The VPN tunnel could not start. Try again or pick another server.';

  @override
  String get rateLimitedMessage => 'Too many attempts, try again shortly.';

  @override
  String get sessionEndingSoon => 'Your free session ends in 2 minutes.';

  @override
  String get pickAnotherServer => 'Pick another server';

  @override
  String get serverFullTitle => 'Server is full';

  @override
  String get serverFullBody => 'This server has no free slots right now.';

  @override
  String get useFastest => 'Use fastest server';

  @override
  String get openServerList => 'Open server list';

  @override
  String get sessionEndedTitle => 'Free session ended';

  @override
  String get sessionEndedBody =>
      'Free sessions are time-limited. Reconnect to start a new session, or go Premium for unlimited time.';

  @override
  String get reconnect => 'Reconnect';

  @override
  String get goPremium => 'Go Premium';

  @override
  String get dailyLimitTitle => 'Daily free limit reached';

  @override
  String get dailyLimitBody =>
      'You\'ve used today\'s free data. It resets tomorrow, or upgrade now for unlimited data.';

  @override
  String get serversTitle => 'Servers';

  @override
  String get premium => 'Premium';

  @override
  String get locked => 'Locked';

  @override
  String loadPercent(int load) {
    return 'Load $load%';
  }

  @override
  String get serverListEmpty => 'No servers are online right now.';

  @override
  String serverLockedLabel(String name) {
    return '$name, premium only';
  }

  @override
  String get paywallTitle => 'Go Premium';

  @override
  String get paywallHeadline => 'Unlock every server';

  @override
  String get paywallBenefitServers =>
      'All servers, including premium locations';

  @override
  String get paywallBenefitTime => 'No session time limit';

  @override
  String get paywallBenefitData => 'No daily data cap';

  @override
  String paywallDevices(int count) {
    return 'Up to $count devices';
  }

  @override
  String get subscribe => 'Subscribe';

  @override
  String get restorePurchases => 'Restore purchases';

  @override
  String get privacyPolicy => 'Privacy policy';

  @override
  String get terms => 'Terms of use';

  @override
  String get priceUnavailable => 'Not available in the store';

  @override
  String get storeUnavailable =>
      'The store is not available on this device. Make sure you are signed in to Google Play or the App Store, then try again.';

  @override
  String get storeProductsNotFound =>
      'Premium plans are not available in the store yet. Please try again later.';

  @override
  String get storeQueryFailed =>
      'Could not load plans from the store. Check your connection and try again.';

  @override
  String get plansLoadFailed => 'Could not load plans.';

  @override
  String get purchaseSuccess => 'You\'re Premium now. Thank you!';

  @override
  String get purchaseInvalid =>
      'Purchase could not be verified. You have not been charged twice; contact support if this persists.';

  @override
  String get purchaseFailed => 'The purchase did not complete.';

  @override
  String get nothingToRestore => 'No purchases found to restore.';

  @override
  String get verifyingPurchase => 'Verifying purchase…';

  @override
  String get paywallLegal =>
      'Subscriptions renew automatically until cancelled in your store account settings.';

  @override
  String get linkedDevicesTitle => 'Device limit reached';

  @override
  String linkedDevicesBody(int count) {
    return 'Your subscription is used on $count devices (the maximum). Remove one to use it here.';
  }

  @override
  String get unlink => 'Remove';

  @override
  String lastSeen(String date) {
    return 'Last seen $date';
  }

  @override
  String get lastSeenUnknown => 'Last seen: unknown';

  @override
  String get settingsTitle => 'Settings';

  @override
  String get plan => 'Plan';

  @override
  String get planFree => 'Free';

  @override
  String get planPremium => 'Premium';

  @override
  String expires(String date) {
    return 'Renews or expires $date';
  }

  @override
  String get autoRenewOn => 'Auto-renew on';

  @override
  String get autoRenewOff => 'Auto-renew off';

  @override
  String get manageSubscription => 'Manage subscription';

  @override
  String get limits => 'Limits';

  @override
  String limitSession(int minutes) {
    return 'Session: $minutes min';
  }

  @override
  String limitData(int mb) {
    return 'Daily data: $mb MB';
  }

  @override
  String limitSpeed(int mbps) {
    return 'Speed: $mbps Mbps';
  }

  @override
  String get limitNone => 'No limits';

  @override
  String linkedDevices(int count) {
    return 'Devices on this subscription: $count';
  }

  @override
  String get appearance => 'Appearance';

  @override
  String get themeDark => 'Dark';

  @override
  String get themeLight => 'Light';

  @override
  String get themeSystem => 'System';

  @override
  String get killSwitch => 'Always-on VPN & kill switch';

  @override
  String get killSwitchSubtitle =>
      'Open system VPN settings and turn on \"Always-on VPN\" and \"Block connections without VPN\".';

  @override
  String get rotateToken => 'Rotate device token';

  @override
  String get rotateTokenDone => 'Device token rotated.';

  @override
  String get deleteMyData => 'Delete my data';

  @override
  String get deleteMyDataSubtitle =>
      'Disconnects, deletes this device from our servers and resets the app.';

  @override
  String get deleteConfirmTitle => 'Delete all data?';

  @override
  String get deleteConfirmBody =>
      'This disconnects the VPN, deletes this device and its data from our servers and resets the app. A subscription stays in your store account and can be restored.';

  @override
  String get delete => 'Delete';

  @override
  String get about => 'About';

  @override
  String version(String version, String build) {
    return 'Version $version ($build)';
  }

  @override
  String deviceIdLabel(String id) {
    return 'Device ID: $id';
  }

  @override
  String get forceUpdateTitle => 'Update required';

  @override
  String get forceUpdateBody =>
      'This version is no longer supported. Please update to keep using the VPN.';

  @override
  String get update => 'Update';

  @override
  String get maintenanceTitle => 'Under maintenance';

  @override
  String get maintenanceBody =>
      'We\'re improving our service. Please try again in a little while.';

  @override
  String get bannedTitle => 'Device blocked';

  @override
  String get bannedBody =>
      'This device has been blocked from using the service.';

  @override
  String get unverifiedTitle => 'Device could not be verified';

  @override
  String get unverifiedBody =>
      'We couldn\'t verify this device. Make sure you installed the app from the official store and try again.';

  @override
  String get noConnectionTitle => 'No connection';

  @override
  String get noConnectionBody =>
      'We can\'t reach the server. Check your internet connection and try again.';

  @override
  String get errorTitle => 'Something went wrong';

  @override
  String get insecureBuild =>
      'This build is misconfigured: release builds require an HTTPS API URL.';
}
