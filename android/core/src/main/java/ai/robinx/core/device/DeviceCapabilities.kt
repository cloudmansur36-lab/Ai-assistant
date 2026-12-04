package ai.robinx.core.device

import android.Manifest
import android.app.role.RoleManager
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.content.ContextCompat

/**
 * Feature gating.
 *
 * Every advanced feature is checked against the device, the Android version and
 * the roles actually granted. Nothing is enabled by assumption, and the UI shows
 * exactly which requirement is missing.
 */
data class CapabilityReport(
    val androidVersion: Int,
    val manufacturer: String,
    val model: String,
    val canScreenCalls: Boolean,
    val hasScreeningRole: Boolean,
    val hasDialerRole: Boolean,
    val canReadCallLog: Boolean,
    val notificationsGranted: Boolean,
    val telephonySupported: Boolean,
    val blockingScreenSupported: Boolean,
    val blockers: List<String>,
) {
    val readyForAiScreening: Boolean
        get() = canScreenCalls && hasScreeningRole && notificationsGranted && telephonySupported
}

object DeviceCapabilities {

    /** CallScreeningService with role-based granting requires Android 10 (API 29). */
    const val MIN_SCREENING_SDK = Build.VERSION_CODES.Q

    fun inspect(context: Context): CapabilityReport {
        val roleManager = context.getSystemService(RoleManager::class.java)
        val sdk = Build.VERSION.SDK_INT
        val pm = context.packageManager

        val hasTelephony = pm.hasSystemFeature(PackageManager.FEATURE_TELEPHONY)
        val screeningRole = roleManager?.isRoleAvailable(RoleManager.ROLE_CALL_SCREENING) == true &&
            roleManager.isRoleHeld(RoleManager.ROLE_CALL_SCREENING)
        val dialerRole = roleManager?.isRoleAvailable(RoleManager.ROLE_DIALER) == true &&
            roleManager.isRoleHeld(RoleManager.ROLE_DIALER)
        val callLog = ContextCompat.checkSelfPermission(
            context, Manifest.permission.READ_CALL_LOG
        ) == PackageManager.PERMISSION_GRANTED
        val notifications = sdk < Build.VERSION_CODES.TIRAMISU || ContextCompat.checkSelfPermission(
            context, Manifest.permission.POST_NOTIFICATIONS
        ) == PackageManager.PERMISSION_GRANTED

        val blockers = buildList {
            if (sdk < MIN_SCREENING_SDK) {
                add("Call screening needs Android 10 (API 29) or newer. This device is API $sdk.")
            }
            if (!hasTelephony) add("This device has no telephony radio, so cellular calls cannot be screened.")
            if (!screeningRole) add("Grant the Call Screening role to RobinX AI in system settings.")
            if (!notifications) add("Allow notifications so call summaries and alerts can be delivered.")
        }

        return CapabilityReport(
            androidVersion = sdk,
            manufacturer = Build.MANUFACTURER ?: "unknown",
            model = Build.MODEL ?: "unknown",
            canScreenCalls = sdk >= MIN_SCREENING_SDK,
            hasScreeningRole = screeningRole,
            hasDialerRole = dialerRole,
            canReadCallLog = callLog,
            notificationsGranted = notifications,
            telephonySupported = hasTelephony,
            // Blocking/silent-reject behaviour varies by OEM; we surface that
            // rather than promising it everywhere.
            blockingScreenSupported = sdk >= Build.VERSION_CODES.Q,
            blockers = blockers,
        )
    }

    /** OEMs known to restrict call-screening or background behaviour. */
    fun oemCaveats(manufacturer: String): List<String> {
        val normalised = manufacturer.lowercase()
        return when {
            normalised.contains("xiaomi") || normalised.contains("redmi") || normalised.contains("poco") ->
                listOf(
                    "MIUI/HyperOS may kill background services: enable Autostart and disable battery optimisation for RobinX AI.",
                )
            normalised.contains("oppo") || normalised.contains("realme") || normalised.contains("oneplus") ->
                listOf("ColorOS/OxygenOS: allow auto-launch and lock the app in recent apps for reliable screening.")
            normalised.contains("vivo") || normalised.contains("iqoo") ->
                listOf("FuntouchOS: enable high background power usage for RobinX AI.")
            normalised.contains("samsung") ->
                listOf("One UI: exclude RobinX AI from 'Put unused apps to sleep' and allow background activity.")
            else -> emptyList()
        }
    }
}
