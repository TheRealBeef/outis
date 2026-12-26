package dev.outis.app.feature.settings

import dev.outis.app.core.ui.attempt
import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.emptyPreferences
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.network.ServerUrl
import dev.outis.app.core.platform.ServerFailover
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.catch
import kotlinx.coroutines.flow.map
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull

private val Context.outisAppPrefs: DataStore<Preferences> by preferencesDataStore(name = "outis_app_prefs")

/**
 * App-only settings that Settings owns, one DataStore file `outis_app_prefs` ([AppPrefs.get]).
 *
 * The keys the shell and platform layer read live in their store instead
 * (`core/platform/ShellPrefs.kt`, file `outis_shell`), and Settings > App writes them there:
 * - `biometric_lock` (Boolean, default false): lock on app open; the platform layer enforces it.
 * - `server_urls` (JSON list): alternate server URLs, tried in order after the primary by
 *   `core/platform/ServerFailover` (https or tailnet-http only).
 * - `nav_slots` (JSON list of 3 feature keys, Today / Tasks / Wiki slot order): see [NavSlots].
 *
 * Keys here:
 * - `device_name` (String): the name used at the next sign-in (default: the phone model).
 * - `dynamic_color` (Boolean, default false): Material You colours instead of the Outis theme.
 * - `follow_system_theme` (Boolean, default false): the server theme's light or dark variant follows the phone's dark mode.
 */
class AppPrefs private constructor(private val context: Context) {
    private val data: Flow<Preferences> = context.outisAppPrefs.data.catch { emit(emptyPreferences()) }

    val deviceName: Flow<String?> = data.map { it[DEVICE_NAME]?.takeIf(String::isNotBlank) }
    val dynamicColor: Flow<Boolean> = data.map { it[DYNAMIC_COLOR] ?: false }
    val followSystemTheme: Flow<Boolean> = data.map { it[FOLLOW_SYSTEM] ?: false }

    suspend fun setDeviceName(name: String) = context.outisAppPrefs.edit {
        if (name.isBlank()) it.remove(DEVICE_NAME) else it[DEVICE_NAME] = name.trim()
    }
    suspend fun setDynamicColor(on: Boolean) = context.outisAppPrefs.edit { it[DYNAMIC_COLOR] = on }
    suspend fun setFollowSystemTheme(on: Boolean) = context.outisAppPrefs.edit { it[FOLLOW_SYSTEM] = on }

    companion object {
        val DEVICE_NAME = stringPreferencesKey("device_name")
        val DYNAMIC_COLOR = booleanPreferencesKey("dynamic_color")
        val FOLLOW_SYSTEM = booleanPreferencesKey("follow_system_theme")

        @Volatile private var instance: AppPrefs? = null

        fun get(context: Context): AppPrefs =
            instance ?: synchronized(this) {
                instance ?: AppPrefs(context.applicationContext).also { instance = it }
            }
    }
}

/**
 * The configurable bottom-bar slots (§3.5): which features sit in the Today / Tasks / Wiki
 * positions. Stored as a JSON list of three feature keys in ShellPrefs `nav_slots`.
 */
object NavSlots {
    val DEFAULT = listOf("today", "tasks", "notes")
    val SLOT_NAMES = listOf("First slot (Today)", "Second slot (Tasks)", "Third slot (Wiki)")

    /** Feature keys that may sit in a slot (everything but Settings, which stays under More). */
    val CHOOSABLE = listOf(
        "today", "tasks", "notes", "email", "messages", "library", "research", "projects", "memory", "skills",
        "entities", "automations", "trust", "workspace", "gallery", "studio", "vault", "theme",
    )

    /**
     * Three distinct choosable keys from a JSON list, a `{"today":k,"tasks":k,"notes":k}` object or
     * a comma list. Unknown, missing or repeated entries fall back to the default slot, or to the
     * first free key when the default is already taken.
     */
    fun parse(raw: String?): List<String> {
        val given: List<String?> = run {
            if (raw.isNullOrBlank()) return@run emptyList()
            when (val el = attempt { OutisJson.parseToJsonElement(raw) }.getOrNull()) {
                is JsonArray -> el.map { (it as? JsonPrimitive)?.contentOrNull }
                is JsonObject -> DEFAULT.map { (el[it] as? JsonPrimitive)?.contentOrNull }
                else -> raw.split(',').map(String::trim)
            }
        }
        val out = mutableListOf<String>()
        for (i in 0 until 3) {
            val k = given.getOrNull(i)
            out += if (k != null && k in CHOOSABLE && k !in out) k else DEFAULT[i]
        }
        for (i in out.indices) {
            if (out.indexOf(out[i]) != i) out[i] = CHOOSABLE.first { it !in out }
        }
        return out
    }

    /** [keys] with slot [index] set to [key]; a key already in another slot swaps places. */
    fun withSlot(keys: List<String>, index: Int, key: String): List<String> {
        val out = parse(JsonArray(keys.map { JsonPrimitive(it) }).toString()).toMutableList()
        val other = out.indexOf(key)
        if (other >= 0 && other != index) out[other] = out[index]
        out[index] = key
        return out
    }
}

/** Settings > App > Server URLs: checks for an alternate URL before it is stored. */
object AlternateUrls {
    sealed interface Check {
        data class Ok(val url: String) : Check
        data class Refused(val reason: String) : Check
    }

    /** Normalise and check [input]; [existing] = primary + alternates already stored. */
    fun check(input: String, existing: List<String>): Check {
        val url = when (val r = ServerUrl.normalise(input)) {
            is ServerUrl.Result.Ok -> r.url
            is ServerUrl.Result.Invalid -> return Check.Refused(r.reason)
        }
        if (existing.any { it.trimEnd('/') == url }) return Check.Refused("That address is already in the list")
        if (!ServerFailover.isSafeFallback(url)) {
            return Check.Refused(
                if (ServerUrl.classify(url) == ServerUrl.Exposure.PRIVATE_LAN) {
                    "An http LAN address is never used as a fallback: on another network the same address can be someone else's machine. Use https or the tailnet address."
                } else {
                    "Plain http over the internet would send your sign-in in clear text. Use https."
                },
            )
        }
        return Check.Ok(url)
    }

    fun move(list: List<String>, from: Int, to: Int): List<String> {
        if (from !in list.indices || to !in list.indices) return list
        val m = list.toMutableList()
        val x = m.removeAt(from)
        m.add(to, x)
        return m
    }
}
