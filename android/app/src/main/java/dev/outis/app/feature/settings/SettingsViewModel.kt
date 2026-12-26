package dev.outis.app.feature.settings

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dev.outis.app.core.network.ApiException
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonElement

object SettingsLive {
    /** settings/bus.js default (`poll_seconds` 15). */
    const val POLL_MS = 15_000L
}

/** Server settings state: specs, values, pages; one save per key like the web cards. */
class SettingsViewModel(private val api: SettingsApi, val isAdmin: Boolean) : ViewModel() {
    /** The raw client, for the cards that call routes of their own. */
    val http get() = api.http

    var loading by mutableStateOf(true)
        private set
    var error by mutableStateOf<String?>(null)
        private set
    var specs by mutableStateOf<Map<String, SettingSpec>>(emptyMap())
        private set
    var pages by mutableStateOf<List<SettingsPage>>(emptyList())
        private set

    /** Pages of the Pages list (tabs a native screen draws are left out). */
    val listedPages: List<SettingsPage> get() = pages.filter { it.nativeRoute == null }

    /** Keys of web tab [tab] that its native admin screen draws as generic rows (empty for non-admins). */
    fun tabKeys(tab: String): List<String> = pages.firstOrNull { it.id == tab && it.nativeRoute != null }?.keys.orEmpty()
    var values by mutableStateOf<Map<String, JsonElement>>(emptyMap())
        private set
    val saving = mutableStateMapOf<String, Boolean>()
    var message by mutableStateOf<String?>(null)

    /** Per-user prefs (`GET /api/prefs`), any account; null until loaded. */
    var prefs by mutableStateOf<Map<String, JsonElement>?>(null)
        private set
    var prefsError by mutableStateOf<String?>(null)
        private set

    init {
        load()
        loadPrefs()
    }

    fun loadPrefs() {
        prefsError = null
        viewModelScope.launch {
            try {
                prefs = api.prefs()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                prefsError = e.userText("Could not load your preferences")
            }
        }
    }

    /** One per-user pref, shown at once and put back when the server refuses (memory/index.js `syncPrefToggle`). */
    fun setPref(key: String, value: JsonElement, done: String? = null) {
        val before = prefs.orEmpty()
        prefs = before + (key to value)
        saving["pref:$key"] = true
        viewModelScope.launch {
            try {
                val saved = api.setPref(key, value)
                prefs = prefs.orEmpty() + (key to saved)
                done?.let { message = it }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                prefs = before
                message = "Failed to save preference" + (": " + e.userText())
            } finally {
                saving.remove("pref:$key")
            }
        }
    }

    /** Settings page "Reset to defaults": each of the page's sections, as the web does (POST .../sections/{id}/reset). */
    fun resetSection(vararg ids: String) {
        viewModelScope.launch {
            try {
                val keys = ids.flatMap { api.resetSection(it) }
                values = api.values()
                message = if (keys.isEmpty()) "Already at the defaults" else "Reset ${keys.size} setting${if (keys.size == 1) "" else "s"}"
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                message = "Not reset: ${e.userText()}"
            }
        }
    }

    fun load() {
        loading = true
        error = null
        viewModelScope.launch {
            try {
                coroutineScope {
                    val s = async { api.specs() }
                    val v = async { api.values() }
                    val sec = async { if (isAdmin) attempt { api.sections() }.getOrNull() else null }
                    val list = s.await()
                    specs = list.associateBy { it.key }
                    values = v.await()
                    pages = SettingsParse.pages(list, sec.await())
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                error = e.userText("Could not load settings")
            } finally {
                loading = false
            }
        }
    }

    private var revision = 0L

    /**
     * Live reload (settings/bus.js:74-89): while Settings is on screen, ask which keys changed elsewhere
     * (the agent, an automation, the web) every [SettingsLive.POLL_MS] and reload the values when any did.
     * Admin only; stops on 401 / 403. The caller runs it only while the screen is RESUMED.
     */
    suspend fun watchChanges() {
        if (!isAdmin) return
        var last = 0L
        while (true) {
            val now = android.os.SystemClock.elapsedRealtime()
            if (last == 0L || dev.outis.app.core.platform.events.PollPolicy.due(dev.outis.app.core.platform.events.LiveEvents.streamUp, now - last, SettingsLive.POLL_MS, dev.outis.app.core.platform.events.PollPolicy.SETTINGS_STREAM_MS)) {
                last = now
                if (!checkChanges()) return
            }
            kotlinx.coroutines.delay(SettingsLive.POLL_MS)
        }
    }

    /** One change check; false = stop watching (signed out / not admin). */
    suspend fun checkChanges(): Boolean {
        if (!isAdmin) return false
        try {
            val (rev, keys) = api.changes(revision)
            val first = revision == 0L
            revision = rev
            if (!first && (keys == null || keys.isNotEmpty())) {
                if (keys == null) load() else values = api.values()
            }
        } catch (e: CancellationException) {
            throw e
        } catch (e: ApiException) {
            if (e.status == 401 || e.status == 403) return false
        } catch (_: Exception) {
        }
        return true
    }

    /** Whether the user can change [key] here: admins only (POST is admin-only), and the key was sent. */
    fun editable(key: String): Boolean = isAdmin && values.containsKey(key)

    fun save(key: String, value: JsonElement, done: (Boolean) -> Unit = {}) {
        saving[key] = true
        viewModelScope.launch {
            try {
                val patch = if (key == DynamicChoices.TTS) ttsPatch(value) else mapOf(key to value)
                val saved = api.save(patch)
                values = if (saved.isNotEmpty()) saved else values + patch
                done(true)
            } catch (e: CancellationException) {
                throw e
            } catch (e: ApiException) {
                message = e.userText()
                done(false)
            } catch (e: Exception) {
                message = "Not saved: ${e.userText()}"
                done(false)
            } finally {
                saving.remove(key)
            }
        }
    }

    /** A TTS provider pick with its reset voice and host model ([DynamicChoices.ttsPatch]). */
    private suspend fun ttsPatch(value: JsonElement): Map<String, JsonElement> {
        val p = (value as? kotlinx.serialization.json.JsonPrimitive)?.content.orEmpty()
        val models = if (p.startsWith("endpoint:")) {
            attempt { AdminApi(api.http).endpoints() }.getOrNull()
                ?.firstOrNull { "endpoint:${it.id}" == p }?.models
        } else null
        val cur = (values["tts_model"] as? kotlinx.serialization.json.JsonPrimitive)?.content.orEmpty()
        return DynamicChoices.ttsPatch(p, models, cur)
    }
}
