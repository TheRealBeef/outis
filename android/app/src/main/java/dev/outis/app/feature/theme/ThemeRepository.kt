package dev.outis.app.feature.theme

import dev.outis.app.core.ui.attempt
import android.content.Context
import android.util.Log
import dev.outis.app.AppContainer
import dev.outis.app.OutisApp
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.ui.OutisThemeState
import dev.outis.app.feature.settings.AppPrefs
import io.ktor.client.statement.bodyAsText
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

/**
 * The app's theme state source. Reads the active Outis theme from the server's prefs
 * (`GET /api/prefs/theme`, `GET /api/prefs/custom-themes`; src/settings/routes/prefs.py:152-174) whenever
 * the account signs in or changes, caches the record for the next cold start (no flash of the
 * default theme), and writes a pick back the way the web does (`PUT /api/prefs/theme {value}`,
 * static/js/ui/theme/index.js:1016-1025). [OutisThemeState] carries the result to `OutisTheme`.
 */
class ThemeRepository private constructor(context: Context) {
    private val app = context.applicationContext
    private val cache = app.getSharedPreferences("outis_theme_cache", Context.MODE_PRIVATE)
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var started = false

    private val _record = MutableStateFlow<JsonElement?>(null)
    /** The saved `theme` pref record (`{name, colors, layout?, ...}`), or null for the default. */
    val record: StateFlow<JsonElement?> = _record.asStateFlow()

    private val _customs = MutableStateFlow<List<ThemeChoice>>(emptyList())
    val customs: StateFlow<List<ThemeChoice>> = _customs.asStateFlow()

    private val _customsRaw = MutableStateFlow(JsonObject(emptyMap()))
    /** The raw `custom-themes` pref (`{name: entry}`, list order kept). */
    val customsRaw: StateFlow<JsonObject> = _customsRaw.asStateFlow()
    @Volatile private var customsSet = false

    init {
        cache.getString(KEY_RECORD, null)?.let { raw ->
            attempt { OutisJson.parseToJsonElement(raw) }.getOrNull()?.let(::applyRecord)
        }
        // custom presets: only the Theme screen shows them, so parsed off Main; a refresh that lands first wins
        scope.launch {
            cache.getString(KEY_CUSTOMS, null)?.let { raw ->
                val el = attempt { OutisJson.parseToJsonElement(raw) }.getOrNull()
                if (!customsSet) setCustoms(el)
            }
        }
        OutisThemeState.dynamicColor.value = cache.getBoolean(KEY_DYNAMIC, false)
        OutisThemeState.followSystem.value = cache.getBoolean(KEY_FOLLOW_SYSTEM, false)
    }

    private val container: AppContainer? get() = (app as? OutisApp)?.container

    /** Idempotent: follow sign-in changes and the Material You switch. */
    fun start() {
        if (started) return
        started = true
        val c = container ?: return
        scope.launch {
            c.store.account
                .map { it.serverUrl to it.token }
                .distinctUntilChanged()
                .collect { (url, token) -> if (!url.isNullOrBlank() && !token.isNullOrBlank()) refresh() }
        }
        scope.launch {
            AppPrefs.get(app).dynamicColor.distinctUntilChanged().collect { on ->
                OutisThemeState.dynamicColor.value = on
                cache.edit().putBoolean(KEY_DYNAMIC, on).apply()
            }
        }
        scope.launch {
            AppPrefs.get(app).followSystemTheme.distinctUntilChanged().collect { on ->
                OutisThemeState.followSystem.value = on
                cache.edit().putBoolean(KEY_FOLLOW_SYSTEM, on).apply()
            }
        }
    }

    /** Re-read the theme prefs; failures keep the cached theme. */
    suspend fun refresh(): Result<Unit> = attempt {
        val api = container?.api ?: return@attempt
        val prefs = dev.outis.app.core.network.ServerPrefs(api)
        val theme = prefs.get("theme")
        val customs = prefs.get("custom-themes")
        val rec = theme?.takeIf { it !is JsonNull }
        applyRecord(rec)
        cache.edit().apply { if (rec == null) remove(KEY_RECORD) else putString(KEY_RECORD, rec.toString()) }.apply()
        setCustoms(customs)
        if (customs != null && customs !is JsonNull) cache.edit().putString(KEY_CUSTOMS, customs.toString()).apply()
    }.onFailure { Log.d(TAG, "theme prefs not loaded: $it") }

    /** The active theme's name ("dark" when nothing is saved). */
    fun activeName(rec: JsonElement? = _record.value): String =
        ((rec as? JsonObject)?.get("name") as? JsonPrimitive)?.content ?: ThemeCatalog.DEFAULT

    /**
     * Pick [choice]: shown at once, then saved to the server pref. Like the web's
     * applyThemeByName, the layout stays (it is a separate choice); the record's colours become
     * the theme's. Font / density / style of a preset travel with it; a built-in's are resolved
     * by name on the web. Reverts and returns the error when the save fails.
     */
    suspend fun pick(choice: ThemeChoice): Result<Unit> {
        val before = _record.value
        val next = recordFor(before, choice)
        applyRecord(next)
        return attempt {
            val api = container?.api ?: error("Not signed in")
            api.putJson("/api/prefs/theme", JsonObject(mapOf("value" to next)))
            cache.edit().putString(KEY_RECORD, next.toString()).apply()
            Unit
        }.onFailure { applyRecord(before) }
    }

    private fun setCustoms(value: JsonElement?) {
        customsSet = true
        _customsRaw.value = value as? JsonObject ?: JsonObject(emptyMap())
        _customs.value = ThemeCatalog.customs(value)
    }

    /**
     * Store the whole preset map, as the web's `_syncCustomThemesToServer` (ui/theme/index.js:328-337:
     * `PUT /api/prefs/custom-themes {value}`). Shown at once; put back when the save fails.
     */
    suspend fun saveCustoms(next: JsonObject): Result<Unit> {
        val before = _customsRaw.value
        setCustoms(next)
        return attempt {
            val api = container?.api ?: error("Not signed in")
            api.putJson("/api/prefs/custom-themes", JsonObject(mapOf("value" to next)))
            cache.edit().putString(KEY_CUSTOMS, next.toString()).apply()
            Unit
        }.onFailure { setCustoms(before) }
    }

    /**
     * Save [colors] as the active theme under [name] (ui/theme/index.js `save`: `{name, colors, ...look}`),
     * keeping the record's look (font, density, style, layout). [look] overrides look keys.
     */
    suspend fun saveRecord(name: String, colors: JsonObject, look: Map<String, JsonElement> = emptyMap()): Result<Unit> {
        val before = _record.value
        val out = LinkedHashMap<String, JsonElement>()
        out["name"] = JsonPrimitive(name)
        out["colors"] = JsonObject(colors.filterKeys { it in ThemePresets.COLOR_KEYS || it == "advanced" })
        val old = before as? JsonObject
        for (k in LOOK_KEYS) (look[k] ?: old?.get(k))?.takeIf { it !is JsonNull }?.let { out[k] = it }
        val next = JsonObject(out)
        applyRecord(next)
        return attempt {
            val api = container?.api ?: error("Not signed in")
            api.putJson("/api/prefs/theme", JsonObject(mapOf("value" to next)))
            cache.edit().putString(KEY_RECORD, next.toString()).apply()
            Unit
        }.onFailure { applyRecord(before) }
    }

    private fun applyRecord(rec: JsonElement?) {
        _record.value = rec
        OutisThemeState.tokens.value = ThemeCatalog.tokensOfRecord(rec)
        OutisThemeState.font.value = ThemeCatalog.fontOfRecord(rec)
    }

    companion object {
        private const val TAG = "ThemeRepository"
        private const val KEY_RECORD = "record"
        private const val KEY_CUSTOMS = "customs"
        private const val KEY_DYNAMIC = "dynamic"
        private const val KEY_FOLLOW_SYSTEM = "follow_system"
        private val LOOK_KEYS = listOf("font", "density", "bgPattern", "bgEffectColor", "bgEffectIntensity", "bgEffectSize", "bgEffectSpeed", "frosted", "style", "layout")

        @Volatile private var instance: ThemeRepository? = null

        fun get(context: Context): ThemeRepository =
            instance ?: synchronized(this) {
                instance ?: ThemeRepository(context).also { instance = it }
            }

        /** The record to save for [choice], keeping [old]'s layout (static/js/ui/theme/index.js:726-744). */
        fun recordFor(old: JsonElement?, choice: ThemeChoice): JsonObject {
            val out = LinkedHashMap<String, JsonElement>()
            out["name"] = JsonPrimitive(choice.name)
            out["colors"] = choice.colors
            if (choice.custom) {
                for (k in listOf("font", "density", "style")) choice.colors[k]?.let { out[k] = it }
            }
            (old as? JsonObject)?.get("layout")?.let { out["layout"] = it }
            return JsonObject(out)
        }
    }
}
