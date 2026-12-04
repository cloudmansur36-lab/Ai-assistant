package ai.robinx.domain.model

/** Domain models shared by data, features and the screening service. */

data class UserProfile(
    val id: String,
    val email: String,
    val displayName: String,
    val phone: String?,
    val plan: String,
    val role: String,
    val locale: String,
    val preferredLanguages: List<String>,
    val timezone: String,
    val agentName: String,
    val agentVoice: String,
    val recordingEnabled: Boolean,
    val retentionDays: Int,
    val onboarded: Boolean,
)

data class DeviceProfile(
    val id: String,
    val name: String,
    val manufacturer: String?,
    val model: String?,
    val androidVersion: Int?,
    val screeningRole: Boolean,
    val dialerRole: Boolean,
    val callLogAccess: Boolean,
    val sipCapable: Boolean,
)

/** A call handled by the platform (cloud-routed or locally screened). */
data class Call(
    val id: String,
    val direction: String,
    val from: String,
    val to: String,
    val callerName: String?,
    val status: String,
    val screeningDecision: String?,
    val provider: String,
    val startedAt: String?,
    val endedAt: String?,
    val durationSeconds: Int,
    val aiSeconds: Int,
    val language: String?,
    val intent: String?,
    val summary: String?,
    val importantPoints: List<String>,
    val urgency: String?,
    val requiresCallback: Boolean,
    val confidence: Double,
    val summarySource: String?,
    val takeoverState: String,
    val spamScore: Double,
    val recordingUrl: String?,
) {
    val displayName: String get() = callerName ?: from
    val isUrgent: Boolean get() = urgency == "high"
}

data class TranscriptLine(
    val seq: Int,
    val speaker: String,
    val text: String,
    val language: String?,
    val startMs: Int,
    val endMs: Int,
)

/** Rule modes mirror the backend so behaviour is identical on-device. */
enum class RuleMode(val wire: String, val label: String, val requiresCarrier: Boolean) {
    RING("ring", "Ring normally", false),
    ALLOW_CONTACTS("allow_contacts", "Let saved contacts ring, screen everyone else", false),
    SCREEN_UNKNOWN("screen_unknown", "Screen unknown callers with AI", false),
    SCREEN_ALL("screen_all", "Screen every eligible caller", false),
    ANSWER_UNKNOWN_CLOUD("answer_unknown_cloud", "Answer unknown callers through cloud routing", true),
    AI_ON_NO_ANSWER("ai_on_no_answer", "AI answers after forwarding on no answer", true),
    AI_ON_BUSY("ai_on_busy", "AI answers after forwarding when busy", true),
    AI_ON_UNREACHABLE("ai_on_unreachable", "AI answers after forwarding when unreachable", true),
    SCHEDULED_AI("scheduled_ai", "Scheduled AI answering", false),
    BLOCK("block", "Block caller", false);

    companion object {
        fun fromWire(value: String?): RuleMode =
            entries.firstOrNull { it.wire == value } ?: SCREEN_UNKNOWN
    }
}

data class Schedule(
    val days: List<String> = emptyList(),
    val start: String? = null,
    val end: String? = null,
)

data class CallRule(
    val id: String,
    val name: String,
    val mode: RuleMode,
    val enabled: Boolean = true,
    val priority: Int = 100,
    val appliesTo: String = "unknown",
    val phoneNumber: String? = null,
    val vipBypass: Boolean = true,
    val blocklistBypass: Boolean = false,
    val schedule: Schedule = Schedule(),
    val languages: List<String> = listOf("en", "hi"),
)

data class Contact(
    val id: String,
    val name: String,
    val phone: String,
    val company: String?,
    val isVip: Boolean,
    val isBlocked: Boolean,
)

data class ScreeningContext(
    val number: String,
    val isContact: Boolean = false,
    val isVip: Boolean = false,
    val isBlocked: Boolean = false,
    val localHour: Int? = null,
    val weekday: String? = null,
    val carrierForwardingSupported: Boolean = true,
)

enum class ScreeningAction {
    RING,
    SCREEN_WITH_AI,
    FORWARD_TO_CLOUD,
    BLOCK,
    CARRIER_FORWARDING_REQUIRED,
}

data class ScreeningDecision(
    val action: ScreeningAction,
    val reason: String,
    val ruleId: String? = null,
    val ruleName: String? = null,
    val answerWithAi: Boolean = false,
    val routeToCloud: Boolean = false,
    val requiresCarrierAction: Boolean = false,
)

data class PlanInfo(
    val id: String,
    val name: String,
    val pricePaise: Int,
    val aiMinutes: Int,
    val maxRules: Int,
    val features: List<String>,
)

data class UsageSummary(
    val plan: String,
    val aiMinutesUsed: Double,
    val aiMinutesIncluded: Int,
    val remainingMinutes: Double,
    val telecomMinutesUsed: Double,
    val estimatedCostPaise: Int,
    val quotaState: String,
)

data class AppNotification(
    val id: String,
    val kind: String,
    val title: String,
    val body: String,
    val callId: String?,
    val read: Boolean,
    val createdAt: String,
)

data class KnowledgeEntry(
    val id: String,
    val title: String,
    val content: String,
    val category: String,
    val approvedForAi: Boolean,
)

data class PlatformCapabilities(
    val provider: String,
    val inboundPstn: Boolean,
    val mediaStream: Boolean,
    val transfer: Boolean,
    val conditionalForwarding: Boolean,
    val indianNumbers: Boolean,
    val notes: List<String>,
)
