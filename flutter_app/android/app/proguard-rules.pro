# WireGuard (GoBackend uses JNI; keep the backend and config model intact).
-keep class com.wireguard.android.backend.** { *; }
-keep class com.wireguard.config.** { *; }
-keep class com.wireguard.crypto.** { *; }
-dontwarn com.wireguard.**

# wireguard_flutter_plus plugin (Klaxon uses Kotlin reflection).
-keep class orban.group.wireguard_flutter.** { *; }
-keep class com.beust.klaxon.** { *; }
-dontwarn com.beust.klaxon.**
-keep class kotlin.Metadata { *; }
-dontwarn kotlin.reflect.jvm.internal.**

# Play Billing ships its own consumer rules; nothing extra needed.

# Strip verbose/debug/info logging in release. wireguard_flutter_plus logs
# the full wg-quick config (including the private key) with Log.i; this
# removes those calls from the release binary.
-assumenosideeffects class android.util.Log {
    public static int v(...);
    public static int d(...);
    public static int i(...);
}
