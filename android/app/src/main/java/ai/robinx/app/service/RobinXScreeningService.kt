package ai.robinx.app.service

import ai.robinx.app.R
import ai.robinx.data.screening.ScreeningPreferences
import ai.robinx.data.local.CallEntity
import ai.robinx.data.local.CallsDao
import ai.robinx.data.local.ContactsDao
import ai.robinx.data.local.RulesDao
import ai.robinx.data.repository.SyncCoordinator
import ai.robinx.data.repository.toDomain
import ai.robinx.domain.model.ScreeningAction
import ai.robinx.domain.model.ScreeningContext
import ai.robinx.domain.screening.CallRulesEngine
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Intent
import android.telecom.Call
import android.telecom.CallScreeningService
import androidx.core.app.NotificationCompat
import dagger.hilt.android.AndroidEntryPoint
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeoutOrNull
import java.util.UUID
import javax.inject.Inject

/**
 * Android call screening.
 *
 * IMPORTANT ARCHITECTURAL NOTE — Android's CallScreeningService can only
 * *allow*, *disallow* or *silently reject* an incoming call. It cannot answer a
 * cellular call, speak to the caller, or capture call audio. AI answering is
 * therefore delivered by:
 *
 *   1. the screening decision (block / allow / reject), and
 *   2. carrier-side conditional forwarding to the RobinX cloud number, which
 *      the voice gateway answers with Gemini Live.
 *
 * When forwarding is configured, rejecting the call makes the carrier forward
 * it (busy/no-answer) to the AI number. When it is not configured we let the
 * call ring and notify the owner — we never pretend the AI answered.
 */
@AndroidEntryPoint
class RobinXScreeningService : CallScreeningService() {

    @Inject lateinit var rulesDao: RulesDao
    @Inject lateinit var contactsDao: ContactsDao
    @Inject lateinit var engine: CallRulesEngine
    @Inject lateinit var callsDao: CallsDao
    @Inject lateinit var preferences: ScreeningPreferences
    @Inject lateinit var sync: SyncCoordinator

    override fun onScreenCall(details: Call.Details) {
        val number = details.handle?.schemeSpecificPart?.trim()
        if (number.isNullOrBlank()) {
            respondToCall(details, CallResponse.Builder().build())
            return
        }

        // Hard 3.5s budget: the platform expects a decision well inside 5s and
        // everything here is local Room data.
        val outcome = runBlocking {
            withTimeoutOrNull(3_500) { decide(number) }
        }

        if (outcome == null) {
            // Timed out: let the phone ring rather than dropping the call.
            respondToCall(details, CallResponse.Builder().build())
            return
        }

        val (decision, forwardingReady) = outcome
        val response = CallResponse.Builder().apply {
            when (decision.action) {
                ScreeningAction.BLOCK -> {
                    setDisallowCall(true)
                    setRejectCall(true)
                    setSkipCallLog(false)
                }
                ScreeningAction.SCREEN_WITH_AI,
                ScreeningAction.FORWARD_TO_CLOUD,
                ScreeningAction.CARRIER_FORWARDING_REQUIRED -> {
                    if (forwardingReady) {
                        // Reject so the carrier forwards to the AI number.
                        setDisallowCall(true)
                        setRejectCall(true)
                    } else {
                        setDisallowCall(false)
                        setSkipCallLog(false)
                    }
                }
                ScreeningAction.RING -> setDisallowCall(false)
            }
            setSkipNotification(false)
        }.build()

        respondToCall(details, response)

        runCatching {
            runBlocking { record(number, decision.action.name, decision.reason) }
        }
        if (!forwardingReady && decision.answerWithAi) {
            notifyOwner(
                title = "Unknown caller while AI forwarding is off",
                body = "Forwarding to your RobinX number is not configured, so the call rang normally. " +
                    "Set up call forwarding to let RobinX AI answer.",
            )
        } else if (decision.action == ScreeningAction.BLOCK) {
            synchronize()
        }
    }

    private suspend fun decide(number: String): Pair<ai.robinx.domain.model.ScreeningDecision, Boolean> {
        val contact = contactsDao.find(number)
        val rules = rulesDao.activeRules().map { it.toDomain() }
        val context = ScreeningContext(
            number = number,
            isContact = contact != null,
            isVip = contact?.isVip == true,
            isBlocked = contact?.isBlocked == true,
            localHour = java.time.LocalTime.now().hour,
            weekday = java.time.LocalDate.now().dayOfWeek.name.take(3),
            carrierForwardingSupported = preferences.forwardingConfigured(),
        )
        val decision = engine.evaluate(rules, context)
        return decision to preferences.forwardingConfigured()
    }

    private suspend fun record(number: String, action: String, reason: String) {
        callsDao.upsert(
            CallEntity(
                id = "local-${UUID.randomUUID()}",
                direction = "inbound",
                fromNumber = number,
                toNumber = "",
                callerName = null,
                status = if (action == "BLOCK") "blocked" else "screened_locally",
                screeningDecision = action,
                provider = "android_local",
                startedAt = java.time.Instant.now().toString(),
                endedAt = null,
                durationSeconds = 0,
                aiSeconds = 0,
                language = null,
                intent = null,
                summary = reason,
                importantPoints = "",
                urgency = "normal",
                requiresCallback = false,
                confidence = 1.0,
                summarySource = "on_device_rules",
                takeoverState = "none",
                spamScore = 0.0,
                recordingUrl = null,
                cachedAt = System.currentTimeMillis(),
            )
        )
    }

    private fun notifyOwner(title: String, body: String) {
        val manager = getSystemService(NotificationManager::class.java) ?: return
        val intent = packageManager.getLaunchIntentForPackage(packageName)
        val pending = intent?.let {
            PendingIntent.getActivity(this, 0, it, PendingIntent.FLAG_IMMUTABLE)
        }
        val notification = NotificationCompat.Builder(this, ai.robinx.app.RobinXApplication.CHANNEL_CALLS)
            .setSmallIcon(R.drawable.ic_robinx_notification)
            .setContentTitle(title)
            .setContentText(body)
            .setStyle(NotificationCompat.BigTextStyle().bigText(body))
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setAutoCancel(true)
            .apply { pending?.let { setContentIntent(it) } }
            .build()
        manager.notify(title.hashCode(), notification)
    }

    private fun synchronize() = sync.syncNow()
}
