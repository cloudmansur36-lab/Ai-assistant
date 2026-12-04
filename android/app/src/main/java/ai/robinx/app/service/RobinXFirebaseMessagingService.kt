package ai.robinx.app.service

import ai.robinx.app.BuildConfig
import ai.robinx.app.R
import ai.robinx.app.RobinXApplication
import ai.robinx.data.repository.DeviceRepository
import ai.robinx.data.repository.SessionStore
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Intent
import android.os.Build
import androidx.core.app.NotificationCompat
import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage
import dagger.hilt.android.AndroidEntryPoint
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import javax.inject.Inject

/**
 * Delivers call-summary and take-over notifications. If Firebase is not
 * configured the app simply relies on its in-app inbox (Room) — no fake pushes.
 */
@AndroidEntryPoint
class RobinXFirebaseMessagingService : FirebaseMessagingService() {

    @Inject lateinit var deviceRepository: DeviceRepository
    @Inject lateinit var session: SessionStore

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    override fun onNewToken(token: String) {
        getSharedPreferences("robinx_fcm", MODE_PRIVATE).edit().putString("fcm_token", token).apply()
        scope.launch {
            session.load()
            deviceRepository.registerDevice(
                name = "${Build.MANUFACTURER} ${Build.MODEL}",
                manufacturer = Build.MANUFACTURER,
                model = Build.MODEL,
                androidVersion = Build.VERSION.SDK_INT,
                appVersion = BuildConfig.VERSION_NAME,
                fcmToken = token,
            )
        }
    }

    override fun onMessageReceived(message: RemoteMessage) {
        val title = message.notification?.title ?: message.data["title"] ?: "RobinX AI"
        val body = message.notification?.body ?: message.data["body"] ?: return
        val callId = message.data["call_id"]

        val launch = packageManager.getLaunchIntentForPackage(packageName)?.apply {
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP
            callId?.let { putExtra("call_id", it) }
        }
        val pending = launch?.let {
            PendingIntent.getActivity(this, 0, it, PendingIntent.FLAG_IMMUTABLE)
        }

        val notification = NotificationCompat.Builder(this, RobinXApplication.CHANNEL_CALLS)
            .setSmallIcon(R.drawable.ic_robinx_notification)
            .setContentTitle(title)
            .setContentText(body)
            .setStyle(NotificationCompat.BigTextStyle().bigText(body))
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setAutoCancel(true)
            .apply { pending?.let { setContentIntent(it) } }
            .build()

        getSystemService(NotificationManager::class.java)
            ?.notify((callId ?: title).hashCode(), notification)
    }
}
