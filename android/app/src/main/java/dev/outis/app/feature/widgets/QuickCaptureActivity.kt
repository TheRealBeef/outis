package dev.outis.app.feature.widgets

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.parsed
import dev.outis.app.core.network.userText
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.Manifest
import android.content.pm.PackageManager
import android.widget.Toast
import androidx.fragment.app.FragmentActivity
import dev.outis.app.core.ui.AppLockGate
import dev.outis.app.core.ui.LockOverlay
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.dp
import androidx.core.content.FileProvider
import dev.outis.app.AppContainer
import dev.outis.app.MainActivity
import dev.outis.app.OutisApp
import dev.outis.app.R
import dev.outis.app.core.network.ApiException
import dev.outis.app.core.network.ChatSend
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.network.StreamEvent
import dev.outis.app.core.platform.ComposerPrefill
import dev.outis.app.core.platform.DeepLink
import dev.outis.app.core.platform.DeepLinks
import dev.outis.app.core.ui.OutisTheme
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.card
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PrimaryButton
import androidx.compose.foundation.border
import io.ktor.client.statement.bodyAsText
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import androidx.core.content.ContextCompat
import dev.outis.app.feature.chat.SpeechEngines
import dev.outis.app.feature.chat.speechErrorCode
import dev.outis.app.feature.chat.sttErrorText
import dev.outis.app.feature.chat.composer.ComposerApi
import dev.outis.app.feature.chat.composer.DeviceSpeech
import dev.outis.app.feature.chat.composer.VoiceRecorder
import kotlinx.coroutines.withTimeoutOrNull
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.put
import java.io.File
import java.time.LocalTime
import java.time.format.DateTimeFormatter


/**
 * Small composer that opens straight away (widget, Quick Settings tile, shortcut), before the full
 * app: the Obsidian "lite mode" complaint (design §6). Modes: chat (send a new chat), voice (speech
 * to text first), camera (photo goes to a new chat's composer in the app), task (quick task; queued
 * in the outbox when offline).
 */
class QuickCaptureActivity : FragmentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val container = (application as OutisApp).container
        AppLockGate.watch(this, container)
        val mode = modeOf(intent)
        val list = listOf(intent)
        setContent { OutisTheme { LockOverlay(this) { CaptureSheet(container, mode, list, onDone = { finish() }) } } }
    }

    override fun onResume() {
        super.onResume()
        AppLockGate.onResume(this, (application as OutisApp).container)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        recreate()
    }

    companion object {
        const val SCHEME = "outis-capture"
        const val MODE_CHAT = "chat"
        const val MODE_VOICE = "voice"
        const val MODE_CAMERA = "camera"
        const val MODE_TASK = "task"

        /** `outis-capture://task?list=<id>` (a list widget's +): the task goes to that list. */
        fun listOf(intent: Intent?): String? = intent?.data?.getQueryParameter("list")?.takeIf { it.isNotBlank() }

        fun modeOf(intent: Intent?): String =
            intent?.data?.host?.lowercase()?.takeIf { it in setOf(MODE_CHAT, MODE_VOICE, MODE_CAMERA, MODE_TASK) } ?: MODE_CHAT
    }
}

@Composable
private fun CaptureSheet(container: AppContainer, startMode: String, listId: String?, onDone: () -> Unit) {
    val ctx = androidx.compose.ui.platform.LocalContext.current
    val scope = rememberCoroutineScope()
    var text by remember { mutableStateOf("") }
    // New chat, or one of the quick-add kinds (quickAdd.js): picked with a chip, never guessed from the text.
    var kind by remember { mutableStateOf(if (startMode == QuickCaptureActivity.MODE_TASK) QuickAdd.Kind.TASK else null) }
    val asTask = kind == QuickAdd.Kind.TASK
    /** A task's day (yyyy-mm-dd) from the Today / Tomorrow / Pick date chips: the /todo day spec as chips. */
    var day by remember { mutableStateOf<java.time.LocalDate?>(null) }
    var pickingDay by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val focus = remember { FocusRequester() }
    val account = remember { mutableStateOf<dev.outis.app.core.data.Account?>(null) }
    LaunchedEffect(Unit) { account.value = container.store.account.first() }

    // Voice on this phone's on-device recognizer (API 31+) or a recording for the server's engine, per Settings >
    // Voice; never the system (cloud) recognizer.
    var listening by remember { mutableStateOf(false) }
    var takeOnServer by remember { mutableStateOf(false) }
    var sttChoice by remember { mutableStateOf<SpeechEngines.Choice?>(null) }
    val recorder = remember { VoiceRecorder(ctx.applicationContext) }
    fun addSaid(said: String) { text = if (text.isBlank()) said else "$text $said" }
    val deviceSpeech = remember {
        DeviceSpeech(ctx, onText = { addSaid(it) }, onError = { error = it }, onEnd = { listening = false })
    }
    DisposableEffect(Unit) { onDispose { deviceSpeech.stop(); recorder.stopQuietly() } }
    suspend fun loadChoice(): SpeechEngines.Choice {
        sttChoice?.let { return it }
        val onDevice = DeviceSpeech.onDeviceAvailable(ctx)
        val setup = attempt { ComposerApi(container).speechSetup() }.getOrNull()
        val choice = if (setup == null) {
            SpeechEngines.Choice(if (onDevice) SpeechEngines.Engine.DEVICE else SpeechEngines.Engine.SERVER)
        } else {
            SpeechEngines.chooseStt(SpeechEngines.merge(setup.third, SpeechEngines.local(ctx)), setup.first, setup.second, onDevice)
        }
        if (setup != null) sttChoice = choice
        return choice
    }
    fun startListening() {
        error = null
        scope.launch {
            val choice = loadChoice()
            when (choice.engine) {
                SpeechEngines.Engine.NONE -> { error = choice.reason.ifEmpty { "No speech-to-text engine" } }
                SpeechEngines.Engine.DEVICE -> { takeOnServer = false; listening = true; deviceSpeech.start() }
                SpeechEngines.Engine.SERVER -> {
                    if (recorder.start()) { takeOnServer = true; listening = true } else { error = "Could not start the microphone" }
                }
            }
            Unit
        }
    }
    fun stopListening() {
        if (!takeOnServer) { deviceSpeech.finish(); return }
        listening = false
        takeOnServer = false
        val rec = recorder.stop() ?: run { error = "Nothing was recorded (too short)"; return }
        busy = true
        scope.launch {
            try {
                val bytes = withContext(Dispatchers.IO) { try { rec.file.readBytes() } finally { rec.file.delete() } }
                val said = ComposerApi(container).transcribe(rec.fileName, rec.mime, bytes).trim()
                if (said.isEmpty()) { error = "No speech heard" } else { addSaid(said) }
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: ApiException) {
                error = sttErrorText(e.status, speechErrorCode(e.body), e.message)
            } catch (e: Exception) {
                error = e.userText("The recording could not be read")
            }
            busy = false
        }
    }
    val micPermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        if (ok) { startListening() } else { error = "Microphone permission denied. Allow it in Android settings > Apps > Outis." }
    }
    fun listen() {
        if (listening) { stopListening(); return }
        if (ContextCompat.checkSelfPermission(ctx, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) startListening()
        else micPermission.launch(Manifest.permission.RECORD_AUDIO)
    }

    val photoFile = remember { File(File(ctx.cacheDir, "capture").apply { mkdirs() }, "photo.jpg") }
    val photoUri = remember { dev.outis.app.core.platform.OutisFileProvider.uriFor(ctx, photoFile) }
    val camera = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) { ok ->
        if (!ok) return@rememberLauncherForActivityResult
        busy = true
        scope.launch {
            error = try {
                val id = uploadPhoto(container.api, photoFile)
                ComposerPrefill.attachments.emit(null to listOf(id))
                if (text.isNotBlank()) ComposerPrefill.requests.emit(null to text)
                openInApp(ctx, DeepLink.Chat(null))
                onDone(); null
            } catch (e: Exception) {
                "Photo not uploaded: ${e.userText()}"
            }
            busy = false
        }
    }
    fun snap() {
        attempt { camera.launch(photoUri) }.onFailure { error = "No camera app" }
    }

    val locked by dev.outis.app.core.platform.AppLock.locked.collectAsState()
    var started by rememberSaveable { mutableStateOf(false) }
    LaunchedEffect(startMode, locked) {
        if (locked || started) return@LaunchedEffect
        started = true
        when (startMode) {
            QuickCaptureActivity.MODE_VOICE -> listen()
            QuickCaptureActivity.MODE_CAMERA -> snap()
            else -> attempt { focus.requestFocus() }
        }
    }

    fun send() {
        val msg = text.trim()
        if (msg.isEmpty() || busy) return
        busy = true
        error = null
        scope.launch {
            val k = kind
            var done: String? = null
            val err = when (k) {
                null -> sendChat(container, msg).also { if (it == null) done = "Sent to Outis" }
                QuickAdd.Kind.TASK -> createTask(container, msg, day, listId).also { if (it == null) done = "Task added" }
                else -> try {
                    done = QuickAdd.save(container.api, k, msg).toast; null
                } catch (e: kotlinx.coroutines.CancellationException) {
                    throw e
                } catch (e: Exception) {
                    "Could not add it: ${e.userText()}"
                }
            }
            busy = false
            if (err == null) {
                Toast.makeText(ctx, done ?: "Added", Toast.LENGTH_SHORT).show()
                onDone()
            } else error = err
        }
    }

    Box(
        Modifier.fillMaxSize().background(MaterialTheme.colorScheme.scrim.copy(alpha = 0.32f))
            .clickable(interactionSource = remember { MutableInteractionSource() }, indication = null, onClick = onDone),
        contentAlignment = Alignment.BottomCenter,
    ) {
        Column(
            Modifier.fillMaxWidth()
                .background(MaterialTheme.colorScheme.card, dev.outis.app.core.ui.OutisShapes.sheet)
                .border(dev.outis.app.core.ui.Borders.width, MaterialTheme.colorScheme.border, dev.outis.app.core.ui.OutisShapes.sheet)
                .clickable(interactionSource = remember { MutableInteractionSource() }, indication = null) {}
                .navigationBarsPadding().imePadding().padding(vertical = Space.lg),
            verticalArrangement = Arrangement.spacedBy(Space.sm),
        ) {
            if (account.value?.isSignedIn == false) {
                Text("Sign in to Outis first", style = MaterialTheme.typography.titleMedium, modifier = Modifier.padding(horizontal = Space.gutter))
                PrimaryButton("Open Outis", onClick = { openInApp(ctx, null); onDone() }, modifier = Modifier.padding(horizontal = Space.gutter))
                return@Column
            }
            PillRow {
                Pill("New chat", selected = kind == null, onClick = { kind = null })
                QuickAdd.Kind.entries.forEach { k -> Pill(k.label, selected = kind == k, onClick = { kind = k }) }
            }
            OutisTextField(
                value = text,
                onValueChange = { text = it },
                modifier = Modifier.fillMaxWidth().padding(horizontal = Space.gutter).focusRequester(focus),
                placeholder = when (kind) { null -> "Ask Outis"; QuickAdd.Kind.TASK -> "Task title"; QuickAdd.Kind.MEMORY -> "What to remember"; else -> "Title, then the text on the next lines" },
                singleLine = false,
                maxLines = 6,
                enabled = !busy,
            )
            if (asTask) {
                val today = java.time.LocalDate.now()
                PillRow {
                    Pill("No date", selected = day == null, onClick = { day = null })
                    Pill("Today", selected = day == today, onClick = { day = today })
                    Pill("Tomorrow", selected = day == today.plusDays(1), onClick = { day = today.plusDays(1) })
                    val picked = day?.takeIf { it != today && it != today.plusDays(1) }
                    Pill(picked?.let { dev.outis.app.core.ui.DateText.shortDate(it, today) } ?: "Pick date", selected = picked != null, onClick = { pickingDay = true })
                }
                if (pickingDay) dev.outis.app.feature.tasks.DatePick(day ?: today, onDismiss = { pickingDay = false }) { day = it; pickingDay = false }
            }
            if (listening) {
                Text(if (takeOnServer) "Listening (audio goes to your Outis server). Tap the stop button when done." else "Listening on this phone…",
                    style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(horizontal = Space.gutter))
            }
            error?.let {
                Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(horizontal = Space.gutter))
            }
            Row(Modifier.padding(horizontal = Space.gutter), verticalAlignment = Alignment.CenterVertically) {
                OutisIconButton(if (listening) OutisIcons.Stop else OutisIcons.Mic,
                    contentDescription = if (listening) "Stop listening" else "Voice", onClick = ::listen, enabled = !busy)
                if (kind == null) {
                    OutisIconButton(OutisIcons.Camera,
                        contentDescription = "Camera", onClick = ::snap, enabled = !busy)
                }
                Spacer(Modifier.weight(1f))
                PrimaryButton(if (busy) "Sending" else if (kind == null) "Send" else "Add", onClick = ::send, enabled = !busy && text.isNotBlank(), loading = busy)
            }
        }
    }
}

private fun openInApp(ctx: android.content.Context, link: DeepLink?) {
    val i = Intent(ctx, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
    if (link != null) i.action = Intent.ACTION_VIEW
    if (link != null) i.data = Uri.parse(DeepLinks.build(link))
    ctx.startActivity(i)
}

/** New chat + first message; returns an error line or null. The turn runs detached on the server. */
private suspend fun sendChat(c: AppContainer, msg: String): String? = try {
    val def = c.api.defaultChat()
    if (def.model.isNullOrBlank() && def.endpointId.isNullOrBlank() && def.endpointUrl.isNullOrBlank()) {
        "No default model is set on the server"
    } else {
        val base = def.model.orEmpty().substringAfterLast('/').ifEmpty { "model" }
        val created = c.api.createSession(dev.outis.app.core.network.stampedChatName(base), def)
        // Wait only until the server took the turn (Started), then leave: leaving never stops it.
        var failure: String? = null
        withTimeoutOrNull(30_000) {
            c.api.chatStream(ChatSend(created.id, msg, agentMode = false)).first { ev ->
                when (ev) {
                    is StreamEvent.Started -> true
                    is StreamEvent.Error -> { failure = ev.message; true }
                    is StreamEvent.Done -> true
                    else -> false
                }
            }
        }
        failure?.let { "Not sent: $it" }
    }
} catch (e: kotlinx.coroutines.CancellationException) {
    throw e
} catch (e: Exception) {
    "Not sent: ${e.userText()}"
}

/**
 * `POST /api/todos/items {title}` (src/tasks/routes/tasks.py:371-382). Offline it goes to the outbox
 * (replayed later, conflicts reported) since creating a task is replay-safe.
 */
private suspend fun createTask(c: AppContainer, text: String, day: java.time.LocalDate? = null, listId: String? = null): String? {
    val shape = QuickAdd.shape(text)
    val title = shape.title
    val body = buildJsonObject {
        put("title", title)
        if (shape.body.isNotEmpty()) put("content", shape.body)
        if (day != null) { put("start", day.toString()); put("due", day.toString()) }
        if (listId != null) put("list", listId)
    }
    return try {
        c.api.postJson("/api/todos/items", body)
        null
    } catch (e: ApiException) {
        if (e.status in 400..499) e.message else {
            c.queueWrite("task.create", "POST", "/api/todos/items", body.toString(), "New task: $title"); null
        }
    } catch (e: kotlinx.coroutines.CancellationException) {
        throw e
    } catch (e: Exception) {
        c.queueWrite("task.create", "POST", "/api/todos/items", body.toString(), "New task: $title")
        null
    }
}

/** `POST /api/upload` multipart `files` → `{files:[{id,...}]}` (src/documents/routes/uploads.py:355-450). */
internal suspend fun uploadPhoto(api: OutisApi, file: File): String {
    val name = "photo-${System.currentTimeMillis()}.jpg"
    val bytes = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { file.readBytes() }
    val resp = api.postMultipart("/api/upload", files = listOf(OutisApi.FilePart("files", name, "image/jpeg", bytes)))
    return resp.parsed { uploadIds(it) }.firstOrNull() ?: throw IllegalStateException("No upload id")
}

/** Upload ids from a `/api/upload` answer. */
fun uploadIds(body: String): List<String> {
    val o = attempt { OutisJson.parseToJsonElement(body) }.getOrNull() as? JsonObject ?: return emptyList()
    return (o["files"] as? JsonArray)?.mapNotNull { ((it as? JsonObject)?.get("id") as? JsonPrimitive)?.contentOrNull }.orEmpty()
}
