package dev.outis.app.feature.chat

import dev.outis.app.core.ui.attempt
import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.media.MediaPlayer
import android.os.Handler
import android.os.Looper
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import android.speech.tts.Voice
import dev.outis.app.core.network.ApiException
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.b
import dev.outis.app.core.network.jsonOrEmpty
import dev.outis.app.core.network.s
import io.ktor.client.statement.readRawBytes
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.put
import java.io.File

/** Speech output: media stream (volume keys), speech content. */
internal val SPEECH_AUDIO: AudioAttributes = AudioAttributes.Builder()
    .setUsage(AudioAttributes.USAGE_MEDIA)
    .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
    .build()

internal const val NO_OFFLINE_VOICE = "This phone has no offline voice for its language. Install one in Android settings > Text-to-speech."

private const val FEATURE_NOT_INSTALLED = "notInstalled"
private const val FEATURE_NETWORK = "networkTts"

/** Offline voices only. Keeps the current voice when it needs no network, else picks an installed offline voice
 * for the same language. False when there is none. */
internal fun TextToSpeech.useOfflineVoice(): Boolean {
    fun offline(v: Voice) = !v.isNetworkConnectionRequired && FEATURE_NOT_INSTALLED !in v.features.orEmpty()
    fun local(v: Voice) = offline(v) && FEATURE_NETWORK !in v.features.orEmpty()
    val cur: Voice? = attempt { voice }.getOrNull()
    if (cur != null && local(cur)) return true
    val lang = (cur?.locale ?: java.util.Locale.getDefault()).language
    val all: Set<Voice> = attempt { voices }.getOrNull().orEmpty()
    val pick = all.filter { offline(it) && it.locale.language == lang }
        .sortedWith(compareByDescending<Voice> { local(it) }.thenByDescending { it.locale == cur?.locale }.thenByDescending { it.quality })
        .firstOrNull() ?: return cur != null && offline(cur)
    return pick == cur || setVoice(pick) == TextToSpeech.SUCCESS
}

/**
 * "Read aloud" on answers (static/js/speech/tts.js). Shown when Settings > Voice > Text to speech is on.
 * Engine (SpeechEngines.chooseTts): Android TextToSpeech on the phone (offline voices only), or the server's
 * engine (`POST /api/tts/synthesize`); a 409 / 503 from the server falls back to the phone. Piece by piece
 * ([speechPieces]), so Pause resumes at the piece it stopped in. One answer at a time; holds audio focus
 * while reading and pauses when another app takes it.
 */
class ChatTts(private val appContext: Context) {
    private var tts: TextToSpeech? = null
    private var ttsInit: CompletableDeferred<Boolean>? = null
    private var player: MediaPlayer? = null
    private var current: CompletableDeferred<Boolean>? = null
    private var session = ""
    private val _speaking = MutableStateFlow<String?>(null)
    val speaking: StateFlow<String?> = _speaking
    private val _paused = MutableStateFlow(false)
    val paused: StateFlow<Boolean> = _paused

    private var key: String? = null
    private var sentences: List<String> = emptyList()
    private var index = 0
    private var run = 0
    private var serverOff = false

    private val audio: AudioManager? by lazy { appContext.getSystemService(AudioManager::class.java) }
    private val focusRequest: AudioFocusRequest by lazy {
        AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_MAY_DUCK)
            .setAudioAttributes(SPEECH_AUDIO)
            .setWillPauseWhenDucked(true)
            .setOnAudioFocusChangeListener(AudioManager.OnAudioFocusChangeListener { change -> if (change < 0) pause() }, Handler(Looper.getMainLooper()))
            .build()
    }
    private var hasFocus = false

    data class Availability(val available: Boolean, val device: Boolean, val speed: Float, val choice: SpeechEngines.Choice? = null)

    /** speech/tts.js checkAvailability. Throws when the settings cannot be read (the caller keeps its last answer). */
    suspend fun availability(api: OutisApi): Availability {
        val settings = api.get("/api/auth/settings").jsonOrEmpty()
        if (!settings.b("tts_enabled")) return Availability(false, false, 1f)
        val stats = attempt { api.get("/api/tts/stats").jsonOrEmpty() }.getOrNull() ?: return Availability(true, true, 1f)
        val speed = (stats["speed"] as? JsonPrimitive)?.doubleOrNull?.toFloat() ?: 1f
        val pref = attempt { (api.get("/api/prefs/speech").jsonOrEmpty()["value"] as? JsonObject) }.getOrNull()
        val user = SpeechEngines.parse(pref?.s("stt_engine"), pref?.s("tts_engine"), pref?.s("mic_mode"))
        val merged = SpeechEngines.merge(user, SpeechEngines.local(appContext))
        val choice = SpeechEngines.chooseTts(merged, enabled = true, serverOk = stats.b("server"))
        return Availability(choice.engine != SpeechEngines.Engine.NONE, choice.engine == SpeechEngines.Engine.DEVICE, speed, choice)
    }

    /** TextToSpeech ready with an offline voice (one init; a failed one is retried next time). */
    private suspend fun engine(): TextToSpeech? = withContext(Dispatchers.Main) {
        val pending = ttsInit
        val have = tts
        if (have != null && pending != null) return@withContext if (pending.await() && tts === have) have else null
        val done = CompletableDeferred<Boolean>()
        ttsInit = done
        val t = TextToSpeech(appContext) { status -> done.complete(status == TextToSpeech.SUCCESS) }
        tts = t
        if (!done.await()) {
            if (tts === t) { t.shutdown(); tts = null; ttsInit = null }
            return@withContext null
        }
        t.setAudioAttributes(SPEECH_AUDIO)
        if (!t.useOfflineVoice()) {
            if (tts === t) { t.shutdown(); tts = null; ttsInit = null }
            throw IllegalStateException(NO_OFFLINE_VOICE)
        }
        t
    }

    /** [session]: the chat it reads; the server keeps no audio of a private one, nor when none is named. */
    suspend fun speak(api: OutisApi, key: String, text: String, av: Availability, session: String?) {
        stop()
        this.session = session.orEmpty()
        if (!av.available) throw IllegalStateException(av.choice?.reason?.takeIf { it.isNotEmpty() } ?: "Read aloud is off in Settings > Voice.")
        val parts = speechPieces(speechPlain(text)).ifEmpty { throw IllegalStateException("Nothing to read in this answer.") }
        this.key = key
        sentences = parts
        index = 0
        serverOff = false
        _speaking.value = key
        playFrom(api, av, ++run)
    }

    /** Pause between / within pieces; resume starts the current piece again. */
    fun pause() {
        if (_speaking.value == null || _paused.value) return
        _paused.value = true
        halt()
        abandonFocus()
    }

    suspend fun resume(api: OutisApi, av: Availability) {
        if (!_paused.value || key == null) return
        _paused.value = false
        playFrom(api, av, ++run)
    }

    private suspend fun playFrom(api: OutisApi, av: Availability, myRun: Int) {
        try {
            if (!requestFocus()) throw IllegalStateException("The phone's audio is busy (a call or another app).")
            while (index < sentences.size && myRun == run) {
                val piece = sentences[index]
                if (!av.device && !serverOff) {
                    val bytes = try {
                        api.send(io.ktor.http.HttpMethod.Post, "/api/tts/synthesize", buildJsonObject { put("text", piece); put("format", "audio"); put("session", session) }, timeoutMs = 120_000).readRawBytes()
                    } catch (e: ApiException) {
                        if (e.status == 409 || e.status == 503) { serverOff = true; continue }
                        throw IllegalStateException(ttsErrorText(e.status, speechErrorCode(e.body), e.message))
                    }
                    if (myRun != run) return
                    playBytes(bytes, myRun)
                } else {
                    val t = engine() ?: throw IllegalStateException("This phone has no speech voice installed.")
                    if (myRun != run) return
                    speakPiece(t, piece, av.speed, myRun)
                }
                if (myRun != run) return
                index++
            }
        } catch (e: Throwable) {
            // a stale run (stopped / paused / replaced) never resets the current one
            if (myRun == run) finish()
            throw e
        }
        if (myRun == run) finish()
    }

    private suspend fun speakPiece(engine: TextToSpeech, text: String, speed: Float, myRun: Int) {
        val done = CompletableDeferred<Boolean>()
        val id = "read-$myRun-$index"
        val started = withContext(Dispatchers.Main) {
            if (myRun != run) return@withContext true
            current = done
            engine.setSpeechRate(speed)
            engine.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
                override fun onStart(utteranceId: String?) = Unit
                override fun onDone(utteranceId: String?) { if (utteranceId == id) done.complete(true) }
                override fun onStop(utteranceId: String?, interrupted: Boolean) { if (utteranceId == id) done.complete(true) }
                @Deprecated("Deprecated in Java") override fun onError(utteranceId: String?) { if (utteranceId == id) done.complete(false) }
                override fun onError(utteranceId: String?, errorCode: Int) { if (utteranceId == id) done.complete(false) }
            })
            engine.speak(text.take(TextToSpeech.getMaxSpeechInputLength()), TextToSpeech.QUEUE_FLUSH, null, id) == TextToSpeech.SUCCESS
        }
        if (myRun != run) return
        val ok = started && done.await()
        if (current === done) current = null
        if (myRun != run) return
        if (!ok) throw IllegalStateException("This phone's voice could not read the answer.")
    }

    private suspend fun playBytes(bytes: ByteArray, myRun: Int) {
        val f = withContext(Dispatchers.IO) { File(appContext.cacheDir, "tts-answer-$myRun-$index.audio").apply { writeBytes(bytes) } }
        val done = CompletableDeferred<Boolean>()
        var mine: MediaPlayer? = null
        try {
            withContext(Dispatchers.Main) {
                if (myRun != run) return@withContext
                current = done
                val p = MediaPlayer()
                mine = p
                player = p
                try {
                    p.setAudioAttributes(SPEECH_AUDIO)
                    p.setOnCompletionListener { done.complete(true) }
                    p.setOnErrorListener { _, _, _ -> done.complete(false); true }
                    p.setDataSource(f.absolutePath)
                    p.prepare()
                    p.start()
                } catch (e: Exception) {
                    done.complete(false)
                }
                Unit
            }
            if (myRun != run) return
            val ok = done.await()
            if (myRun != run) return
            if (!ok) throw IllegalStateException("The server's audio could not be played on this phone.")
        } finally {
            withContext(NonCancellable + Dispatchers.Main) {
                if (player === mine) { mine?.let { attempt { it.release() } }; player = null }
                if (current === done) current = null
            }
            withContext(NonCancellable + Dispatchers.IO) { f.delete() }
        }
    }

    private fun requestFocus(): Boolean {
        if (hasFocus) return true
        val am = audio ?: return true
        hasFocus = am.requestAudioFocus(focusRequest) == AudioManager.AUDIOFOCUS_REQUEST_GRANTED
        return hasFocus
    }

    private fun abandonFocus() {
        if (!hasFocus) return
        hasFocus = false
        audio?.abandonAudioFocusRequest(focusRequest)
    }

    /** Ends the current piece now; the read's position stays. */
    private fun halt() {
        run++
        tts?.stop()
        player?.let { p -> attempt { p.stop() }; attempt { p.release() } }
        player = null
        current?.complete(true)
        current = null
    }

    private fun finish() {
        key = null
        sentences = emptyList()
        index = 0
        _paused.value = false
        _speaking.value = null
        abandonFocus()
    }

    fun stop() {
        halt()
        finish()
    }

    fun shutdown() {
        stop()
        tts?.shutdown()
        tts = null
        ttsInit = null
    }
}
