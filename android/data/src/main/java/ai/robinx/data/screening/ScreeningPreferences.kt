package ai.robinx.data.screening

import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import javax.inject.Inject
import javax.inject.Singleton

/**
 * Local screening configuration.
 *
 * `cloudNumber` is the RobinX (or carrier) number calls are forwarded to, and
 * `forwardingConfirmedAt` records that the owner has actually enabled
 * conditional forwarding with their carrier. The screening service only
 * rejects-to-forward when that confirmation exists, so a misconfigured device
 * never silently drops calls.
 */
@Singleton
class ScreeningPreferences @Inject constructor(
    private val dataStore: DataStore<Preferences>,
) {
    private object Keys {
        val CLOUD_NUMBER = stringPreferencesKey("cloud_number")
        val FORWARDING_CONFIRMED_AT = stringPreferencesKey("forwarding_confirmed_at")
        val AI_ENABLED = booleanPreferencesKey("ai_answering_enabled")
        val NOTIFY_UNKNOWN = booleanPreferencesKey("notify_unknown")
    }

    val cloudNumber = dataStore.data.map { it[Keys.CLOUD_NUMBER] }
    val aiEnabled = dataStore.data.map { it[Keys.AI_ENABLED] ?: false }
    val notifyUnknown = dataStore.data.map { it[Keys.NOTIFY_UNKNOWN] ?: true }

    suspend fun forwardingConfigured(): Boolean {
        val prefs = dataStore.data.first()
        val number = prefs[Keys.CLOUD_NUMBER]
        val confirmed = prefs[Keys.FORWARDING_CONFIRMED_AT]
        return !number.isNullOrBlank() && !confirmed.isNullOrBlank() && prefs[Keys.AI_ENABLED] == true
    }

    suspend fun setCloudNumber(number: String) {
        dataStore.edit { it[Keys.CLOUD_NUMBER] = number.trim() }
    }

    suspend fun confirmForwarding(enabled: Boolean) {
        dataStore.edit { prefs ->
            if (enabled) {
                prefs[Keys.FORWARDING_CONFIRMED_AT] = java.time.Instant.now().toString()
                prefs[Keys.AI_ENABLED] = true
            } else {
                prefs.remove(Keys.FORWARDING_CONFIRMED_AT)
                prefs[Keys.AI_ENABLED] = false
            }
        }
    }

    suspend fun setAiEnabled(enabled: Boolean) {
        dataStore.edit { it[Keys.AI_ENABLED] = enabled }
    }

    suspend fun setNotifyUnknown(enabled: Boolean) {
        dataStore.edit { it[Keys.NOTIFY_UNKNOWN] = enabled }
    }
}
