package dev.outis.app.feature.chat.composer

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import dev.outis.app.feature.chat.MicMachine
import dev.outis.app.feature.chat.SpeechEngines
import android.Manifest
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.provider.OpenableColumns
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.waitForUpOrCancellation
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalViewConfiguration
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import androidx.lifecycle.viewmodel.compose.viewModel
import dev.outis.app.OutisApp
import dev.outis.app.core.ui.Borders
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.Radius
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.card
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillVariant
import dev.outis.app.core.ui.divider
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.success
import dev.outis.app.core.network.PlanState
import dev.outis.app.core.ui.raised
import dev.outis.app.core.ui.warn
import dev.outis.app.feature.workspace.refId
import androidx.compose.ui.graphics.asImageBitmap
import dev.outis.app.feature.shell.FeatureNav
import dev.outis.app.openInBrowser
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import java.io.File

/**
 * One send from the composer. The chat screen maps it onto the `/api/chat_stream` multipart form
 * (src/chat/routes/chat.py ~1974-2056): [agentMode] → `mode` ("agent"/"chat"), [planState] → `plan_state`,
 * [attachmentIds] → `attachments` (a JSON list). [fields] carries every other form field the composer
 * owns, with the server's names, to send verbatim: `preset_id`, `allow_web_search`, `use_web`,
 * `allow_bash`, `incognito`, `workspace`, `refs`, `selected_model`,
 * `selected_endpoint_url`, `selected_endpoint_id`, `thinking_mode` / `reasoning_effort` (see [TurnFields]).
 * [message] already has picked `@` entities expanded and the Chat Overrides inject applied.
 */
data class TurnRequest(
    val message: String,
    val agentMode: Boolean,
    /** The chat's type; null = not the user's composer turn. */
    val planState: PlanState? = null,
    /** The server already has [planState] for this chat: the send leaves `plan_state` out. */
    val typeStored: Boolean = false,
    /** Who approves plans, picked before the chat existed. */
    val newApproval: String? = null,
    /** Ids from `POST /api/upload`, sent as `attachments`. */
    val attachmentIds: List<String> = emptyList(),
    val fields: Map<String, String> = emptyMap(),
)

internal enum class Sheet { PLUS, PERSONA, TYPE, MODEL, THINKING, OVERRIDES, WORKSPACE, RECENT, CHIPS, SEND_LATER, CONNECTIONS }

/**
 * The composer's view model, shared by everything on this screen that shows the composer's choices
 * (the chat header's model and Thinking pill uses [ModelSheet] / [ThinkingSheet] / [rememberModelThinking]).
 */
@Composable
fun composerViewModel(): ComposerViewModel {
    val ctx = LocalContext.current
    val app = ctx.applicationContext as OutisApp
    return viewModel { ComposerViewModel(app.container, ctx.applicationContext) }
}

/**
 * The chat composer (design §4.4), laid out like the web's (android/design/web-ref/composer_popup.png):
 * one bordered box with the chip strip (at most two wrapped lines, then "+N"), the message field and
 * one row: **+** (everything less common, [PlusSheet]), the persona pill, the chat's type ([ChatTypeSheet]), and one
 * action button that is the mic while the box is empty, Send once there is text, and Stop while a turn runs.
 * Typing `# + ~ @ /` opens the trigger popup above the box.
 *
 * [cardPending]: an approval / ask / plan card waits, so queued steer messages stay queued at turn end.
 * [onOpenFeature] opens a native screen for slash commands like `/settings` (its argument goes through
 * [FeatureNav]); without it those show "Open in web". [commands] runs the chat-level commands
 * (`/retry`, `/undo`, `/compact`, `/chats rename|delete`): pass `chatCommandHost(vm)`.
 */
@Composable
fun ChatComposer(
    sessionId: String?,
    running: Boolean,
    agentMode: Boolean,
    onAgentMode: (Boolean) -> Unit,
    onSend: (TurnRequest) -> Unit,
    onStop: () -> Unit,
    cardPending: Boolean = false,
    /** Sends unless a turn already runs (false = not sent); the turn-end queue drain needs the answer. */
    trySend: (TurnRequest) -> Boolean = { onSend(it); true },
    onOpenFeature: ((String) -> Unit)? = null,
    /**
     * Gets the composer's current `/api/chat_stream` fields (no one-shot chips) whenever they change,
     * so sends the chat starts by itself (resend, Continue, card answers) use the same toggles.
     */
    onFields: ((Map<String, String>) -> Unit)? = null,
    commands: ChatCommandHost? = null,
    /** The running goal and how many helpers work for it. */
    goal: dev.outis.app.feature.chat.GoalView? = null,
    goalHelpers: Int = 0,
    /** Short notices (mic, clipboard, speech): the chat screen's snackbar; a Toast without one. */
    onNotice: ((String) -> Unit)? = null,
) {
    val ctx = LocalContext.current
    fun notice(text: String) { val n = onNotice; if (n != null) n(text) else android.widget.Toast.makeText(ctx, text, android.widget.Toast.LENGTH_SHORT).show() }
    val app = ctx.applicationContext as OutisApp
    val vm = composerViewModel()
    val s by vm.state.collectAsState()
    val scope = rememberCoroutineScope()
    val c = MaterialTheme.colorScheme

    var sheet by remember { mutableStateOf<Sheet?>(null) }
    var chipInfo by remember { mutableStateOf<Chip?>(null) }
    var cropFor by remember { mutableStateOf<Upload?>(null) }
    var editQueued by remember { mutableStateOf<SteerItem?>(null) }
    var wsUpload by remember { mutableStateOf(false) }
    /** The persona editor: null = closed, "" = New persona, else the persona id to show. */
    var editPersona by remember { mutableStateOf<String?>(null) }
    var wsOutside by remember { mutableStateOf(false) }
    var prevRunning by remember { mutableStateOf(running) }

    val openWeb: () -> Unit = {
        scope.launch {
            val base = app.container.api.baseUrlNow() ?: return@launch
            openInBrowser(ctx, base + (sessionId?.let { "/#chat-$it" } ?: "/"))
        }
    }
    val openFeature: ((String, String?) -> Unit)? = onOpenFeature?.let { open ->
        { key, arg -> if (arg == null) open(key) else FeatureNav.requests.tryEmit(key to arg) }
    }
    val submit = { vm.submit(running, onSend, openFeature, openWeb, commands) }

    LaunchedEffect(sessionId) { vm.bind(sessionId) }
    LaunchedEffect(s.model) { dev.outis.app.feature.chat.list.OpenChat.model.value = s.model?.let { m -> m.endpointId.orEmpty() to m.model } }
    val tryPersona by dev.outis.app.feature.shell.ChatNav.personaOnOpen.collectAsState()
    var lastSid by remember { mutableStateOf(sessionId) }
    LaunchedEffect(sessionId, tryPersona) {
        val was = lastSid
        lastSid = sessionId
        val want = tryPersona ?: return@LaunchedEffect
        if (sessionId == null) vm.tryPersona(want, onAgentMode)
        else if (was == null) dev.outis.app.feature.shell.ChatNav.personaOnOpen.value = null
    }
    val currentFields = remember(s, sessionId) { vm.buildRequest("", withChips = false).fields }
    LaunchedEffect(currentFields, onFields) { onFields?.invoke(currentFields) }
    LaunchedEffect(s.persona?.id, s.privileges.agent) {
        val want = s.persona?.agent?.let { it && s.privileges.agent } ?: return@LaunchedEffect
        if (want != agentMode) onAgentMode(want)
    }
    LaunchedEffect(running) {
        if (prevRunning && !running) vm.onTurnEnded(cardPending, trySend)
        prevRunning = running
    }
    val kickoff by dev.outis.app.feature.wizards.ChatKickoff.pending.collectAsState()
    LaunchedEffect(kickoff, sessionId, running) {
        val sid = sessionId ?: return@LaunchedEffect
        if (running || kickoff?.sessionId != sid) return@LaunchedEffect
        kotlinx.coroutines.delay(400)
        dev.outis.app.feature.wizards.ChatKickoff.take(sid)?.let { vm.sendKickoff(it.text, onSend, it.goal) }
    }
    LaunchedEffect(s.openSheet) {
        when (s.openSheet) {
            "model" -> { sheet = Sheet.MODEL; if (s.routes.isEmpty()) vm.loadModels(false) }
            "persona" -> sheet = Sheet.PERSONA
            "workspace" -> sheet = Sheet.WORKSPACE
            "persona-new" -> editPersona = ""
        }
        if (s.openSheet != null) vm.sheetOpened()
    }
    LaunchedEffect(vm) {
        vm.effects.collect { e ->
            when (e) {
                is ComposerEffect.Share -> {
                    val send = Intent(Intent.ACTION_SEND).apply {
                        type = "text/markdown"
                        putExtra(Intent.EXTRA_SUBJECT, e.title)
                        putExtra(Intent.EXTRA_TEXT, e.text)
                    }
                    attempt { ctx.startActivity(Intent.createChooser(send, e.title).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
                }
            }
        }
    }

    // ── attachments ─────────────────────────────────────────────────
    fun addUri(uri: Uri) {
        scope.launch {
            val (name, size, mime) = withContext(Dispatchers.IO) { describe(ctx, uri) }
            val longest = if (mime.startsWith("image/")) withContext(Dispatchers.IO) { imageLongestSide(ctx, uri) } else null
            vm.addUpload(name, mime, size, source = uri.toString(), longest = longest) {
                withContext(Dispatchers.IO) { ctx.contentResolver.openInputStream(uri)?.use { it.readBytes() } ?: ByteArray(0) }
            }
        }
    }
    val photoPicker = rememberLauncherForActivityResult(ActivityResultContracts.PickMultipleVisualMedia(UploadRules.MAX_FILES)) { uris -> uris.forEach(::addUri) }
    val filePicker = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris -> uris.forEach(::addUri) }
    var cameraUri by rememberSaveable { mutableStateOf<String?>(null) }
    val camera = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) { ok -> if (ok) cameraUri?.let { addUri(Uri.parse(it)) } }
    fun takePhoto() {
        val dir = File(ctx.cacheDir, "composer").apply { mkdirs() }
        val f = File(dir, "photo-${System.currentTimeMillis()}.jpg")
        val uri = dev.outis.app.core.platform.OutisFileProvider.uriFor(ctx, f)
        cameraUri = uri.toString()
        attempt { camera.launch(uri) }
    }
    fun pasteImage() {
        val cm = ctx.getSystemService(Context.CLIPBOARD_SERVICE) as? ClipboardManager
        val clip = cm?.primaryClip
        val uri = (0 until (clip?.itemCount ?: 0)).firstNotNullOfOrNull { clip?.getItemAt(it)?.uri }
        if (uri != null) addUri(uri) else notice("No image on the clipboard")
    }

    // ── upload to workspace (workspace/files.js:859-916 `openComposerUpload` / `_uploadFromComposer`) ───
    fun uploadToWorkspace(sources: List<dev.outis.app.feature.workspace.ui.UploadSource>) {
        if (sources.isEmpty()) return
        val outside = wsOutside
        scope.launch {
            vm.notify("Uploading ${sources.size} file${if (sources.size == 1) "" else "s"} to the workspace…")
            try {
                val wapi = dev.outis.app.feature.workspace.WorkspaceApi(app.container.api, sessionId)
                val fields = if (sessionId != null) wapi.uploadFields("", outside, chatFolder = true) else wapi.uploadFields("Shared", outside)
                val out = dev.outis.app.feature.workspace.ui.uploadToWorkspace(ctx, app.container, fields, sources)
                vm.notify(out.message())
                out.chip?.takeIf { it.paths.isNotEmpty() }?.let { chip ->
                    vm.addRef(Ref("workspace", chip.refId(), chip.label ?: "${chip.paths.size} workspace items"))
                }
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                vm.notify(e.userText("Upload failed"))
            }
        }
    }
    val wsFiles = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris ->
        uploadToWorkspace(uris.map { dev.outis.app.feature.workspace.ui.uploadSource(ctx, it) })
    }
    val wsFolder = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { tree ->
        if (tree != null) scope.launch { uploadToWorkspace(attempt { dev.outis.app.feature.workspace.ui.treeSources(ctx, tree) }.getOrDefault(emptyList())) }
    }

    // ── voice ---- (static/js/speech/voiceRecorder.js; engine choice feature/chat/SpeechEngines.kt) ───
    val recorder = remember { VoiceRecorder(ctx.applicationContext) }
    var micState by remember { mutableStateOf(MicMachine.State.IDLE) }
    val recording = micState == MicMachine.State.LISTENING || micState == MicMachine.State.STARTING
    var micLevel by remember { mutableStateOf(0f) }
    var partial by remember { mutableStateOf("") }
    var sttChoice by remember { mutableStateOf<SpeechEngines.Choice?>(null) }
    var micMode by remember { mutableStateOf("hold") }
    var takeOnDevice by remember { mutableStateOf(false) }
    var transcribeJob by remember { mutableStateOf<kotlinx.coroutines.Job?>(null) }
    fun step(e: MicMachine.Event) { micState = MicMachine.step(micState, e) }
    val deviceSpeech = remember {
        DeviceSpeech(ctx, onText = { vm.appendText(it) }, onError = { notice(it) }, onPartial = { partial = it },
            onLevel = { micLevel = it }, onEnd = { micState = MicMachine.State.IDLE; micLevel = 0f; partial = "" })
    }
    DisposableEffect(Unit) {
        onDispose { recorder.stopQuietly(); deviceSpeech.stop() }
    }
    LaunchedEffect(Unit) {
        val (enabled, serverOk, user) = attempt { vm.speechSetup() }.getOrNull() ?: return@LaunchedEffect
        val pref = SpeechEngines.merge(user, SpeechEngines.local(ctx))
        micMode = pref.micMode
        sttChoice = SpeechEngines.chooseStt(pref, enabled, serverOk, DeviceSpeech.onDeviceAvailable(ctx))
    }
    LaunchedEffect(micState) {
        while (micState == MicMachine.State.LISTENING && !takeOnDevice) {
            micLevel = recorder.level()
            kotlinx.coroutines.delay(80)
        }
    }
    val micPermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        notice(if (ok) "Microphone allowed. Use the mic again to talk." else "Microphone permission denied. Allow it in Android settings > Apps > Outis.")
    }
    fun hasMic() = ContextCompat.checkSelfPermission(ctx, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
    fun startMic(): Boolean {
        if (!hasMic()) { micPermission.launch(Manifest.permission.RECORD_AUDIO); return false }
        if (micState != MicMachine.State.IDLE && micState != MicMachine.State.ERROR) return false
        partial = ""
        step(MicMachine.Event.PRESS)
        takeOnDevice = sttChoice?.engine == SpeechEngines.Engine.DEVICE
        if (takeOnDevice) { deviceSpeech.start(); step(MicMachine.Event.GRANTED); return true }
        if (!recorder.start()) { notice("Could not start the microphone"); step(MicMachine.Event.FAIL); step(MicMachine.Event.RESET); return false }
        step(MicMachine.Event.GRANTED)
        return true
    }
    /** Drops the take: nothing is transcribed or attached. */
    fun cancelMic() {
        transcribeJob?.cancel()
        transcribeJob = null
        recorder.stopQuietly()
        deviceSpeech.stop()
        micState = MicMachine.State.IDLE
        micLevel = 0f
        partial = ""
    }
    fun stopMic() {
        if (micState == MicMachine.State.STARTING) { cancelMic(); return }
        if (micState != MicMachine.State.LISTENING) return
        step(MicMachine.Event.STOP)
        micLevel = 0f
        if (takeOnDevice) { deviceSpeech.finish(); return }
        val rec = recorder.stop() ?: run {
            notice("Nothing was recorded (too short)")
            step(MicMachine.Event.CANCEL); return
        }
        val choice = sttChoice
        transcribeJob = scope.launch {
            try {
                val bytes = withContext(Dispatchers.IO) { try { rec.file.readBytes() } finally { rec.file.delete() } }
                if (choice?.engine == SpeechEngines.Engine.NONE || !vm.transcribe(rec.fileName, rec.mime, bytes)) {
                    vm.addUpload(rec.fileName, rec.mime, bytes.size.toLong()) { bytes }
                    val why = if (choice?.engine == SpeechEngines.Engine.NONE) choice?.reason?.takeIf { it.isNotEmpty() } ?: "No speech-to-text engine."
                        else "The server has no speech-to-text engine."
                    notice("$why The recording is attached as audio.")
                    if (choice?.engine != SpeechEngines.Engine.NONE && DeviceSpeech.onDeviceAvailable(ctx)) {
                        sttChoice = SpeechEngines.Choice(SpeechEngines.Engine.DEVICE, true, "The server has no speech-to-text engine.")
                    }
                }
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                notice("Voice: " + e.userText("the recording could not be read"))
            }
            step(MicMachine.Event.DONE)
            transcribeJob = null
        }
    }
    // Keyed on the mode only: a new key mid-hold would drop the release. State is read live (the block is not
    // renewed).
    val micGesture = Modifier.pointerInput(micMode) {
        if (micMode == "toggle") {
            detectTapGestures(onTap = {
                if (micState == MicMachine.State.LISTENING || micState == MicMachine.State.STARTING) stopMic() else startMic()
            })
        } else {
            detectTapGestures(onPress = {
                if (!startMic()) return@detectTapGestures
                if (tryAwaitRelease()) stopMic() else cancelMic()
            })
        }
    }

    Column(Modifier.fillMaxWidth().background(c.background).padding(start = Space.sm, end = Space.sm, top = Space.xs, bottom = Space.sm)) {
        dev.outis.app.feature.wizards.ChatWizardStrip(app.container, sessionId, running, cardPending)
        s.notice?.let { n -> NoticeRow(n, onDismiss = vm::dismissNotice) }
        if (micState != MicMachine.State.IDLE) MicStatusRow(micState, micLevel, partial, micMode, sttChoice, onCancel = { cancelMic() })
        if (s.queue.chips.isNotEmpty()) {
            Text("Queued for the agent's next step", style = OutisText.meta, color = c.muted, modifier = Modifier.padding(start = Space.xs, bottom = Space.xs))
            ChipFlow(
                keys = s.queue.chips.map { "q-" + it.id },
                maxLines = 2,
                modifier = Modifier.padding(bottom = Space.xs),
                item = { i ->
                    val q = s.queue.chips[i]
                    Pill(q.text.take(60), modifier = Modifier.widthIn(max = 240.dp), variant = PillVariant.Input, icon = ComposerIcons.Edit,
                        onClick = { editQueued = q }, onRemove = { vm.removeQueued(q) })
                },
                more = { n -> Pill("+$n", variant = PillVariant.Input) },
            )
        }
        s.popup?.let { p -> TriggerPopupView(p, onPick = vm::pick, onClose = vm::closePopup) }
        Column(
            Modifier.fillMaxWidth()
                .clip(RoundedCornerShape(Radius.xl))
                .background(c.card)
                .border(Borders.width, c.border, RoundedCornerShape(Radius.xl))
                .then(typeSwipe(vm::stepType))
                .padding(horizontal = Space.sm, vertical = Space.xs),
        ) {
            val chips = s.chips
            if (chips.isNotEmpty()) {
                ChipFlow(
                    keys = chips.map { "chip-${it.kind}-${it.itemId}" },
                    maxLines = 2,
                    modifier = Modifier.padding(top = Space.xs, bottom = Space.xxs),
                    item = { i ->
                        val chip = chips[i]
                        val up = s.uploads.firstOrNull { it.key == chip.itemId }?.takeIf { chip.kind == ChipKind.IMAGE || chip.kind == ChipKind.UPLOAD }
                        StripChip(
                            chip,
                            onTap = { chipInfo = chip },
                            onRemove = { vm.removeChip(chip) },
                            upload = up,
                            full = up != null && up.key in s.fullSize,
                            onFull = up?.takeIf { vm.canSendFull(it) }?.let { u -> { vm.toggleFull(u.key) } },
                            sideCap = s.visionMaxSide,
                            onOutside = up?.takeIf { s.uploadsTrusted && it.source != null }?.let { u -> { vm.toggleOutside(u.key) } },
                        )
                    },
                    more = { n -> Pill("+$n", variant = PillVariant.Input, onClick = { sheet = Sheet.CHIPS }, modifier = Modifier.semantics { contentDescription = "$n more attached" }) },
                )
            }
            MessageField(
                s = s,
                placeholder = when {
                    running -> "Steer the agent…"
                    else -> "Message"
                },
                onValue = vm::onField,
                onLongPressEmpty = { if (s.recentMessages.isNotEmpty() || commands?.sentMessages()?.isNotEmpty() == true) sheet = Sheet.RECENT },
            )
            val nobody = dev.outis.app.feature.chat.list.IncognitoChats.contains(sessionId)
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                OutisIconButton(OutisIcons.Plus, contentDescription = "More tools", onClick = { sheet = Sheet.PLUS }, size = Dimens.control)
                Pill(
                    (s.persona?.name ?: "Persona").let { n ->
                        if (nobody) (if (n.length > 14) n.take(12).trimEnd() + "…" else n) + " · ${s.nobodyTools}" else n
                    },
                    modifier = Modifier.widthIn(max = if (nobody) 200.dp else 150.dp),
                    icon = ComposerIcons.Persona,
                    onClick = { sheet = Sheet.PERSONA },
                    variant = PillVariant.Input,
                )
                val type = if (nobody) dev.outis.app.core.network.PlanState.AUTO else s.planState
                val line = if (s.chatType.running) "Working on a goal" else "${type.label}: ${type.about}"
                Pill(
                    type.label,
                    modifier = Modifier.semantics { contentDescription = "What this chat does: $line" },
                    icon = type.icon,
                    onClick = { sheet = Sheet.TYPE },
                    variant = PillVariant.Input,
                )
                Spacer(Modifier.weight(1f))
                if (s.field.text.isNotBlank() && !nobody) {
                    OutisIconButton(OutisIcons.Clock, contentDescription = "Send later", onClick = { sheet = Sheet.SEND_LATER }, size = Dimens.control)
                }
                ActionButton(
                    mode = when {
                        running && s.field.text.isBlank() -> ActionMode.STOP
                        running -> ActionMode.QUEUE
                        s.field.text.isNotBlank() || s.uploads.isNotEmpty() -> ActionMode.SEND
                        else -> ActionMode.MIC
                    },
                    enabled = !(s.uploading && !running),
                    recording = recording,
                    micGesture = micGesture,
                    onClick = { mode ->
                        when (mode) {
                            ActionMode.STOP -> { onStop(); vm.onStopped() }
                            ActionMode.SEND, ActionMode.QUEUE -> submit()
                            ActionMode.MIC -> Unit
                        }
                    },
                )
            }
        }
    }

    when (sheet) {
        Sheet.PLUS -> PlusSheet(
            s = s,
            onDismiss = { sheet = null },
            onFiles = { filePicker.launch(arrayOf("*/*")) },
            onPhotos = { photoPicker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageAndVideo)) },
            onCamera = ::takePhoto,
            onPaste = ::pasteImage,
            onPicker = { vm.openPicker() },
            onTrigger = vm::insertTrigger,
            onWeb = vm::toggleWeb,
            onShell = vm::toggleShell,
            onGroup = { dev.outis.app.feature.chat.GroupSetupRequests.open() },
            onWorkspace = { sheet = Sheet.WORKSPACE },
            onOverrides = { sheet = Sheet.OVERRIDES },
            onRecent = { sheet = Sheet.RECENT },
            onTemplates = vm::openTemplates,
            onWorkspaceUpload = { wsUpload = true },
            onDocuments = openFeature?.let { o -> { o("library", "documents") } },
            connections = { ConnectionsEntry(app.container.api, sessionId, s.nobodyTools) { sheet = Sheet.CONNECTIONS } },
        )
        Sheet.CONNECTIONS -> ConnectionsSheet(app.container.api, sessionId, s.planState, s.nobodyTools, onDismiss = { sheet = null })
        Sheet.PERSONA -> PersonaSheet(s, onPick = { dev.outis.app.feature.shell.ChatNav.personaOnOpen.value = null; vm.choosePersona(it, onAgentMode) }, onDismiss = { sheet = null }, onEdit = { editPersona = it ?: "" })
        Sheet.TYPE -> ChatTypeSheet(s, goal, goalHelpers, onPick = { t, approval -> vm.setType(t, approval) }, onGoal = vm::goalAction, onDismiss = { sheet = null })
        Sheet.MODEL -> ModelSheetContent(s, vm, onDismiss = { sheet = null })
        Sheet.THINKING -> ThinkingSheetContent(s, onPick = vm::setThinking, onDismiss = { sheet = null })
        Sheet.OVERRIDES -> OverridesSheet(s, vm, onPersona = { sheet = Sheet.PERSONA }, onOpenWeb = openWeb, onDismiss = { sheet = null }, onEditPersonas = { editPersona = s.personaId ?: "" })
        Sheet.WORKSPACE -> WorkspaceSheet(s.workspace, vm, onDismiss = { sheet = null })
        Sheet.RECENT -> RecentSheet(s.recentMessages, onPick = { vm.useRecent(it); sheet = null }, onDismiss = { sheet = null },
            inChat = remember(sessionId) { commands?.sentMessages().orEmpty().map { it.text }.filter { it.isNotBlank() }.asReversed() })
        Sheet.CHIPS -> AllChipsSheet(s.chips, onTap = { sheet = null; chipInfo = it }, onRemove = vm::removeChip, onDismiss = { sheet = null })
        Sheet.SEND_LATER -> SendLaterSheet(app.container.api, sessionId, running,
            onQueue = { newChat, start -> vm.sendLater(newChat, start) { sheet = null } }, onDismiss = { sheet = null })
        null -> Unit
    }
    AttachPickerSheet(s, vm)
    s.reply?.let { ReplySheet(it, onDismiss = vm::closeReply) }
    if (s.messages && commands != null) MessagesSheet(commands, vm, onDismiss = vm::closeMessages)
    s.skillPick?.let { SkillPickSheet(it, onPick = { n, f -> vm.refineSkill(n, f) }, onDismiss = vm::closeSkillPick) }
    s.draft?.let { d -> sessionId?.let { sid -> DraftSheet(app.container, sid, d, onDismiss = vm::closeDraft, onNotice = vm::notify) } }
    s.run?.let { dev.outis.app.feature.memory.RunResultSheet(it, onDismiss = vm::closeRun, onUndoRun = vm::undoRun, onUndoStep = vm::undoRunStep) }
    s.templates?.let { t -> TemplateSheet(t, onPick = { vm.useTemplate(it.name, "") }, onDismiss = vm::closeTemplates) }
    chipInfo?.let { chip ->
        val upload = s.uploads.firstOrNull { it.key == chip.itemId && it.isImage && it.source != null }?.takeIf { chip.kind == ChipKind.IMAGE }
        ChipInfoDialog(
            chip,
            canPin = sessionId != null,
            onPin = { chip.ref?.let(vm::pin) },
            onUnpinKeep = { chip.ref?.let { vm.unpin(it, keep = true) } },
            onRemove = { vm.removeChip(chip) },
            onCrop = upload?.let { u -> { cropFor = u } },
            onDismiss = { chipInfo = null },
        )
    }
    cropFor?.let { u ->
        CropSheet(
            source = Uri.parse(u.source),
            name = u.name,
            onDismiss = { cropFor = null },
            onResult = { name, mime, bytes -> cropFor = null; vm.replaceUpload(u.key, name, mime, bytes) },
        )
    }
    editPersona?.let { id ->
        PersonaEditorSheet(app.container, id.ifEmpty { "" }, onDismiss = { editPersona = null }, onChanged = vm::reloadPersonas,
            onTryIt = { pid -> editPersona = null; dev.outis.app.feature.shell.ChatNav.newChatWith(pid) })
    }
    if (wsUpload) {
        dev.outis.app.core.ui.components.OutisDialog(
            onDismiss = { wsUpload = false },
            title = "Upload to workspace",
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                    Text("The files go to this chat's upload folder; a chip tells the agent where they are.", style = MaterialTheme.typography.bodySmall, color = c.muted)
                    dev.outis.app.core.ui.components.SwitchRow("From outside sources", checked = wsOutside, onCheckedChange = { wsOutside = it },
                        subtitle = "Untrusted until you mark them in Trust")
                }
            },
            confirmButton = {
                Row {
                    LinkButton("Folder…", onClick = { wsUpload = false; attempt { wsFolder.launch(null) } })
                    LinkButton("Files…", onClick = { wsUpload = false; wsFiles.launch(arrayOf("*/*")) })
                }
            },
            dismissButton = { LinkButton("Cancel", onClick = { wsUpload = false }) },
        )
    }
    editQueued?.let { q -> QueueEditDialog(q, onDismiss = { editQueued = null }) { vm.editQueued(q, it); editQueued = null } }
}

/**
 * The web's phone gesture (static/js/app.js:1898-1922): a quick, mostly horizontal swipe across the composer picks
 * the next chat type (under 700 ms, at least 56 dp across, at most 28 dp up or down, twice as wide as tall). Watches the touch
 * without consuming it, so taps, typing and selection work as before.
 */
private fun typeSwipe(onStep: (back: Boolean) -> Unit): Modifier = Modifier.pointerInput(Unit) {
    awaitEachGesture {
        val down = awaitFirstDown(requireUnconsumed = false, pass = PointerEventPass.Initial)
        val start = down.position
        val t0 = down.uptimeMillis
        var last = start
        var lastAt = t0
        while (true) {
            val ev = awaitPointerEvent(PointerEventPass.Initial)
            val ch = ev.changes.firstOrNull { it.id == down.id } ?: break
            last = ch.position
            lastAt = ch.uptimeMillis
            if (ev.changes.size > 1) return@awaitEachGesture
            if (!ch.pressed) break
        }
        val dx = last.x - start.x
        val dy = last.y - start.y
        val ok = lastAt - t0 <= 700 && kotlin.math.abs(dx) >= 56.dp.toPx() && kotlin.math.abs(dy) <= 28.dp.toPx() && kotlin.math.abs(dx) >= kotlin.math.abs(dy) * 2
        if (ok) onStep(dx > 0)
    }
}

/** The composer's message field: borderless inside the composer box; long-press while empty offers recent messages. */
@Composable
private fun MessageField(s: ComposerState, placeholder: String, onValue: (androidx.compose.ui.text.input.TextFieldValue) -> Unit, onLongPressEmpty: () -> Unit) {
    val c = MaterialTheme.colorScheme
    val longPress = LocalViewConfiguration.current.longPressTimeoutMillis
    val style = MaterialTheme.typography.bodyLarge.copy(color = c.onSurface)
    BasicTextField(
        value = s.field,
        onValueChange = onValue,
        textStyle = style,
        cursorBrush = SolidColor(c.primary),
        modifier = Modifier.fillMaxWidth().heightIn(min = 44.dp, max = 200.dp)
            .pointerInput(s.field.text.isEmpty()) {
                if (s.field.text.isNotEmpty()) return@pointerInput
                awaitEachGesture {
                    awaitFirstDown(requireUnconsumed = false, pass = PointerEventPass.Initial)
                    val up = withTimeoutOrNull(longPress) { waitForUpOrCancellation(PointerEventPass.Initial) }
                    if (up == null) onLongPressEmpty()
                }
            },
        decorationBox = { inner ->
            Box(Modifier.fillMaxWidth().padding(horizontal = Space.xs, vertical = Space.sm + Space.xxs)) {
                if (s.field.text.isEmpty()) Text(placeholder, style = style, color = c.muted)
                inner()
            }
        },
    )
}

/** Mic state line (web: #mic-status): listening with level and partial text, transcribing, where audio goes. */
@Composable
private fun MicStatusRow(state: MicMachine.State, level: Float, partial: String, micMode: String, choice: SpeechEngines.Choice?, onCancel: () -> Unit) {
    val c = MaterialTheme.colorScheme
    Column(
        Modifier.fillMaxWidth().padding(bottom = Space.xs).clip(OutisShapes.control).background(c.card)
            .border(Borders.width, if (state == MicMachine.State.ERROR) c.error else c.border, OutisShapes.control)
            .padding(horizontal = Space.md, vertical = Space.xs)
            .semantics { contentDescription = "Microphone: ${state.name.lowercase()}" },
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            if (state == MicMachine.State.LISTENING) {
                Box(Modifier.width(48.dp).heightIn(min = 6.dp, max = 6.dp).clip(RoundedCornerShape(3.dp)).background(c.border)) {
                    Box(Modifier.width((48 * level.coerceIn(0f, 1f)).dp).heightIn(min = 6.dp, max = 6.dp).background(c.error))
                }
                Spacer(Modifier.width(Space.sm))
            }
            Text(
                when (state) {
                    MicMachine.State.STARTING -> "Starting the microphone…"
                    MicMachine.State.LISTENING -> if (micMode == "toggle") "Listening, tap to stop" else "Listening, release to stop"
                    MicMachine.State.TRANSCRIBING -> "Transcribing…"
                    else -> "Microphone error"
                },
                style = MaterialTheme.typography.bodySmall, color = c.onSurface,
                modifier = Modifier.weight(1f),
            )
            if (state != MicMachine.State.ERROR) LinkButton("Cancel", onClick = onCancel)
        }
        if (partial.isNotEmpty() && state == MicMachine.State.LISTENING) {
            Text("“$partial”", style = MaterialTheme.typography.bodySmall, color = c.onSurface)
        }
        choice?.let { Text(it.describe(), style = MaterialTheme.typography.labelSmall, color = c.onSurface.copy(alpha = 0.65f)) }
    }
}

private enum class ActionMode { MIC, SEND, QUEUE, STOP }

/** The one action slot (messaging-app style): mic while empty, Send with text, Stop while running. */
@Composable
private fun ActionButton(mode: ActionMode, enabled: Boolean, recording: Boolean, micGesture: Modifier, onClick: (ActionMode) -> Unit) {
    val c = MaterialTheme.colorScheme
    val (icon, label) = when (mode) {
        ActionMode.MIC -> ComposerIcons.Mic to "Hold to talk"
        ActionMode.SEND -> OutisIcons.Send to "Send"
        ActionMode.QUEUE -> OutisIcons.Send to "Queue for the agent"
        ActionMode.STOP -> OutisIcons.Stop to "Stop"
    }
    val bg = when {
        mode == ActionMode.MIC && recording -> c.error
        mode == ActionMode.MIC -> c.raised
        !enabled -> c.raised
        else -> c.primary
    }
    val fg = when {
        mode == ActionMode.MIC && recording -> c.onError
        mode == ActionMode.MIC || !enabled -> c.onSurface
        else -> c.onPrimary
    }
    val base = Modifier.size(Dimens.touch).clip(OutisShapes.control).background(bg)
    Box(
        if (mode == ActionMode.MIC) base.then(micGesture).semantics { contentDescription = label }
        else base.clickable(enabled = enabled, role = Role.Button, onClickLabel = label) { onClick(mode) }.semantics { contentDescription = label },
        contentAlignment = Alignment.Center,
    ) { Icon(icon, contentDescription = null, tint = fg, modifier = Modifier.size(Dimens.icon)) }
}

/** The composer's one-line notice (result of a command, an error) with up to two actions. */
@Composable
private fun NoticeRow(n: Notice, onDismiss: () -> Unit) {
    val c = MaterialTheme.colorScheme
    Row(
        Modifier.fillMaxWidth().padding(bottom = Space.xs).clip(OutisShapes.control).background(c.card)
            .border(Borders.width, c.border, OutisShapes.control).padding(start = Space.md),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(n.text, style = MaterialTheme.typography.bodySmall, color = c.onSurface, modifier = Modifier.weight(1f).padding(vertical = Space.sm))
        if (n.actionLabel != null && n.action != null) LinkButton(n.actionLabel, onClick = { onDismiss(); n.action.invoke() })
        if (n.action2Label != null && n.action2 != null) LinkButton(n.action2Label, onClick = { onDismiss(); n.action2.invoke() })
        OutisIconButton(OutisIcons.Cross, contentDescription = "Dismiss", onClick = onDismiss, size = 36.dp)
    }
}

/**
 * The trigger popup above the composer (static/js/chat/triggerPopup.js): a bordered card; slash commands are grouped
 * under their category, as the web's popup (web-ref composer_popup.png).
 */
@Composable
private fun TriggerPopupView(p: PopupState, onPick: (PopupItem) -> Unit, onClose: () -> Unit) {
    val c = MaterialTheme.colorScheme
    Column(
        Modifier.fillMaxWidth().padding(bottom = Space.xs).clip(OutisShapes.card).background(c.card)
            .border(Borders.width, c.border, OutisShapes.card),
    ) {
        Row(Modifier.fillMaxWidth().padding(start = Space.md), verticalAlignment = Alignment.CenterVertically) {
            Text(p.match.kind.label, style = OutisText.section, color = c.muted, modifier = Modifier.weight(1f))
            if (p.loading) LinearProgressIndicator(Modifier.width(48.dp), color = c.primary)
            OutisIconButton(OutisIcons.Cross, contentDescription = "Close", onClick = onClose, size = 36.dp)
        }
        androidx.compose.material3.HorizontalDivider(thickness = Borders.width, color = c.divider)
        LazyColumn(Modifier.heightIn(max = 260.dp)) {
            itemsIndexed(p.items, key = { i, it -> popupKey(it, i) }) { i, item ->
                val cat = (item as? PopupItem.CommandItem)?.cmd?.category.orEmpty().ifEmpty { if (item is PopupItem.CommandItem) "Skills" else "" }
                val prevCat = (p.items.getOrNull(i - 1) as? PopupItem.CommandItem)?.cmd?.category.orEmpty().ifEmpty { if (i > 0 && p.items[i - 1] is PopupItem.CommandItem) "Skills" else "" }
                if (item is PopupItem.CommandItem && cat != prevCat) {
                    Text(cat.uppercase(), style = OutisText.section, color = c.muted, modifier = Modifier.padding(start = Space.md, top = Space.sm, bottom = Space.xxs))
                }
                if (item is PopupItem.CommandItem) {
                    Row(Modifier.fillMaxWidth().clickable { onPick(item) }.padding(horizontal = Space.md, vertical = Space.sm), verticalAlignment = Alignment.CenterVertically) {
                        Text(item.cmd.token, style = MaterialTheme.typography.bodyMedium, color = c.accent, maxLines = 1)
                        Spacer(Modifier.width(Space.sm))
                        Text(item.help, style = MaterialTheme.typography.bodySmall, color = c.onSurface, maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
                    }
                } else {
                    Column(Modifier.fillMaxWidth().clickable { onPick(item) }.padding(horizontal = Space.md, vertical = Space.sm)) {
                        Text(item.title, style = MaterialTheme.typography.bodyMedium, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        val help = remember(item.help, item.title) { popupHelp(item.help, item.title) }
                        if (help.isNotBlank()) Text(help, style = MaterialTheme.typography.bodySmall, color = c.muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    }
                }
            }
            if (p.items.isEmpty() && !p.loading && p.note != null) {
                item { Text(p.note, Modifier.padding(Space.md), style = MaterialTheme.typography.bodySmall, color = c.muted) }
            }
        }
    }
}

/** "Note · # Env vars": a note's snippet starts with its own Markdown heading; drop the `#` and a snippet that only repeats the title. */
internal fun popupHelp(help: String, title: String): String =
    help.split(" \u00b7 ").map { it.replace(Regex("^#{1,6}\\s+"), "").trim() }
        .filter { it.isNotEmpty() && !it.equals(title.trim(), ignoreCase = true) }
        .joinToString(" \u00b7 ")

private fun popupKey(it: PopupItem, i: Int): String =
    (it as? PopupItem.RefItem)?.let { r -> "r:" + r.ref.kind + r.ref.id } ?: (it as? PopupItem.EntityItem)?.id?.let { "e:$it" } ?: "c:${it.title}:$i"

/**
 * A chip of the strip: compact input pill; tap = what it does on send, × = remove (upload: cancel). An image upload
 * shows its thumbnail (chat/fileHandler.js `_createChip`), a "Full" / "<cap>" size toggle when the photo is longer than the
 * vision cap ([onFull]), and the "from outside sources" toggle ([onOutside]).
 */
@Composable
internal fun StripChip(
    c: Chip,
    onTap: () -> Unit,
    onRemove: () -> Unit,
    upload: Upload? = null,
    full: Boolean = false,
    onFull: (() -> Unit)? = null,
    sideCap: Int = 0,
    onOutside: (() -> Unit)? = null,
) {
    val base = c.label.let { if (upload != null && it.length > 22) it.take(20) + "…" else it }
    val text = when {
        c.error != null -> "$base (failed)"
        c.progress != null -> "$base ${(c.progress * 100).toInt()}%"
        else -> base
    }
    val thumb = upload?.takeIf { it.isImage }?.source?.let { rememberThumbnail(it) }
    val cs = MaterialTheme.colorScheme
    Pill(
        text,
        modifier = Modifier.widthIn(max = 280.dp).semantics { contentDescription = c.summary + if (upload?.outside == true) " (from outside sources)" else "" },
        variant = PillVariant.Input,
        selected = c.kind.chatScoped,
        icon = chipIcon(c),
        onClick = onTap,
        onRemove = onRemove,
        leading = thumb?.let { bmp ->
            {
                androidx.compose.foundation.Image(
                    bmp, contentDescription = null,
                    contentScale = androidx.compose.ui.layout.ContentScale.Crop,
                    modifier = Modifier.size(Dimens.controlSmall - Space.xs).clip(OutisShapes.control),
                )
            }
        },
        trailing = if (onFull == null && onOutside == null) null else ({
            if (onFull != null) {
                val label = if (full) "Full" else sideCap.toString()
                Text(
                    label,
                    style = OutisText.meta,
                    color = if (full) cs.primary else cs.muted,
                    modifier = Modifier.clip(OutisShapes.pill).border(Borders.width, if (full) cs.primary else cs.border, OutisShapes.pill)
                        .clickable(role = Role.Button, onClickLabel = if (full) "Send at $sideCap px" else "Send at full size", onClick = onFull)
                        .semantics { contentDescription = if (full) "Sent at full size; tap to send at $sideCap px" else "Sent at $sideCap px; tap to send at full size" }
                        .padding(horizontal = Space.xs, vertical = Space.xxs),
                )
            }
            if (onOutside != null) {
                val on = upload?.outside == true
                Icon(
                    ComposerIcons.Web, contentDescription = null, tint = if (on) cs.warn else cs.muted,
                    modifier = Modifier.padding(start = Space.xxs).size(28.dp).clip(OutisShapes.pill)
                        .clickable(role = Role.Switch, onClickLabel = if (on) "Mark as your own file" else "Mark as from outside sources", onClick = onOutside)
                        .semantics { contentDescription = if (on) "Marked from outside sources" else "Mark as from outside sources" }
                        .padding(Space.xs),
                )
            }
        }),
    )
}

/** A small thumbnail of a local image (content URI), decoded off the main thread at ~96 px. */
@Composable
private fun rememberThumbnail(source: String): androidx.compose.ui.graphics.ImageBitmap? {
    val ctx = LocalContext.current
    val state = androidx.compose.runtime.produceState<androidx.compose.ui.graphics.ImageBitmap?>(null, source) {
        value = withContext(Dispatchers.IO) {
            attempt {
                val uri = Uri.parse(source)
                val bounds = android.graphics.BitmapFactory.Options().apply { inJustDecodeBounds = true }
                ctx.contentResolver.openInputStream(uri)?.use { android.graphics.BitmapFactory.decodeStream(it, null, bounds) }
                var sample = 1
                while (maxOf(bounds.outWidth, bounds.outHeight) / (sample * 2) >= 96) sample *= 2
                val opts = android.graphics.BitmapFactory.Options().apply { inSampleSize = sample }
                ctx.contentResolver.openInputStream(uri)?.use { android.graphics.BitmapFactory.decodeStream(it, null, opts) }?.asImageBitmap()
            }.getOrNull()
        }
    }
    return state.value
}

/** An image's longest side from its header only (null = unreadable). */
internal fun imageLongestSide(ctx: Context, uri: Uri): Int? = attempt {
    val o = android.graphics.BitmapFactory.Options().apply { inJustDecodeBounds = true }
    ctx.contentResolver.openInputStream(uri)?.use { android.graphics.BitmapFactory.decodeStream(it, null, o) }
    maxOf(o.outWidth, o.outHeight).takeIf { it > 0 }
}.getOrNull()

internal fun chipIcon(c: Chip): ImageVector = when (c.kind) {
    ChipKind.IMAGE -> ComposerIcons.Image
    ChipKind.UPLOAD -> ComposerIcons.File
    ChipKind.PIN -> ComposerIcons.Pin
    ChipKind.LOOP -> ComposerIcons.History
    ChipKind.GRANT -> ComposerIcons.Shell
    ChipKind.ENTITY -> ComposerIcons.Persona
    ChipKind.OVERRIDES -> ComposerIcons.Sliders
    ChipKind.TOOL -> when (c.itemId) {
        "web" -> ComposerIcons.Web
        "shell" -> ComposerIcons.Shell
        "research" -> ComposerIcons.Research
        else -> ComposerIcons.Folder
    }
    else -> ComposerIcons.Attach
}

/** Name, size (-1 unknown) and type of a content URI. */
internal fun describe(ctx: Context, uri: Uri): Triple<String, Long, String> {
    var name = uri.lastPathSegment ?: "file"
    var size = -1L
    attempt {
        ctx.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE), null, null, null)?.use { c ->
            if (c.moveToFirst()) {
                c.getString(0)?.let { name = it }
                if (!c.isNull(1)) size = c.getLong(1)
            }
        }
    }
    val mime = ctx.contentResolver.getType(uri) ?: "application/octet-stream"
    return Triple(name, size, mime)
}

/** Model and Thinking of the open chat, for the chat header's pill. */
data class ModelThinking(
    /** The model id, or null before the route has loaded. */
    val model: String?,
    /** Short label: the model id after its last "/", or "Model". */
    val modelLabel: String,
    /** The Thinking choice's label ("Default", "Off", "High", ...). */
    val thinkingLabel: String,
    /** The model has a Thinking control (else hide the Thinking part, as the web does). */
    val thinkingAvailable: Boolean,
)

/**
 * The open chat's model and Thinking choice, read from the composer (same view model as [ChatComposer]).
 * For the chat header pill; open [ModelSheet] / [ThinkingSheet] from it.
 */
@Composable
fun rememberModelThinking(): ModelThinking {
    val s by composerViewModel().state.collectAsState()
    return ModelThinking(
        model = s.model?.model,
        modelLabel = s.model?.model?.substringAfterLast('/') ?: "Model",
        thinkingLabel = s.thinkingLabel,
        thinkingAvailable = s.thinkingAvailable,
    )
}

/**
 * The model picker (static/js/models/picker.js): search, favourites, recents, every route, refresh. Picking saves
 * the model to the open chat (`PATCH /api/session/{sid}`), or to the next new chat. Uses the composer's view
 * model, so it must be shown on the same screen as [ChatComposer]. Call: `if (open) ModelSheet(onDismiss = { open = false })`.
 */
@Composable
fun ModelSheet(onDismiss: () -> Unit) {
    val vm = composerViewModel()
    val s by vm.state.collectAsState()
    LaunchedEffect(Unit) { if (s.routes.isEmpty() && !s.routesLoading) vm.loadModels(false) }
    ModelSheetContent(s, vm, onDismiss)
}

/**
 * The Thinking choice of the open chat's model (static/js/models/picker.js:1153-1230), saved per chat
 * (`POST /api/session/{sid}/generation-settings`). Same rules as [ModelSheet].
 */
@Composable
fun ThinkingSheet(onDismiss: () -> Unit) {
    val vm = composerViewModel()
    val s by vm.state.collectAsState()
    ThinkingSheetContent(s, onPick = vm::setThinking, onDismiss = onDismiss)
}
