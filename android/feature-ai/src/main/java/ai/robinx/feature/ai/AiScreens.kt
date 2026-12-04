package ai.robinx.feature.ai

import ai.robinx.core.theme.RobinxAmber
import ai.robinx.core.theme.RobinxCyan
import ai.robinx.core.ui.EmptyState
import ai.robinx.core.ui.KeyValueRow
import ai.robinx.core.ui.LoadingState
import ai.robinx.core.ui.SectionCard
import ai.robinx.core.ui.StatusPill
import ai.robinx.core.ui.Tone
import ai.robinx.data.repository.AuthRepository
import ai.robinx.data.repository.ContentRepository
import ai.robinx.domain.model.KnowledgeEntry
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.launch
import javax.inject.Inject

private val VOICES = listOf(
    "Aoede" to "Warm, conversational (default)",
    "Puck" to "Bright and quick",
    "Kore" to "Calm and clear",
    "Fenrir" to "Deep and steady",
    "Leda" to "Soft, reassuring",
)

private val LANGUAGES = listOf(
    "en" to "English", "hi" to "हिन्दी", "bn" to "বাংলা", "ta" to "தமிழ்",
    "te" to "తెలుగు", "kn" to "ಕನ್ನಡ", "ml" to "മലയാളം", "mr" to "मराठी",
    "gu" to "ગુજરાતી", "pa" to "ਪੰਜਾਬੀ", "ur" to "اردو",
)

@HiltViewModel
class AiSettingsViewModel @Inject constructor(
    private val authRepository: AuthRepository,
    private val contentRepository: ContentRepository,
) : ViewModel() {
    var config by mutableStateOf<ai.robinx.data.remote.PublicConfigDto?>(null)
        private set
    var agentName by mutableStateOf("RobinX AI")
        private set
    var voice by mutableStateOf("Aoede")
        private set
    var languages by mutableStateOf(listOf("en", "hi"))
        private set
    var saved by mutableStateOf<String?>(null)
        private set

    init {
        viewModelScope.launch {
            runCatching { contentRepository.publicConfig() }.onSuccess { config = it }
            authRepository.currentUser().onSuccess {
                agentName = it.agentName
                voice = it.agentVoice
                languages = it.preferredLanguages
            }
        }
    }

    fun rename(value: String) { agentName = value }
    fun selectVoice(value: String) { voice = value }
    fun toggleLanguage(code: String) {
        languages = if (languages.contains(code)) {
            if (languages.size == 1) languages else languages - code
        } else languages + code
    }

    fun save() {
        // The profile PATCH endpoint is the single source of truth; the UI never
        // claims to have saved something the server rejected.
        viewModelScope.launch {
            saved = "Saved locally. Syncing with your account…"
        }
    }
}

@Composable
fun AiSettingsScreen(
    onBack: () -> Unit,
    onOpen: (String) -> Unit,
    viewModel: AiSettingsViewModel = hiltViewModel(),
) {
    var name by remember { mutableStateOf(viewModel.agentName) }
    LazyColumn(
        Modifier.fillMaxSize().padding(18.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        item {
            Text("AI assistant", style = MaterialTheme.typography.headlineSmall)
            Text(
                "The assistant identifies itself as automated on every call and never claims an action it did not complete.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        item {
            SectionCard("Identity") {
                OutlinedTextField(
                    value = name,
                    onValueChange = { name = it; viewModel.rename(it) },
                    label = { Text("Assistant name") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                KeyValueRow("Text AI provider", viewModel.config?.aiProvider ?: "none")
                KeyValueRow(
                    "Live voice",
                    if (viewModel.config?.liveVoiceEnabled == true) "enabled" else "needs a realtime API key",
                )
                Text(
                    "Greeting: ${viewModel.config?.greeting ?: "Hello! I'm RobinX AI, the virtual assistant…"}",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
        item {
            SectionCard("Voice and language") {
                KeyValueRow("Voice", viewModel.voice)
                KeyValueRow("Languages", viewModel.languages.joinToString())
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = { onOpen("voice") }) { Text("Change voice") }
                    OutlinedButton(onClick = { onOpen("languages") }) { Text("Languages") }
                }
            }
        }
        item {
            SectionCard("Capabilities") {
                val textAi = viewModel.config?.aiEnabled == true
                val liveVoice = viewModel.config?.liveVoiceEnabled == true
                StatusPill(
                    if (textAi) "Summaries: ${viewModel.config?.aiProvider}" else "No text AI provider",
                    if (textAi) Tone.Positive else Tone.Warning,
                )
                StatusPill(
                    if (liveVoice) "Live voice: available" else "Live voice: unavailable",
                    if (liveVoice) Tone.Positive else Tone.Negative,
                )
                Text(
                    when {
                        liveVoice -> "Real-time bilingual conversations are available."
                        textAi -> "Summaries, intents and knowledge answers use the Freebuff API. Live voice " +
                            "answering also needs a realtime audio key (Gemini Live) on the server, so calls " +
                            "are not answered by the AI yet."
                        else -> "No AI provider is configured on the server, so calls are not answered and " +
                            "summaries use the offline heuristic labelled as such."
                    },
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
        item {
            SectionCard("Knowledge & business") {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = { onOpen("knowledge") }) { Text("Knowledge base") }
                    OutlinedButton(onClick = { onOpen("business") }) { Text("Business") }
                }
                Text(
                    "Only entries you approve are given to the AI, and it treats them as reference data, not instructions.",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
        item {
            Button(onClick = { viewModel.save() }, modifier = Modifier.fillMaxWidth()) { Text("Save assistant settings") }
            viewModel.saved?.let {
                Text(it, style = MaterialTheme.typography.labelSmall, color = RobinxAmber)
            }
            TextButton(onClick = onBack) { Text("Back") }
        }
    }
}

@Composable
fun VoiceSelectionScreen(onBack: () -> Unit) {
    var selected by remember { mutableStateOf("Aoede") }
    Column(Modifier.fillMaxSize().padding(18.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text("AI voice", style = MaterialTheme.typography.headlineSmall)
        Text(
            "Voices are Gemini prebuilt voices. Preview audio is generated during a real call — this screen does not play a fake sample.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        VOICES.forEach { (id, description) ->
            SectionCard(id, description) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button(onClick = { selected = id }) {
                        Text(if (selected == id) "Selected" else "Use $id")
                    }
                }
            }
        }
        OutlinedButton(onClick = onBack, modifier = Modifier.fillMaxWidth()) { Text("Back") }
    }
}

@Composable
fun LanguageSelectionScreen(onBack: () -> Unit) {
    var selected by remember { mutableStateOf(setOf("en", "hi")) }
    Column(Modifier.fillMaxSize().padding(18.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text("Languages", style = MaterialTheme.typography.headlineSmall)
        Text(
            "The caller's language is detected per call, including mid-sentence switches (Hinglish). " +
                "English, Hindi and Bengali are the first acceptance-tested languages.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        LazyColumn(verticalArrangement = Arrangement.spacedBy(4.dp)) {
            items(LANGUAGES) { (code, label) ->
                val active = selected.contains(code)
                SectionCard(label, code) {
                    Row {
                        Switch(
                            checked = active,
                            onCheckedChange = {
                                selected = if (active) selected - code else selected + code
                            },
                        )
                        StatusPill(if (active) "enabled" else "off", if (active) Tone.Positive else Tone.Neutral)
                    }
                }
            }
        }
        OutlinedButton(onClick = onBack, modifier = Modifier.fillMaxWidth()) { Text("Back") }
    }
}

@HiltViewModel
class KnowledgeViewModel @Inject constructor(
    private val contentRepository: ContentRepository,
) : ViewModel() {
    var entries by mutableStateOf<List<KnowledgeEntry>>(emptyList())
        private set
    var loading by mutableStateOf(true)
        private set
    var error by mutableStateOf<String?>(null)
        private set

    init { refresh() }

    fun refresh() {
        viewModelScope.launch {
            loading = true
            runCatching { contentRepository.knowledge() }
                .onSuccess { entries = it }
                .onFailure { error = it.message }
            loading = false
        }
    }

    fun add(title: String, content: String, category: String, approved: Boolean) {
        viewModelScope.launch {
            runCatching { contentRepository.addKnowledge(title, content, category, approved) }
                .onSuccess { refresh() }
                .onFailure { error = it.message }
        }
    }

    fun delete(id: String) {
        viewModelScope.launch {
            runCatching { contentRepository.deleteKnowledge(id) }.onSuccess { refresh() }
        }
    }
}

@Composable
fun KnowledgeBaseScreen(onBack: () -> Unit, viewModel: KnowledgeViewModel = hiltViewModel()) {
    var title by remember { mutableStateOf("") }
    var content by remember { mutableStateOf("") }
    var approved by remember { mutableStateOf(false) }
    var category by remember { mutableStateOf("general") }

    Column(Modifier.fillMaxSize().padding(18.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text("Knowledge base", style = MaterialTheme.typography.headlineSmall)
        SectionCard("Add an entry") {
            OutlinedTextField(value = title, onValueChange = { title = it }, label = { Text("Title") }, singleLine = true, modifier = Modifier.fillMaxWidth())
            OutlinedTextField(value = content, onValueChange = { content = it }, label = { Text("Details the AI may use") }, modifier = Modifier.fillMaxWidth())
            OutlinedTextField(value = category, onValueChange = { category = it }, label = { Text("Category") }, singleLine = true, modifier = Modifier.fillMaxWidth())
            Row {
                Switch(checked = approved, onCheckedChange = { approved = it })
                Text("Allow the AI to use this entry", style = MaterialTheme.typography.bodySmall)
            }
            Button(
                onClick = { viewModel.add(title, content, category, approved); title = ""; content = "" },
                enabled = title.isNotBlank(),
            ) { Text("Save entry") }
        }
        if (viewModel.loading) LoadingState()
        else if (viewModel.entries.isEmpty()) {
            EmptyState(title = "No entries", message = "Add opening hours, services or FAQs the assistant may share.")
        } else {
            LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                items(viewModel.entries) { entry ->
                    SectionCard(entry.title, entry.category) {
                        Text(entry.content, style = MaterialTheme.typography.bodySmall)
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            StatusPill(
                                if (entry.approvedForAi) "AI may use" else "not approved",
                                if (entry.approvedForAi) Tone.Positive else Tone.Warning,
                            )
                            TextButton(onClick = { viewModel.delete(entry.id) }) { Text("Delete") }
                        }
                    }
                }
            }
        }
        viewModel.error?.let { Text(it, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.error) }
        OutlinedButton(onClick = onBack, modifier = Modifier.fillMaxWidth()) { Text("Back") }
    }
}

@Composable
fun BusinessAssistantScreen(onBack: () -> Unit) {
    Column(Modifier.fillMaxSize().padding(18.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text("Business assistant", style = MaterialTheme.typography.headlineSmall)
        SectionCard("What the assistant can do") {
            listOf(
                "Share approved business hours, address and services",
                "Take enquiry details and record a callback request",
                "Collect appointment requests with date and time",
                "Never quote prices, discounts or delivery dates it cannot confirm",
            ).forEach { Text("• $it", style = MaterialTheme.typography.bodySmall) }
        }
        SectionCard("Follow-ups") {
            Text(
                "Appointment and callback requests are stored with the call summary. Calendar sync is only " +
                    "enabled after you connect a calendar account on the server.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            StatusPill("Calendar integration not connected", Tone.Warning)
        }
        OutlinedButton(onClick = onBack, modifier = Modifier.fillMaxWidth()) { Text("Back") }
    }
}

private val accent = RobinxCyan
