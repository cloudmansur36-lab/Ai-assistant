package ai.robinx.app

import ai.robinx.app.service.RobinXFirebaseMessagingService
import ai.robinx.data.repository.SessionStore
import ai.robinx.data.sync.WorkManagerSync
import android.app.Application
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.os.Build
import androidx.hilt.work.HiltWorkerFactory
import androidx.work.Configuration
import dagger.hilt.android.HiltAndroidApp
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import javax.inject.Inject

@HiltAndroidApp
class RobinXApplication : Application(), Configuration.Provider {

    @Inject lateinit var workerFactory: HiltWorkerFactory
    @Inject lateinit var session: SessionStore

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    override val workManagerConfiguration: Configuration
        get() = Configuration.Builder()
            .setWorkerFactory(workerFactory)
            .setMinimumLoggingLevel(if (BuildConfig.DEBUG) android.util.Log.DEBUG else android.util.Log.INFO)
            .build()

    override fun onCreate() {
        super.onCreate()
        createChannels(this)
        scope.launch {
            session.load()
            WorkManagerSync(this@RobinXApplication).schedulePeriodic()
        }
    }

    companion object {
        const val CHANNEL_CALLS = "robinx_calls"
        const val CHANNEL_SYSTEM = "robinx_system"

        fun createChannels(context: Context) {
            if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
            val manager = context.getSystemService(NotificationManager::class.java) ?: return
            manager.createNotificationChannel(
                NotificationChannel(
                    CHANNEL_CALLS,
                    "Handled calls",
                    NotificationManager.IMPORTANCE_HIGH,
                ).apply {
                    description = "AI receptionist call summaries and take-over alerts"
                }
            )
            manager.createNotificationChannel(
                NotificationChannel(
                    CHANNEL_SYSTEM,
                    "RobinX AI",
                    NotificationManager.IMPORTANCE_DEFAULT,
                ).apply { description = "Screening status and account notices" }
            )
        }

        fun instance(context: Context): RobinXApplication = context.applicationContext as RobinXApplication
    }
}

/** FCM token is re-uploaded whenever it rotates. */
class FcmTokenSync {
    companion object {
        const val PREF = "robinx_fcm"
        const val KEY = "token"
    }
}

internal val unusedServiceRef: Class<RobinXFirebaseMessagingService> = RobinXFirebaseMessagingService::class.java
