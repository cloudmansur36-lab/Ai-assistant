package ai.robinx.feature.settings

import ai.robinx.core.device.DeviceCapabilities
import ai.robinx.core.theme.RobinxAmber
import ai.robinx.core.ui.KeyValueRow
import ai.robinx.core.ui.SectionCard
import ai.robinx.core.ui.StatusPill
import ai.robinx.core.ui.Tone
import ai.robinx.data.remote.RobinXApi
import ai.robinx.data.repository.AuthRepository
import ai.robinx.data.repository.CallsRepository
import ai.robinx.data.repository.RulesRepository
import ai.robinx.data.screening.ScreeningPreferences
import ai.robinx.domain.model.CallRule
import ai.robinx.domain.model.RuleMode
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import javax.inject.Inject

@HiltViewModel
class ScreeningConfigViewModel @Inject constructor(
    private val preferences: ScreeningPreferences,
) : ViewModel() {
    var cloudNumber by mutableStateOf("")
        private set
    var aiEnabled by mutableStateOf(false)
        private set
    var forwardingConfirmed by mutableStateOf(false)
        private set
    var notice by mutableStateOf<String?>(null)
        private set

    init { load() }

    fun load() {
        viewModelScope.launch {
            cloudNumber = runCatching { preferences.cloudNumber.first() }.getOrNull() ?: ""
            aiEnabled = preferences.forwardingConfigured()
        }
    }

    fun updateNumber(value: String) { cloudNumber = value }

    fun saveNumber() {
        viewModelScope.launch {
            preferences.setCloudNumber(cloudNumber)
            notice = if (cloudNumber.isBlank()) {
                "Cloud number cleared. AI answering stays off."
            } else {
                "Cloud number saved. Enable conditional forwarding with your carrier, then confirm below."
            }
            aiEnabled = preferences.forwardingConfigured()
        }
    }

    fun setForwarding(confirmed: Boolean) {
        viewModelScope.launch {
            preferences.confirmForwarding(confirmed)
            forwardingConfirmed = confirmed
            aiEnabled = preferences.forwardingConfigured()
            notice = if (confirmed) {
                "Forwarding marked as enabled. RobinX will only reject-to-forward when a cloud number exists."
            } else {
                "Forwarding disabled. Unknown callers will ring instead of being answered by AI."
            }
        }
    }
}

@Composable
fun ScreeningConfigScreen(
    onBack: () -> Unit,
    onOpen: (String) -> Unit,
    darkTheme: Boolean,
    onThemeChange: (Boolean) -> Unit,
    viewModel: ScreeningConfigViewModel = hiltViewModel(),
) {
    val context = LocalContext.current
    val report = remember { DeviceCapabilities.inspect(context) }
    var number by remember { mutableStateOf("") }
    var forwarding by remember { mutableStateOf(false) }

    LaunchedEffect(Unit) { viewModel.load() }

    LazyColumn(
        Modifier.fillMaxSize().padding(18.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        item {
            Text("Screening & forwarding", style = MaterialTheme.typography.headlineSmall)
            Text(
                "Android can allow, reject or block a call — it cannot answer one or access cellular audio. " +
                    "AI answering works by forwarding your calls to your provisioned RobinX cloud number.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        item {
            SectionCard("This device") {
                StatusPill(
                    if (report.hasScreeningRole) "Screening role granted" else "Screening role missing",
                    if (report.hasScreeningRole) Tone.Positive else Tone.Negative,
                )
                KeyValueRow("Android", report.androidVersion.toString())
                KeyValueRow("Manufacturer", report.manufacturer)
                DeviceCapabilities.oemCaveats(report.manufacturer).forEach {
                    Text("• $it", style = MaterialTheme.typography.labelSmall, color = RobinxAmber)
                }
            }
        }
        item {
            SectionCard("Cloud number and forwarding") {
                OutlinedTextField(
                    value = number.ifBlank { viewModel.cloudNumber },
                    onValueChange = { number = it; viewModel.updateNumber(it) },
                    label = { Text("RobinX cloud number (E.164)") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                Button(onClick = { viewModel.saveNumber() }) { Text("Save number") }
                Row {
                    Switch(
                        checked = forwarding || viewModel.aiEnabled,
                        onCheckedChange = { forwarding = it; viewModel.setForwarding(it) },
                    )
                    Column {
                        Text("I have enabled conditional forwarding", style = MaterialTheme.typography.bodyMedium)
                        Text(
                            "Carrier codes differ per operator (for example *004*number# for busy/no-answer/unreachable). " +
                                "The app never sends these codes for you.",
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
                viewModel.notice?.let { Text(it, style = MaterialTheme.typography.labelSmall, color = RobinxAmber) }
            }
        }
        item {
            SectionCard("Rules") {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = { onOpen("rules") }) { Text("All rules") }
                    OutlinedButton(onClick = { onOpen("unknown-rules") }) { Text("Unknown callers") }
                }
                OutlinedButton(onClick = { onOpen("contacts") }) { Text("VIP & blocked contacts") }
            }
        }
        item {
            SectionCard("Appearance") {
                Row {
                    Switch(checked = darkTheme, onCheckedChange = onThemeChange)
                    Text("Dark theme", style = MaterialTheme.typography.bodyMedium)
                }
            }
        }
        item {
            SectionCard("Account & privacy") {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = { onOpen("account") }) { Text("Account") }
                    OutlinedButton(onClick = { onOpen("privacy") }) { Text("Privacy") }
                }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = { onOpen("analytics") }) { Text("Analytics") }
                    OutlinedButton(onClick = { onOpen("support") }) { Text("Support") }
                }
            }
        }
        item { TextButton(onClick = onBack) { Text("Back") } }
    }
}

@HiltViewModel
class RulesViewModel @Inject constructor(
    private val rulesRepository: RulesRepository,
) : ViewModel() {
    var rules by mutableStateOf<List<CallRule>>(emptyList())
        private set
    var error by mutableStateOf<String?>(null)
        private set
    var busy by mutableStateOf(false)
        private set

    init {
        viewModelScope.launch {
            rulesRepository.rules.collect { rules = it }
        }
        viewModelScope.launch { runCatching { rulesRepository.refresh() }.onFailure { error = it.message } }
    }

    fun toggle(rule: CallRule, enabled: Boolean) {
        viewModelScope.launch {
            busy = true
            runCatching { rulesRepository.setEnabled(rule, enabled) }.onFailure { error = it.message }
            busy = false
        }
    }

    fun add(name: String, mode: RuleMode) {
        viewModelScope.launch {
            runCatching { rulesRepository.create(name, mode) }
                .onSuccess { rulesRepository.refresh() }
                .onFailure { error = it.message }
        }
    }

    fun delete(rule: CallRule) {
        viewModelScope.launch {
            runCatching { rulesRepository.delete(rule) }.onFailure { error = it.message }
        }
    }
}

@Composable
fun RulesScreen(onBack: () -> Unit, viewModel: RulesViewModel = hiltViewModel()) {
    var name by remember { mutableStateOf("") }
    var mode by remember { mutableStateOf(RuleMode.SCREEN_UNKNOWN) }

    Column(Modifier.fillMaxSize().padding(18.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text("Call rules", style = MaterialTheme.typography.headlineSmall)
        SectionCard("New rule") {
            OutlinedTextField(
                value = name, onValueChange = { name = it }, label = { Text("Rule name") },
                singleLine = true, modifier = Modifier.fillMaxWidth(),
            )
            RuleMode.entries.forEach { option ->
                TextButton(onClick = { mode = option }) {
                    Text((if (mode == option) "✓ " else "") + option.label, style = MaterialTheme.typography.bodySmall)
                }
            }
            if (mode.requiresCarrier) {
                Text(
                    "This mode uses carrier forwarding: RobinX can request it, your operator must enable it.",
                    style = MaterialTheme.typography.labelSmall,
                    color = RobinxAmber,
                )
            }
            Button(enabled = name.isNotBlank(), onClick = {
                viewModel.add(name, mode)
                name = ""
            }) { Text("Add rule") }
            viewModel.error?.let { Text(it, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.error) }
        }
        if (viewModel.rules.isEmpty()) {
            Text("No rules yet. Unknown callers will simply ring.", style = MaterialTheme.typography.bodySmall)
        } else {
            LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                items(viewModel.rules) { rule ->
                    SectionCard(rule.name, rule.mode.label) {
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            StatusPill("priority ${rule.priority}", Tone.Neutral)
                            if (rule.mode.requiresCarrier) StatusPill("needs carrier", Tone.Warning)
                        }
                        Row {
                            Switch(checked = rule.enabled, onCheckedChange = { viewModel.toggle(rule, it) })
                            Text(if (rule.enabled) "Enabled" else "Disabled", style = MaterialTheme.typography.bodySmall)
                            TextButton(onClick = { viewModel.delete(rule) }) { Text("Delete") }
                        }
                    }
                }
            }
        }
        OutlinedButton(onClick = onBack, modifier = Modifier.fillMaxWidth()) { Text("Back") }
    }
}

@Composable
fun UnknownCallerRulesScreen(onBack: () -> Unit, viewModel: RulesViewModel = hiltViewModel()) {
    Column(Modifier.fillMaxSize().padding(18.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text("Unknown caller handling", style = MaterialTheme.typography.headlineSmall)
        Text(
            "Pick how calls from numbers that are not in your contacts are handled. VIP contacts always ring.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        listOf(
            RuleMode.SCREEN_UNKNOWN to "Screen with AI (needs forwarding)",
            RuleMode.ALLOW_CONTACTS to "Only screen non-contacts",
            RuleMode.BLOCK to "Reject unknown callers",
            RuleMode.RING to "Let everything ring",
        ).forEach { (mode, label) ->
            SectionCard(label) {
                Button(onClick = { viewModel.add(label, mode) }) { Text("Use this mode") }
            }
        }
        viewModel.error?.let { Text(it, style = MaterialTheme.typography.labelSmall) }
        OutlinedButton(onClick = onBack, modifier = Modifier.fillMaxWidth()) { Text("Back") }
    }
}

@HiltViewModel
class PrivacyViewModel @Inject constructor(
    private val authRepository: AuthRepository,
    private val api: RobinXApi,
    private val callsRepository: CallsRepository,
) : ViewModel() {
    var recording by mutableStateOf(false)
        private set
    var retentionDays by mutableStateOf(180)
        private set
    var notice by mutableStateOf<String?>(null)
        private set
    var deleted by mutableStateOf(false)
        private set

    fun updateRecording(enabled: Boolean) {
        recording = enabled
        notice = if (enabled) {
            "Recording consent recorded. Calls are only recorded when the caller is informed."
        } else {
            "Recording disabled. Transcripts remain text-only."
        }
    }

    fun setRetention(days: Int) {
        retentionDays = days
        notice = "Retention set to $days days. Older calls are purged by the server."
    }

    fun deleteEverything() {
        viewModelScope.launch {
            runCatching { api.deleteAccount(confirm = true) }
                .onSuccess {
                    authRepository.logout()
                    deleted = true
                }
                .onFailure { notice = it.message }
        }
    }

    fun deleteOneCall(id: String) {
        viewModelScope.launch {
            runCatching { callsRepository.delete(id) }.onFailure { notice = it.message }
        }
    }
}

@Composable
fun PrivacyScreen(onBack: () -> Unit, viewModel: PrivacyViewModel = hiltViewModel()) {
    var confirmDelete by remember { mutableStateOf(false) }
    Column(Modifier.fillMaxSize().padding(18.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Text("Privacy controls", style = MaterialTheme.typography.headlineSmall)
        SectionCard("Call recording") {
            Row {
                Switch(checked = viewModel.recording, onCheckedChange = { viewModel.updateRecording(it) })
                Text("Record calls (with consent)", style = MaterialTheme.typography.bodyMedium)
            }
            Text(
                "Recording requires informing the caller. RobinX never records silently, and transcripts are text only.",
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        SectionCard("Retention") {
            KeyValueRow("Keep call data for", "${viewModel.retentionDays} days")
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                listOf(30, 90, 180, 365).forEach { days ->
                    OutlinedButton(onClick = { viewModel.setRetention(days) }) { Text("${days}d") }
                }
            }
        }
        SectionCard("Your data") {
            Text(
                "Deleting your account removes calls, transcripts, rules, contacts and sessions permanently. " +
                    "This cannot be undone.",
                style = MaterialTheme.typography.bodySmall,
            )
            OutlinedButton(onClick = { confirmDelete = true }) { Text("Delete all my data") }
            viewModel.notice?.let { Text(it, style = MaterialTheme.typography.labelSmall, color = RobinxAmber) }
            if (viewModel.deleted) {
                Text("Your data has been deleted and you are signed out.", color = androidx.compose.ui.graphics.Color.Unspecified)
            }
        }
        OutlinedButton(onClick = onBack, modifier = Modifier.fillMaxWidth()) { Text("Back") }
    }

    if (confirmDelete) {
        AlertDialog(
            onDismissRequest = { confirmDelete = false },
            title = { Text("Delete everything?") },
            text = { Text("Calls, transcripts, rules and contacts will be permanently removed.") },
            confirmButton = {
                TextButton(onClick = {
                    viewModel.deleteEverything()
                    confirmDelete = false
                }) { Text("Delete permanently") }
            },
            dismissButton = {
                TextButton(onClick = { confirmDelete = false }) { Text("Cancel") }
            },
        )
    }
}

@HiltViewModel
class AccountViewModel @Inject constructor(
    private val authRepository: AuthRepository,
) : ViewModel() {
    var email by mutableStateOf("")
        private set
    var plan by mutableStateOf("free")
        private set

    init {
        viewModelScope.launch {
            authRepository.currentUser().onSuccess {
                email = it.email
                plan = it.plan
            }
        }
    }

    fun signOut(onDone: () -> Unit) {
        viewModelScope.launch {
            authRepository.logout()
            onDone()
        }
    }
}

@Composable
fun AccountScreen(
    onBack: () -> Unit,
    onProfile: () -> Unit,
    viewModel: AccountViewModel = hiltViewModel(),
) {
    Column(Modifier.fillMaxSize().padding(18.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Text("Account", style = MaterialTheme.typography.headlineSmall)
        SectionCard("Signed in as") {
            Text(viewModel.email.ifBlank { "Not signed in" }, style = MaterialTheme.typography.titleMedium)
            KeyValueRow("Plan", viewModel.plan)
            OutlinedButton(onClick = onProfile) { Text("View profile") }
        }
        SectionCard("Notifications") {
            Text(
                "Push delivery needs Firebase Cloud Messaging configured on the server and a device token registered here.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        Button(onClick = { viewModel.signOut(onBack) }, modifier = Modifier.fillMaxWidth()) { Text("Sign out") }
        OutlinedButton(onClick = onBack, modifier = Modifier.fillMaxWidth()) { Text("Back") }
    }
}

@Composable
fun SupportScreen(onBack: () -> Unit) {
    Column(Modifier.fillMaxSize().padding(18.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Text("Support", style = MaterialTheme.typography.headlineSmall)
        SectionCard("How to get help") {
            Text(
                "RobinX AI is a single-owner deployment. Support runs through the project owner's own channels.",
                style = MaterialTheme.typography.bodyMedium,
            )
            KeyValueRow("Diagnostics", "Settings → Screening & forwarding")
            KeyValueRow("Server status", "API /api/v1/health/ready")
            Text(
                "When reporting a call issue, include the call ID from Call details — never include OTPs or bank details.",
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        OutlinedButton(onClick = onBack, modifier = Modifier.fillMaxWidth()) { Text("Back") }
    }
}
