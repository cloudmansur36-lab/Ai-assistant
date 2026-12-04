package ai.robinx.data.sync

import android.content.Context
import androidx.hilt.work.HiltWorker
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import ai.robinx.data.repository.CallsRepository
import ai.robinx.data.repository.ContentRepository
import ai.robinx.data.repository.RulesRepository
import ai.robinx.data.repository.SessionStore
import ai.robinx.data.repository.SyncCoordinator
import dagger.assisted.Assisted
import dagger.assisted.AssistedInject
import java.util.concurrent.TimeUnit

/**
 * Refreshes rules, contacts, calls and notifications into Room. The app never
 * blocks a screen on the network: screens read Room, this worker fills it.
 */
@HiltWorker
class SyncWorker @AssistedInject constructor(
    @Assisted context: Context,
    @Assisted params: WorkerParameters,
    private val rulesRepository: RulesRepository,
    private val callsRepository: CallsRepository,
    private val contentRepository: ContentRepository,
    private val session: SessionStore,
) : CoroutineWorker(context, params) {

    override suspend fun doWork(): Result {
        session.load()
        var failures = 0

        suspend fun step(block: suspend () -> Unit) {
            runCatching { block() }.onFailure { failures++ }
        }

        step { rulesRepository.refresh() }
        step { callsRepository.refresh() }
        step { contentRepository.refreshNotifications() }

        return if (failures == 0) Result.success() else Result.retry()
    }

    companion object {
        const val PERIODIC_NAME = "robinx-periodic-sync"
        const val ONESHOT_NAME = "robinx-sync-now"
    }
}

class WorkManagerSync(private val context: Context) : SyncCoordinator {

    override fun syncNow() {
        val request = OneTimeWorkRequestBuilder<SyncWorker>()
            .setConstraints(
                Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()
            )
            .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 30, TimeUnit.SECONDS)
            .build()
        WorkManager.getInstance(context)
            .enqueueUniqueWork(SyncWorker.ONESHOT_NAME, ExistingWorkPolicy.REPLACE, request)
    }

    fun schedulePeriodic() {
        val request = PeriodicWorkRequestBuilder<SyncWorker>(15, TimeUnit.MINUTES)
            .setConstraints(
                Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()
            )
            .build()
        WorkManager.getInstance(context).enqueueUniquePeriodicWork(
            SyncWorker.PERIODIC_NAME,
            ExistingPeriodicWorkPolicy.KEEP,
            request,
        )
    }
}
