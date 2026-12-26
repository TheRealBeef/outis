package dev.outis.app.core.platform

import dev.outis.app.core.ui.attempt
import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import dev.outis.app.core.network.OutisJson
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.catch
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull

private val Context.shellStore: DataStore<Preferences> by preferencesDataStore(name = "outis_shell")

/**
 * App-level preferences shared by the shell, platform integration and the Settings screens
 * (`container.shellPrefs`). One DataStore file (`outis_shell`); the account lives in SessionStore.
 *
 * Keys other agents write (read defensively here, wrong types fall back to the default):
 * - `biometric_lock` (Boolean, default false): ask for the fingerprint / screen lock on app open.
 * - `server_urls` (String, JSON list of base URLs): alternates tried in order after the primary.
 * - `nav_slots` (String, JSON list of 3 feature keys, or `{"today":k,"tasks":k,"notes":k}`).
 *
 * Keys owned by the platform layer: `server_features`, `push_*`, `needs_you_last_total`,
 * `notify_feed_last_id`, `events_mode`, `events_seen_ids`.
 */
class ShellPrefs(private val context: Context) {

    private val data: Flow<Preferences> = context.shellStore.data.catch { emit(androidx.datastore.preferences.core.emptyPreferences()) }

    val biometricLock: Flow<Boolean> = data.map { p -> readBool(p, BIOMETRIC_LOCK) }
    val serverUrls: Flow<List<String>> = data.map { p -> parseUrlList(rawString(p, SERVER_URLS_RAW.name)) }
    val navSlots: Flow<String?> = data.map { p -> rawString(p, NAV_SLOTS.name) }
    val serverFeatures: Flow<Set<String>> = data.map { p -> parseStringList(rawString(p, SERVER_FEATURES.name)).toSet() }

    suspend fun biometricLockNow(): Boolean = biometricLock.first()
    suspend fun serverUrlsNow(): List<String> = serverUrls.first()
    suspend fun featuresNow(): Set<String> = serverFeatures.first()

    suspend fun setBiometricLock(on: Boolean) = context.shellStore.edit { it[BIOMETRIC_LOCK] = on }
    suspend fun setServerUrls(urls: List<String>) =
        context.shellStore.edit { it[SERVER_URLS_RAW] = JsonArray(urls.map { u -> JsonPrimitive(u) }).toString() }
    suspend fun setNavSlots(keys: List<String>) =
        context.shellStore.edit { it[NAV_SLOTS] = JsonArray(keys.map { k -> JsonPrimitive(k) }).toString() }
    suspend fun setServerFeatures(features: Collection<String>) =
        context.shellStore.edit { it[SERVER_FEATURES] = JsonArray(features.map { f -> JsonPrimitive(f) }).toString() }

    suspend fun getString(key: String): String? = rawString(data.first(), key)
    /** A raw string key as a flow (e.g. `events_mode`). */
    fun stringFlow(key: String): Flow<String?> = data.map { p -> rawString(p, key) }
    suspend fun putString(key: String, value: String?) = context.shellStore.edit {
        val k = stringPreferencesKey(key)
        if (value == null) it.remove(k) else it[k] = value
    }

    companion object {
        val BIOMETRIC_LOCK = booleanPreferencesKey("biometric_lock")
        val SERVER_URLS_RAW = stringPreferencesKey("server_urls")
        val NAV_SLOTS = stringPreferencesKey("nav_slots")
        val SERVER_FEATURES = stringPreferencesKey("server_features")

        /** A key written with another type throws ClassCastException on read; treat that as unset. */
        private fun raw(p: Preferences, name: String): Any? =
            p.asMap().entries.firstOrNull { it.key.name == name }?.value

        private fun rawString(p: Preferences, name: String): String? = when (val v = raw(p, name)) {
            is String -> v
            is Set<*> -> JsonArray(v.map { JsonPrimitive(it.toString()) }).toString()
            else -> null
        }

        private fun readBool(p: Preferences, key: Preferences.Key<Boolean>): Boolean = when (val v = raw(p, key.name)) {
            is Boolean -> v
            is String -> v.toBooleanStrictOrNull() ?: false
            is Int -> v != 0
            else -> false
        }

        /** JSON list of strings; a bare string is one entry; anything else is empty. */
        fun parseStringList(raw: String?): List<String> {
            if (raw.isNullOrBlank()) return emptyList()
            val el = attempt { OutisJson.parseToJsonElement(raw) }.getOrNull()
                ?: return listOf(raw.trim())
            return when (el) {
                is JsonArray -> el.mapNotNull { (it as? JsonPrimitive)?.contentOrNull?.trim()?.takeIf(String::isNotEmpty) }
                is JsonPrimitive -> listOfNotNull(el.contentOrNull?.trim()?.takeIf(String::isNotEmpty))
                is JsonObject -> emptyList()
            }
        }

        fun parseUrlList(raw: String?): List<String> = parseStringList(raw)
    }
}
