package ai.robinx.feature.dashboard

import ai.robinx.core.theme.RobinxAmber
import ai.robinx.core.theme.RobinxCyan
import ai.robinx.core.theme.RobinxRed
import ai.robinx.core.ui.EmptyState
import ai.robinx.core.ui.ErrorState
import ai.robinx.core.ui.KeyValueRow
import ai.robinx.core.ui.LoadingState
import ai.robinx.core.ui.OfflineBanner
import ai.robinx.core.ui.SectionCard
import ai.robinx.core.ui.StatusPill
import ai.robinx.core.ui.Tone
import ai.robinx.data.remote.AnalyticsDto
import ai.robinx.data.repository.CallsRepository
import ai.robinx.data.repository.ContentRepository
import ai.robinx.data.repository.RulesRepository
import ai.robinx.domain.model.Call
import ai.robinx.domain.model.PlanInfo
import ai.robinx.domain.model.UsageSummary
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AssistChip
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch
import javax.inject.Inject

data class HomeUiState(
    val calls: List<Call> = emptyList(),
    val callbacks: List<Call> = emptyList(),
    val unread: Int = 0,
    val plan: String = "free",
    val aiEnabled: Boolean = false,
    val provider: String = "sandbox",
    val pstnReady: Boolean = false,
)

@HiltViewModel
class HomeViewModel @Inject constructor(
    private val callsRepository: CallsRepository,
    private val contentRepository: ContentRepository,
) : ViewModel() {

    var refreshing by mutableStateOf(false)
        private set
    var error by mutableStateOf<String?>(null)
        private set

    val state: StateFlow<HomeUiState> = combine(
        callsRepository.calls,
        callsRepository.callbacks,
        contentRepository.unreadCount,
    ) { calls, callbacks, unread ->
        HomeUiState(calls = calls, callbacks = callbacks, unread = unread)
    }.stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), HomeUiState())

    var platform by mutableStateOf<ai.robinx.data.remote.CapabilitiesDto?>(null)
        private set

    init {
        refresh()
    }

    fun refresh() {
        if (refreshing) return
        refreshing = true
        viewModelScope.launch {
            runCatching { callsRepository.refresh() }
                .onFailure { error = "Showing saved calls — ${it.message}" }
            runCatching { platform = contentRepository.capabilities() }
            refreshing = false
        }
    }
}

@Composable
fun HomeScreen(
    onOpenCall: (String) -> Unit,
    onNavigate: (String) -> Unit,
    viewModel: HomeViewModel = hiltViewModel(),
) {
    val state by viewModel.state.collectAsStateWithLifecycleCompat(HomeUiState())
    val caps = viewModel.platform?.capabilities

    LazyColumn(
        Modifier.fillMaxSize().padding(horizontal = 18.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        item {
            Row(
                Modifier.fillMaxWidth().padding(top = 12.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Column {
                    Text("RobinX AI", style = MaterialTheme.typography.headlineSmall)
                    Text(
                        if (viewModel.refreshing) "Syncing…" else "Your AI receptionist is on duty",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                AssistChip(
                    onClick = { onNavigate("notifications") },
                    label = { Text("${state.unread} new") },
                )
            }
        }

        if (viewModel.error != null) {
            item { OfflineBanner() }
        }

        item {
            SectionCard("AI answering") {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    StatusPill(
                        text = if (caps?.inboundPstn == true) "Cloud number ready" else "Cloud number not configured",
                        tone = if (caps?.inboundPstn == true) Tone.Positive else Tone.Warning,
                    )
                    StatusPill(
                        text = if (caps?.mediaStream == true) "Media stream" else "No media stream",
                        tone = if (caps?.mediaStream == true) Tone.Positive else Tone.Negative,
                    )
                }
                Text(
                    "Provider: ${viewModel.platform?.provider ?: "unknown"}",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                caps?.notes?.take(2)?.forEach {
                    Text("• $it", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                OutlinedButton(onClick = { onNavigate("screening") }) { Text("Screening & forwarding") }
            }
        }

        item {
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                MetricTile("Today", state.calls.size.toString(), "calls synced", Modifier.weight(1f))
                MetricTile("Callbacks", state.callbacks.size.toString(), "to return", Modifier.weight(1f), RobinxAmber)
                MetricTile(
                    "Urgent",
                    state.calls.count { it.isUrgent }.toString(),
                    "flagged",
                    Modifier.weight(1f),
                    RobinxRed,
                )
            }
        }

        item {
            SectionCard(
                title = "Recent calls",
                subtitle = "Tap a call for transcript and summary",
                action = {
                    TextButton(onClick = { onNavigate("calls") }) { Text("All") }
                },
            ) {
                if (state.calls.isEmpty()) {
                    EmptyState(
                        title = "No calls yet",
                        message = "Once RobinX answers or screens a call it appears here, with a summary you can read offline.",
                    )
                } else {
                    state.calls.take(4).forEach { call ->
                        CallRow(call, onOpenCall)
                        Spacer(Modifier.height(8.dp))
                    }
                }
            }
        }

        item {
            SectionCard("Quick actions") {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = { onNavigate("rules") }, modifier = Modifier.weight(1f)) {
                        Text("Rules")
                    }
                    OutlinedButton(onClick = { onNavigate("voice") }, modifier = Modifier.weight(1f)) {
                        Text("Voice")
                    }
                }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = { onNavigate("knowledge") }, modifier = Modifier.weight(1f)) {
                        Text("Knowledge")
                    }
                    OutlinedButton(onClick = { onNavigate("analytics") }, modifier = Modifier.weight(1f)) {
                        Text("Analytics")
                    }
                }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = { onNavigate("subscription") }, modifier = Modifier.weight(1f)) {
                        Text("Plan")
                    }
                    OutlinedButton(onClick = { onNavigate("support") }, modifier = Modifier.weight(1f)) {
                        Text("Support")
                    }
                }
            }
        }

        item { Spacer(Modifier.height(16.dp)) }
    }
}

@Composable
private fun MetricTile(
    label: String,
    value: String,
    caption: String,
    modifier: Modifier = Modifier,
    accent: androidx.compose.ui.graphics.Color = RobinxCyan,
) {
    Box(
        modifier
            .background(MaterialTheme.colorScheme.surface, RoundedCornerShape(18.dp))
            .padding(14.dp)
    ) {
        Column {
            Text(label.uppercase(), style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Text(value, style = MaterialTheme.typography.headlineSmall, color = accent)
            Text(caption, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

@Composable
private fun CallRow(call: Call, onOpenCall: (String) -> Unit) {
    Row(
        Modifier.fillMaxWidth(),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        Column(Modifier.weight(1f)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(call.displayName, style = MaterialTheme.typography.titleMedium)
                Spacer(Modifier.width(8.dp))
                if (call.isUrgent) StatusPill("urgent", Tone.Negative)
            }
            Text(
                call.summary?.take(110) ?: "No summary yet",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                maxLines = 2,
            )
        }
        TextButton(onClick = { onOpenCall(call.id) }) { Text("Open") }
    }
}

@Composable
fun <T> kotlinx.coroutines.flow.Flow<T>.collectAsStateWithLifecycleCompat(
    initial: T,
): androidx.compose.runtime.State<T> = collectAsState(initial)

// ---- analytics ------------------------------------------------------------
@HiltViewModel
class AnalyticsViewModel @Inject constructor(
    private val contentRepository: ContentRepository,
) : ViewModel() {
    var data by mutableStateOf<AnalyticsDto?>(null)
        private set
    var error by mutableStateOf<String?>(null)
        private set
    var loading by mutableStateOf(true)
        private set

    init {
        viewModelScope.launch {
            runCatching { contentRepository.analytics(30) }
                .onSuccess { data = it }
                .onFailure { error = it.message ?: "Could not load analytics" }
            loading = false
        }
    }
}

@Composable
fun AnalyticsScreen(onBack: () -> Unit, viewModel: AnalyticsViewModel = hiltViewModel()) {
    Column(Modifier.fillMaxSize().padding(18.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Text("Usage analytics", style = MaterialTheme.typography.headlineSmall)
        when {
            viewModel.loading -> LoadingState()
            viewModel.error != null -> ErrorState(viewModel.error!!)
            viewModel.data != null -> {
                val data = viewModel.data!!
                SectionCard("Last ${data.windowDays} days") {
                    KeyValueRow("Calls", data.totalCalls.toString())
                    KeyValueRow("Handled by AI", data.handledByAi.toString())
                    KeyValueRow("Completed", data.completed.toString())
                    KeyValueRow("Urgent", data.urgent.toString())
                    KeyValueRow("Callbacks required", data.callbacksRequired.toString())
                    KeyValueRow("Talk time", "${data.talkMinutes} min")
                    KeyValueRow("AI talk time", "${data.aiMinutes} min")
                }
                SectionCard("By intent") {
                    if (data.byIntent.isEmpty()) Text("No intents recorded yet.", style = MaterialTheme.typography.bodySmall)
                    data.byIntent.entries.sortedByDescending { it.value }.forEach { (intent, count) ->
                        KeyValueRow(intent, count.toString())
                    }
                }
                SectionCard("By language") {
                    if (data.byLanguage.isEmpty()) Text("No languages detected yet.", style = MaterialTheme.typography.bodySmall)
                    data.byLanguage.entries.sortedByDescending { it.value }.forEach { (language, count) ->
                        KeyValueRow(language, count.toString())
                    }
                }
            }
        }
        OutlinedButton(onClick = onBack, modifier = Modifier.fillMaxWidth()) { Text("Back") }
    }
}

// ---- notifications --------------------------------------------------------
@HiltViewModel
class NotificationsViewModel @Inject constructor(
    private val contentRepository: ContentRepository,
) : ViewModel() {
    val notifications = contentRepository.notifications
    var error by mutableStateOf<String?>(null)
        private set

    init {
        refresh()
    }

    fun refresh() {
        viewModelScope.launch {
            runCatching { contentRepository.refreshNotifications() }
                .onFailure { error = it.message }
        }
    }

    fun markAllRead() {
        viewModelScope.launch { runCatching { contentRepository.markAllRead() } }
    }
}

@Composable
fun NotificationsScreen(
    onBack: () -> Unit,
    onOpenCall: (String) -> Unit,
    viewModel: NotificationsViewModel = hiltViewModel(),
) {
    val items by viewModel.notifications.collectAsStateWithLifecycleCompat(emptyList())
    Column(Modifier.fillMaxSize()) {
        Row(
            Modifier.fillMaxWidth().padding(18.dp),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text("Notifications", style = MaterialTheme.typography.headlineSmall)
            TextButton(onClick = { viewModel.markAllRead() }) { Text("Mark all read") }
        }
        if (items.isEmpty()) {
            EmptyState(
                title = "Nothing yet",
                message = "Call summaries, take-over alerts and digests land here.",
            )
        } else {
            LazyColumn(
                Modifier.padding(horizontal = 18.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                items(items) { item ->
                    SectionCard(item.title, if (item.read) "read" else "unread") {
                        Text(item.body, style = MaterialTheme.typography.bodySmall)
                        item.callId?.let { callId ->
                            TextButton(onClick = { onOpenCall(callId) }) { Text("Open call") }
                        }
                    }
                }
                item {
                    OutlinedButton(onClick = onBack, modifier = Modifier.fillMaxWidth()) { Text("Back") }
                }
            }
        }
    }
}

// ---- subscription ---------------------------------------------------------
@HiltViewModel
class SubscriptionViewModel @Inject constructor(
    private val contentRepository: ContentRepository,
) : ViewModel() {
    var plans by mutableStateOf<List<PlanInfo>>(emptyList())
        private set
    var usage by mutableStateOf<UsageSummary?>(null)
        private set
    var loading by mutableStateOf(true)
        private set
    var notice by mutableStateOf<String?>(null)
        private set

    init {
        viewModelScope.launch {
            runCatching { contentRepository.plans() }.onSuccess { plans = it }
            runCatching { contentRepository.usage() }.onSuccess { usage = it }
            loading = false
        }
    }

    fun select(plan: PlanInfo) {
        // Purchases must go through Play Billing (or Razorpay on non-Play builds).
        // We never flip a plan locally and pretend a payment succeeded.
        notice = "Upgrades are completed through Google Play Billing or the Razorpay checkout link " +
            "sent by the server. No charge has been made from this screen."
    }
}

@Composable
fun SubscriptionScreen(onBack: () -> Unit, viewModel: SubscriptionViewModel = hiltViewModel()) {
    Column(Modifier.fillMaxSize().padding(18.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Text("Plan & usage", style = MaterialTheme.typography.headlineSmall)
        if (viewModel.loading) {
            LoadingState()
        } else {
            viewModel.usage?.let { usage ->
                SectionCard("Current plan") {
                    Text(usage.plan.replaceFirstChar { it.uppercase() }, style = MaterialTheme.typography.titleLarge)
                    KeyValueRow("AI minutes used", "${usage.aiMinutesUsed} / ${usage.aiMinutesIncluded}")
                    KeyValueRow("Remaining", "${usage.remainingMinutes} min")
                    KeyValueRow("Telecom minutes", usage.telecomMinutesUsed.toString())
                    KeyValueRow("Estimated cost", "₹${"%.2f".format(usage.estimatedCostPaise / 100.0)}")
                    StatusPill(
                        text = when (usage.quotaState) {
                            "exhausted" -> "Quota exhausted — calls fall back to voicemail"
                            "grace" -> "In grace period"
                            "warning" -> "80% used"
                            else -> "Within plan"
                        },
                        tone = when (usage.quotaState) {
                            "exhausted" -> Tone.Negative
                            "grace", "warning" -> Tone.Warning
                            else -> Tone.Positive
                        },
                    )
                }
            }
            LazyColumn(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                items(viewModel.plans) { plan ->
                    SectionCard(plan.name, "₹${plan.pricePaise / 100} • ${plan.aiMinutes} AI minutes") {
                        plan.features.forEach { Text("• $it", style = MaterialTheme.typography.bodySmall) }
                        Button(onClick = { viewModel.select(plan) }) { Text("Choose ${plan.name}") }
                    }
                }
            }
            viewModel.notice?.let {
                Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        OutlinedButton(onClick = onBack, modifier = Modifier.fillMaxWidth()) { Text("Back") }
    }
}
