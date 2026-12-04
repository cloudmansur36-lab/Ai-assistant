package ai.robinx.feature.calls

import ai.robinx.core.theme.RobinxAmber
import ai.robinx.core.theme.RobinxCyan
import ai.robinx.core.theme.RobinxRed
import ai.robinx.core.ui.EmptyState
import ai.robinx.core.ui.ErrorState
import ai.robinx.core.ui.KeyValueRow
import ai.robinx.core.ui.LoadingState
import ai.robinx.core.ui.SectionCard
import ai.robinx.core.ui.StatusPill
import ai.robinx.core.ui.Tone
import ai.robinx.data.remote.TakeoverDto
import ai.robinx.data.repository.CallsRepository
import ai.robinx.data.repository.RulesRepository
import ai.robinx.domain.model.Call
import ai.robinx.domain.model.Contact
import ai.robinx.domain.model.TranscriptLine
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.LaunchedEffect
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
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch
import javax.inject.Inject

// ---- history --------------------------------------------------------------
@HiltViewModel
class CallHistoryViewModel @Inject constructor(
    private val callsRepository: CallsRepository,
) : ViewModel() {
    var query by mutableStateOf("")
        private set
    var error by mutableStateOf<String?>(null)
        private set

    val calls = callsRepository.calls
    val results = callsRepository.search("")

    fun updateQuery(value: String) { query = value }

    fun refresh() {
        viewModelScope.launch {
            runCatching { callsRepository.refresh() }.onFailure { error = it.message }
        }
    }
}

@Composable
fun CallHistoryScreen(
    onOpenCall: (String) -> Unit,
    viewModel: CallHistoryViewModel = hiltViewModel(),
) {
    val calls by viewModel.calls.collectAsStateCompat(emptyList())
    var search by androidx.compose.runtime.remember { mutableStateOf("") }

    LaunchedEffect(Unit) { viewModel.refresh() }

    Column(Modifier.fillMaxSize()) {
        Column(Modifier.padding(horizontal = 18.dp, vertical = 10.dp)) {
            Text("Call history", style = MaterialTheme.typography.headlineSmall)
            OutlinedTextField(
                value = search,
                onValueChange = { search = it; viewModel.updateQuery(it) },
                label = { Text("Search number, name or summary") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth().padding(top = 8.dp),
            )
        }
        viewModel.error?.let {
            Text(it, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(horizontal = 18.dp))
        }
        if (calls.isEmpty()) {
            EmptyState(
                title = "No calls yet",
                message = "Calls handled by the AI or screened on this device show up here, available offline.",
            )
        } else {
            LazyColumn(
                Modifier.padding(horizontal = 18.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                items(calls) { call ->
                    SectionCard(call.displayName, subtitle = call.startedAt ?: "unknown time") {
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            StatusPill(call.status, statusTone(call.status))
                            call.language?.let { StatusPill(it.uppercase(), Tone.Neutral) }
                            if (call.requiresCallback) StatusPill("callback", Tone.Warning)
                        }
                        Text(
                            call.summary ?: "No summary yet",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            maxLines = 3,
                        )
                        TextButton(onClick = { onOpenCall(call.id) }) { Text("Open call") }
                    }
                }
                item { Spacer(Modifier.height(16.dp)) }
            }
        }
    }
}

private fun statusTone(status: String): Tone = when (status) {
    "completed", "bridged", "ai_active" -> Tone.Positive
    "failed", "blocked" -> Tone.Negative
    "missed", "voicemail" -> Tone.Warning
    else -> Tone.Neutral
}

@Composable
private fun <T> kotlinx.coroutines.flow.Flow<T>.collectAsStateCompat(
    initial: T,
): androidx.compose.runtime.State<T> = collectAsState(initial)

// ---- detail ---------------------------------------------------------------
@HiltViewModel
class CallDetailViewModel @Inject constructor(
    private val callsRepository: CallsRepository,
) : ViewModel() {
    var call by mutableStateOf<Call?>(null)
        private set
    var transcript by mutableStateOf<List<TranscriptLine>>(emptyList())
        private set
    var loading by mutableStateOf(true)
        private set
    var error by mutableStateOf<String?>(null)
        private set
    var takeover by mutableStateOf<TakeoverDto?>(null)
        private set
    var busy by mutableStateOf(false)
        private set

    private var callId: String = ""

    fun bind(id: String) {
        if (callId == id) return
        callId = id
        viewModelScope.launch {
            loading = true
            callsRepository.loadDetail(id)
                .onSuccess { call = it }
                .onFailure { error = it.message ?: "Could not load this call" }
            loading = false
        }
        viewModelScope.launch {
            callsRepository.transcript(id).collect { transcript = it }
        }
        viewModelScope.launch {
            callsRepository.call(id).collect { call = it }
        }
    }

    fun summarize() {
        viewModelScope.launch {
            busy = true
            runCatching { callsRepository.summarize(callId) }.onFailure { error = it.message }
            busy = false
        }
    }

    fun takeOver(agentNumber: String?) {
        viewModelScope.launch {
            busy = true
            callsRepository.takeover(callId, agentNumber)
                .onSuccess { takeover = it }
                .onFailure { error = it.message }
            busy = false
        }
    }
}

@Composable
fun CallDetailScreen(
    callId: String,
    onBack: () -> Unit,
    onOpenTranscript: () -> Unit,
    onOpenSummary: () -> Unit,
    onLive: () -> Unit,
    viewModel: CallDetailViewModel = hiltViewModel(),
) {
    LaunchedEffect(callId) { viewModel.bind(callId) }
    var agentNumber by androidx.compose.runtime.remember { mutableStateOf("") }

    Column(Modifier.fillMaxSize().padding(18.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
            Text("Call details", style = MaterialTheme.typography.headlineSmall)
            TextButton(onClick = onBack) { Text("Close") }
        }
        when {
            viewModel.loading && viewModel.call == null -> LoadingState()
            viewModel.error != null && viewModel.call == null -> ErrorState(viewModel.error!!)
            viewModel.call != null -> {
                val call = viewModel.call!!
                SectionCard(call.displayName, call.from) {
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        StatusPill(call.status, statusTone(call.status))
                        StatusPill("AI ${call.aiSeconds}s", Tone.Neutral)
                        StatusPill("${call.durationSeconds}s total", Tone.Neutral)
                    }
                    KeyValueRow("Language", call.language ?: "unknown")
                    KeyValueRow("Intent", call.intent ?: "unknown")
                    KeyValueRow("Urgency", call.urgency ?: "normal")
                    KeyValueRow("Callback needed", if (call.requiresCallback) "yes" else "no")
                    KeyValueRow("Take-over", call.takeoverState)
                    KeyValueRow("Provider", call.provider)
                    if (call.summarySource == "heuristic") {
                        Text(
                            "Summary generated offline without Gemini; confidence ${(call.confidence * 100).toInt()}%.",
                            style = MaterialTheme.typography.labelSmall,
                            color = RobinxAmber,
                        )
                    }
                }
                SectionCard("Summary") {
                    Text(
                        call.summary ?: "No summary available yet.",
                        style = MaterialTheme.typography.bodyMedium,
                    )
                    if (call.importantPoints.isNotEmpty()) {
                        call.importantPoints.forEach { Text("• $it", style = MaterialTheme.typography.bodySmall) }
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedButton(onClick = onOpenTranscript) { Text("Transcript") }
                        OutlinedButton(onClick = { viewModel.summarize() }, enabled = !viewModel.busy) {
                            Text("Regenerate")
                        }
                        OutlinedButton(onClick = onOpenSummary) { Text("Open summary") }
                    }
                }
                SectionCard("Take over this call", "Transfers only if the provider supports it") {
                    OutlinedTextField(
                        value = agentNumber,
                        onValueChange = { agentNumber = it },
                        label = { Text("Number to transfer to (optional)") },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                    Button(
                        onClick = { viewModel.takeOver(agentNumber.ifBlank { null }) },
                        enabled = !viewModel.busy,
                    ) { Text("Request take-over") }
                    viewModel.takeover?.let { result ->
                        Text(result.message, style = MaterialTheme.typography.bodySmall)
                        StatusPill(
                            text = result.takeoverState,
                            tone = if (result.takeoverState == "bridged") Tone.Positive else Tone.Warning,
                        )
                    }
                    OutlinedButton(onClick = onLive) { Text("Open live session view") }
                }
            }
        }
    }
}

// ---- transcript -----------------------------------------------------------
@HiltViewModel
class TranscriptViewModel @Inject constructor(
    private val callsRepository: CallsRepository,
) : ViewModel() {
    var lines by mutableStateOf<List<TranscriptLine>>(emptyList())
        private set

    fun bind(callId: String) {
        viewModelScope.launch {
            callsRepository.transcript(callId).collect { lines = it }
            runCatching { callsRepository.loadDetail(callId) }
        }
    }
}

@Composable
fun TranscriptScreen(
    callId: String,
    onBack: () -> Unit,
    viewModel: TranscriptViewModel = hiltViewModel(),
) {
    LaunchedEffect(callId) { viewModel.bind(callId) }
    Column(Modifier.fillMaxSize()) {
        Row(
            Modifier.fillMaxWidth().padding(18.dp),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text("Transcript", style = MaterialTheme.typography.headlineSmall)
            TextButton(onClick = onBack) { Text("Close") }
        }
        if (viewModel.lines.isEmpty()) {
            EmptyState(
                title = "No transcript",
                message = "A transcript is stored when the AI handles the call and recording consent allows it.",
            )
        } else {
            LazyColumn(
                Modifier.padding(horizontal = 18.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                items(viewModel.lines) { line ->
                    SectionCard(
                        title = if (line.speaker == "assistant") "RobinX AI" else "Caller",
                        subtitle = "${line.startMs / 1000}s" + (line.language?.let { " • $it" } ?: ""),
                    ) {
                        Text(line.text, style = MaterialTheme.typography.bodyMedium)
                    }
                }
            }
        }
    }
}

// ---- summary --------------------------------------------------------------
@Composable
fun SummaryScreen(
    callId: String,
    onBack: () -> Unit,
    viewModel: CallDetailViewModel = hiltViewModel(),
) {
    LaunchedEffect(callId) { viewModel.bind(callId) }
    val call = viewModel.call
    Column(Modifier.fillMaxSize().padding(18.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Text("Call summary", style = MaterialTheme.typography.headlineSmall)
        if (call == null) {
            LoadingState()
        } else {
            SectionCard(call.displayName) {
                Text(call.summary ?: "No summary yet", style = MaterialTheme.typography.bodyLarge)
                call.importantPoints.forEach { Text("• $it", style = MaterialTheme.typography.bodySmall) }
                KeyValueRow("Intent", call.intent ?: "unknown")
                KeyValueRow("Urgency", call.urgency ?: "normal")
                KeyValueRow("Confidence", "${(call.confidence * 100).toInt()}%")
                KeyValueRow("Source", call.summarySource ?: "unknown")
            }
        }
        OutlinedButton(onClick = onBack, modifier = Modifier.fillMaxWidth()) { Text("Back") }
    }
}

// ---- live -----------------------------------------------------------------
@HiltViewModel
class LiveCallViewModel @Inject constructor(
    private val callsRepository: CallsRepository,
) : ViewModel() {
    var call by mutableStateOf<Call?>(null)
        private set
    var lines by mutableStateOf<List<TranscriptLine>>(emptyList())
        private set
    var takeover by mutableStateOf<TakeoverDto?>(null)
        private set
    var note by mutableStateOf("Live updates every few seconds while the call is connected.")
        private set

    private var callId: String = ""

    fun bind(id: String) {
        if (callId == id) return
        callId = id
        viewModelScope.launch {
            callsRepository.transcript(id).collect { lines = it }
        }
        viewModelScope.launch {
            callsRepository.call(id).collect { call = it }
        }
        viewModelScope.launch {
            // Poll for live status only while the call is still in progress.
            repeat(60) {
                delay(3_000)
                runCatching { callsRepository.loadDetail(id) }
            }
        }
    }

    fun takeOver() {
        viewModelScope.launch {
            callsRepository.takeover(callId, null)
                .onSuccess {
                    takeover = it
                    note = it.message
                }
                .onFailure { note = it.message ?: "Take-over failed" }
        }
    }
}

@Composable
fun LiveCallScreen(callId: String, onBack: () -> Unit, viewModel: LiveCallViewModel = hiltViewModel()) {
    LaunchedEffect(callId) { viewModel.bind(callId) }
    Column(Modifier.fillMaxSize().padding(18.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Text("Live AI call", style = MaterialTheme.typography.headlineSmall)
        val call = viewModel.call
        SectionCard(
            title = call?.displayName ?: "Connecting…",
            subtitle = call?.status ?: "waiting for session",
        ) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                StatusPill(call?.status ?: "unknown", statusTone(call?.status ?: "unknown"))
                call?.language?.let { StatusPill(it.uppercase(), Tone.Neutral) }
            }
            Text(viewModel.note, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Button(onClick = { viewModel.takeOver() }) { Text("Take over") }
        }
        SectionCard("Live transcript") {
            if (viewModel.lines.isEmpty()) {
                Text("Waiting for speech…", style = MaterialTheme.typography.bodySmall)
            }
            viewModel.lines.takeLast(12).forEach { line ->
                Text(
                    (if (line.speaker == "assistant") "AI: " else "Caller: ") + line.text,
                    style = MaterialTheme.typography.bodySmall,
                )
            }
        }
        OutlinedButton(onClick = onBack, modifier = Modifier.fillMaxWidth()) { Text("Close") }
    }
}

// ---- contacts -------------------------------------------------------------
@HiltViewModel
class ContactsViewModel @Inject constructor(
    private val rulesRepository: RulesRepository,
) : ViewModel() {
    val contacts = rulesRepository.contacts
    var error by mutableStateOf<String?>(null)
        private set

    init {
        viewModelScope.launch { runCatching { rulesRepository.refresh() } }
    }

    fun add(name: String, phone: String, vip: Boolean, blocked: Boolean) {
        viewModelScope.launch {
            runCatching { rulesRepository.addContact(name, phone, vip, blocked) }
                .onFailure { error = it.message }
        }
    }
}

@Composable
fun ContactsScreen(onBack: () -> Unit, viewModel: ContactsViewModel = hiltViewModel()) {
    val contacts by viewModel.contacts.collectAsStateCompat(emptyList<Contact>())
    var name by androidx.compose.runtime.remember { mutableStateOf("") }
    var phone by androidx.compose.runtime.remember { mutableStateOf("") }
    var vip by androidx.compose.runtime.remember { mutableStateOf(false) }

    Column(Modifier.fillMaxSize().padding(18.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text("Contacts", style = MaterialTheme.typography.headlineSmall)
        SectionCard("Add VIP or blocked contact") {
            OutlinedTextField(value = name, onValueChange = { name = it }, label = { Text("Name") }, singleLine = true, modifier = Modifier.fillMaxWidth())
            OutlinedTextField(value = phone, onValueChange = { phone = it }, label = { Text("Phone") }, singleLine = true, modifier = Modifier.fillMaxWidth())
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(onClick = { vip = !vip }) { Text(if (vip) "VIP ✓" else "Mark VIP") }
                Button(
                    onClick = { viewModel.add(name, phone, vip, blocked = false); name = ""; phone = "" },
                    enabled = name.isNotBlank() && phone.length >= 6,
                ) { Text("Save") }
            }
            viewModel.error?.let { Text(it, style = MaterialTheme.typography.labelSmall, color = RobinxRed) }
        }
        if (contacts.isEmpty()) {
            EmptyState(title = "No contacts", message = "VIP contacts bypass AI screening. Blocked numbers are rejected.")
        } else {
            LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                items(contacts) { contact ->
                    SectionCard(contact.name, contact.phone) {
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            if (contact.isVip) StatusPill("VIP", Tone.Positive)
                            if (contact.isBlocked) StatusPill("blocked", Tone.Negative)
                            if (!contact.isVip && !contact.isBlocked) StatusPill("normal", Tone.Neutral)
                        }
                    }
                }
            }
        }
        OutlinedButton(onClick = onBack, modifier = Modifier.fillMaxWidth()) { Text("Back") }
    }
}

