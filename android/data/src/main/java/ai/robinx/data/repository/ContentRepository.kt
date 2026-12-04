package ai.robinx.data.repository

import ai.robinx.data.local.NotificationEntity
import ai.robinx.data.remote.AnalyticsDto
import ai.robinx.data.remote.KnowledgeDto
import ai.robinx.data.remote.PlanDto
import ai.robinx.data.remote.PublicConfigDto
import ai.robinx.data.remote.RobinXApi
import ai.robinx.data.remote.SubscriptionDto
import ai.robinx.data.remote.UsageDto
import ai.robinx.data.remote.CapabilitiesDto
import ai.robinx.domain.model.AppNotification
import ai.robinx.domain.model.KnowledgeEntry
import ai.robinx.domain.model.PlanInfo
import ai.robinx.domain.model.UsageSummary
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map

class ContentRepository(
    private val api: RobinXApi,
    private val notificationsDao: ai.robinx.data.local.NotificationsDao,
) {
    val notifications: Flow<List<AppNotification>> =
        notificationsDao.observeAll().map { rows ->
            rows.map {
                AppNotification(
                    id = it.id,
                    kind = it.kind,
                    title = it.title,
                    body = it.body,
                    callId = it.callId,
                    read = it.read,
                    createdAt = it.createdAt,
                )
            }
        }

    val unreadCount: Flow<Int> = notificationsDao.unreadCount()

    suspend fun refreshNotifications() {
        val remote = api.notifications()
        notificationsDao.upsertAll(
            remote.map {
                NotificationEntity(
                    id = it.id,
                    kind = it.kind,
                    title = it.title,
                    body = it.body,
                    callId = it.callId,
                    read = it.read,
                    createdAt = it.createdAt,
                )
            }
        )
    }

    suspend fun markAllRead() {
        notificationsDao.markAllRead()
    }

    suspend fun plans(): List<PlanInfo> = api.plans().map {
        PlanInfo(it.id, it.name, it.pricePaise, it.aiMinutes, it.maxRules, it.features)
    }

    suspend fun usage(): UsageSummary {
        val usage: UsageDto = api.usage()
        return UsageSummary(
            plan = usage.plan,
            aiMinutesUsed = usage.aiMinutesUsed,
            aiMinutesIncluded = usage.aiMinutesIncluded,
            remainingMinutes = usage.remainingMinutes,
            telecomMinutesUsed = usage.telecomMinutesUsed,
            estimatedCostPaise = usage.estimatedCostPaise,
            quotaState = usage.quotaState,
        )
    }

    suspend fun subscription(): SubscriptionDto = api.subscription()

    suspend fun analytics(days: Int = 30): AnalyticsDto = api.analytics(days)

    suspend fun capabilities(): CapabilitiesDto = api.capabilities()

    suspend fun publicConfig(): PublicConfigDto = api.publicConfig()

    suspend fun knowledge(): List<KnowledgeEntry> = api.knowledge().map {
        KnowledgeEntry(it.id, it.title, it.content, it.category, it.approvedForAi)
    }

    suspend fun addKnowledge(title: String, content: String, category: String, approved: Boolean) {
        api.createKnowledge(
            KnowledgeDto(
                title = title,
                content = content,
                category = category,
                approvedForAi = approved,
            )
        )
    }

    suspend fun deleteKnowledge(id: String) = api.deleteKnowledge(id)

    suspend fun markNotificationRead(id: String) = api.markRead(id)
}

class DeviceRepository(private val api: RobinXApi) {
    suspend fun registerDevice(
        name: String,
        manufacturer: String?,
        model: String?,
        androidVersion: Int?,
        appVersion: String?,
        fcmToken: String?,
    ): Result<String> = runCatching {
        api.registerDevice(
            ai.robinx.data.remote.DeviceDto(
                name = name,
                manufacturer = manufacturer,
                model = model,
                androidVersion = androidVersion,
                appVersion = appVersion,
                fcmToken = fcmToken,
            )
        ).id
    }
}

class PlanCatalog(private val content: ContentRepository) {
    suspend fun load(): List<PlanInfo> = runCatching { content.plans() }.getOrDefault(emptyList())
}
