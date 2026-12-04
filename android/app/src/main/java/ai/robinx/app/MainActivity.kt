package ai.robinx.app

import ai.robinx.core.theme.RobinXTheme
import ai.robinx.app.navigation.RobinXNavigation
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.systemBars
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import dagger.hilt.android.AndroidEntryPoint

@AndroidEntryPoint
class MainActivity : ComponentActivity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val openCallId = intent?.getStringExtra("call_id")

        setContent {
            RobinXTheme(darkTheme = androidx.compose.foundation.isSystemInDarkTheme()) {
                Surface(Modifier.fillMaxSize()) {
                    val initialRoute = remember {
                        if (openCallId != null) "call/$openCallId" else "splash"
                    }
                    var useDark by remember { mutableStateOf(true) }
                    Box(Modifier.fillMaxSize()) {
                        RobinXNavigation(
                            startDestination = initialRoute,
                            darkTheme = useDark,
                            onThemeChange = { useDark = it },
                        )
                    }
                }
            }
        }
    }
}

@androidx.compose.runtime.Composable
private fun EmptyScaffold(content: @androidx.compose.runtime.Composable () -> Unit) {
    Scaffold(contentWindowInsets = WindowInsets.systemBars) { padding ->
        Box(Modifier.padding(padding).consumeWindowInsets(WindowInsets.systemBars)) { content() }
    }
}
