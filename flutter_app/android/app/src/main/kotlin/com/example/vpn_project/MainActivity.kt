package com.example.vpn_project

import android.Manifest
import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.Intent
import android.content.pm.PackageManager
import android.net.VpnService
import android.os.Build
import android.provider.Settings
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

/**
 * Hosts the `vpn_project/system` channel:
 *
 * - VPN permission (`VpnService.prepare`). wireguard_flutter_plus 1.0.9 never
 *   registers an activity-result listener, so its own permission request never
 *   completes. The app asks here first; the plugin then finds the permission
 *   already granted.
 * - POST_NOTIFICATIONS (Android 13+) for the ongoing "Connected" notification.
 * - Opening Settings → VPN (Always-on VPN / Block connections without VPN).
 */
class MainActivity : FlutterActivity() {
    private var pendingVpnResult: MethodChannel.Result? = null

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, CHANNEL)
            .setMethodCallHandler { call, result ->
                when (call.method) {
                    "isVpnPermissionGranted" -> result.success(VpnService.prepare(this) == null)
                    "requestVpnPermission" -> requestVpnPermission(result)
                    "requestNotificationPermission" -> {
                        requestNotificationPermission()
                        result.success(null)
                    }
                    "openVpnSettings" -> {
                        openVpnSettings()
                        result.success(null)
                    }
                    else -> result.notImplemented()
                }
            }
    }

    private fun requestVpnPermission(result: MethodChannel.Result) {
        val intent = try {
            VpnService.prepare(this)
        } catch (e: Exception) {
            result.error("PREPARE_FAILED", e.message, null)
            return
        }
        if (intent == null) {
            result.success(true)
            return
        }
        // A second request while the dialog is open: answer the first one.
        pendingVpnResult?.success(false)
        pendingVpnResult = result
        try {
            startActivityForResult(intent, VPN_REQUEST_CODE)
        } catch (e: ActivityNotFoundException) {
            pendingVpnResult = null
            result.error("NO_VPN_DIALOG", e.message, null)
        }
    }

    @Deprecated("Deprecated in Java")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        if (requestCode == VPN_REQUEST_CODE) {
            pendingVpnResult?.success(resultCode == Activity.RESULT_OK)
            pendingVpnResult = null
            return
        }
        super.onActivityResult(requestCode, resultCode, data)
    }

    private fun requestNotificationPermission() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU) return
        if (checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) ==
            PackageManager.PERMISSION_GRANTED
        ) return
        requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), NOTIF_REQUEST_CODE)
    }

    private fun openVpnSettings() {
        try {
            startActivity(Intent(Settings.ACTION_VPN_SETTINGS))
        } catch (e: ActivityNotFoundException) {
            startActivity(Intent(Settings.ACTION_WIRELESS_SETTINGS))
        }
    }

    companion object {
        private const val CHANNEL = "vpn_project/system"
        private const val VPN_REQUEST_CODE = 24601
        private const val NOTIF_REQUEST_CODE = 24602
    }
}
