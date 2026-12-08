import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:intl/intl.dart' as intl;

import 'app_localizations_en.dart';

// ignore_for_file: type=lint

/// Callers can lookup localized strings with an instance of AppLocalizations
/// returned by `AppLocalizations.of(context)`.
///
/// Applications need to include `AppLocalizations.delegate()` in their app's
/// `localizationDelegates` list, and the locales they support in the app's
/// `supportedLocales` list. For example:
///
/// ```dart
/// import 'l10n/app_localizations.dart';
///
/// return MaterialApp(
///   localizationsDelegates: AppLocalizations.localizationsDelegates,
///   supportedLocales: AppLocalizations.supportedLocales,
///   home: MyApplicationHome(),
/// );
/// ```
///
/// ## Update pubspec.yaml
///
/// Please make sure to update your pubspec.yaml to include the following
/// packages:
///
/// ```yaml
/// dependencies:
///   # Internationalization support.
///   flutter_localizations:
///     sdk: flutter
///   intl: any # Use the pinned version from flutter_localizations
///
///   # Rest of dependencies
/// ```
///
/// ## iOS Applications
///
/// iOS applications define key application metadata, including supported
/// locales, in an Info.plist file that is built into the application bundle.
/// To configure the locales supported by your app, you’ll need to edit this
/// file.
///
/// First, open your project’s ios/Runner.xcworkspace Xcode workspace file.
/// Then, in the Project Navigator, open the Info.plist file under the Runner
/// project’s Runner folder.
///
/// Next, select the Information Property List item, select Add Item from the
/// Editor menu, then select Localizations from the pop-up menu.
///
/// Select and expand the newly-created Localizations item then, for each
/// locale your application supports, add a new item and select the locale
/// you wish to add from the pop-up menu in the Value field. This list should
/// be consistent with the languages listed in the AppLocalizations.supportedLocales
/// property.
abstract class AppLocalizations {
  AppLocalizations(String locale)
    : localeName = intl.Intl.canonicalizedLocale(locale.toString());

  final String localeName;

  static AppLocalizations of(BuildContext context) {
    return Localizations.of<AppLocalizations>(context, AppLocalizations)!;
  }

  static const LocalizationsDelegate<AppLocalizations> delegate =
      _AppLocalizationsDelegate();

  /// A list of this localizations delegate along with the default localizations
  /// delegates.
  ///
  /// Returns a list of localizations delegates containing this delegate along with
  /// GlobalMaterialLocalizations.delegate, GlobalCupertinoLocalizations.delegate,
  /// and GlobalWidgetsLocalizations.delegate.
  ///
  /// Additional delegates can be added by appending to this list in
  /// MaterialApp. This list does not have to be used at all if a custom list
  /// of delegates is preferred or required.
  static const List<LocalizationsDelegate<dynamic>> localizationsDelegates =
      <LocalizationsDelegate<dynamic>>[
        delegate,
        GlobalMaterialLocalizations.delegate,
        GlobalCupertinoLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
      ];

  /// A list of this localizations delegate's supported locales.
  static const List<Locale> supportedLocales = <Locale>[Locale('en')];

  /// No description provided for @appTitle.
  ///
  /// In en, this message translates to:
  /// **'Zoa'**
  String get appTitle;

  /// No description provided for @retry.
  ///
  /// In en, this message translates to:
  /// **'Retry'**
  String get retry;

  /// No description provided for @cancel.
  ///
  /// In en, this message translates to:
  /// **'Cancel'**
  String get cancel;

  /// No description provided for @close.
  ///
  /// In en, this message translates to:
  /// **'Close'**
  String get close;

  /// No description provided for @ok.
  ///
  /// In en, this message translates to:
  /// **'OK'**
  String get ok;

  /// No description provided for @loading.
  ///
  /// In en, this message translates to:
  /// **'Loading…'**
  String get loading;

  /// No description provided for @requestIdLabel.
  ///
  /// In en, this message translates to:
  /// **'Request ID: {id}'**
  String requestIdLabel(String id);

  /// No description provided for @genericError.
  ///
  /// In en, this message translates to:
  /// **'Something went wrong. Please try again.'**
  String get genericError;

  /// No description provided for @splashStarting.
  ///
  /// In en, this message translates to:
  /// **'Starting secure connection…'**
  String get splashStarting;

  /// No description provided for @homeTitle.
  ///
  /// In en, this message translates to:
  /// **'VPN'**
  String get homeTitle;

  /// No description provided for @settingsTooltip.
  ///
  /// In en, this message translates to:
  /// **'Settings'**
  String get settingsTooltip;

  /// No description provided for @upgradeTooltip.
  ///
  /// In en, this message translates to:
  /// **'Go Premium'**
  String get upgradeTooltip;

  /// No description provided for @connectTap.
  ///
  /// In en, this message translates to:
  /// **'Tap to connect'**
  String get connectTap;

  /// No description provided for @connecting.
  ///
  /// In en, this message translates to:
  /// **'Connecting…'**
  String get connecting;

  /// No description provided for @connected.
  ///
  /// In en, this message translates to:
  /// **'Connected'**
  String get connected;

  /// No description provided for @disconnecting.
  ///
  /// In en, this message translates to:
  /// **'Disconnecting…'**
  String get disconnecting;

  /// No description provided for @errorTapRetry.
  ///
  /// In en, this message translates to:
  /// **'Error, tap to retry'**
  String get errorTapRetry;

  /// No description provided for @connectButtonLabel.
  ///
  /// In en, this message translates to:
  /// **'Connect'**
  String get connectButtonLabel;

  /// No description provided for @disconnectButtonLabel.
  ///
  /// In en, this message translates to:
  /// **'Disconnect'**
  String get disconnectButtonLabel;

  /// No description provided for @selectedServer.
  ///
  /// In en, this message translates to:
  /// **'Server'**
  String get selectedServer;

  /// No description provided for @fastestServer.
  ///
  /// In en, this message translates to:
  /// **'Fastest server'**
  String get fastestServer;

  /// No description provided for @fastestServerSubtitle.
  ///
  /// In en, this message translates to:
  /// **'Picks the least loaded server for you'**
  String get fastestServerSubtitle;

  /// No description provided for @changeServer.
  ///
  /// In en, this message translates to:
  /// **'Change server'**
  String get changeServer;

  /// No description provided for @connectedFor.
  ///
  /// In en, this message translates to:
  /// **'Connected for {duration}'**
  String connectedFor(String duration);

  /// No description provided for @download.
  ///
  /// In en, this message translates to:
  /// **'Download'**
  String get download;

  /// No description provided for @upload.
  ///
  /// In en, this message translates to:
  /// **'Upload'**
  String get upload;

  /// No description provided for @freeSessionRemaining.
  ///
  /// In en, this message translates to:
  /// **'Free session: {time} left'**
  String freeSessionRemaining(String time);

  /// No description provided for @freeTierBanner.
  ///
  /// In en, this message translates to:
  /// **'Free plan: {minutes} min sessions. Upgrade for unlimited time and all servers.'**
  String freeTierBanner(int minutes);

  /// No description provided for @freeTierBannerNoLimit.
  ///
  /// In en, this message translates to:
  /// **'Free plan. Upgrade for all servers.'**
  String get freeTierBannerNoLimit;

  /// No description provided for @upgrade.
  ///
  /// In en, this message translates to:
  /// **'Upgrade'**
  String get upgrade;

  /// No description provided for @dataUsedToday.
  ///
  /// In en, this message translates to:
  /// **'Data today: {used} of {limit} MB'**
  String dataUsedToday(String used, int limit);

  /// No description provided for @offlineBanner.
  ///
  /// In en, this message translates to:
  /// **'Can\'t reach the server. Your VPN connection is still running.'**
  String get offlineBanner;

  /// No description provided for @vpnPermissionDenied.
  ///
  /// In en, this message translates to:
  /// **'VPN permission is needed to protect your connection. Allow it in the system dialog to continue.'**
  String get vpnPermissionDenied;

  /// No description provided for @networkErrorMessage.
  ///
  /// In en, this message translates to:
  /// **'No internet or the server is unreachable. Check your connection and try again.'**
  String get networkErrorMessage;

  /// No description provided for @serverUnavailableMessage.
  ///
  /// In en, this message translates to:
  /// **'This server is not available right now. Try another server.'**
  String get serverUnavailableMessage;

  /// No description provided for @tunnelFailedMessage.
  ///
  /// In en, this message translates to:
  /// **'The VPN tunnel could not start. Try again or pick another server.'**
  String get tunnelFailedMessage;

  /// No description provided for @rateLimitedMessage.
  ///
  /// In en, this message translates to:
  /// **'Too many attempts, try again shortly.'**
  String get rateLimitedMessage;

  /// No description provided for @sessionEndingSoon.
  ///
  /// In en, this message translates to:
  /// **'Your free session ends in 2 minutes.'**
  String get sessionEndingSoon;

  /// No description provided for @pickAnotherServer.
  ///
  /// In en, this message translates to:
  /// **'Pick another server'**
  String get pickAnotherServer;

  /// No description provided for @serverFullTitle.
  ///
  /// In en, this message translates to:
  /// **'Server is full'**
  String get serverFullTitle;

  /// No description provided for @serverFullBody.
  ///
  /// In en, this message translates to:
  /// **'This server has no free slots right now.'**
  String get serverFullBody;

  /// No description provided for @useFastest.
  ///
  /// In en, this message translates to:
  /// **'Use fastest server'**
  String get useFastest;

  /// No description provided for @openServerList.
  ///
  /// In en, this message translates to:
  /// **'Open server list'**
  String get openServerList;

  /// No description provided for @sessionEndedTitle.
  ///
  /// In en, this message translates to:
  /// **'Free session ended'**
  String get sessionEndedTitle;

  /// No description provided for @sessionEndedBody.
  ///
  /// In en, this message translates to:
  /// **'Free sessions are time-limited. Reconnect to start a new session, or go Premium for unlimited time.'**
  String get sessionEndedBody;

  /// No description provided for @reconnect.
  ///
  /// In en, this message translates to:
  /// **'Reconnect'**
  String get reconnect;

  /// No description provided for @goPremium.
  ///
  /// In en, this message translates to:
  /// **'Go Premium'**
  String get goPremium;

  /// No description provided for @dailyLimitTitle.
  ///
  /// In en, this message translates to:
  /// **'Daily free limit reached'**
  String get dailyLimitTitle;

  /// No description provided for @dailyLimitBody.
  ///
  /// In en, this message translates to:
  /// **'You\'ve used today\'s free data. It resets tomorrow, or upgrade now for unlimited data.'**
  String get dailyLimitBody;

  /// No description provided for @serversTitle.
  ///
  /// In en, this message translates to:
  /// **'Servers'**
  String get serversTitle;

  /// No description provided for @premium.
  ///
  /// In en, this message translates to:
  /// **'Premium'**
  String get premium;

  /// No description provided for @locked.
  ///
  /// In en, this message translates to:
  /// **'Locked'**
  String get locked;

  /// No description provided for @loadPercent.
  ///
  /// In en, this message translates to:
  /// **'Load {load}%'**
  String loadPercent(int load);

  /// No description provided for @serverListEmpty.
  ///
  /// In en, this message translates to:
  /// **'No servers are online right now.'**
  String get serverListEmpty;

  /// No description provided for @serverLockedLabel.
  ///
  /// In en, this message translates to:
  /// **'{name}, premium only'**
  String serverLockedLabel(String name);

  /// No description provided for @paywallTitle.
  ///
  /// In en, this message translates to:
  /// **'Go Premium'**
  String get paywallTitle;

  /// No description provided for @paywallHeadline.
  ///
  /// In en, this message translates to:
  /// **'Unlock every server'**
  String get paywallHeadline;

  /// No description provided for @paywallBenefitServers.
  ///
  /// In en, this message translates to:
  /// **'All servers, including premium locations'**
  String get paywallBenefitServers;

  /// No description provided for @paywallBenefitTime.
  ///
  /// In en, this message translates to:
  /// **'No session time limit'**
  String get paywallBenefitTime;

  /// No description provided for @paywallBenefitData.
  ///
  /// In en, this message translates to:
  /// **'No daily data cap'**
  String get paywallBenefitData;

  /// No description provided for @paywallDevices.
  ///
  /// In en, this message translates to:
  /// **'Up to {count} devices'**
  String paywallDevices(int count);

  /// No description provided for @subscribe.
  ///
  /// In en, this message translates to:
  /// **'Subscribe'**
  String get subscribe;

  /// No description provided for @restorePurchases.
  ///
  /// In en, this message translates to:
  /// **'Restore purchases'**
  String get restorePurchases;

  /// No description provided for @privacyPolicy.
  ///
  /// In en, this message translates to:
  /// **'Privacy policy'**
  String get privacyPolicy;

  /// No description provided for @terms.
  ///
  /// In en, this message translates to:
  /// **'Terms of use'**
  String get terms;

  /// No description provided for @priceUnavailable.
  ///
  /// In en, this message translates to:
  /// **'Not available in the store'**
  String get priceUnavailable;

  /// No description provided for @storeUnavailable.
  ///
  /// In en, this message translates to:
  /// **'The store is not available on this device. Make sure you are signed in to Google Play or the App Store, then try again.'**
  String get storeUnavailable;

  /// No description provided for @storeProductsNotFound.
  ///
  /// In en, this message translates to:
  /// **'Premium plans are not available in the store yet. Please try again later.'**
  String get storeProductsNotFound;

  /// No description provided for @storeQueryFailed.
  ///
  /// In en, this message translates to:
  /// **'Could not load plans from the store. Check your connection and try again.'**
  String get storeQueryFailed;

  /// No description provided for @plansLoadFailed.
  ///
  /// In en, this message translates to:
  /// **'Could not load plans.'**
  String get plansLoadFailed;

  /// No description provided for @purchaseSuccess.
  ///
  /// In en, this message translates to:
  /// **'You\'re Premium now. Thank you!'**
  String get purchaseSuccess;

  /// No description provided for @purchaseInvalid.
  ///
  /// In en, this message translates to:
  /// **'Purchase could not be verified. You have not been charged twice; contact support if this persists.'**
  String get purchaseInvalid;

  /// No description provided for @purchaseFailed.
  ///
  /// In en, this message translates to:
  /// **'The purchase did not complete.'**
  String get purchaseFailed;

  /// No description provided for @nothingToRestore.
  ///
  /// In en, this message translates to:
  /// **'No purchases found to restore.'**
  String get nothingToRestore;

  /// No description provided for @verifyingPurchase.
  ///
  /// In en, this message translates to:
  /// **'Verifying purchase…'**
  String get verifyingPurchase;

  /// No description provided for @paywallLegal.
  ///
  /// In en, this message translates to:
  /// **'Subscriptions renew automatically until cancelled in your store account settings.'**
  String get paywallLegal;

  /// No description provided for @linkedDevicesTitle.
  ///
  /// In en, this message translates to:
  /// **'Device limit reached'**
  String get linkedDevicesTitle;

  /// No description provided for @linkedDevicesBody.
  ///
  /// In en, this message translates to:
  /// **'Your subscription is used on {count} devices (the maximum). Remove one to use it here.'**
  String linkedDevicesBody(int count);

  /// No description provided for @unlink.
  ///
  /// In en, this message translates to:
  /// **'Remove'**
  String get unlink;

  /// No description provided for @lastSeen.
  ///
  /// In en, this message translates to:
  /// **'Last seen {date}'**
  String lastSeen(String date);

  /// No description provided for @lastSeenUnknown.
  ///
  /// In en, this message translates to:
  /// **'Last seen: unknown'**
  String get lastSeenUnknown;

  /// No description provided for @settingsTitle.
  ///
  /// In en, this message translates to:
  /// **'Settings'**
  String get settingsTitle;

  /// No description provided for @plan.
  ///
  /// In en, this message translates to:
  /// **'Plan'**
  String get plan;

  /// No description provided for @planFree.
  ///
  /// In en, this message translates to:
  /// **'Free'**
  String get planFree;

  /// No description provided for @planPremium.
  ///
  /// In en, this message translates to:
  /// **'Premium'**
  String get planPremium;

  /// No description provided for @expires.
  ///
  /// In en, this message translates to:
  /// **'Renews or expires {date}'**
  String expires(String date);

  /// No description provided for @autoRenewOn.
  ///
  /// In en, this message translates to:
  /// **'Auto-renew on'**
  String get autoRenewOn;

  /// No description provided for @autoRenewOff.
  ///
  /// In en, this message translates to:
  /// **'Auto-renew off'**
  String get autoRenewOff;

  /// No description provided for @manageSubscription.
  ///
  /// In en, this message translates to:
  /// **'Manage subscription'**
  String get manageSubscription;

  /// No description provided for @limits.
  ///
  /// In en, this message translates to:
  /// **'Limits'**
  String get limits;

  /// No description provided for @limitSession.
  ///
  /// In en, this message translates to:
  /// **'Session: {minutes} min'**
  String limitSession(int minutes);

  /// No description provided for @limitData.
  ///
  /// In en, this message translates to:
  /// **'Daily data: {mb} MB'**
  String limitData(int mb);

  /// No description provided for @limitSpeed.
  ///
  /// In en, this message translates to:
  /// **'Speed: {mbps} Mbps'**
  String limitSpeed(int mbps);

  /// No description provided for @limitNone.
  ///
  /// In en, this message translates to:
  /// **'No limits'**
  String get limitNone;

  /// No description provided for @linkedDevices.
  ///
  /// In en, this message translates to:
  /// **'Devices on this subscription: {count}'**
  String linkedDevices(int count);

  /// No description provided for @appearance.
  ///
  /// In en, this message translates to:
  /// **'Appearance'**
  String get appearance;

  /// No description provided for @themeDark.
  ///
  /// In en, this message translates to:
  /// **'Dark'**
  String get themeDark;

  /// No description provided for @themeLight.
  ///
  /// In en, this message translates to:
  /// **'Light'**
  String get themeLight;

  /// No description provided for @themeSystem.
  ///
  /// In en, this message translates to:
  /// **'System'**
  String get themeSystem;

  /// No description provided for @killSwitch.
  ///
  /// In en, this message translates to:
  /// **'Always-on VPN & kill switch'**
  String get killSwitch;

  /// No description provided for @killSwitchSubtitle.
  ///
  /// In en, this message translates to:
  /// **'Open system VPN settings and turn on \"Always-on VPN\" and \"Block connections without VPN\".'**
  String get killSwitchSubtitle;

  /// No description provided for @rotateToken.
  ///
  /// In en, this message translates to:
  /// **'Rotate device token'**
  String get rotateToken;

  /// No description provided for @rotateTokenDone.
  ///
  /// In en, this message translates to:
  /// **'Device token rotated.'**
  String get rotateTokenDone;

  /// No description provided for @deleteMyData.
  ///
  /// In en, this message translates to:
  /// **'Delete my data'**
  String get deleteMyData;

  /// No description provided for @deleteMyDataSubtitle.
  ///
  /// In en, this message translates to:
  /// **'Disconnects, deletes this device from our servers and resets the app.'**
  String get deleteMyDataSubtitle;

  /// No description provided for @deleteConfirmTitle.
  ///
  /// In en, this message translates to:
  /// **'Delete all data?'**
  String get deleteConfirmTitle;

  /// No description provided for @deleteConfirmBody.
  ///
  /// In en, this message translates to:
  /// **'This disconnects the VPN, deletes this device and its data from our servers and resets the app. A subscription stays in your store account and can be restored.'**
  String get deleteConfirmBody;

  /// No description provided for @delete.
  ///
  /// In en, this message translates to:
  /// **'Delete'**
  String get delete;

  /// No description provided for @about.
  ///
  /// In en, this message translates to:
  /// **'About'**
  String get about;

  /// No description provided for @version.
  ///
  /// In en, this message translates to:
  /// **'Version {version} ({build})'**
  String version(String version, String build);

  /// No description provided for @deviceIdLabel.
  ///
  /// In en, this message translates to:
  /// **'Device ID: {id}'**
  String deviceIdLabel(String id);

  /// No description provided for @forceUpdateTitle.
  ///
  /// In en, this message translates to:
  /// **'Update required'**
  String get forceUpdateTitle;

  /// No description provided for @forceUpdateBody.
  ///
  /// In en, this message translates to:
  /// **'This version is no longer supported. Please update to keep using the VPN.'**
  String get forceUpdateBody;

  /// No description provided for @update.
  ///
  /// In en, this message translates to:
  /// **'Update'**
  String get update;

  /// No description provided for @maintenanceTitle.
  ///
  /// In en, this message translates to:
  /// **'Under maintenance'**
  String get maintenanceTitle;

  /// No description provided for @maintenanceBody.
  ///
  /// In en, this message translates to:
  /// **'We\'re improving our service. Please try again in a little while.'**
  String get maintenanceBody;

  /// No description provided for @bannedTitle.
  ///
  /// In en, this message translates to:
  /// **'Device blocked'**
  String get bannedTitle;

  /// No description provided for @bannedBody.
  ///
  /// In en, this message translates to:
  /// **'This device has been blocked from using the service.'**
  String get bannedBody;

  /// No description provided for @unverifiedTitle.
  ///
  /// In en, this message translates to:
  /// **'Device could not be verified'**
  String get unverifiedTitle;

  /// No description provided for @unverifiedBody.
  ///
  /// In en, this message translates to:
  /// **'We couldn\'t verify this device. Make sure you installed the app from the official store and try again.'**
  String get unverifiedBody;

  /// No description provided for @noConnectionTitle.
  ///
  /// In en, this message translates to:
  /// **'No connection'**
  String get noConnectionTitle;

  /// No description provided for @noConnectionBody.
  ///
  /// In en, this message translates to:
  /// **'We can\'t reach the server. Check your internet connection and try again.'**
  String get noConnectionBody;

  /// No description provided for @errorTitle.
  ///
  /// In en, this message translates to:
  /// **'Something went wrong'**
  String get errorTitle;

  /// No description provided for @insecureBuild.
  ///
  /// In en, this message translates to:
  /// **'This build is misconfigured: release builds require an HTTPS API URL.'**
  String get insecureBuild;
}

class _AppLocalizationsDelegate
    extends LocalizationsDelegate<AppLocalizations> {
  const _AppLocalizationsDelegate();

  @override
  Future<AppLocalizations> load(Locale locale) {
    return SynchronousFuture<AppLocalizations>(lookupAppLocalizations(locale));
  }

  @override
  bool isSupported(Locale locale) =>
      <String>['en'].contains(locale.languageCode);

  @override
  bool shouldReload(_AppLocalizationsDelegate old) => false;
}

AppLocalizations lookupAppLocalizations(Locale locale) {
  // Lookup logic when only language code is specified.
  switch (locale.languageCode) {
    case 'en':
      return AppLocalizationsEn();
  }

  throw FlutterError(
    'AppLocalizations.delegate failed to load unsupported locale "$locale". This is likely '
    'an issue with the localizations generation tool. Please file an issue '
    'on GitHub with a reproducible sample app and the gen-l10n configuration '
    'that was used.',
  );
}
