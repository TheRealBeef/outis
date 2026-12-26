package dev.outis.app.feature.chat.composer

import dev.outis.app.core.ui.attempt
import android.content.Context
import android.content.Intent
import android.media.MediaRecorder
import android.os.Build
import android.os.Bundle
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import java.io.File

/** A finished recording for `POST /api/stt/transcribe`. */
class Recording(val file: File, val fileName: String, val mime: String)

/**
 * Hold-to-record. Opus in Ogg on Android 10+, else AAC in MPEG-4 (m4a); WebM/Opus if the first
 * choice cannot be prepared on this device. The web sends its MediaRecorder type (static/js/speech/voiceRecorder.js).
 */
class VoiceRecorder(private val context: Context) {
    private var recorder: MediaRecorder? = null
    private var current: Recording? = null

    private data class Format(val out: Int, val enc: Int, val ext: String, val mime: String)

    private fun formats(): List<Format> = buildList {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) add(Format(MediaRecorder.OutputFormat.OGG, MediaRecorder.AudioEncoder.OPUS, "ogg", "audio/ogg"))
        add(Format(MediaRecorder.OutputFormat.MPEG_4, MediaRecorder.AudioEncoder.AAC, "m4a", "audio/mp4"))
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) add(Format(MediaRecorder.OutputFormat.WEBM, MediaRecorder.AudioEncoder.OPUS, "webm", "audio/webm"))
    }

    @Suppress("DEPRECATION")
    private fun newRecorder(): MediaRecorder = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) MediaRecorder(context) else MediaRecorder()

    /** True when recording started. Needs RECORD_AUDIO already granted. */
    fun start(): Boolean {
        stopQuietly()
        for (f in formats()) {
            val file = File(context.cacheDir, "voice-${System.currentTimeMillis()}.${f.ext}")
            val r = newRecorder()
            try {
                r.setAudioSource(MediaRecorder.AudioSource.MIC)
                r.setOutputFormat(f.out)
                r.setAudioEncoder(f.enc)
                r.setAudioSamplingRate(16000)
                r.setAudioEncodingBitRate(32000)
                r.setOutputFile(file.absolutePath)
                r.prepare()
                r.start()
                recorder = r
                current = Recording(file, "audio.${f.ext}", f.mime)
                return true
            } catch (e: Exception) {
                attempt { r.release() }
                file.delete()
            }
        }
        return false
    }

    /** Stops; null when nothing usable was recorded (too short); the caller says so. */
    fun stop(): Recording? {
        val r = recorder ?: return null
        recorder = null
        val ok = attempt { r.stop() }.isSuccess
        attempt { r.release() }
        val rec = current
        current = null
        if (!ok || rec == null || rec.file.length() < 512) { rec?.file?.delete(); return null }
        return rec
    }

    fun stopQuietly() { stop()?.file?.delete() }

    /** 0..1 input level since the last call (meter). */
    fun level(): Float = attempt { (recorder?.maxAmplitude ?: 0) / 20000f }.getOrDefault(0f).coerceIn(0f, 1f)
}

/**
 * On-device speech recognition (API 31+ `createOnDeviceSpeechRecognizer`): audio never leaves the phone.
 * No cloud fallback: without it the caller records for the server instead.
 */
class DeviceSpeech(
    private val context: Context,
    private val onText: (String) -> Unit,
    private val onError: (String) -> Unit,
    private val onPartial: (String) -> Unit = {},
    private val onLevel: (Float) -> Unit = {},
    private val onEnd: () -> Unit = {},
) {
    private var sr: SpeechRecognizer? = null

    fun available(): Boolean = Build.VERSION.SDK_INT >= Build.VERSION_CODES.S && onDeviceAvailable(context)

    fun start() {
        stop()
        if (!available()) { onError("This phone has no on-device speech recognizer."); onEnd(); return }
        val r = SpeechRecognizer.createOnDeviceSpeechRecognizer(context)
        r.setRecognitionListener(object : RecognitionListener {
            override fun onResults(results: Bundle?) {
                val text = results?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull()
                if (text.isNullOrBlank()) onError("No speech heard") else onText(text)
                stop(); onEnd()
            }
            override fun onError(error: Int) {
                onError(when (error) {
                    SpeechRecognizer.ERROR_NO_MATCH, SpeechRecognizer.ERROR_SPEECH_TIMEOUT -> "No speech heard"
                    SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS -> "Microphone permission denied"
                    SpeechRecognizer.ERROR_LANGUAGE_UNAVAILABLE, SpeechRecognizer.ERROR_LANGUAGE_NOT_SUPPORTED ->
                        "The on-device language pack is missing (Android settings > Speech recognition)"
                    SpeechRecognizer.ERROR_AUDIO -> "The microphone could not be read"
                    SpeechRecognizer.ERROR_RECOGNIZER_BUSY -> "The speech recognizer is busy. Try again in a moment"
                    else -> "On-device speech recognition failed ($error)"
                })
                stop(); onEnd()
            }
            override fun onReadyForSpeech(params: Bundle?) = Unit
            override fun onBeginningOfSpeech() = Unit
            override fun onRmsChanged(rmsdB: Float) = onLevel(((rmsdB + 2f) / 12f).coerceIn(0f, 1f))
            override fun onBufferReceived(buffer: ByteArray?) = Unit
            override fun onEndOfSpeech() = Unit
            override fun onPartialResults(partialResults: Bundle?) {
                partialResults?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull()?.takeIf { it.isNotBlank() }?.let(onPartial)
            }
            override fun onEvent(eventType: Int, params: Bundle?) = Unit
        })
        r.startListening(Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
            putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
            putExtra(RecognizerIntent.EXTRA_PREFER_OFFLINE, true)
        })
        sr = r
    }

    /** Release: stop listening; results arrive afterwards through onResults. */
    fun finish() { sr?.stopListening() }

    fun stop() {
        sr?.let { attempt { it.cancel(); it.destroy() } }
        sr = null
    }

    companion object {
        fun onDeviceAvailable(context: Context): Boolean =
            Build.VERSION.SDK_INT >= Build.VERSION_CODES.S && attempt { SpeechRecognizer.isOnDeviceRecognitionAvailable(context) }.getOrDefault(false)
    }
}
