package dev.outis.app.feature.chat

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.InlineSpinner
import android.content.Intent
import dev.outis.app.feature.trash.trashUndo
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.rememberScrollState
import androidx.compose.ui.draw.clip
import dev.outis.app.core.ui.border
import androidx.compose.foundation.gestures.Orientation
import androidx.compose.foundation.gestures.draggable
import androidx.compose.foundation.gestures.rememberDraggableState
import androidx.compose.foundation.interaction.DragInteraction
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.material3.Badge
import androidx.compose.material3.BadgedBox
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DrawerValue
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalDrawerSheet
import androidx.compose.material3.ModalNavigationDrawer
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Text
import androidx.compose.material3.VerticalDivider
import androidx.compose.material3.rememberDrawerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.LocalLayoutDirection
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.platform.UriHandler
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import dev.outis.app.core.platform.DeepLink
import dev.outis.app.core.platform.DeepLinks
import dev.outis.app.core.ui.ActionSheet
import dev.outis.app.core.ui.Borders
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.SheetAction
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.card
import dev.outis.app.core.ui.components.scrollEdgeFade
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.divider
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.warn
import dev.outis.app.feature.chat.cards.CardView
import dev.outis.app.feature.chat.cards.HelperCards
import dev.outis.app.feature.chat.cards.HelperSubChat
import dev.outis.app.feature.chat.cards.LocalChatRunning
import dev.outis.app.feature.chat.cards.LoopChips
import dev.outis.app.feature.chat.cards.ResearchCard
import dev.outis.app.feature.chat.cards.UnsupportedRow
import dev.outis.app.feature.chat.composer.ChatComposer
import dev.outis.app.feature.chat.composer.ModelSheet
import dev.outis.app.feature.chat.composer.PersonaSheet
import dev.outis.app.feature.chat.composer.ThinkingSheet
import dev.outis.app.feature.chat.composer.chatCommandHost
import dev.outis.app.feature.chat.composer.composerViewModel
import dev.outis.app.feature.chat.composer.rememberModelThinking
import dev.outis.app.feature.chat.drawer.ChatDrawer
import dev.outis.app.feature.chat.drawer.DrawerTab
import dev.outis.app.core.network.s
import dev.outis.app.core.network.b
import dev.outis.app.core.network.i
import dev.outis.app.feature.chat.render.ChatEnv
import dev.outis.app.feature.chat.render.ExternalLinks
import dev.outis.app.feature.chat.render.LocalChatEnv
import dev.outis.app.feature.shell.ChatNav
import dev.outis.app.feature.shell.Features
import dev.outis.app.openInBrowser
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.launch

/**
 * One chat: header, transcript, cards, composer and the right drawer (Plan / Lookout / Background).
 *
 * [onOpenFeature] opens another feature (a wiki page: `("notes", path)`; in-app links in answers).
 * The shell hands FeatureContext only to features, so the chat list owner wires it; when null, the web opens.
 * [onOpenChat] opens another chat (a branch, a chat link); null uses the shell's [ChatNav].
 * [showTitle] draws the chat title in the header (off while the host's top bar shows it).
 */
@Composable
fun ChatScreen(
    vm: ChatViewModel,
    modifier: Modifier = Modifier,
    onOpenFeature: ((key: String, arg: String?) -> Unit)? = null,
    onOpenChat: ((String?) -> Unit)? = null,
    showTitle: Boolean = false,
) {
    val state by vm.state.collectAsState()
    val ctx = LocalContext.current
    val clipboard = LocalClipboardManager.current
    val snackbar = remember { SnackbarHostState() }
    val scope = rememberCoroutineScope()
    val baseUrl by produceState<String?>(null) { value = vm.api.baseUrlNow() }
    val env = remember(baseUrl, state.sessionId) { ChatEnv(vm.api, baseUrl, state.sessionId) }
    fun web(path: String) = baseUrl?.let { openInBrowser(ctx, it.trimEnd('/') + "/" + path.trimStart('/')) }
    var drawerTab by rememberSaveable { mutableStateOf(DrawerTab.PLAN) }
    var scrollRequest by remember { mutableStateOf<String?>(null) }
    var closeDrawer by remember { mutableStateOf(0) }
    var drawerRequest by remember { mutableStateOf(0) }
    val openFeature: (String, String?) -> Unit = { k, a -> onOpenFeature?.invoke(k, a) ?: web("/") }
    val openChat: (String?) -> Unit = { id -> onOpenChat?.invoke(id) ?: ChatNav.open(id) }

    LifecycleEventEffect(Lifecycle.Event.ON_RESUME) {
        vm.reattachIfRunning()
        vm.startPolling()
    }
    LifecycleEventEffect(Lifecycle.Event.ON_PAUSE) { vm.stopPolling() }
    DisposableEffect(vm) { onDispose { vm.stopPolling() } }
    androidx.lifecycle.compose.LifecycleResumeEffect(state.sessionId) {
        val sid = state.sessionId
        dev.outis.app.core.platform.events.VisibleChat.set(sid)
        if (sid != null) dev.outis.app.core.platform.Notifier.cancel(ctx, dev.outis.app.core.platform.events.EventNotifier.chatNotificationId(sid))
        onPauseOrDispose { dev.outis.app.core.platform.events.VisibleChat.clear(sid) }
    }

    LaunchedEffect(Unit) {
        ChatDrawerRequests.requests.collect { tab ->
            ChatDrawerRequests.consumed()
            drawerTab = DrawerTab.entries.firstOrNull { it.name.equals(tab, ignoreCase = true) } ?: DrawerTab.PLAN
            drawerRequest++
        }
    }
    LaunchedEffect(vm) {
        vm.effects.collect { e ->
            when (e) {
                is ChatEffect.Snack -> scope.launch {
                    val acted = if (e.trashSource != null) snackbar.trashUndo(e.text, e.trashSource, e.action)
                    else snackbar.showSnackbar(e.text, e.action, duration = if (e.action != null) SnackbarDuration.Long else SnackbarDuration.Short) == SnackbarResult.ActionPerformed
                    if (acted) e.onAction?.invoke()
                }
                is ChatEffect.Copy -> {
                    clipboard.setText(AnnotatedString(e.text))
                    scope.launch { snackbar.showSnackbar("Copied") }
                }
                is ChatEffect.OpenChat -> openChat(e.sessionId)
                is ChatEffect.OpenFeature -> openFeature(e.key, e.arg)
                is ChatEffect.OpenWeb -> web(e.path)
                is ChatEffect.OpenDrawer -> {
                    drawerTab = DrawerTab.entries.firstOrNull { it.name.equals(e.tab, ignoreCase = true) } ?: DrawerTab.PLAN
                    drawerRequest++
                }
                is ChatEffect.Print -> printHtml(ctx, e.title, e.html)
                is ChatEffect.ScrollTo -> scrollRequest = e.key
                is ChatEffect.Share -> {
                    val send = Intent(Intent.ACTION_SEND).apply {
                        type = "text/markdown"
                        putExtra(Intent.EXTRA_SUBJECT, e.title)
                        putExtra(Intent.EXTRA_TEXT, e.text)
                    }
                    attempt { ctx.startActivity(Intent.createChooser(send, "Export chat").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
                }
            }
        }
    }

    var pendingLink by remember { mutableStateOf<String?>(null) }
    val uriHandler = remember(baseUrl, onOpenFeature, onOpenChat) {
        ChatLinkHandler(
            baseUrl, Features.all.map { it.key }.toSet(), openFeature, openChat,
            onPlan = { drawerTab = DrawerTab.PLAN; drawerRequest++ },
            external = { raw ->
                if (ExternalLinks.asks(raw, baseUrl)) pendingLink = raw.trim().let { if (it.startsWith("//")) "https:$it" else it }
                else openInBrowser(ctx, env.absolute(raw))
            },
            onDrawer = { t -> drawerTab = if (t == "lookout") DrawerTab.LOOKOUT else DrawerTab.BACKGROUND; drawerRequest++ },
        )
    }

    var helperOpen by rememberSaveable { mutableStateOf<String?>(null) }

    val snackFn: (String, String?, (() -> Unit)?) -> Unit = remember(snackbar) {
        { text, action, onAction ->
            scope.launch {
                val r = snackbar.showSnackbar(text, action, duration = if (action != null) SnackbarDuration.Long else SnackbarDuration.Short)
                if (r == SnackbarResult.ActionPerformed) onAction?.invoke()
            }
        }
    }
    CompositionLocalProvider(LocalChatEnv provides env, LocalUriHandler provides uriHandler, LocalChatRunning provides state.running, LocalChatSnack provides snackFn) {
        BoxWithConstraints(modifier.fillMaxSize()) {
            val wide = maxWidth >= 840.dp
            var paneOpen by rememberSaveable { mutableStateOf(true) }
            val drawerContent: @Composable (Boolean) -> Unit = { shown ->
                ChatDrawer(
                    visible = shown,
                    sessionId = state.sessionId,
                    api = vm.api,
                    snackbar = snackbar,
                    onOpenFeature = onOpenFeature,
                    onOpenWeb = { web(it) },
                    onOpenHelper = { helperOpen = it },
                    tab = drawerTab,
                    onTab = { drawerTab = it },
                    running = state.running,
                    onOpenChat = openChat,
                    cards = vm,
                    onShowCard = { planId ->
                        state.items.firstOrNull { it is ChatItem.CardItem && (it.card as? dev.outis.app.feature.chat.cards.Card.Plan)?.planId == planId }?.let { vm.jumpTo(it.key) }
                        closeDrawer++
                    },
                )
            }
            if (wide) {
                LaunchedEffect(drawerRequest) { if (drawerRequest > 0) paneOpen = true }
                Row(Modifier.fillMaxSize()) {
                    Box(Modifier.weight(1f).fillMaxHeight()) {
                        ChatColumn(vm, state, showTitle, onDrawer = { paneOpen = !paneOpen }, onHelper = { helperOpen = it }, onOpenFeature = openFeature, scrollRequest = scrollRequest, onScrolled = { scrollRequest = null }, onDrawerTab = { drawerTab = it; drawerRequest++ })
                    }
                    if (paneOpen) {
                        VerticalDivider(thickness = Borders.width, color = MaterialTheme.colorScheme.divider)
                        Box(Modifier.width(360.dp).fillMaxHeight()) { drawerContent(true) }
                    }
                }
            } else {
                val drawer = rememberDrawerState(DrawerValue.Closed)
                LaunchedEffect(drawerRequest) { if (drawerRequest > 0) drawer.open() }
                LaunchedEffect(closeDrawer) { if (closeDrawer > 0) drawer.close() }
                // Back closes the open drawer first (it must never leave the chat while the drawer covers it).
                androidx.activity.compose.BackHandler(enabled = drawer.isOpen) { scope.launch { drawer.close() } }
                val ltr = LocalLayoutDirection.current
                CompositionLocalProvider(LocalLayoutDirection provides if (ltr == LayoutDirection.Ltr) LayoutDirection.Rtl else LayoutDirection.Ltr) {
                    ModalNavigationDrawer(
                        drawerState = drawer,
                        gesturesEnabled = drawer.isOpen,
                        drawerContent = {
                            CompositionLocalProvider(LocalLayoutDirection provides ltr) {
                                ModalDrawerSheet(drawerContainerColor = MaterialTheme.colorScheme.background, modifier = Modifier.width(340.dp)) { drawerContent(drawer.isOpen) }
                            }
                        },
                    ) {
                        CompositionLocalProvider(LocalLayoutDirection provides ltr) {
                            Box(Modifier.fillMaxSize()) {
                                ChatColumn(vm, state, showTitle, onDrawer = { scope.launch { drawer.open() } }, onHelper = { helperOpen = it }, onOpenFeature = openFeature, scrollRequest = scrollRequest, onScrolled = { scrollRequest = null }, onDrawerTab = { drawerTab = it; drawerRequest++ })
                                Box(
                                    Modifier.align(Alignment.CenterEnd).width(16.dp).fillMaxHeight(0.7f)
                                        .draggable(
                                            orientation = Orientation.Horizontal,
                                            state = rememberDraggableState { dx -> if (dx < -8f) scope.launch { drawer.open() } },
                                        ),
                                )
                            }
                        }
                    }
                }
            }
            OutisSnackbarHost(snackbar, Modifier.align(Alignment.BottomCenter).padding(bottom = 96.dp))
        }
        helperOpen?.let { id -> HelperSubChat(id, vm.api, chatTitle = state.title) { helperOpen = null } }
        pendingLink?.let { url ->
            ExternalLinkDialog(
                url,
                onOpen = { pendingLink = null; openInBrowser(ctx, url) },
                onCopy = { pendingLink = null; clipboard.setText(AnnotatedString(url)); snackFn("Link copied", null, null) },
                onDismiss = { pendingLink = null },
            )
        }
    }
}

/** Open / Copy / Cancel for a link that leaves the app: host large, full URL below. */
@Composable
private fun ExternalLinkDialog(url: String, onOpen: () -> Unit, onCopy: () -> Unit, onDismiss: () -> Unit) {
    OutisDialog(
        onDismiss = onDismiss,
        title = "Open link?",
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                ExternalLinks.host(url)?.let { Text(it, style = MaterialTheme.typography.titleMedium) }
                Text(url, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, maxLines = 6, overflow = TextOverflow.Ellipsis)
            }
        },
        confirmButton = { PrimaryButton("Open", onOpen, small = true) },
        dismissButton = {
            Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                GhostButton("Cancel", onDismiss, small = true)
                GhostButton("Copy", onCopy, small = true)
            }
        },
    )
}

/**
 * Routes a link tapped in an answer: the web's hash links (`#todo-`, `#entity-`, `#document-`, `#note-`,
 * `#session-`, `#event-`, `#open=...`, chat/renderer.js:2202), same-server URLs with such a hash, and vault
 * page paths (`Knowledge/X.md`) open in the app; `#plan` opens the Plan tab; anything else in the browser.
 */
class ChatLinkHandler(
    private val baseUrl: String?,
    private val known: Set<String>,
    private val openFeature: (String, String?) -> Unit,
    private val openChat: (String?) -> Unit,
    private val onPlan: () -> Unit,
    private val external: (String) -> Unit,
    private val onDrawer: (String) -> Unit = { onPlan() },
) : UriHandler {
    override fun openUri(uri: String) {
        when (val r = route(uri, baseUrl, known)) {
            is LinkRoute.App -> when (val d = r.link) {
                is DeepLink.Chat -> openChat(d.sessionId)
                is DeepLink.Feature -> openFeature(d.key, d.arg)
            }
            LinkRoute.Plan -> onPlan()
            is LinkRoute.Drawer -> onDrawer(r.tab)
            is LinkRoute.External -> external(r.url)
        }
    }

    sealed interface LinkRoute {
        data class App(val link: DeepLink) : LinkRoute
        data object Plan : LinkRoute
        /** `#lookout` / `#background`: that tab of the chat's drawer (the web's Lookout / Background windows). */
        data class Drawer(val tab: String) : LinkRoute
        data class External(val url: String) : LinkRoute
    }

    companion object {
        /** Pure routing, unit-tested. */
        fun route(uri: String, baseUrl: String?, known: Set<String>): LinkRoute {
            val u = uri.trim()
            val host = baseUrl?.let { attempt { java.net.URI(it).host }.getOrNull() }
            val fragment = when {
                u.startsWith("#") -> u.substring(1)
                host != null && (u.startsWith("http://") || u.startsWith("https://")) &&
                    attempt { java.net.URI(u).host }.getOrNull().equals(host, ignoreCase = true) -> u.substringAfter('#', "")
                else -> ""
            }
            if (fragment == "plan") return LinkRoute.Plan
            if (fragment == "lookout" || fragment == "background") return LinkRoute.Drawer(fragment)
            DeepLinks.parse(u, known, setOfNotNull(host))?.let { return LinkRoute.App(it) }
            if (fragment.isNotEmpty()) DeepLinks.parseFragment(fragment, known)?.let { return LinkRoute.App(it) }
            if (!u.contains("://") && !u.startsWith("#") && !u.startsWith("/") && !u.startsWith("mailto:") &&
                (u.lowercase().endsWith(".md") || u.lowercase().contains(".md#")) && "notes" in known
            ) return LinkRoute.App(DeepLink.Feature("notes", u))
            return LinkRoute.External(u)
        }
    }
}

@Composable
private fun ChatColumn(
    vm: ChatViewModel,
    state: ChatState,
    showTitle: Boolean,
    onDrawer: () -> Unit,
    onHelper: (String) -> Unit,
    onOpenFeature: (key: String, arg: String?) -> Unit,
    scrollRequest: String? = null,
    onScrolled: () -> Unit = {},
    onDrawerTab: (DrawerTab) -> Unit = {},
) {
    var editing by remember { mutableStateOf<ChatItem.User?>(null) }
    var manifestFor by remember { mutableStateOf<ChatItem.Assistant?>(null) }
    var editingAnswer by remember { mutableStateOf<ChatItem.Assistant?>(null) }
    var templateFor by remember { mutableStateOf<ChatItem.User?>(null) }
    var skillPick by remember { mutableStateOf<Pair<ChatItem.Assistant, List<kotlinx.serialization.json.JsonObject>>?>(null) }
    val colScope = rememberCoroutineScope()
    val snackHost = LocalChatSnack.current
    var pendingRunSend by remember(state.sessionId) { mutableStateOf<dev.outis.app.feature.chat.composer.TurnRequest?>(null) }
    var runGate by remember(state.sessionId) { mutableStateOf<Pair<dev.outis.app.feature.projects.SendGate, String>?>(null) }
    val refusedText by vm.runPausedSend.collectAsState()
    val leadApi = remember(vm) { dev.outis.app.feature.projects.LeadApi(vm.api) }
    val goalComposer = composerViewModel()
    val sidNow by rememberUpdatedState(state.sessionId)
    androidx.compose.runtime.DisposableEffect(goalComposer) {
        goalComposer.holdSend = { req ->
            val role = dev.outis.app.feature.projects.RunRoles.get(sidNow)
            val held = dev.outis.app.feature.projects.SendChoice.holds(role?.kind, role?.run?.control, req.message)
            if (held) {
                pendingRunSend = req
                runGate = dev.outis.app.feature.projects.SendChoice.gate(role?.kind, role?.run?.control) to req.message.trim()
            }
            held
        }
        onDispose { goalComposer.holdSend = null }
    }
    var hadGoal by remember(state.sessionId) { mutableStateOf(false) }
    LaunchedEffect(state.sessionId, state.goal != null) {
        if (state.goal != null) hadGoal = true
        else if (hadGoal) { hadGoal = false; goalComposer.goalEnded() }
    }
    // Kept across streamed tokens: a new instance would recompose every message row (and LocalMessageCallbacks
    // readers).
    val openFeatureNow by rememberUpdatedState(onOpenFeature)
    val cb = remember(
        vm, snackHost, state.latestAssistantKey, state.latestUserKey, state.running, state.grants, state.costUsd,
        state.persona, state.sessionId, state.ttsAvailable, state.speakingKey, state.speakingPaused, state.personaChatMode, state.censor,
    ) { MessageCallbacks(
        latestAssistantKey = state.latestAssistantKey,
        latestUserKey = state.latestUserKey,
        running = state.running,
        grants = state.grants,
        sessionCost = state.costUsd,
        persona = state.persona,
        cards = vm,
        onCopy = vm::copy,
        onRegenerate = vm::regenerate,
        onBranch = vm::branch,
        onRewrite = vm::rewrite,
        onDelete = vm::delete,
        onContinue = vm::continueAnswer,
        onEdit = { editing = it },
        onResend = vm::resend,
        onTemplate = { templateFor = it },
        onShowManifest = { manifestFor = it },
        onRetry = vm::retry,
        onSaveToWiki = vm::saveToWiki,
        onCompact = vm::compact,
        onRemoveGrant = vm::removeGrant,
        onRemoveAllGrants = vm::removeAllGrants,
        sessionId = state.sessionId,
        onSnack = snackHost,
        onOpenFeature = { k, a -> openFeatureNow(k, a) },
        onEditAnswer = { editingAnswer = it },
        onSaveSkill = vm::saveAsSkill,
        onUpdateSkill = { item -> colScope.launch { vm.skillsForUpdate(item)?.let { skillPick = item to it } } },
        ttsAvailable = state.ttsAvailable,
        speakingKey = state.speakingKey,
        onReadAloud = vm::readAloud,
        speakingPaused = state.speakingPaused,
        onPauseReading = vm::pauseReading,
        personaChatMode = state.personaChatMode,
        onSwitchPersona = vm::switchPersonaTo,
        censor = state.censor,
        onUndoHandoff = vm::undoHandoff,
        onAttachImage = vm::attachImage,
        onDeleteImage = vm::deleteImage,
    ) }
    val keyboard = LocalSoftwareKeyboardController.current
    val focusManager = LocalFocusManager.current
    val pending = state.pendingCard
    val actionCardKey = pending?.takeIf { it !is dev.outis.app.feature.chat.cards.Card.Question }?.key
    LaunchedEffect(actionCardKey) {
        if (actionCardKey != null) {
            focusManager.clearFocus()
            keyboard?.hide()
        }
    }
    CompositionLocalProvider(LocalMessageCallbacks provides cb, dev.outis.app.feature.chat.cards.LocalQuestionCards provides state.questions) {
    Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background).imePadding()) {
        val ctx = LocalContext.current
        var outsideHidden by rememberSaveable(state.sessionId) { mutableStateOf(OutsideHide.isHidden(ctx, state.sessionId)) }
        // Captures sid, not state: a lambda over state is new each token and the header would not skip.
        val sid = state.sessionId
        ChatHeader(vm, HeaderFacts.of(state, pending), showTitle, onDrawer, outsideIcon = state.outsideContent && outsideHidden, onShowOutside = { outsideHidden = false; OutsideHide.set(ctx, sid, false) }, onDrawerTab = onDrawerTab)
        state.branchOf?.let { b ->
            Row(Modifier.padding(horizontal = Space.md, vertical = Space.xxs), verticalAlignment = Alignment.CenterVertically) {
                Text("Branched from ", style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
                if (b.b("exists")) LinkButton(b.s("name") ?: "the original chat", onClick = { b.s("session_id")?.let { id -> vm.openChat(id) } })
                else Text("${b.s("name") ?: "a chat"} (deleted)", style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
            }
        }
        if (state.outsideContent && !outsideHidden) {
            OutsideContentBanner(
                state,
                onHide = { outsideHidden = true; OutsideHide.set(ctx, state.sessionId, true) },
                onReview = { state.sessionId?.let { onOpenFeature("trust", "chat:$it") } },
            )
        }
        state.restartPaused?.let { detail ->
            Banner(
                detail.ifBlank { "Outis restarted: continue the waiting continuations and loops and interrupted helpers." },
                title = "Paused after restart",
                tone = BannerTone.Warn,
                actionLabel = "Resume",
                onAction = vm::resumeAfterRestart,
                modifier = Modifier.padding(horizontal = Space.md, vertical = Space.xs),
            )
        }
        Box(Modifier.weight(1f).fillMaxWidth()) {
            Transcript(state, cb, vm, onHelper, onOpenFeature, scrollRequest, onScrolled)
            if (state.loading) CircularProgressIndicator(Modifier.align(Alignment.Center))
        }
        state.error?.let { err ->
            Banner(err, tone = BannerTone.Error, onDismiss = vm::dismissError, modifier = Modifier.padding(horizontal = Space.md, vertical = Space.xs))
        }
        TurnEndLine(turnEndLabel(state.running, pending, state.endState, state.turn), error = state.endState == "error" || state.turn?.state == "failed")
        pending?.let {
            Text(
                "Answer the card above",
                style = OutisText.meta,
                color = MaterialTheme.colorScheme.primary,
                modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.xxs),
            )
        }
        state.replyQuestion?.let { q ->
            dev.outis.app.core.ui.components.PillRow {
                dev.outis.app.core.ui.components.Pill(dev.outis.app.feature.questions.QuestionCards.chipLabel(q), selected = true,
                    icon = dev.outis.app.core.ui.OutisIcons.CircleHelp, onRemove = { vm.dropQuestionChip(q.id) })
            }
        }
        ChatComposer(
            onNotice = { text -> snackHost(text, null, null) },
            sessionId = state.sessionId,
            running = state.running,
            agentMode = state.agentMode,
            onAgentMode = vm::setAgentMode,
            onSend = vm::send,
            trySend = vm::trySend,
            onStop = vm::stop,
            onFields = vm::setComposerFields,
            cardPending = pending != null,
            onOpenFeature = { key -> onOpenFeature(key, null) },
            commands = remember(vm) { chatCommandHost(vm) },
        )
    }
    }
    val gateNow = runGate ?: refusedText?.let { dev.outis.app.feature.projects.SendGate.Paused to it }
    gateNow?.let { (g, text) ->
        val held = runGate != null
        val close = { runGate = null; pendingRunSend = null; vm.clearRunPausedSend() }
        dev.outis.app.feature.projects.RunSendChoiceDialog(g, dev.outis.app.feature.projects.RunRoles.get(state.sessionId), state.sessionId, text, leadApi,
            send = { val r = pendingRunSend; if (r != null) vm.send(r) else vm.send(text) },
            notice = { snackHost(it, null, null) },
            onDone = {
                if (dev.outis.app.feature.projects.SendChoice.clearsComposer(held, dev.outis.app.feature.projects.SendOutcome.Sent)) goalComposer.clearHeldSend()
                close(); vm.reloadHistory()
            },
            onDismiss = close)
    }
    editing?.let { item ->
        EditMessageDialog(
            item, below = vm.messagesBelow(item), first = state.items.none { it.key != item.key && (it is ChatItem.User || it is ChatItem.Assistant) && state.items.indexOf(it) < state.items.indexOf(item) },
            onDismiss = { editing = null },
            onBranch = { text, atts -> editing = null; vm.editAndBranch(item, text, atts) },
        ) { text, atts ->
            editing = null
            vm.editAndSend(item, text, atts)
        }
    }
    editingAnswer?.let { item ->
        var text by rememberSaveable(item.key) { mutableStateOf(item.answerText()) }
        OutisDialog(
            onDismiss = { editingAnswer = null },
            title = "Edit answer",
            text = { OutisTextField(text, { text = it }, Modifier.fillMaxWidth(), singleLine = false, minLines = 6) },
            confirmButton = { PrimaryButton("Save", onClick = { editingAnswer = null; vm.editAnswer(item, text) }, small = true) },
            dismissButton = { GhostButton("Cancel", onClick = { editingAnswer = null }, small = true) },
        )
    }
    templateFor?.let { item ->
        var name by rememberSaveable(item.key) { mutableStateOf(item.text.lineSequence().first().take(60)) }
        OutisDialog(
            onDismiss = { templateFor = null },
            title = "Save as template",
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                    Text("Template name: use it with /t <name>.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                    OutisTextField(name, { name = it.take(80) }, Modifier.fillMaxWidth(), placeholder = "Template name")
                }
            },
            confirmButton = { PrimaryButton("Save", enabled = name.isNotBlank(), onClick = { templateFor = null; vm.saveAsTemplate(item, name) }, small = true) },
            dismissButton = { GhostButton("Cancel", onClick = { templateFor = null }, small = true) },
        )
    }
    skillPick?.let { (item, skills) -> SkillPickSheet(skills, onPick = { name, focus -> skillPick = null; vm.updateSkill(item, name, focus) }) { skillPick = null } }
    manifestFor?.meta?.manifest?.let { m -> ManifestSheet(m, vm::promptPart) { manifestFor = null } }
}

/**
 * Header (the web's chat top bar): the title (when [showTitle]), then pills for the persona, the model and
 * Thinking choice, and the context (ring, %, session cost); the drawer button (badge when a plan waits) and
 * the chat menu.
 */
@Composable
private fun ChatHeader(
    vm: ChatViewModel,
    state: HeaderFacts,
    showTitle: Boolean,
    onDrawer: () -> Unit,
    outsideIcon: Boolean = false,
    onShowOutside: () -> Unit = {},
    onDrawerTab: (DrawerTab) -> Unit = {},
) {
    var menu by remember { mutableStateOf(false) }
    var renaming by remember { mutableStateOf(false) }
    var sheet by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(Unit) { GroupSetupRequests.requests.collect { sheet = "group" } }
    val c = MaterialTheme.colorScheme
    val mt = rememberModelThinking()
    Column(Modifier.fillMaxWidth()) {
        Row(
            Modifier.fillMaxWidth().padding(start = Space.md, end = Space.xs, top = Space.xs, bottom = Space.xs),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            val pillScroll = rememberScrollState()
            Row(
                Modifier.weight(1f).scrollEdgeFade(pillScroll).horizontalScroll(pillScroll),
                horizontalArrangement = Arrangement.spacedBy(Space.xs),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                if (showTitle) {
                    Text(
                        state.title ?: "New chat", style = MaterialTheme.typography.titleSmall, maxLines = 1, overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.padding(end = Space.xs).width(160.dp),
                    )
                }
                if (outsideIcon) OutisIconButton(OutisIcons.Warning, "Outside content read in this chat: show the line", onClick = onShowOutside, size = Dimens.controlSmall, tint = c.warn)
                state.group?.let { g ->
                    Pill("Group \u00b7 ${g.models.size} \u00b7 ${if (g.mode == "parallel") "Parallel" else "Sequential"}", icon = OutisIcons.Agent, variant = dev.outis.app.core.ui.components.PillVariant.Input, onClick = { sheet = "group-info" })
                }
                state.currentPlan?.let { PlanChip(it) { onDrawerTab(DrawerTab.PLAN) } }
                GoalChip(state.goal, state.running) { onDrawerTab(DrawerTab.GOAL) }
                LaterChip(state.queued)
                BackgroundChip(state.statuses) { onDrawerTab(DrawerTab.BACKGROUND) }
                LookoutChip(state.lookoutNew, state.lookoutReviewing) { onDrawerTab(DrawerTab.LOOKOUT) }
                Pill(mt.modelLabel, icon = MsgIcons.Layers, onClick = { sheet = "model" }, variant = dev.outis.app.core.ui.components.PillVariant.Input)
                if (mt.thinkingAvailable) Pill("Thinking: ${mt.thinkingLabel}", onClick = { sheet = "thinking" }, variant = dev.outis.app.core.ui.components.PillVariant.Input)
                val pct = state.contextPercent
                if (pct != null || (state.costUsd ?: 0.0) > 0) {
                    Row(
                        Modifier.clip(OutisShapes.pill).border(Borders.width, c.border, OutisShapes.pill).clickable { sheet = "context" }.padding(horizontal = Space.sm, vertical = Space.xs),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        pct?.let { ContextRing(it) }
                        Text(
                            listOfNotNull(pct?.let { "%.1f%%".format(it) }, state.costUsd?.takeIf { it > 0 }?.let { MessageStats.cost(it) }).joinToString(" · "),
                            style = OutisText.meta, color = if ((pct ?: 0.0) >= 70) c.warn else c.muted,
                        )
                    }
                }
            }
            val waiting = state.planWaiting
            BadgedBox(badge = { if (waiting) Badge(containerColor = c.primary) }) {
                OutisIconButton(MsgIcons.Panel, "Plan, Lookout and Background", onClick = onDrawer)
            }
            OutisIconButton(OutisIcons.More, "More actions", onClick = { menu = true }, enabled = state.sessionId != null)
        }
        androidx.compose.material3.HorizontalDivider(thickness = Borders.width, color = c.divider)
    }
    if (menu) {
        ActionSheet(
            title = state.title,
            onDismiss = { menu = false },
            actions = buildList {
                add(SheetAction("Rename", MsgIcons.Edit) { renaming = true })
                if (!state.running) add(SheetAction("Compact", MsgIcons.Layers) { vm.compact() })
                add(SheetAction(if (state.recapBusy) "Writing a recap of this chat\u2026" else "Write a recap", MsgIcons.Layers) { if (!state.recapBusy) vm.writeRecap() })
                add(SheetAction("File chat", OutisIcons.Notes) { vm.fileChat() })
                add(SheetAction("Copy chat", MsgIcons.Copy) { vm.copyChat() })
                add(SheetAction("Export as Markdown", MsgIcons.Download) { vm.exportMarkdown() })
                add(SheetAction("Export...", MsgIcons.Download) { sheet = "export" })
                add(SheetAction("PDF", MsgIcons.Download) { vm.printChat() })
                add(SheetAction("Your messages", MsgIcons.Branch) { sheet = "messages" })
                add(SheetAction("Fork chat...", MsgIcons.Branch) { sheet = "fork" })
                add(SheetAction("Display", EyeIcon) { sheet = "display" })
                add(SheetAction("Group chat...", OutisIcons.Agent) { sheet = "group" })
                if (vm.deleteUndoLive()) add(SheetAction("Undo delete (${state.deleteUndoCount ?: 1} messages)", OutisIcons.Refresh) { vm.undoDelete() })
                add(SheetAction("Move chat to Trash", MsgIcons.Trash, danger = true) { vm.deleteChat() })
            },
        )
    }
    if (renaming) {
        var name by rememberSaveable { mutableStateOf(state.title.orEmpty()) }
        OutisDialog(
            onDismiss = { renaming = false },
            title = "Rename chat",
            text = { OutisTextField(name, { name = it }, Modifier.fillMaxWidth()) },
            confirmButton = { PrimaryButton("Rename", enabled = name.isNotBlank(), onClick = { renaming = false; vm.rename(name) }, small = true) },
            dismissButton = { GhostButton("Cancel", onClick = { renaming = false }, small = true) },
        )
    }
    when (sheet) {
        "model" -> ModelSheet(onDismiss = { sheet = null })
        "thinking" -> ThinkingSheet(onDismiss = { sheet = null })
        "persona" -> {
            val cvm = composerViewModel()
            val cs by cvm.state.collectAsState()
            PersonaSheet(cs, onPick = { cvm.choosePersona(it, vm::setAgentMode); sheet = null; vm.refreshSideFacts() }, onPlan = cvm::setPlanState, onDismiss = { sheet = null })
        }
        "context" -> {
            val full by vm.state.collectAsState()
            ContextPillSheet(full, onSwitch = vm::setChatSwitch, onGeneration = vm::setGeneration, onCompact = { sheet = null; vm.compact() }) { sheet = null }
        }
        "display" -> ChatDisplaySheet(onChange = vm::setDisplay) { sheet = null }
        "group" -> GroupSetupSheet(vm.api, onStarted = { g -> sheet = null; vm.groupStarted(g) }, onMessage = LocalChatSnack.current) { sheet = null }
        "group-info" -> state.group?.let { g ->
            OutisSheet(onDismiss = { sheet = null }, title = "Group chat", icon = OutisIcons.Agent, fullHeight = false) {
                CardGroup(if (g.mode == "parallel") "Parallel" else "Sequential", count = g.models.size) {
                    g.models.forEachIndexed { i, m -> ListRow(m.name, subtitle = m.display.takeIf { it != m.name }, divider = i < g.models.lastIndex) }
                }
                Row(Modifier.padding(Space.gutter)) { dev.outis.app.core.ui.components.DangerButton("Leave group", small = true, onClick = { sheet = null; vm.leaveGroup() }) }
            }
        }
        "export" -> ExportSheet(onPick = vm::exportAs, onPrint = vm::printChat) { sheet = null }
        "fork" -> {
            val full by vm.state.collectAsState()
            ForkDialog(full.items.count { it is ChatItem.User || it is ChatItem.Assistant }, onDismiss = { sheet = null }) { n -> sheet = null; vm.fork(n) }
        }
        "messages" -> MessagesSheet(
            vm.sentMessages(), state.running,
            onJump = { sheet = null; vm.jumpTo(it.key) },
            onRewind = { sheet = null; vm.rewindTo(it) },
            onRetry = { sheet = null; vm.resend(it) },
        ) { sheet = null }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Transcript(state: ChatState, cb: MessageCallbacks, vm: ChatViewModel, onHelper: (String) -> Unit, onOpenFeature: (String, String?) -> Unit, scrollRequest: String? = null, onScrolled: () -> Unit = {}) {
    val listState = rememberLazyListState()
    val auto = remember { AutoscrollState() }
    var showJump by remember { mutableStateOf(false) }
    var userDragging by remember { mutableStateOf(false) }
    var userGesture by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()

    val atBottom by remember { derivedStateOf { listState.isAtBottom() } }

    LaunchedEffect(listState) {
        listState.interactionSource.interactions.collect { i ->
            when (i) {
                is DragInteraction.Start -> { userDragging = true; userGesture = true }
                is DragInteraction.Stop, is DragInteraction.Cancel -> userDragging = false
            }
        }
    }
    LaunchedEffect(listState) {
        snapshotFlow { Triple(atBottom, userDragging, listState.isScrollInProgress) }
            .distinctUntilChanged()
            .collect { (bottom, dragging, scrolling) ->
                if (!dragging && !scrolling) userGesture = false
                auto.onScrollObserved(atBottom = bottom, userScrolling = dragging || (userGesture && scrolling))
                showJump = auto.showJumpButton
            }
    }
    LaunchedEffect(listState) {
        snapshotFlow {
            val info = listState.layoutInfo
            val last = info.visibleItemsInfo.lastOrNull()
            listOf(info.totalItemsCount, last?.index, last?.size, info.viewportEndOffset - info.viewportStartOffset)
        }
            .distinctUntilChanged()
            .collect {
                if (auto.onContentChanged() && !userGesture && !listState.isAtBottom()) listState.scrollToEnd()
            }
    }
    val hasMoreBefore by rememberUpdatedState(state.hasMoreBefore)
    LaunchedEffect(listState) {
        snapshotFlow { listState.firstVisibleItemIndex }
            .distinctUntilChanged()
            .collect { if (it <= 1 && hasMoreBefore) vm.loadOlder() }
    }

    val pendingQuestion = remember(state.items, state.questions) { state.items.lastOrNull { it is ChatItem.CardItem && it.card is dev.outis.app.feature.chat.cards.Card.Question && state.resolve(it.card).pending } }
    val items = remember(state.items, pendingQuestion) { HistoryMapper.uniqueKeys(if (pendingQuestion != null) state.items - pendingQuestion else state.items) }
    val helpersUnder = remember(items, state.helpers) {
        val byNumber = state.helpers.associateBy { it.i("number") }
        val out = LinkedHashMap<String, List<kotlinx.serialization.json.JsonObject>>()
        val used = HashSet<Int>()
        items.asReversed().forEach { it2 ->
            if (it2 is ChatItem.Assistant) {
                val nums = dev.outis.app.feature.chat.cards.spawnedHelperNumbers(it2.blocks).filter { n -> n !in used && byNumber[n] != null }
                if (nums.isNotEmpty()) { used += nums; out[it2.key] = nums.mapNotNull { n -> byNumber[n] } }
            }
        }
        out
    }
    val liveCards = remember(state.liveCards) { state.liveCards.filter { it !is dev.outis.app.feature.chat.cards.Card.Question }.asReversed().distinctBy { it.key }.asReversed() }
    val liveQuestions = remember(state.liveCards) { state.liveCards.filterIsInstance<dev.outis.app.feature.chat.cards.Card.Question>() }
    val unknownCards = remember(state.unknownCards) { state.unknownCards.distinct() }
    val researchJobs = remember(state.researchJobs) { state.researchJobs.distinctBy { it.s("id") ?: it.hashCode().toString() } }
    val runs = remember(state.runs) { state.runs.distinctBy { (if (it.b("_hk")) "hk-" else "") + (it.s("id") ?: it.hashCode().toString()) } }
    val loose = remember(state.helpers, helpersUnder) { state.helpers.filter { h -> helpersUnder.values.none { list -> h in list } } }
    LaunchedEffect(scrollRequest) {
        val key = scrollRequest ?: return@LaunchedEffect
        val idx = items.indexOfFirst { it.key == key }
        if (idx >= 0) {
            auto.onScrollObserved(atBottom = false, userScrolling = true)
            listState.animateScrollToItem(idx + if (state.hasMoreBefore) 1 else 0)
        }
        onScrolled()
    }

    Box(Modifier.fillMaxSize()) {
        LazyColumn(
            state = listState,
            contentPadding = PaddingValues(horizontal = Space.md, vertical = Space.md),
            verticalArrangement = Arrangement.spacedBy(Space.md),
            modifier = Modifier.fillMaxSize(),
        ) {
            if (state.hasMoreBefore) {
                item(key = "more-before") {
                    Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
                        if (state.loadingOlder) InlineSpinner()
                        else LinkButton("Load older messages", onClick = vm::loadOlder)
                    }
                }
            }
            items(items, key = { it.key }, contentType = { it::class }) { item ->
                val under = helpersUnder[item.key]
                if (under.isNullOrEmpty()) ChatItemView(item, cb)
                else Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                    ChatItemView(item, cb)
                    HelperCards(under, onHelper)
                }
            }
            if (state.running && state.group != null) {
                items(state.groupLive.withIndex().toList(), key = { "group-live-${it.index}" }) { (_, g) -> GroupLiveCard(g) }
                if (state.groupLive.isEmpty()) item(key = "group-wait") { OutisCard(contentPadding = PaddingValues(Space.md)) { LiveStatusLine(state) } }
            } else if (state.running) {
                item(key = "live") {
                    Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                        InjectedLines(state.liveLookout)
                        OutisCard(contentPadding = PaddingValues(Space.md)) {
                            Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                                if (state.live.isNotEmpty()) AssistantBlocks(state.live, streaming = true, censor = state.censor)
                                LiveStatusLine(state, onRunAnyway = vm::runAnyway)
                            }
                        }
                    }
                }
            }
            items(liveCards, key = { "live-" + it.key }) { c -> CardView(c, vm) }
            items(unknownCards, key = { "unknown-$it" }) { t -> UnsupportedRow(t, vm) }
            items(researchJobs, key = { "research-" + (it.s("id") ?: it.hashCode().toString()) }) { j ->
                ResearchCard(j, dev.outis.app.feature.status.StatusText.find(state.statuses, "research", j.s("id"))) { id -> onOpenFeature("research", id) }
            }
            state.roundsExhausted?.takeIf { !state.running }?.let { n ->
                item(key = "rounds-exhausted") {
                    Banner(
                        "Reached the ${if (n > 0) "$n-" else ""}step limit — not finished.",
                        tone = BannerTone.Warn, actionLabel = "Continue", onAction = vm::continueAfterStepLimit,
                    )
                }
            }
            items(runs, key = { "run-" + (if (it.b("_hk")) "hk-" else "") + (it.s("id") ?: it.hashCode().toString()) }) { run ->
                dev.outis.app.feature.chat.cards.RunCard(run, onChanged = { vm.runChanged(run, it) }, onOpenAutomation = { tid -> onOpenFeature("automations", tid) })
            }
            if (state.recapBusy) item(key = "recap-busy") {
                OutisCard(title = "Writing a recap of this chat\u2026", icon = MsgIcons.Layers) { dev.outis.app.core.ui.components.LoadingState() }
            }
            state.recap?.takeIf { !state.recapBusy }?.let { r ->
                item(key = "recap") { RecapCard(r, vm) }
            }
            if (loose.isNotEmpty()) item(key = "helpers") { HelperCards(loose, onHelper) }
            if (state.wakeups.isNotEmpty()) item(key = "loops") { FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs)) { LoopChips(state.wakeups, vm::cancelWakeup) } }
            (pendingQuestion as? ChatItem.CardItem)?.let { q -> item(key = q.key) { CardView(q.card, vm) } }
            liveQuestions.forEach { q ->
                item(key = "live-" + q.key) { CardView(q, vm) }
            }
            if (state.items.isEmpty() && !state.running && !state.loading) {
                item(key = "empty") { EmptyState("Send a message to start.", icon = OutisIcons.Chat) }
            }
        }
        if (showJump) {
            OutisIconButton(
                OutisIcons.ArrowDown, "Jump to latest",
                onClick = {
                    auto.jumpToLatest()
                    showJump = false
                    scope.launch { listState.scrollToEnd() }
                },
                bordered = true,
                modifier = Modifier.align(Alignment.BottomEnd).padding(Space.lg).background(MaterialTheme.colorScheme.card, OutisShapes.control),
            )
        }
    }
}

/** Recap card: Use as context / Edit / Dismiss (static/js/chat/summaries.js:101-197). */
@Composable
private fun RecapCard(r: kotlinx.serialization.json.JsonObject, vm: ChatViewModel) {
    var editing by remember { mutableStateOf(false) }
    var text by rememberSaveable(r.s("id")) { mutableStateOf(r.s("content").orEmpty()) }
    OutisCard(title = "Recap", icon = MsgIcons.Layers, contentPadding = PaddingValues(Space.md)) {
        Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            if (editing) OutisTextField(text, { text = it }, Modifier.fillMaxWidth(), singleLine = false, minLines = 4)
            else Text(r.s("content").orEmpty(), style = MaterialTheme.typography.bodySmall, maxLines = 12, overflow = TextOverflow.Ellipsis)
            Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                if (editing) {
                    PrimaryButton("Save", onClick = { editing = false; vm.recapEdit(text) }, small = true)
                    GhostButton("Cancel", onClick = { editing = false }, small = true)
                } else {
                    PrimaryButton("Use as context", onClick = vm::recapUse, small = true)
                    GhostButton("Edit", onClick = { editing = true }, small = true)
                    GhostButton("Dismiss", onClick = vm::recapDismiss, small = true)
                }
            }
        }
    }
}

private fun LazyListState.isAtBottom(slopPx: Int = 48): Boolean {
    val info = layoutInfo
    val last = info.visibleItemsInfo.lastOrNull() ?: return true
    if (last.index < info.totalItemsCount - 1) return false
    return last.offset + last.size <= info.viewportEndOffset + slopPx
}

private suspend fun LazyListState.scrollToEnd() {
    val n = layoutInfo.totalItemsCount
    if (n > 0) scrollToItem(n - 1, Int.MAX_VALUE)
}

/**
 * Opens the chat drawer at a tab from outside the chat screen ("plan", "lookout", "background"): the shell's
 * Plan window entry, `#open=plan`, `/open plan`. Call it with the chat shown (or right before opening one);
 * the chat screen on screen consumes it once.
 */
object ChatDrawerRequests {
    val requests = kotlinx.coroutines.flow.MutableSharedFlow<String>(replay = 1, extraBufferCapacity = 2)
    fun open(tab: String) { requests.tryEmit(tab) }
    @OptIn(kotlinx.coroutines.ExperimentalCoroutinesApi::class)
    fun consumed() = requests.resetReplayCache()
}

/** A participant's live answer in a group chat (chat/group.js `_createGroupBubble` / `_streamToHolder`). */
@Composable
private fun GroupLiveCard(g: GroupLive) {
    val c = MaterialTheme.colorScheme
    val dot = ModelLabels.hue(g.model)?.let { androidx.compose.ui.graphics.Color.hsl(it, 0.55f, 0.65f) } ?: c.primary
    OutisCard(contentPadding = PaddingValues(Space.md)) {
        Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(10.dp).clip(androidx.compose.foundation.shape.CircleShape).background(dot))
                Spacer(Modifier.width(Space.sm))
                Text(g.name, style = MaterialTheme.typography.titleSmall, color = dot)
            }
            g.tools.forEach { Text(it, style = OutisText.meta, color = c.muted) }
            if (g.text.isNotEmpty()) RichText(g.text)
            else if (!g.done) Row(verticalAlignment = Alignment.CenterVertically) {
                InlineSpinner()
                Spacer(Modifier.width(Space.sm))
                Text("Generating response", style = MaterialTheme.typography.bodySmall, color = c.muted)
            }
            g.error?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = c.error) }
        }
    }
}

/** Opens the group chat setup from the composer (the + sheet, Chat Overrides > Group). */
object GroupSetupRequests {
    val requests = kotlinx.coroutines.flow.MutableSharedFlow<Unit>(extraBufferCapacity = 1)
    fun open() { requests.tryEmit(Unit) }
}
