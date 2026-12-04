package ai.robinx.feature.onboarding

import ai.robinx.core.device.DeviceCapabilities
import ai.robinx.core.theme.RobinxCyan
import ai.robinx.core.theme.RobinxIndigo
import ai.robinx.core.ui.ErrorState
import ai.robinx.core.ui.LoadingState
import ai.robinx.core.ui.SectionCard
import ai.robinx.data.repository.AuthRepository
import android.Manifest
import android.app.role.RoleManager
import android.content.Intent
import android.os.Build
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Canvas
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
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.CheckCircle
import androidx.compose.material.icons.outlined.RadioButtonUnchecked
import androidx.compose.material3.Button
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import javax.inject.Inject

/** RobinX mark: an "R" formed by two arcs and a signal dot. */
@Composable
fun RobinXLogo(size: Int = 96) {
    Canvas(Modifier.size(size.dp)) {
        val stroke = this.size.minDimension * 0.09f
        drawCircle(
            brush = Brush.linearGradient(listOf(RobinxIndigo, RobinxCyan)),
            radius = this.size.minDimension / 2.2f,
            style = androidx.compose.ui.graphics.drawscope.Stroke(width = stroke),
        )
        val w = this.size.width
        val h = this.size.height
        drawLine(
            color = RobinxCyan,
            start = Offset(w * 0.38f, h * 0.72f),
            end = Offset(w * 0.38f, h * 0.3f),
            strokeWidth = stroke,
        )
        drawLine(
            color = RobinxCyan,
            start = Offset(w * 0.38f, h * 0.3f),
            end = Offset(w * 0.62f, h * 0.42f),
            strokeWidth = stroke,
        )
        drawLine(
            color = RobinxCyan,
            start = Offset(w * 0.62f, h * 0.42f),
            end = Offset(w * 0.38f, h * 0.55f),
            strokeWidth = stroke,
        )
        drawLine(
            color = RobinxCyan,
            start = Offset(w * 0.38f, h * 0.55f),
            end = Offset(w * 0.66f, h * 0.74f),
            strokeWidth = stroke,
        )
        drawCircle(color = RobinxCyan, radius = stroke * 0.8f, center = Offset(w * 0.72f, h * 0.24f))
    }
}

@Composable
fun SplashScreen(onContinue: () -> Unit) {
    LaunchedEffect(Unit) {
        delay(900)
        onContinue()
    }
    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            RobinXLogo(112)
            Spacer(Modifier.height(18.dp))
            Text("RobinX AI", style = MaterialTheme.typography.displaySmall)
            Text(
                "Your intelligent AI receptionist",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}

private data class OnboardPage(val title: String, val body: String, val eyebrow: String)

private val PAGES = listOf(
    OnboardPage(
        "Answers when you can't",
        "RobinX AI picks up unknown callers through your cloud number, greets them in their language and takes a message.",
        "AI RECEPTIONIST",
    ),
    OnboardPage(
        "Screens with your rules",
        "VIP contacts ring straight through. Spam is blocked. Everything else is screened by rules you control.",
        "CALL SCREENING",
    ),
    OnboardPage(
        "Never lose a follow-up",
        "Transcripts, summaries, urgency and callback requests appear in the app the moment a call ends.",
        "CALL INTELLIGENCE",
    ),
)

@Composable
fun OnboardingScreen(onContinue: () -> Unit) {
    val pager = rememberPagerState(pageCount = { PAGES.size })
    Column(Modifier.fillMaxSize().padding(24.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        Spacer(Modifier.height(24.dp))
        RobinXLogo(72)
        Spacer(Modifier.height(24.dp))
        HorizontalPager(state = pager, modifier = Modifier.weight(1f)) { index ->
            val page = PAGES[index]
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text(page.eyebrow, style = MaterialTheme.typography.labelSmall, color = RobinxCyan)
                Text(page.title, style = MaterialTheme.typography.headlineMedium)
                Text(
                    page.body,
                    style = MaterialTheme.typography.bodyLarge,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            repeat(PAGES.size) { index ->
                val active = pager.currentPage == index
                Box(
                    Modifier
                        .size(width = if (active) 22.dp else 8.dp, height = 8.dp)
                        .background(
                            color = if (active) RobinxCyan else MaterialTheme.colorScheme.surfaceVariant,
                            shape = RoundedCornerShape(4.dp),
                        )
                )
            }
        }
        Spacer(Modifier.height(20.dp))
        val scope = rememberCoroutineScope()
        Button(
            onClick = {
                if (pager.currentPage < PAGES.lastIndex) {
                    scope.launch { pager.animateScrollToPage(pager.currentPage + 1) }
                } else {
                    onContinue()
                }
            },
            modifier = Modifier.fillMaxWidth(),
        ) {
            Text(if (pager.currentPage == PAGES.lastIndex) "Get started" else "Continue")
        }
        Spacer(Modifier.height(8.dp))
        TextButton(onClick = onContinue) { Text("I already have an account") }
    }
}

@HiltViewModel
class AuthViewModel @Inject constructor(
    private val authRepository: AuthRepository,
) : ViewModel() {
    var busy by mutableStateOf(false)
        private set
    var error by mutableStateOf<String?>(null)
        private set
    var mode by mutableStateOf("login")
        private set

    fun switchMode(next: String) { mode = next }

    fun submit(email: String, password: String, displayName: String, onSuccess: () -> Unit) {
        if (busy) return
        busy = true
        error = null
        viewModelScope.launch {
            val result = if (mode == "login") {
                authRepository.login(email.trim(), password)
            } else {
                authRepository.register(email.trim(), password, displayName.ifBlank { email.substringBefore("@") })
            }
            result.onSuccess { onSuccess() }
                .onFailure { error = it.message ?: "Sign-in failed" }
            busy = false
        }
    }
}

@Composable
fun AuthScreen(
    onAuthenticated: () -> Unit,
    onSkipToDemo: () -> Unit,
    viewModel: AuthViewModel = hiltViewModel(),
) {
    var email by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var displayName by remember { mutableStateOf("") }

    Column(
        Modifier.fillMaxSize().padding(24.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Text(
            if (viewModel.mode == "login") "Welcome back" else "Create your account",
            style = MaterialTheme.typography.headlineMedium,
        )
        Text(
            "Your account keeps call summaries, rules and languages in sync with the RobinX cloud number.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        if (viewModel.mode == "register") {
            OutlinedTextField(
                value = displayName,
                onValueChange = { displayName = it },
                label = { Text("Your name") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
        }
        OutlinedTextField(
            value = email,
            onValueChange = { email = it },
            label = { Text("Email") },
            singleLine = true,
            modifier = Modifier.fillMaxWidth(),
        )
        OutlinedTextField(
            value = password,
            onValueChange = { password = it },
            label = { Text("Password") },
            singleLine = true,
            visualTransformation = PasswordVisualTransformation(),
            modifier = Modifier.fillMaxWidth(),
        )
        viewModel.error?.let { Text(it, color = MaterialTheme.colorScheme.error) }
        Button(
            onClick = { viewModel.submit(email, password, displayName, onAuthenticated) },
            enabled = !viewModel.busy && email.isNotBlank() && password.length >= 8,
            modifier = Modifier.fillMaxWidth(),
        ) {
            Text(if (viewModel.busy) "Please wait…" else if (viewModel.mode == "login") "Sign in" else "Create account")
        }
        TextButton(onClick = {
            viewModel.switchMode(if (viewModel.mode == "login") "register" else "login")
        }) {
            Text(
                if (viewModel.mode == "login") "New to RobinX AI? Create an account"
                else "Already registered? Sign in"
            )
        }
        Spacer(Modifier.height(4.dp))
        TextButton(onClick = onSkipToDemo) { Text("Set up permissions first") }
        Text(
            "Phone verification is available once your account is created. OTP delivery requires an SMS " +
                "provider configured on the server; the app never shows a code that was not sent.",
            style = MaterialTheme.typography.labelSmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}

@Composable
fun PermissionsScreen(onDone: () -> Unit) {
    val context = LocalContext.current
    var report by remember { mutableStateOf(DeviceCapabilities.inspect(context)) }
    val scope = rememberCoroutineScope()

    val roleLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.StartActivityForResult()
    ) { report = DeviceCapabilities.inspect(context) }

    val notificationLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { report = DeviceCapabilities.inspect(context) }

    LazyColumn(
        Modifier.fillMaxSize().padding(20.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        item {
            Text("Set up RobinX AI", style = MaterialTheme.typography.headlineSmall)
            Text(
                "RobinX AI only shows features this device can actually support.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        item {
            SectionCard("Device", "${report.manufacturer} ${report.model} • Android ${report.androidVersion}") {
                DeviceCapabilities.oemCaveats(report.manufacturer).forEach {
                    Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        }
        item {
            SectionCard("Requirements") {
                PermissionRow("Call screening supported", report.canScreenCalls)
                PermissionRow("Call screening role granted", report.hasScreeningRole)
                PermissionRow("Notifications allowed", report.notificationsGranted)
                PermissionRow("Telephony available", report.telephonySupported)
                PermissionRow("Call log access (optional)", report.canReadCallLog)
                PositionedButtons(
                    onRole = {
                        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                            val roleManager = context.getSystemService(RoleManager::class.java)
                            if (roleManager?.isRoleAvailable(RoleManager.ROLE_CALL_SCREENING) == true) {
                                roleLauncher.launch(roleManager.createRequestRoleIntent(RoleManager.ROLE_CALL_SCREENING))
                            }
                        }
                    },
                    onNotifications = {
                        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                            notificationLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
                        }
                    },
                    onRefresh = { report = DeviceCapabilities.inspect(context) },
                )
            }
        }
        item {
            SectionCard(
                "AI answering needs carrier forwarding",
                "Android cannot answer a cellular call or capture its audio. RobinX AI answers through your " +
                    "provisioned cloud number, and your carrier forwards the call to it.",
            ) {
                Text(
                    "Open the settings screen after onboarding and confirm forwarding, so the screening service " +
                        "never rejects a call that cannot be answered.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                OutlinedButton(onClick = {
                    runCatching {
                        context.startActivity(
                            android.content.Intent(android.provider.Settings.ACTION_MANAGE_DEFAULT_APPS_SETTINGS)
                                .addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK)
                        )
                    }.onFailure {
                        // Older OEM builds may not expose the default-apps screen.
                        runCatching {
                            context.startActivity(
                                android.content.Intent(
                                    android.provider.Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                                    android.net.Uri.parse("package:" + context.packageName),
                                ).addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK)
                            )
                        }
                    }
                }) { Text("Open default apps settings") }
            }
        }
        item {
            if (report.blockers.isNotEmpty()) {
                SectionCard("Still to do") {
                    report.blockers.forEach {
                        Text("• $it", style = MaterialTheme.typography.bodySmall)
                    }
                }
            }
            Spacer(Modifier.height(12.dp))
            Button(
                onClick = {
                    scope.launch { onDone() }
                },
                modifier = Modifier.fillMaxWidth(),
            ) { Text("Continue to dashboard") }
            Text(
                "You can change these permissions any time in Account settings.",
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(top = 6.dp),
            )
        }
    }
}

@Composable
private fun PermissionRow(label: String, granted: Boolean) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Icon(
            if (granted) Icons.Outlined.CheckCircle else Icons.Outlined.RadioButtonUnchecked,
            contentDescription = null,
            tint = if (granted) RobinxCyan else MaterialTheme.colorScheme.onSurfaceVariant,
        )
        Text(label, Modifier.padding(start = 10.dp), style = MaterialTheme.typography.bodyMedium)
    }
}

@Composable
private fun PositionedButtons(onRole: () -> Unit, onNotifications: () -> Unit, onRefresh: () -> Unit) {
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(top = 6.dp)) {
        OutlinedButton(onClick = onRole) { Text("Screening role") }
        OutlinedButton(onClick = onNotifications) { Text("Notifications") }
        TextButton(onClick = onRefresh) { Text("Refresh") }
    }
}

@HiltViewModel
class ProfileViewModel @Inject constructor(
    private val authRepository: AuthRepository,
) : ViewModel() {
    var state by mutableStateOf<ProfileState>(ProfileState.Loading)
        private set

    init {
        viewModelScope.launch {
            state = authRepository.currentUser()
                .fold(
                    onSuccess = { ProfileState.Ready(it) },
                    onFailure = { ProfileState.Failed(it.message ?: "Could not load profile") },
                )
        }
    }

    sealed interface ProfileState {
        data object Loading : ProfileState
        data class Ready(val user: ai.robinx.data.remote.UserDto) : ProfileState
        data class Failed(val message: String) : ProfileState
    }
}

@Composable
fun ProfileScreen(onBack: () -> Unit, viewModel: ProfileViewModel = hiltViewModel()) {
    Column(Modifier.fillMaxSize().padding(20.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Text("Your profile", style = MaterialTheme.typography.headlineSmall)
        when (val state = viewModel.state) {
            is ProfileViewModel.ProfileState.Loading -> LoadingState()
            is ProfileViewModel.ProfileState.Failed -> ErrorState(state.message)
            is ProfileViewModel.ProfileState.Ready -> {
                SectionCard("Account") {
                    Text(state.user.displayName.ifBlank { "Unnamed" }, style = MaterialTheme.typography.titleMedium)
                    Text(state.user.email, style = MaterialTheme.typography.bodySmall)
                    Text(
                        "Plan: ${state.user.plan} • Languages: ${state.user.preferredLanguages.joinToString()}",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    Text(
                        "Assistant name: ${state.user.agentName} • Voice: ${state.user.agentVoice}",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
        }
        OutlinedButton(onClick = onBack, modifier = Modifier.fillMaxWidth()) { Text("Back") }
    }
}

