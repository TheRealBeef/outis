package dev.outis.app.feature.chat

import dev.outis.app.core.network.userText
import androidx.compose.foundation.layout.BoxWithConstraints
import dev.outis.app.feature.trash.trashUndo
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.layout.statusBars
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.material3.DrawerValue
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalDrawerSheet
import androidx.compose.material3.ModalNavigationDrawer
import androidx.compose.material3.Scaffold
import androidx.compose.material3.ScaffoldDefaults
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.VerticalDivider
import androidx.compose.material3.rememberDrawerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.lifecycle.repeatOnLifecycle
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.flow.filter
import dev.outis.app.AppContainer
import dev.outis.app.core.network.SignedOutException
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.feature.chat.list.ChatListActions
import dev.outis.app.feature.chat.list.ChatListView
import dev.outis.app.feature.chat.list.IncognitoChats
import dev.outis.app.feature.shell.ChatNav
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import dev.outis.app.feature.chat.list.ChatListViewModel as ListVm

/**
 * Chats tab (design §3.5, §4.1). Phones: the chat list is a left drawer over the open chat.
 * 840dp and wider: list and chat side by side. [ChatNav.pending] opens a chat (null = a new one)
 * for the shell, features, notifications and deep links.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ChatsPane(container: AppContainer) {
    val drawer = rememberDrawerState(DrawerValue.Closed)
    val scope = rememberCoroutineScope()
    val appContext = LocalContext.current.applicationContext
    val listVm: ListVm = viewModel { ListVm(container, appContext) }
    val listState by listVm.state.collectAsState()
    val snackbar = remember { SnackbarHostState() }
    var openId by rememberSaveable { mutableStateOf<String?>(null) }
    var generation by rememberSaveable { mutableIntStateOf(0) }

    fun leaveIncognito(next: String?) {
        val cur = IncognitoChats.current
        if (cur != null && cur != next) {
            listVm.purgeIncognito(cur)
            IncognitoChats.left(cur)
        }
    }
    fun open(id: String?) {
        leaveIncognito(id)
        if (id == null) generation++
        openId = id
        listVm.openId = id
        dev.outis.app.feature.chat.list.OpenChat.id.value = id
        scope.launch { drawer.close() }
    }
    fun startNobody() {
        scope.launch {
            try {
                val def = container.api.defaultChat()
                if (def.model.isNullOrBlank() && def.endpointId.isNullOrBlank() && def.endpointUrl.isNullOrBlank()) {
                    snackbar.showSnackbar("No default model is set on the server. Pick one in the web app first.")
                    return@launch
                }
                val created = container.api.createSession(IncognitoChats.NAME, def, private = true)
                leaveIncognito(created.id)
                IncognitoChats.add(created.id)
                openId = created.id
                listVm.openId = created.id
                dev.outis.app.feature.chat.list.OpenChat.id.value = created.id
                drawer.close()
            } catch (e: CancellationException) {
                throw e
            } catch (e: SignedOutException) {
                Unit
            } catch (e: Exception) {
                snackbar.showSnackbar("Could not start a Nobody chat: ${e.userText()}")
            }
        }
    }

    val chatRequest by ChatNav.pending.collectAsState()
    var backTo by remember { mutableStateOf<Pair<String, String?>?>(null) }
    LaunchedEffect(chatRequest) { ChatNav.consume()?.let { open(it.sessionId); backTo = it.back } }
    LaunchedEffect(drawer.isOpen) { if (drawer.isOpen) listVm.refresh() }
    LaunchedEffect(Unit) { dev.outis.app.feature.chat.list.ChatListRefresh.requests.collect { listVm.refresh(quiet = true) } }
    val lifecycle = androidx.lifecycle.compose.LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(lifecycle) {
        lifecycle.repeatOnLifecycle(androidx.lifecycle.Lifecycle.State.RESUMED) {
            launch { dev.outis.app.core.platform.events.LiveEvents.sessions.collect { listVm.applySession(it.chatId, it.running, it.waiting, it.state?.let { st -> dev.outis.app.feature.status.StatusBrief(st, it.reason, it.label) }) } }
            launch {
                dev.outis.app.core.platform.events.LiveEvents.projects.collectLatest { e ->
                    if (dev.outis.app.feature.projects.ProjectEvents.touchesList(e.what)) {
                        kotlinx.coroutines.delay(dev.outis.app.feature.projects.ProjectEvents.DEBOUNCE_MS)
                        listVm.loadProjects()
                        if (e.what == "chats") listVm.refresh(quiet = true)
                    }
                }
            }
            launch {
                with(dev.outis.app.core.platform.events.LiveRefresh) {
                    dev.outis.app.core.platform.events.LiveEvents.areas.filter { chatListChanged(it) }.coalesced().collect { listVm.refresh(quiet = true) }
                }
            }
            var wasUp = dev.outis.app.core.platform.events.LiveEvents.streamUp
            dev.outis.app.core.platform.events.pollWhileResumed(20_000) {
                val up = dev.outis.app.core.platform.events.LiveEvents.streamUp
                if (!up || !wasUp) listVm.refresh(quiet = true)
                wasUp = up
                true
            }
        }
    }
    LaunchedEffect(Unit) {
        listVm.notices.collect { n ->
            val acted = if (n.trashSource != null) snackbar.trashUndo(n.text, n.trashSource, if (n.undo != null) "Undo" else null)
            else snackbar.showSnackbar(n.text, actionLabel = if (n.undo != null) "Undo" else null, duration = SnackbarDuration.Short) == SnackbarResult.ActionPerformed
            if (acted) n.undo?.invoke()
        }
    }

    val vmSlots: ChatVmSlots = viewModel()
    val key = openId?.let { vmSlots.keyShowing(it) ?: "chat-$it" } ?: "new-$generation"
    val chatVm: ChatViewModel = viewModel(viewModelStoreOwner = vmSlots.owner(key), key = key) {
        ChatViewModel(container, openId) { sid ->
            listVm.openId = sid
            dev.outis.app.feature.chat.list.OpenChat.id.value = sid
            listVm.refresh()
        }
    }
    LaunchedEffect(key, chatVm) {
        vmSlots.bind(key, chatVm)
        vmSlots.show(key)
    }
    // Pane facts only: a streamed token must not recompose the pane (and the drawer's chat list).
    val chatState = chatVm.state.collectAsState()
    val chat by remember(chatVm) { derivedStateOf { chatState.value.let { PaneChat(it.sessionId, it.title, it.running) } } }
    LaunchedEffect(chat.sessionId) { dev.outis.app.feature.chat.list.OpenChat.id.value = chat.sessionId }
    val sendReq by ChatNav.sendOnOpen.collectAsState()
    LaunchedEffect(sendReq, chat.sessionId) {
        val r = sendReq ?: return@LaunchedEffect
        if (r.first == chat.sessionId) { ChatNav.sendOnOpen.value = null; chatVm.send(r.second) }
    }
    val privateChats by IncognitoChats.all.collectAsState()
    val incognito = chat.sessionId in privateChats
    val title = when {
        incognito && IncognitoChats.current == chat.sessionId -> "Nobody"
        else -> chat.title ?: listState.rows.firstOrNull { it.id == chat.sessionId }?.name ?: "New chat"
    }
    // Captures only remembered holders, so one instance; a new one would re-run every list row.
    val actions = remember(listVm) { ChatListActions(
        onOpen = { backTo = null; open(it) },
        onNew = { backTo = null; open(null) },
        onNobody = { startNobody() },
        onOpenProject = { pid -> scope.launch { drawer.close() }; dev.outis.app.feature.shell.FeatureNav.requests.tryEmit("projects" to pid) },
    ) }

    androidx.activity.compose.BackHandler(enabled = backTo != null) {
        val b = backTo
        backTo = null
        if (b != null) dev.outis.app.feature.shell.FeatureNav.requests.tryEmit(b)
    }
    BoxWithConstraints(Modifier.fillMaxSize()) {
        val wide = maxWidth >= 840.dp
        val chatPane: @Composable (Boolean) -> Unit = { showMenu ->
            Scaffold(
                containerColor = MaterialTheme.colorScheme.background,
                topBar = {
                  androidx.compose.foundation.layout.Column {
                    OutisTopBar(
                        title = title,
                        accentTitle = false,
                        icon = if (incognito) dev.outis.app.feature.chat.list.ChatListIcons.Nobody else null,
                        subtitle = when {
                            !incognito -> null
                            IncognitoChats.current == chat.sessionId -> "Nobody mode: not saved, deleted when you leave"
                            else -> "Nobody mode: messages are not saved"
                        },
                        leading = if (showMenu) {
                            { OutisIconButton(OutisIcons.Menu, contentDescription = "Chats", onClick = { scope.launch { drawer.open() } }) }
                        } else null,
                        actions = {
                            if (incognito) dev.outis.app.core.ui.components.LinkButton("Leave", onClick = actions.onNew)
                            OutisIconButton(OutisIcons.Plus, contentDescription = "New chat", onClick = actions.onNew)
                        },
                    )
                    if (!incognito) dev.outis.app.feature.projects.ProjectStrip(container, chat.sessionId, refreshKey = chat.running,
                        toast = { m -> scope.launch { snackbar.showSnackbar(m) } })
                  }
                },
            ) { pad ->
                ChatScreen(
                    chatVm,
                    Modifier.padding(pad),
                    onOpenFeature = { key, arg -> dev.outis.app.feature.shell.FeatureNav.requests.tryEmit(key to arg) },
                )
            }
        }
        if (wide) {
            Row(Modifier.fillMaxSize()) {
                Surface(color = MaterialTheme.colorScheme.background, modifier = Modifier.width(360.dp).fillMaxHeight()) {
                    ChatListView(listVm, listState, chat.sessionId, actions, Modifier.windowInsetsPadding(androidx.compose.foundation.layout.WindowInsets.statusBars))
                }
                VerticalDivider(thickness = dev.outis.app.core.ui.Borders.width, color = MaterialTheme.colorScheme.border)
                androidx.compose.foundation.layout.Box(Modifier.weight(1f).fillMaxHeight()) { chatPane(false) }
            }
        } else {
            ModalNavigationDrawer(
                drawerState = drawer,
                drawerContent = {
                    ModalDrawerSheet(drawerContainerColor = MaterialTheme.colorScheme.background, drawerTonalElevation = 0.dp) {
                        ChatListView(listVm, listState, chat.sessionId, actions)
                    }
                },
            ) { chatPane(true) }
        }
        // Above the drawer: list actions (Delete -> Undo) run with the drawer open, and a host inside the chat
        // Scaffold would sit under the drawer sheet, its Undo unreachable.
        OutisSnackbarHost(
            snackbar,
            Modifier.align(Alignment.BottomCenter)
                .windowInsetsPadding(ScaffoldDefaults.contentWindowInsets.only(WindowInsetsSides.Bottom)),
        )
    }
}

/** The open chat as the pane reads it. */
private data class PaneChat(val sessionId: String?, val title: String?, val running: Boolean)
