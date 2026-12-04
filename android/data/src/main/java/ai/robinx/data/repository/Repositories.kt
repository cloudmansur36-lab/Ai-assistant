package ai.robinx.data.repository

import ai.robinx.data.local.CallEntity
import ai.robinx.data.local.ContactEntity
import ai.robinx.data.local.RuleEntity
import ai.robinx.data.local.TranscriptEntity
import ai.robinx.data.remote.RobinXApi
import ai.robinx.data.remote.RuleDto
import ai.robinx.data.remote.ScreeningRequestDto
import ai.robinx.domain.model.Call
import ai.robinx.domain.model.CallRule
import ai.robinx.domain.model.Contact
import ai.robinx.domain.model.RuleMode
import ai.robinx.domain.model.Schedule
import ai.robinx.domain.model.ScreeningDecision
import ai.robinx.domain.model.ScreeningAction
import ai.robinx.domain.model.TranscriptLine
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import java.io.IOException

/** In-memory access token the OkHttp interceptor can read synchronously. */
class TokenProvider {
    @Volatile var accessToken: String? = null
    @Volatile var refreshToken: String? = null
}

class SessionStore(
    private val dataStore: DataStore<Preferences>,
    private val tokens: TokenProvider,
) {
    private object Keys {
        val ACCESS = stringPreferencesKey("access_token")
        val REFRESH = stringPreferencesKey("refresh_token")
        val USER_ID = stringPreferencesKey("user_id")
        val ONBOARDED = stringPreferencesKey("onboarded")
    }

    val isSignedIn: Flow<Boolean> = dataStore.data.map { !it[Keys.ACCESS].isNullOrBlank() }
    val userId: Flow<String?> = dataStore.data.map { it[Keys.USER_ID] }

    suspend fun save(access: String, refresh: String, userId: String? = null) {
        tokens.accessToken = access
        tokens.refreshToken = refresh
        dataStore.edit { prefs ->
            prefs[Keys.ACCESS] = access
            prefs[Keys.REFRESH] = refresh
            if (userId != null) prefs[Keys.USER_ID] = userId
        }
    }

    suspend fun load() {
        val prefs = dataStore.data.first()
        tokens.accessToken = prefs[Keys.ACCESS]
        tokens.refreshToken = prefs[Keys.REFRESH]
    }

    suspend fun clear() {
        tokens.accessToken = null
        tokens.refreshToken = null
        dataStore.edit { it.clear() }
    }
}

class AuthRepository(
    private val api: RobinXApi,
    private val session: SessionStore,
    private val sync: SyncCoordinator,
) {
    suspend fun login(email: String, password: String): Result<Unit> = runCatching {
        val tokens = api.login(ai.robinx.data.remote.LoginRequest(email, password))
        session.save(tokens.accessToken, tokens.refreshToken, userId = null)
        sync.syncNow()
    }.mapError()

    suspend fun register(email: String, password: String, displayName: String): Result<Unit> =
        runCatching {
            val tokens = api.register(
                ai.robinx.data.remote.RegisterRequest(email, password, displayName)
            )
            session.save(tokens.accessToken, tokens.refreshToken)
            sync.syncNow()
        }.mapError()

    suspend fun logout() {
        session.clear()
    }

    suspend fun currentUser() = runCatching { api.me() }.mapError()
}

/**
 * Small indirection so repositories do not depend on WorkManager directly and
 * can be tested without a scheduler.
 */
interface SyncCoordinator {
    fun syncNow()
}

private fun <T> Result<T>.mapError(): Result<T> = fold(
    onSuccess = { Result.success(it) },
    onFailure = { error ->
        Result.failure(
            when (error) {
                is retrofit2.HttpException ->
                    IOException("Server error ${error.code()}: ${error.message()}")
                else -> error
            }
        )
    },
)

class RulesRepository(
    private val api: RobinXApi,
    private val rulesDao: ai.robinx.data.local.RulesDao,
    private val contactsDao: ai.robinx.data.local.ContactsDao,
) {
    val rules: Flow<List<CallRule>> = rulesDao.observeRules().map { rows -> rows.map { it.toDomain() } }
    val contacts: Flow<List<Contact>> = contactsDao.observeAll().map { rows ->
        rows.map { Contact(it.id, it.name, it.phone, it.company, it.isVip, it.isBlocked) }
    }

    suspend fun refresh() {
        val remote = api.rules()
        rulesDao.upsertAll(remote.map { it.toEntity() })
        contactsDao.upsertAll(api.contacts().map { it.toEntity() })
    }

    suspend fun create(name: String, mode: RuleMode, priority: Int = 100, appliesTo: String = "unknown") {
        val created = api.createRule(
            RuleDto(name = name, mode = mode.wire, priority = priority, appliesTo = appliesTo)
        )
        rulesDao.upsertAll(listOf(created.toEntity()))
    }

    suspend fun setEnabled(rule: CallRule, enabled: Boolean) {
        api.updateRule(
            rule.id,
            RuleDto(
                name = rule.name,
                mode = rule.mode.wire,
                enabled = enabled,
                priority = rule.priority,
                appliesTo = rule.appliesTo,
                phoneNumber = rule.phoneNumber,
                vipBypass = rule.vipBypass,
                blocklistBypass = rule.blocklistBypass,
            ),
        )
        refresh()
    }

    suspend fun delete(rule: CallRule) {
        api.deleteRule(rule.id)
        refresh()
    }

    suspend fun addContact(name: String, phone: String, vip: Boolean = false, blocked: Boolean = false) {
        contactsDao.upsert(
            ContactEntity(
                id = java.util.UUID.randomUUID().toString(),
                name = name,
                phone = phone,
                company = null,
                isVip = vip,
                isBlocked = blocked,
                updatedAt = System.currentTimeMillis(),
            )
        )
        api.createContact(
            ai.robinx.data.remote.ContactDto(
                name = name, phone = phone, isVip = vip, isBlocked = blocked
            )
        )
        refresh()
    }

    /** Server-side evaluation, used only when the local cache is empty. */
    suspend fun serverDecision(number: String, carrierForwarding: Boolean): ScreeningDecision? =
        runCatching {
            val response = api.screeningDecision(
                ScreeningRequestDto(number = number, carrierForwardingSupported = carrierForwarding)
            )
            ScreeningDecision(
                action = when (response.decision) {
                    "block" -> ScreeningAction.BLOCK
                    "forward_to_cloud" -> ScreeningAction.FORWARD_TO_CLOUD
                    "carrier_forwarding_required" -> ScreeningAction.CARRIER_FORWARDING_REQUIRED
                    "screen_with_ai" -> ScreeningAction.SCREEN_WITH_AI
                    else -> ScreeningAction.RING
                },
                reason = response.reason,
                ruleId = response.ruleId,
                ruleName = response.ruleName,
                answerWithAi = response.answerWithAi,
                routeToCloud = response.routeToCloud,
                requiresCarrierAction = response.requiresCarrierAction,
            )
        }.getOrNull()
}

class CallsRepository(
    private val api: RobinXApi,
    private val callsDao: ai.robinx.data.local.CallsDao,
    private val transcriptDao: ai.robinx.data.local.TranscriptDao,
) {
    val calls: Flow<List<Call>> = callsDao.observeCalls().map { rows -> rows.map { it.toDomain() } }
    val callbacks: Flow<List<Call>> = callsDao.callbacks().map { rows -> rows.map { it.toDomain() } }

    fun search(query: String): Flow<List<Call>> =
        callsDao.search(query).map { rows -> rows.map { it.toDomain() } }

    fun call(id: String): Flow<Call?> = callsDao.observeCall(id).map { it?.toDomain() }

    fun transcript(callId: String): Flow<List<TranscriptLine>> =
        transcriptDao.observe(callId).map { rows ->
            rows.map {
                TranscriptLine(it.seq, it.speaker, it.text, it.language, it.startMs, it.endMs)
            }
        }

    suspend fun refresh(search: String? = null) {
        val page = api.calls(search = search)
        callsDao.upsertAll(page.items.map { it.toEntity() })
    }

    suspend fun loadDetail(id: String): Result<Call> = runCatching {
        val remote = api.call(id)
        callsDao.upsert(remote.toEntity())
        val lines = api.transcript(id)
        transcriptDao.clear(id)
        transcriptDao.insertAll(
            lines.map {
                TranscriptEntity(
                    callId = id,
                    seq = it.seq,
                    speaker = it.speaker,
                    text = it.text,
                    language = it.language,
                    startMs = it.startMs,
                    endMs = it.endMs,
                )
            }
        )
        remote.toEntity().toDomain()
    }

    suspend fun summarize(id: String): Result<Unit> = runCatching {
        api.summarize(id)
        loadDetail(id)
        Unit
    }

    suspend fun takeover(id: String, agentNumber: String?): Result<ai.robinx.data.remote.TakeoverDto> =
        runCatching { api.takeover(id, agentNumber) }

    suspend fun delete(id: String) {
        api.deleteCall(id)
        callsDao.delete(id)
        transcriptDao.clear(id)
    }
}

fun RuleEntity.toDomain() = CallRule(
    id = id,
    name = name,
    mode = RuleMode.fromWire(mode),
    enabled = enabled,
    priority = priority,
    appliesTo = appliesTo,
    phoneNumber = phoneNumber,
    vipBypass = vipBypass,
    blocklistBypass = blocklistBypass,
    schedule = Schedule(
        days = scheduleDays.split(",").filter { it.isNotBlank() },
        start = scheduleStart,
        end = scheduleEnd,
    ),
    languages = languages.split(",").filter { it.isNotBlank() },
)

private fun RuleDto.toEntity() = RuleEntity(
    id = id,
    name = name,
    mode = mode,
    enabled = enabled,
    priority = priority,
    appliesTo = appliesTo,
    phoneNumber = phoneNumber,
    vipBypass = vipBypass,
    blocklistBypass = blocklistBypass,
    scheduleDays = (schedule["days"] ?: ""),
    scheduleStart = schedule["start"],
    scheduleEnd = schedule["end"],
    languages = languages.joinToString(","),
    updatedAt = System.currentTimeMillis(),
)

private fun ai.robinx.data.remote.ContactDto.toEntity() = ContactEntity(
    id = id.ifBlank { java.util.UUID.randomUUID().toString() },
    name = name,
    phone = phone,
    company = company,
    isVip = isVip,
    isBlocked = isBlocked,
    updatedAt = System.currentTimeMillis(),
)

fun CallEntity.toDomain() = Call(
    id = id,
    direction = direction,
    from = fromNumber,
    to = toNumber,
    callerName = callerName,
    status = status,
    screeningDecision = screeningDecision,
    provider = provider,
    startedAt = startedAt,
    endedAt = endedAt,
    durationSeconds = durationSeconds,
    aiSeconds = aiSeconds,
    language = language,
    intent = intent,
    summary = summary,
    importantPoints = importantPoints.split("||").filter { it.isNotBlank() },
    urgency = urgency,
    requiresCallback = requiresCallback,
    confidence = confidence,
    summarySource = summarySource,
    takeoverState = takeoverState,
    spamScore = spamScore,
    recordingUrl = recordingUrl,
)

private fun ai.robinx.data.remote.CallDto.toEntity() = CallEntity(
    id = id,
    direction = direction,
    fromNumber = fromNumber,
    toNumber = toNumber,
    callerName = callerName,
    status = status,
    screeningDecision = screeningDecision,
    provider = provider,
    startedAt = startedAt,
    endedAt = endedAt,
    durationSeconds = durationSeconds,
    aiSeconds = aiSeconds,
    language = language,
    intent = intent,
    summary = summary,
    importantPoints = importantPoints.joinToString("||"),
    urgency = urgency,
    requiresCallback = requiresCallback,
    confidence = confidence,
    summarySource = summarySource,
    takeoverState = takeoverState,
    spamScore = spamScore,
    recordingUrl = recordingUrl,
    cachedAt = System.currentTimeMillis(),
)
