package ai.robinx.app.navigation

import ai.robinx.core.theme.RobinxCyan
import ai.robinx.feature.ai.AiSettingsScreen
import ai.robinx.feature.ai.BusinessAssistantScreen
import ai.robinx.feature.ai.KnowledgeBaseScreen
import ai.robinx.feature.ai.LanguageSelectionScreen
import ai.robinx.feature.ai.VoiceSelectionScreen
import ai.robinx.feature.calls.CallDetailScreen
import ai.robinx.feature.calls.CallHistoryScreen
import ai.robinx.feature.calls.ContactsScreen
import ai.robinx.feature.calls.LiveCallScreen
import ai.robinx.feature.calls.SummaryScreen
import ai.robinx.feature.calls.TranscriptScreen
import ai.robinx.feature.dashboard.AnalyticsScreen
import ai.robinx.feature.dashboard.HomeScreen
import ai.robinx.feature.dashboard.NotificationsScreen
import ai.robinx.feature.dashboard.SubscriptionScreen
import ai.robinx.feature.onboarding.AuthScreen
import ai.robinx.feature.onboarding.OnboardingScreen
import ai.robinx.feature.onboarding.PermissionsScreen
import ai.robinx.feature.onboarding.ProfileScreen
import ai.robinx.feature.onboarding.SplashScreen
import ai.robinx.feature.settings.AccountScreen
import ai.robinx.feature.settings.PrivacyScreen
import ai.robinx.feature.settings.RulesScreen
import ai.robinx.feature.settings.ScreeningConfigScreen
import ai.robinx.feature.settings.SupportScreen
import ai.robinx.feature.settings.UnknownCallerRulesScreen
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.AutoAwesome
import androidx.compose.material.icons.outlined.Call
import androidx.compose.material.icons.outlined.Home
import androidx.compose.material.icons.outlined.Tune
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.navigation.NavGraph.Companion.findStartDestination
import androidx.navigation.NavHostController
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.compose.rememberNavController

object Routes {
    const val SPLASH = "splash"
    const val ONBOARDING = "onboarding"
    const val AUTH = "auth"
    const val PERMISSIONS = "permissions"
    const val HOME = "home"
    const val CALLS = "calls"
    const val AI = "ai"
    const val SETTINGS = "settings"
    const val PROFILE = "profile"
    const val ANALYTICS = "analytics"
    const val NOTIFICATIONS = "notifications"
    const val SUBSCRIPTION = "subscription"
    const val CONTACTS = "contacts"
    const val KNOWLEDGE = "knowledge"
    const val BUSINESS = "business"
    const val VOICE = "voice"
    const val LANGUAGES = "languages"
    const val PRIVACY = "privacy"
    const val ACCOUNT = "account"
    const val SUPPORT = "support"
    const val SCREENING = "screening"
    const val UNKNOWN_RULES = "unknown-rules"
    const val RULES = "rules"
    const val CALL_DETAIL = "call/{id}"
    const val CALL_LIVE = "call/{id}/live"
    const val CALL_TRANSCRIPT = "call/{id}/transcript"
    const val CALL_SUMMARY = "call/{id}/summary"

    fun callDetail(id: String) = "call/$id"
    fun callLive(id: String) = "call/$id/live"
    fun callTranscript(id: String) = "call/$id/transcript"
    fun callSummary(id: String) = "call/$id/summary"
}

private data class Tab(val route: String, val label: String, val icon: ImageVector)

private val TABS = listOf(
    Tab(Routes.HOME, "Home", Icons.Outlined.Home),
    Tab(Routes.CALLS, "Calls", Icons.Outlined.Call),
    Tab(Routes.AI, "Assistant", Icons.Outlined.AutoAwesome),
    Tab(Routes.SETTINGS, "Settings", Icons.Outlined.Tune),
)

@Composable
fun RobinXNavigation(
    startDestination: String,
    darkTheme: Boolean,
    onThemeChange: (Boolean) -> Unit,
    navController: NavHostController = rememberNavController(),
) {
    val backStack by navController.currentBackStackEntryAsState()
    val currentRoute = backStack?.destination?.route
    val showTabs = TABS.any { it.route == currentRoute }

    fun open(route: String) {
        navController.navigate(route) { launchSingleTop = true }
    }

    Scaffold(
        containerColor = androidx.compose.material3.MaterialTheme.colorScheme.background,
        bottomBar = {
            if (showTabs) {
                NavigationBar {
                    TABS.forEach { tab ->
                        NavigationBarItem(
                            selected = currentRoute == tab.route,
                            onClick = {
                                navController.navigate(tab.route) {
                                    popUpTo(navController.graph.findStartDestination().id) {
                                        saveState = true
                                    }
                                    launchSingleTop = true
                                    restoreState = true
                                }
                            },
                            icon = { Icon(tab.icon, contentDescription = null) },
                            label = { Text(tab.label) },
                        )
                    }
                }
            }
        },
    ) { padding ->
        NavHost(
            navController = navController,
            startDestination = startDestination,
            modifier = Modifier.padding(padding),
        ) {
            composable(Routes.SPLASH) {
                SplashScreen(
                    onContinue = {
                        navController.navigate(Routes.ONBOARDING) { popUpTo(Routes.SPLASH) { inclusive = true } }
                    }
                )
            }
            composable(Routes.ONBOARDING) {
                OnboardingScreen(onContinue = { open(Routes.AUTH) })
            }
            composable(Routes.AUTH) {
                AuthScreen(
                    onAuthenticated = {
                        navController.navigate(Routes.PERMISSIONS) { popUpTo(Routes.AUTH) { inclusive = true } }
                    },
                    onSkipToDemo = { open(Routes.PERMISSIONS) },
                )
            }
            composable(Routes.PERMISSIONS) {
                PermissionsScreen(onDone = {
                    navController.navigate(Routes.HOME) {
                        popUpTo(Routes.PERMISSIONS) { inclusive = true }
                    }
                })
            }
            composable(Routes.HOME) {
                HomeScreen(
                    onOpenCall = { open(Routes.callDetail(it)) },
                    onNavigate = { open(it) },
                )
            }
            composable(Routes.CALLS) {
                CallHistoryScreen(onOpenCall = { open(Routes.callDetail(it)) })
            }
            composable(Routes.CALL_DETAIL) { entry ->
                val id = entry.arguments?.getString("id") ?: return@composable
                CallDetailScreen(
                    callId = id,
                    onBack = { navController.popBackStack() },
                    onOpenTranscript = { open(Routes.callTranscript(id)) },
                    onOpenSummary = { open(Routes.callSummary(id)) },
                    onLive = { open(Routes.callLive(id)) },
                )
            }
            composable(Routes.CALL_LIVE) { entry ->
                val id = entry.arguments?.getString("id") ?: return@composable
                LiveCallScreen(callId = id, onBack = { navController.popBackStack() })
            }
            composable(Routes.CALL_TRANSCRIPT) { entry ->
                val id = entry.arguments?.getString("id") ?: return@composable
                TranscriptScreen(callId = id, onBack = { navController.popBackStack() })
            }
            composable(Routes.CALL_SUMMARY) { entry ->
                val id = entry.arguments?.getString("id") ?: return@composable
                SummaryScreen(callId = id, onBack = { navController.popBackStack() })
            }
            composable(Routes.AI) {
                AiSettingsScreen(
                    onBack = { navController.popBackStack() },
                    onOpen = { open(it) },
                )
            }
            composable(Routes.VOICE) { VoiceSelectionScreen(onBack = { navController.popBackStack() }) }
            composable(Routes.LANGUAGES) { LanguageSelectionScreen(onBack = { navController.popBackStack() }) }
            composable(Routes.KNOWLEDGE) { KnowledgeBaseScreen(onBack = { navController.popBackStack() }) }
            composable(Routes.BUSINESS) { BusinessAssistantScreen(onBack = { navController.popBackStack() }) }
            composable(Routes.SETTINGS) {
                ScreeningConfigScreen(
                    onBack = { navController.popBackStack() },
                    onOpen = { open(it) },
                    onThemeChange = onThemeChange,
                    darkTheme = darkTheme,
                )
            }
            composable(Routes.SCREENING) { UnknownCallerRulesScreen(onBack = { navController.popBackStack() }) }
            composable(Routes.UNKNOWN_RULES) { RulesScreen(onBack = { navController.popBackStack() }) }
            composable(Routes.CONTACTS) { ContactsScreen(onBack = { navController.popBackStack() }) }
            composable(Routes.NOTIFICATIONS) { NotificationsScreen(onBack = { navController.popBackStack() }, onOpenCall = { open(Routes.callDetail(it)) }) }
            composable(Routes.ANALYTICS) { AnalyticsScreen(onBack = { navController.popBackStack() }) }
            composable(Routes.SUBSCRIPTION) { SubscriptionScreen(onBack = { navController.popBackStack() }) }
            composable(Routes.PRIVACY) { PrivacyScreen(onBack = { navController.popBackStack() }) }
            composable(Routes.ACCOUNT) { AccountScreen(onBack = { navController.popBackStack() }, onProfile = { open(Routes.PROFILE) }) }
            composable(Routes.PROFILE) { ProfileScreen(onBack = { navController.popBackStack() }) }
            composable(Routes.SUPPORT) { SupportScreen(onBack = { navController.popBackStack() }) }
        }
    }
}

@Suppress("unused")
private val brandAccent = RobinxCyan
