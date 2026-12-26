package dev.outis.app.feature.chat

import android.content.Context

/**
 * Speech engine choice (static/js/speech/engines.js): Auto / On this device / On the server, per user
 * (`/api/prefs/speech`) with this phone's own override. On-device STT is the platform's on-device
 * recognizer only (API 31+), never the cloud recognizer; without it the server's engine is used.
 */
object SpeechEngines {
    enum class Engine { DEVICE, SERVER, NONE }

    data class Pref(val stt: String = "auto", val tts: String = "auto", val micMode: String = "hold")

    data class Choice(val engine: Engine, val fellBack: Boolean = false, val reason: String = "") {
        val where: String get() = when (engine) {
            Engine.DEVICE -> "Audio stays on this phone."
            Engine.SERVER -> "Audio goes to your Outis server only."
            Engine.NONE -> ""
        }

        fun describe(): String = when (engine) {
            Engine.NONE -> reason.ifEmpty { "Off" }
            else -> (if (engine == Engine.DEVICE) "On this phone. " else "On the server. ") + where +
                (if (fellBack && reason.isNotEmpty()) " Fell back: $reason" else "")
        }
    }

    val ENGINES = listOf("auto", "device", "server")
    val MIC_MODES = listOf("hold", "toggle")

    private fun valid(v: String?, allowed: List<String>, default: String) = v?.takeIf { it in allowed } ?: default

    /** Server pref then this phone's override (empty = follow the account). */
    fun merge(user: Pref, local: Pref?): Pref = local ?: user

    fun parse(stt: String?, tts: String?, mic: String?): Pref =
        Pref(valid(stt, ENGINES, "auto"), valid(tts, ENGINES, "auto"), valid(mic, MIC_MODES, "hold"))

    /**
     * @param enabled Settings > Voice > Speech to text on
     * @param serverOk the server has an engine (`/api/stt/stats` available)
     * @param onDevice the phone has an on-device recognizer (API 31+, `isOnDeviceRecognitionAvailable`)
     */
    fun chooseStt(pref: Pref, enabled: Boolean, serverOk: Boolean, onDevice: Boolean): Choice {
        if (!enabled) return Choice(Engine.NONE, reason = "Speech to text is off in Settings > Voice.")
        val noDevice = "This phone has no on-device speech recognizer."
        val noServer = "The server has no speech-to-text engine."
        return when (pref.stt) {
            "device" -> when {
                onDevice -> Choice(Engine.DEVICE)
                serverOk -> Choice(Engine.SERVER, true, noDevice)
                else -> Choice(Engine.NONE, reason = noDevice)
            }
            "server" -> when {
                serverOk -> Choice(Engine.SERVER)
                onDevice -> Choice(Engine.DEVICE, true, noServer)
                else -> Choice(Engine.NONE, reason = noServer)
            }
            else -> when {
                onDevice -> Choice(Engine.DEVICE)
                serverOk -> Choice(Engine.SERVER)
                else -> Choice(Engine.NONE, reason = "$noDevice $noServer")
            }
        }
    }

    /** Android TextToSpeech is always on the phone; the server only when it has an engine. */
    fun chooseTts(pref: Pref, enabled: Boolean, serverOk: Boolean, deviceOk: Boolean = true): Choice {
        if (!enabled) return Choice(Engine.NONE, reason = "Text to speech is off in Settings > Voice.")
        return when {
            pref.tts == "server" && serverOk -> Choice(Engine.SERVER)
            pref.tts == "server" && deviceOk -> Choice(Engine.DEVICE, true, "The server has no text-to-speech engine.")
            deviceOk -> Choice(Engine.DEVICE)
            serverOk -> Choice(Engine.SERVER, pref.tts == "device", "This phone has no speech voice.")
            else -> Choice(Engine.NONE, reason = "No voice on this phone or the server.")
        }
    }

    // ── this phone's override ───────────────────────────────────────
    private const val STORE = "outis_speech"

    fun local(context: Context): Pref? {
        val p = context.getSharedPreferences(STORE, Context.MODE_PRIVATE)
        if (!p.getBoolean("set", false)) return null
        return parse(p.getString("stt", null), p.getString("tts", null), p.getString("mic", null))
    }

    fun saveLocal(context: Context, pref: Pref?) {
        val e = context.getSharedPreferences(STORE, Context.MODE_PRIVATE).edit()
        if (pref == null) e.clear() else e.putBoolean("set", true).putString("stt", pref.stt).putString("tts", pref.tts).putString("mic", pref.micMode)
        e.apply()
    }
}

/** Mic states (static/js/speech/voiceRecorder.js micStep). */
object MicMachine {
    enum class State { IDLE, STARTING, LISTENING, TRANSCRIBING, ERROR }
    enum class Event { PRESS, GRANTED, DENIED, STOP, CANCEL, DONE, FAIL, RESET }

    fun step(s: State, e: Event): State = when (s) {
        State.IDLE -> if (e == Event.PRESS) State.STARTING else s
        State.STARTING -> when (e) { Event.GRANTED -> State.LISTENING; Event.DENIED, Event.FAIL -> State.ERROR; Event.CANCEL -> State.IDLE; else -> s }
        State.LISTENING -> when (e) { Event.STOP -> State.TRANSCRIBING; Event.CANCEL -> State.IDLE; Event.FAIL -> State.ERROR; else -> s }
        State.TRANSCRIBING -> when (e) { Event.DONE, Event.CANCEL -> State.IDLE; Event.FAIL -> State.ERROR; else -> s }
        State.ERROR -> when (e) { Event.PRESS -> State.STARTING; Event.RESET -> State.IDLE; else -> s }
    }
}

/** Sentences for read aloud (one utterance each: pause / resume by sentence). A line break always ends one. */
fun speechSentences(text: String): List<String> {
    val out = mutableListOf<String>()
    val cur = StringBuilder()
    for (i in text.indices) {
        val ch = text[i]
        cur.append(ch)
        val next = text.getOrNull(i + 1)
        val stop = ch == '\n' || ((ch == '.' || ch == '!' || ch == '?') && (next == null || next.isWhitespace()))
        if (stop) {
            val last = cur.trim().split(Regex("\\s")).lastOrNull().orEmpty()
            if (ch == '.' && (Regex("^\\d+\\.$").matches(last) || Regex("^[A-Z][a-z]?\\.$").matches(last))) continue
            cur.trim().takeIf { it.isNotEmpty() }?.let { out += it.toString() }
            cur.clear()
        }
    }
    cur.trim().takeIf { it.isNotEmpty() }?.let { out += it.toString() }
    return out
}


/** Longest piece sent per request / utterance: well under the server's 5000 and TextToSpeech's ~4000. */
const val SPEECH_PIECE_MAX = 1000

/** [speechSentences], with sentences over [max] split at a space (else hard cut). */
fun speechPieces(text: String, max: Int = SPEECH_PIECE_MAX): List<String> = speechSentences(text).flatMap { s ->
    val out = mutableListOf<String>()
    var rest = s
    while (rest.length > max) {
        val cut = rest.lastIndexOf(' ', max).takeIf { it > 0 } ?: max
        rest.substring(0, cut).trim().takeIf { it.isNotEmpty() }?.let { out += it }
        rest = rest.substring(cut).trim()
    }
    if (rest.isNotEmpty()) out += rest
    out
}

/** Answer Markdown as text to speak: code blocks, URLs, tags, rules and Markdown marks dropped. */
fun speechPlain(md: String): String = md
    .replace(Regex("```[\\s\\S]*?(?:```|$)"), " ")
    .replace(Regex("`([^`]*)`"), "$1")
    .replace(Regex("!?\\[([^\\]]*)]\\([^)]*\\)"), "$1")
    .replace(Regex("https?://\\S+"), "")
    .replace(Regex("</?[A-Za-z][^>\\n]*>"), "")
    .replace(Regex("(?m)^[ \\t|:-]*-{3,}[ \\t|:-]*$"), "")
    .replace(Regex("(?m)^[ \\t]*[-+][ \\t]+"), "")
    .replace(Regex("[*_#>~|]"), "")
    .replace(Regex("[ \\t]+"), " ")
    .replace(Regex(" ?\\n ?"), "\n")
    .replace(Regex("\\n{3,}"), "\n\n")
    .trim()

/** `error_code` of an error body: top level (core/error_shape.py), else inside a `detail` object. */
fun speechErrorCode(body: String?): String? {
    if (body.isNullOrBlank()) return null
    val o = try { kotlinx.serialization.json.Json.parseToJsonElement(body) as? kotlinx.serialization.json.JsonObject } catch (e: Exception) { null } ?: return null
    fun code(x: kotlinx.serialization.json.JsonObject?) = (x?.get("error_code") as? kotlinx.serialization.json.JsonPrimitive)?.takeIf { it.isString }?.content
    return code(o) ?: code(o["detail"] as? kotlinx.serialization.json.JsonObject)
}

private fun reason(message: String?): String? = message?.trim()?.takeIf { it.isNotEmpty() && !it.startsWith("Server answered") }

/** What a failed `POST /api/stt/transcribe` tells the user. */
fun sttErrorText(status: Int, code: String?, message: String?): String = when {
    status == 400 -> "Nothing was recorded."
    status == 413 -> "The recording is too long for the server. Try a shorter one."
    code == "bad_audio" || status == 422 -> "The server could not read the recording" + (reason(message)?.let { ": $it" } ?: ".")
    code == "server_stt_failed" || status == 502 -> "Speech to text failed on the server" + (reason(message)?.let { ": $it" } ?: ".")
    code == "no_server_stt" || status == 503 -> "The server has no speech-to-text engine."
    else -> reason(message) ?: "Speech to text failed (server answered $status)."
}

/** What a failed `POST /api/tts/synthesize` tells the user (409 / 503 never get here: the phone speaks). */
fun ttsErrorText(status: Int, code: String?, message: String?): String = when {
    code == "tts_text_too_long" || status == 413 -> "This part is too long for the server's voice."
    code == "server_tts_failed" || status == 502 -> "The server's voice failed" + (reason(message)?.let { ": $it" } ?: ".")
    status == 400 -> "Nothing to read."
    else -> reason(message) ?: "The server's voice failed (server answered $status)."
}
