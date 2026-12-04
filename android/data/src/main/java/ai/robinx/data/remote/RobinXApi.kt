package ai.robinx.data.remote

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.PATCH
import retrofit2.http.POST
import retrofit2.http.Path
import retrofit2.http.Query

/** Retrofit surface for the RobinX AI backend (see docs/API.md). */
interface RobinXApi {

    @POST("api/v1/auth/login")
    suspend fun login(@Body body: LoginRequest): TokenPairDto

    @POST("api/v1/auth/register")
    suspend fun register(@Body body: RegisterRequest): TokenPairDto

    @POST("api/v1/auth/refresh")
    suspend fun refresh(@Body body: RefreshRequest): TokenPairDto

    @GET("api/v1/users/me")
    suspend fun me(): UserDto

    @PATCH("api/v1/users/me")
    suspend fun updateMe(@Body body: Map<String, String>): UserDto

    @GET("api/v1/rules")
    suspend fun rules(): List<RuleDto>

    @POST("api/v1/rules")
    suspend fun createRule(@Body body: RuleDto): RuleDto

    @PATCH("api/v1/rules/{id}")
    suspend fun updateRule(@Path("id") id: String, @Body body: RuleDto): RuleDto

    @DELETE("api/v1/rules/{id}")
    suspend fun deleteRule(@Path("id") id: String)

    @POST("api/v1/screening/decision")
    suspend fun screeningDecision(@Body body: ScreeningRequestDto): ScreeningResponseDto

    @GET("api/v1/screening/cache")
    suspend fun screeningCache(): ScreeningCacheDto

    @GET("api/v1/contacts")
    suspend fun contacts(): List<ContactDto>

    @POST("api/v1/contacts")
    suspend fun createContact(@Body body: ContactDto): ContactDto

    @GET("api/v1/calls")
    suspend fun calls(
        @Query("page") page: Int = 1,
        @Query("page_size") pageSize: Int = 50,
        @Query("search") search: String? = null,
    ): PageDto<CallDto>

    @GET("api/v1/calls/{id}")
    suspend fun call(@Path("id") id: String): CallDto

    @GET("api/v1/calls/{id}/transcript")
    suspend fun transcript(@Path("id") id: String): List<TranscriptDto>

    @DELETE("api/v1/calls/{id}")
    suspend fun deleteCall(@Path("id") id: String)

    @POST("api/v1/calls/{id}/summary")
    suspend fun summarize(@Path("id") id: String): SummaryDto

    @POST("api/v1/calls/{id}/takeover")
    suspend fun takeover(
        @Path("id") id: String,
        @Query("agent_number") agentNumber: String? = null,
    ): TakeoverDto

    @GET("api/v1/notifications")
    suspend fun notifications(): List<NotificationDto>

    @POST("api/v1/notifications/{id}/read")
    suspend fun markRead(@Path("id") id: String)

    @GET("api/v1/billing/plans")
    suspend fun plans(): List<PlanDto>

    @GET("api/v1/billing/usage")
    suspend fun usage(): UsageDto

    @GET("api/v1/billing/subscription")
    suspend fun subscription(): SubscriptionDto

    @GET("api/v1/telephony/capabilities")
    suspend fun capabilities(): CapabilitiesDto

    @GET("api/v1/analytics/overview")
    suspend fun analytics(@Query("days") days: Int = 30): AnalyticsDto

    @GET("api/v1/knowledge")
    suspend fun knowledge(): List<KnowledgeDto>

    @POST("api/v1/knowledge")
    suspend fun createKnowledge(@Body body: KnowledgeDto): Map<String, String>

    @DELETE("api/v1/knowledge/{id}")
    suspend fun deleteKnowledge(@Path("id") id: String)

    @GET("api/v1/config/public")
    suspend fun publicConfig(): PublicConfigDto

    @POST("api/v1/devices")
    suspend fun registerDevice(@Body body: DeviceDto): DeviceResponseDto

    @POST("api/v1/privacy/delete")
    suspend fun deleteAccount(@Query("confirm") confirm: Boolean = true)

    @POST("api/v1/auth/logout")
    suspend fun logout(@Body body: RefreshRequest)
}

// ---- DTOs -----------------------------------------------------------------
@Serializable data class LoginRequest(val email: String, val password: String, @SerialName("device_name") val deviceName: String? = null)
@Serializable data class RegisterRequest(val email: String, val password: String, @SerialName("display_name") val displayName: String, val phone: String? = null)
@Serializable data class RefreshRequest(@SerialName("refresh_token") val refreshToken: String)
@Serializable data class TokenPairDto(
    @SerialName("access_token") val accessToken: String,
    @SerialName("refresh_token") val refreshToken: String,
    @SerialName("expires_in") val expiresIn: Int = 1800,
)

@Serializable data class UserDto(
    val id: String,
    val email: String,
    @SerialName("display_name") val displayName: String = "",
    @SerialName("phone_e164") val phone: String? = null,
    val plan: String = "free",
    val role: String = "owner",
    val locale: String = "en-IN",
    @SerialName("preferred_languages") val preferredLanguages: List<String> = listOf("en"),
    val timezone: String = "Asia/Kolkata",
    @SerialName("agent_name") val agentName: String = "RobinX AI",
    @SerialName("agent_voice") val agentVoice: String = "Aoede",
    @SerialName("recording_enabled") val recordingEnabled: Boolean = false,
    @SerialName("retention_days") val retentionDays: Int = 180,
    val onboarded: Boolean = false,
)

@Serializable data class RuleDto(
    val id: String = "",
    val name: String,
    val mode: String,
    val enabled: Boolean = true,
    val priority: Int = 100,
    @SerialName("applies_to") val appliesTo: String = "unknown",
    @SerialName("phone_e164") val phoneNumber: String? = null,
    @SerialName("vip_bypass") val vipBypass: Boolean = true,
    @SerialName("blocklist_bypass") val blocklistBypass: Boolean = false,
    val schedule: Map<String, String> = emptyMap(),
    val languages: List<String> = listOf("en", "hi"),
)

@Serializable data class ContactDto(
    val id: String = "",
    val name: String,
    @SerialName("phone_e164") val phone: String,
    val company: String? = null,
    val tags: List<String> = emptyList(),
    @SerialName("is_vip") val isVip: Boolean = false,
    @SerialName("is_blocked") val isBlocked: Boolean = false,
    val notes: String? = null,
)

@Serializable data class ScreeningRequestDto(
    val number: String,
    val direction: String = "inbound",
    @SerialName("is_contact") val isContact: Boolean = false,
    @SerialName("is_vip") val isVip: Boolean = false,
    @SerialName("is_blocked") val isBlocked: Boolean = false,
    @SerialName("local_hour") val localHour: Int? = null,
    val weekday: String? = null,
    @SerialName("carrier_forwarding_supported") val carrierForwardingSupported: Boolean = true,
)

@Serializable data class ScreeningResponseDto(
    val decision: String,
    val reason: String,
    @SerialName("rule_id") val ruleId: String? = null,
    @SerialName("rule_name") val ruleName: String? = null,
    @SerialName("answer_with_ai") val answerWithAi: Boolean = false,
    @SerialName("route_to_cloud") val routeToCloud: Boolean = false,
    val block: Boolean = false,
    @SerialName("requires_carrier_action") val requiresCarrierAction: Boolean = false,
    @SerialName("latency_budget_ms") val latencyBudgetMs: Int = 4500,
    @SerialName("cache_ttl_seconds") val cacheTtlSeconds: Int = 300,
)

@Serializable data class ScreeningCacheDto(
    val rules: List<ScreeningRuleDto> = emptyList(),
    @SerialName("vip_numbers") val vipNumbers: List<String> = emptyList(),
    @SerialName("blocked_numbers") val blockedNumbers: List<String> = emptyList(),
    @SerialName("ttl_seconds") val ttlSeconds: Int = 300,
)

@Serializable data class ScreeningRuleDto(
    val id: String,
    val name: String,
    val mode: String,
    val priority: Int = 100,
    @SerialName("applies_to") val appliesTo: String = "unknown",
    @SerialName("phone_e164") val phoneNumber: String? = null,
    @SerialName("vip_bypass") val vipBypass: Boolean = true,
    @SerialName("blocklist_bypass") val blocklistBypass: Boolean = false,
    val schedule: Map<String, String> = emptyMap(),
)

@Serializable data class CallDto(
    val id: String,
    val direction: String = "inbound",
    @SerialName("from_e164") val fromNumber: String = "",
    @SerialName("to_e164") val toNumber: String = "",
    @SerialName("caller_name") val callerName: String? = null,
    val status: String = "",
    @SerialName("screening_decision") val screeningDecision: String? = null,
    val provider: String = "sandbox",
    @SerialName("started_at") val startedAt: String? = null,
    @SerialName("ended_at") val endedAt: String? = null,
    @SerialName("duration_seconds") val durationSeconds: Int = 0,
    @SerialName("ai_seconds") val aiSeconds: Int = 0,
    val language: String? = null,
    val intent: String? = null,
    val summary: String? = null,
    @SerialName("important_points") val importantPoints: List<String> = emptyList(),
    val urgency: String? = null,
    @SerialName("requires_callback") val requiresCallback: Boolean = false,
    val confidence: Double = 0.0,
    @SerialName("summary_source") val summarySource: String? = null,
    @SerialName("takeover_state") val takeoverState: String = "none",
    @SerialName("spam_score") val spamScore: Double = 0.0,
    @SerialName("recording_url") val recordingUrl: String? = null,
)

@Serializable data class AnalyticsDto(
    @SerialName("window_days") val windowDays: Int = 30,
    @SerialName("total_calls") val totalCalls: Int = 0,
    @SerialName("handled_by_ai") val handledByAi: Int = 0,
    val completed: Int = 0,
    val urgent: Int = 0,
    @SerialName("callbacks_required") val callbacksRequired: Int = 0,
    @SerialName("talk_minutes") val talkMinutes: Double = 0.0,
    @SerialName("ai_minutes") val aiMinutes: Double = 0.0,
    @SerialName("unread_notifications") val unreadNotifications: Int = 0,
    @SerialName("by_intent") val byIntent: Map<String, Int> = emptyMap(),
    @SerialName("by_language") val byLanguage: Map<String, Int> = emptyMap(),
    @SerialName("by_day") val byDay: Map<String, Int> = emptyMap(),
)

@Serializable data class PageDto<T>(val items: List<T> = emptyList(), val total: Int = 0, val page: Int = 1)
@Serializable data class TranscriptDto(
    val seq: Int,
    val speaker: String,
    val text: String = "",
    val language: String? = null,
    @SerialName("start_ms") val startMs: Int = 0,
    @SerialName("end_ms") val endMs: Int = 0,
)
@Serializable data class SummaryDto(
    @SerialName("call_id") val callId: String,
    val summary: String,
    val intent: String = "other",
    val urgency: String = "normal",
    @SerialName("requires_callback") val requiresCallback: Boolean = false,
    @SerialName("important_points") val importantPoints: List<String> = emptyList(),
    val extracted: Map<String, String> = emptyMap(),
    val confidence: Double = 0.0,
    val source: String = "heuristic",
    val language: String? = null,
)
@Serializable data class TakeoverDto(
    @SerialName("call_id") val callId: String,
    @SerialName("takeover_state") val takeoverState: String,
    val supported: Boolean,
    val method: String? = null,
    val message: String = "",
)
@Serializable data class NotificationDto(
    val id: String,
    val kind: String = "call_summary",
    val title: String,
    val body: String = "",
    @SerialName("call_id") val callId: String? = null,
    val read: Boolean = false,
    @SerialName("created_at") val createdAt: String = "",
)
@Serializable data class PlanDto(
    val id: String,
    val name: String,
    @SerialName("price_paise") val pricePaise: Int = 0,
    @SerialName("ai_minutes") val aiMinutes: Int = 0,
    @SerialName("max_rules") val maxRules: Int = 0,
    val features: List<String> = emptyList(),
)
@Serializable data class UsageDto(
    val plan: String = "free",
    @SerialName("ai_minutes_used") val aiMinutesUsed: Double = 0.0,
    @SerialName("ai_minutes_included") val aiMinutesIncluded: Int = 0,
    @SerialName("remaining_minutes") val remainingMinutes: Double = 0.0,
    @SerialName("telecom_minutes_used") val telecomMinutesUsed: Double = 0.0,
    @SerialName("estimated_cost_paise") val estimatedCostPaise: Int = 0,
    @SerialName("quota_state") val quotaState: String = "ok",
)
@Serializable data class SubscriptionDto(
    val plan: String = "free",
    val status: String = "active",
    @SerialName("ai_minutes_included") val aiMinutesIncluded: Int = 0,
    @SerialName("cancel_at_period_end") val cancelAtPeriodEnd: Boolean = false,
)
@Serializable data class CapabilitiesDto(
    val provider: String,
    val capabilities: CapabilitiesBodyDto = CapabilitiesBodyDto(),
)
@Serializable data class CapabilitiesBodyDto(
    @SerialName("inbound_pstn") val inboundPstn: Boolean = false,
    @SerialName("bidirectional_media_stream") val mediaStream: Boolean = false,
    val transfer: Boolean = false,
    @SerialName("conditional_forwarding") val conditionalForwarding: Boolean = false,
    @SerialName("indian_numbers") val indianNumbers: Boolean = false,
    val notes: List<String> = emptyList(),
)
@Serializable data class KnowledgeDto(
    val id: String = "",
    val title: String,
    val content: String = "",
    val category: String = "general",
    @SerialName("approved_for_ai") val approvedForAi: Boolean = false,
)
@Serializable data class PublicConfigDto(
    @SerialName("app_name") val appName: String = "RobinX AI",
    val tagline: String = "",
    @SerialName("agent_name") val agentName: String = "RobinX AI",
    val greeting: String = "",
    @SerialName("default_voice") val defaultVoice: String = "Aoede",
    @SerialName("telephony_provider") val telephonyProvider: String = "sandbox",
    @SerialName("ai_enabled") val aiEnabled: Boolean = false,
    @SerialName("ai_provider") val aiProvider: String = "none",
    @SerialName("live_voice_enabled") val liveVoiceEnabled: Boolean = false,
    @SerialName("screening_latency_budget_ms") val screeningLatencyBudgetMs: Int = 4500,
)
@Serializable data class DeviceDto(
    val name: String,
    val platform: String = "android",
    val manufacturer: String? = null,
    val model: String? = null,
    @SerialName("android_version") val androidVersion: Int? = null,
    @SerialName("app_version") val appVersion: String? = null,
    @SerialName("fcm_token") val fcmToken: String? = null,
)
@Serializable data class DeviceResponseDto(val id: String)
