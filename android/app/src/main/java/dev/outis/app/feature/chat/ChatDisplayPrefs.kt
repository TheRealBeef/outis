package dev.outis.app.feature.chat

import dev.outis.app.core.ui.attempt
import android.content.Context
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.network.ServerPrefs
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull

/**
 * The web's chat display settings (Settings > Appearance, static/index.html:2212-2226), shared through the
 * `web_view` pref (`{localStorage key: text}`, src/constants.WEB_VIEW_PREF_PARTS; PUT merges a patch):
 * - Text-only Emojis: `outis-ui-visibility` JSON `"text-emojis": true` (default off; app.js:2863 deEmojify);
 * - Thinking Process: `"show-thinking"` (default on). Reasoning a model sent is always shown; off only shows it
 *   as one compact line (tap still opens it);
 * - Sensitive Blur: `outis-sensitive-blur` `"on"` / `"off"` (default off; chat/censor.js).
 * The device keeps the last values for first paint.
 */
object ChatDisplayPrefs {
    data class Values(val textEmojis: Boolean = false, val showThinking: Boolean = true, val blur: Boolean = false)

    private const val VIS = "outis-ui-visibility"
    private const val BLUR = "outis-sensitive-blur"
    private val _values = MutableStateFlow(Values())
    val values: StateFlow<Values> = _values.asStateFlow()
    private var visRaw: JsonObject = JsonObject(emptyMap())
    private var loadedLocal = false

    private fun prefs(ctx: Context) = ctx.getSharedPreferences("outis_chat_view", Context.MODE_PRIVATE)

    fun loadLocal(ctx: Context) {
        if (loadedLocal) return
        loadedLocal = true
        val p = prefs(ctx)
        _values.value = Values(p.getBoolean("text_emojis", false), p.getBoolean("show_thinking", true), p.getBoolean("sensitive_blur", false))
    }

    /** Parses the `web_view` value (pure, unit-tested). */
    fun parse(webView: JsonObject?, fallback: Values): Pair<Values, JsonObject> {
        val visText = (webView?.get(VIS) as? JsonPrimitive)?.contentOrNull
        val vis = visText?.let { attempt { OutisJson.parseToJsonElement(it) as? JsonObject }.getOrNull() } ?: JsonObject(emptyMap())
        fun flag(k: String, def: Boolean) = (vis[k] as? JsonPrimitive)?.booleanOrNull ?: def
        val blur = (webView?.get(BLUR) as? JsonPrimitive)?.contentOrNull
        return Values(
            textEmojis = if (visText != null) flag("text-emojis", false) else fallback.textEmojis,
            showThinking = if (visText != null) flag("show-thinking", true) else fallback.showThinking,
            blur = if (blur != null) blur == "on" else fallback.blur,
        ) to vis
    }

    suspend fun refresh(ctx: Context, api: OutisApi) {
        loadLocal(ctx)
        val v = attempt { ServerPrefs(api).get(ServerPrefs.WEB_VIEW) as? JsonObject }.getOrNull() ?: return
        val (vals, vis) = parse(v, _values.value)
        visRaw = vis
        store(ctx, vals)
    }

    private fun store(ctx: Context, v: Values) {
        _values.value = v
        prefs(ctx).edit().putBoolean("text_emojis", v.textEmojis).putBoolean("show_thinking", v.showThinking).putBoolean("sensitive_blur", v.blur).apply()
    }

    suspend fun set(ctx: Context, api: OutisApi, change: (Values) -> Values) {
        val next = change(_values.value)
        store(ctx, next)
        visRaw = JsonObject(visRaw + mapOf("text-emojis" to JsonPrimitive(next.textEmojis), "show-thinking" to JsonPrimitive(next.showThinking)))
        ServerPrefs(api).putSoft(ServerPrefs.WEB_VIEW, JsonObject(mapOf(VIS to JsonPrimitive(visRaw.toString()), BLUR to JsonPrimitive(if (next.blur) "on" else "off"))))
    }

    /** app.js deEmojify / emojiToText: emoji become `:name:` (the Unicode name; the web keeps a short map). */
    fun deEmojify(text: String): String {
        if (text.none { Character.isSurrogate(it) || it.code in 0x2190..0x2BFF }) return text
        val sb = StringBuilder()
        var i = 0
        while (i < text.length) {
            val cp = text.codePointAt(i)
            val n = Character.charCount(cp)
            if (isEmoji(cp)) {
                sb.append(':').append(Character.getName(cp)?.lowercase() ?: "emoji").append(':')
            } else if (cp != 0xFE0F && cp != 0x200D) sb.appendCodePoint(cp)
            i += n
        }
        return sb.toString()
    }

    private val CODE = Regex("(```[\\s\\S]*?(?:```|$)|`[^`\n]*`)")

    /** [deEmojify] outside code fences and inline code. */
    fun deEmojifyMarkdown(md: String): String {
        val code = CODE
        val out = StringBuilder()
        var last = 0
        code.findAll(md).forEach { m -> out.append(deEmojify(md.substring(last, m.range.first))).append(m.value); last = m.range.last + 1 }
        out.append(deEmojify(md.substring(last)))
        return out.toString()
    }

    private fun isEmoji(cp: Int) = cp in 0x1F300..0x1FAFF || cp in 0x2600..0x27BF || cp in 0x1F000..0x1F2FF || cp in 0x2B00..0x2BFF
}
