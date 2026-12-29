package dev.outis.app.feature.shell

import dev.outis.app.core.ui.attempt
import android.Manifest
import android.net.Uri
import android.os.Build
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBars
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.VerticalDivider
import androidx.compose.material3.adaptive.navigationsuite.NavigationSuiteScaffold
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.layout.boundsInRoot
import androidx.compose.ui.layout.findRootCoordinates
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.unit.dp
import androidx.navigation.NavType
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import androidx.navigation.navArgument
import dev.outis.app.AppContainer
import dev.outis.app.core.data.Account
import dev.outis.app.core.platform.ConnectivityBanner
import dev.outis.app.core.platform.DeepLink
import dev.outis.app.core.platform.DeepLinkBus
import dev.outis.app.core.platform.NotifyPollWorker
import dev.outis.app.core.platform.bannerText
import dev.outis.app.core.ui.OutisIcons
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.material3.NavigationRailItemDefaults
import androidx.compose.material3.adaptive.currentWindowAdaptiveInfo
import androidx.compose.material3.adaptive.navigationsuite.NavigationSuiteDefaults
import androidx.compose.material3.adaptive.navigationsuite.NavigationSuiteScaffoldDefaults
import androidx.compose.material3.adaptive.navigationsuite.NavigationSuiteType
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.geometry.Offset
import dev.outis.app.core.ui.Borders
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accentFill
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.card
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.feature.chat.ChatsPane
import dev.outis.app.feature.settings.NavSlots
import dev.outis.app.openInBrowser
import kotlinx.coroutines.launch

/** Chats and More are fixed; the three middle tabs come from `nav_slots` (default Today / Tasks / Notes). */
private const val TAB_CHATS = "chats"
private const val TAB_MORE = "more"
private const val MESSAGES = dev.outis.app.feature.messages.MessagesUnread.KEY

/** Pull this far down from the top bar to open the palette (high on purpose: Obsidian had accidental triggers). */
private val PULL_THRESHOLD = 160.dp
/** Where a pull must start: the top bar area. */
private val PULL_START_ZONE = 96.dp

/**
 * Signed-in shell: bottom bar on phones, rail on tablets (NavigationSuiteScaffold), More -> feature screens.
 * Also: deep links (DeepLinkBus), connectivity banner, pull-down command palette, predictive back
 * (screens pop via NavHost; tabs go back to Chats; sheets and drawers inside features handle back first).
 */
@Composable
fun MainShell(container: AppContainer, account: Account) {
    val nav = rememberNavController()
    var tabState by rememberSaveable { mutableStateOf(TAB_CHATS) }
    // Consume-once item for a tab (deep link / openFeature): [tabSeq] re-keys the tab so a repeat link reopens it.
    // Kept over a rotation: the tab's saved state hangs on it.
    var tabSeq by rememberSaveable { mutableLongStateOf(0L) }
    val tabArg = remember { TabArg(tabSeq) }
    var palette by rememberSaveable { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val ctx = LocalContext.current

    val knownKeys = remember { Features.all.map { it.key }.toSet() }
    val navSlotsRaw by container.shellPrefs.navSlots.collectAsState(initial = null)
    val slotKeys = remember(navSlotsRaw) { NavSlots.parse(navSlotsRaw).filter { it in knownKeys }.ifEmpty { NavSlots.DEFAULT } }
    val tabKeys = listOf(TAB_CHATS) + slotKeys + TAB_MORE
    val tab = if (tabState in tabKeys) tabState else TAB_CHATS

    fun openFeature(keyIn: String, argIn: String?) {
        val (key0, arg0) = dev.outis.app.core.platform.DeepLinks.route(keyIn, argIn)
        val ms = dev.outis.app.feature.settings.MODEL_SETTINGS
        val shortcut = (key0 == ms && arg0 == null) || (key0 == "settings" && arg0 == ms)
        val key = if (shortcut) "settings" else key0
        val arg = if (shortcut) dev.outis.app.feature.settings.ModelPickerLogic.chatRoute(dev.outis.app.feature.chat.list.OpenChat.model.value) else arg0
        if (key == dev.outis.app.core.platform.DeepLinks.PLAN_WINDOW) {
            nav.popBackStack("tabs", inclusive = false)
            tabState = TAB_CHATS
            dev.outis.app.feature.chat.ChatDrawerRequests.open("plan")
            return
        }
        if (key == dev.outis.app.core.platform.DeepLinks.HELPER_WINDOW) {
            val (sid, hid) = arg?.split('/', limit = 2)?.takeIf { it.size == 2 } ?: return
            nav.popBackStack("tabs", inclusive = false)
            tabState = TAB_CHATS
            if (dev.outis.app.feature.chat.list.OpenChat.id.value != sid) ChatNav.open(sid)
            dev.outis.app.feature.chat.ChatDrawerRequests.open("helper:$hid")
            return
        }
        dev.outis.app.core.platform.DeepLinks.WINDOW_VIEWS[key]?.let { (f, a) -> if (arg == null && Features.byKey(f) != null) return openFeature(f, a) }
        if (Features.byKey(key) == null) return
        if (key in slotKeys) {
            nav.popBackStack("tabs", inclusive = false)
            tabSeq = tabArg.post(arg)
            tabState = key
        } else {
            nav.navigate("feature/$key" + (arg?.let { "?arg=" + Uri.encode(it) } ?: ""))
        }
    }
    fun openChat(sessionId: String?) {
        nav.popBackStack("tabs", inclusive = false)
        tabState = TAB_CHATS
        ChatNav.open(sessionId)
    }
    fun openChatFrom(sessionId: String, backKey: String, backArg: String?) {
        nav.popBackStack("tabs", inclusive = false)
        tabState = TAB_CHATS
        ChatNav.open(sessionId, backKey to backArg)
    }
    fun open(link: DeepLink) {
        palette = false
        when (link) {
            is DeepLink.Chat -> openChat(link.sessionId)
            is DeepLink.Feature -> openFeature(link.key, link.arg)
        }
    }
    fun ctx(arg: String?, onBack: (() -> Unit)?) =
        FeatureContext(container, account, ::openChat, ::openFeature, onBack, arg, ::openChatFrom,
            openPhoneSetup = { nav.navigate("notifications") })

    val pending by DeepLinkBus.pending.collectAsState()
    LaunchedEffect(pending) { DeepLinkBus.consume()?.let(::open) }
    val latestOpenFeature = rememberUpdatedState<(String, String?) -> Unit> { k, a -> openFeature(k, a) }
    LaunchedEffect(Unit) { FeatureNav.requests.collect { (key, arg) -> latestOpenFeature.value(key, arg) } }

    val askPermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { }
    LaunchedEffect(Unit) {
        if (Build.VERSION.SDK_INT >= 33 && container.shellPrefs.getString(KEY_NOTIF_ASKED) == null) {
            container.shellPrefs.putString(KEY_NOTIF_ASKED, "1")
            askPermission.launch(Manifest.permission.POST_NOTIFICATIONS)
        }
        attempt { NotifyPollWorker.runOncePerProcess(ctx) }
    }

    val more = remember { MoreState(container) }
    LaunchedEffect(Unit) { more.load() }
    NeedsBadgeUpdater(container)
    dev.outis.app.feature.messages.MessagesUnreadUpdater(container)
    val needsBadges by NeedsBadges.counts.collectAsState()
    val unreadMessages by dev.outis.app.feature.messages.MessagesUnread.count.collectAsState()
    val badges = remember(needsBadges, unreadMessages) {
        if (unreadMessages > 0) needsBadges + (dev.outis.app.feature.messages.MessagesUnread.KEY to unreadMessages) else needsBadges
    }
    val shellSnack = remember { androidx.compose.material3.SnackbarHostState() }
    LaunchedEffect(Unit) {
        ShellToasts.flow.collect { t ->
            scope.launch {
                t.link?.let { dev.outis.app.core.platform.ToastLog.record(t.text, t.action, it) }
                val r = shellSnack.showSnackbar(t.text, actionLabel = t.action, withDismissAction = true,
                    duration = if (t.action != null) androidx.compose.material3.SnackbarDuration.Long else androidx.compose.material3.SnackbarDuration.Short)
                if (r == androidx.compose.material3.SnackbarResult.ActionPerformed) t.link?.let {
                    dev.outis.app.core.platform.events.InAppPending.opened(it)
                    open(it)
                }
            }
        }
    }

    val netState by container.connectivity.state.collectAsState()
    val bannerShown = bannerText(netState) != null
    dev.outis.app.core.platform.ConnectionLostWatch()
    val lost by dev.outis.app.core.platform.events.LiveEvents.lost.collectAsState()
    val lineShown = lost && !bannerShown
    val haptic = LocalHapticFeedback.current
    val density = LocalDensity.current
    val statusTop = WindowInsets.statusBars.getTop(density)

    Box(
        Modifier.fillMaxSize().pointerInput(statusTop) {
            val threshold = with(density) { PULL_THRESHOLD.toPx() }
            val zone = with(density) { PULL_START_ZONE.toPx() } + statusTop
            awaitPointerEventScope {
                while (true) {
                    val down = awaitPointerEvent(PointerEventPass.Initial).changes.firstOrNull { it.pressed } ?: continue
                    if (down.position.y > zone) continue
                    val start = down.position
                    var fired = false
                    while (true) {
                        val ev = awaitPointerEvent(PointerEventPass.Initial)
                        val ch = ev.changes.firstOrNull { it.id == down.id } ?: break
                        if (!ch.pressed) break
                        val dy = ch.position.y - start.y
                        val dx = kotlin.math.abs(ch.position.x - start.x)
                        if (!fired && dy > threshold && dx < dy / 2) {
                            fired = true
                            haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                            palette = true
                        }
                    }
                }
            }
        },
    ) {
        Column(Modifier.fillMaxSize()) {
            if (bannerShown) ConnectivityBanner(container.connectivity, Modifier.statusBarsPadding())
            if (lineShown) dev.outis.app.core.platform.ConnectionLostLine(Modifier.statusBarsPadding())
            Box(Modifier.weight(1f).then(if (bannerShown || lineShown) Modifier.consumeWindowInsets(WindowInsets.statusBars) else Modifier)) {
                NavHost(nav, startDestination = "tabs") {
                    composable("tabs") {
                        Tabs(
                            tab = tab, tabKeys = tabKeys,
                            onTab = { tabState = it; tabArg.clear() },
                            container = container, argSeq = tabSeq, takeArg = tabArg::take, ctxFor = { ctx(it, null) },
                            onOpenMore = { key -> openFeature(key, null) },
                            onLongPressTab = { palette = true },
                            moreCtx = { _ -> ctx(null, null) },
                            onOpenNotifications = { openFeature(MESSAGES, null) },
                            onOpenMessages = { openFeature(MESSAGES, InboxLogic.ARG_MESSAGES) },
                            more = more,
                            badges = badges,
                            serverUrl = account.serverUrl.orEmpty(),
                        )
                    }
                    composable(
                        "feature/{key}?arg={arg}",
                        arguments = listOf(
                            navArgument("key") { type = NavType.StringType },
                            navArgument("arg") { type = NavType.StringType; nullable = true; defaultValue = null },
                        ),
                    ) { back ->
                        val key = back.arguments?.getString("key").orEmpty()
                        val arg = back.arguments?.getString("arg")
                        LaunchedEffect(key) { if (key != "lookout") LastWindow.key = key }
                        Features.byKey(key)?.content?.invoke(ctx(arg) { nav.popBackStack() })
                    }
                    composable("notifications") {
                        NotificationSetupScreen(container, onBack = { nav.popBackStack() })
                    }
                }
            }
        }
        if (palette) {
            CommandPalette(
                container,
                windows = MoreLayout.ordered(Features.all, more.order).filter { it.key !in more.hidden }.map { it.key to it.label } +
                    (dev.outis.app.core.platform.DeepLinks.PLAN_WINDOW to "Plan") +
                    (if (account.isAdmin) listOf("model_settings" to "Model settings") else emptyList()),
                onOpen = ::open,
                onClose = { palette = false },
                onAttach = { ref ->
                    palette = false
                    nav.popBackStack("tabs", inclusive = false)
                    tabState = TAB_CHATS
                    dev.outis.app.core.platform.ComposerPrefill.refs.tryEmit(ref)
                    ShellToasts.show("Attached ${ref.third}")
                },
                onToast = { text, link -> palette = false; ShellToasts.show(text, link) },
            )
        }
        dev.outis.app.feature.wizards.WizardHost(container, onOpenChat = { openChat(it) }, onOpenFeature = { k, a -> openFeature(k, a) })
        dev.outis.app.core.ui.components.OutisSnackbarHost(shellSnack, Modifier.align(Alignment.BottomCenter).padding(bottom = 80.dp))
    }
}

private const val KEY_NOTIF_ASKED = "notifications_permission_asked"

@Composable
private fun Tabs(
    tab: String,
    tabKeys: List<String>,
    onTab: (String) -> Unit,
    container: AppContainer,
    argSeq: Long,
    takeArg: () -> String?,
    ctxFor: (String?) -> FeatureContext,
    onOpenMore: (String) -> Unit,
    onLongPressTab: () -> Unit,
    moreCtx: (String) -> FeatureContext,
    onOpenNotifications: () -> Unit,
    onOpenMessages: () -> Unit,
    serverUrl: String,
    more: MoreState,
    badges: Map<String, Int>,
) {
    BackHandler(enabled = tab != TAB_CHATS) { onTab(TAB_CHATS) }
    val waiting by NeedsBadges.total.collectAsState()
    // Windows' own counts already hold what waits, so More adds unread messages only
    val inboxCount = waiting + (badges[MESSAGES] ?: 0)
    val c = MaterialTheme.colorScheme
    val layout = NavigationSuiteScaffoldDefaults.calculateFromAdaptiveInfo(currentWindowAdaptiveInfo())
    val itemColors = NavigationSuiteDefaults.itemColors(
        navigationBarItemColors = NavigationBarItemDefaults.colors(
            selectedIconColor = c.primary, selectedTextColor = c.primary, indicatorColor = c.accentFill,
            unselectedIconColor = c.muted, unselectedTextColor = c.muted,
        ),
        navigationRailItemColors = NavigationRailItemDefaults.colors(
            selectedIconColor = c.primary, selectedTextColor = c.primary, indicatorColor = c.accentFill,
            unselectedIconColor = c.muted, unselectedTextColor = c.muted,
        ),
    )
    val line = c.border
    NavigationSuiteScaffold(
        layoutType = layout,
        navigationSuiteColors = NavigationSuiteDefaults.colors(
            navigationBarContainerColor = c.card,
            navigationRailContainerColor = c.card,
            navigationDrawerContainerColor = c.card,
        ),
        containerColor = c.background,
        navigationSuiteItems = {
            tabKeys.forEach { k ->
                val (label, icon) = tabLabel(k)
                item(
                    selected = k == tab,
                    onClick = { onTab(k) },
                    icon = {
                        val n = when (k) {
                            TAB_MORE -> badges.filterKeys { it !in tabKeys }.values.sum()
                            MESSAGES -> inboxCount
                            else -> badges[k] ?: 0
                        }
                        if (n > 0) androidx.compose.material3.BadgedBox(badge = { androidx.compose.material3.Badge { Text(if (n > 99) "99+" else n.toString()) } }) {
                            Icon(icon, contentDescription = "$label, $n waiting")
                        } else Icon(icon, contentDescription = label)
                    },
                    label = { Text(label, style = MaterialTheme.typography.labelSmall, maxLines = 1) },
                    colors = itemColors,
                )
            }
        },
    ) {
        // The bottom bar stays under the keyboard, so a tab's imePadding would add the bar's height again (a gap
        // between the chat composer and the keyboard): what lies below this box counts as consumed. As
        // WindowInsets, not PaddingValues: insets union with what the scaffold already consumed (the nav bar),
        // padding adds to it, which counted the nav bar twice and left the composer / quick add half under the
        // keyboard.
        val density = LocalDensity.current
        var below by remember { mutableStateOf(0.dp) }
        Box(
            Modifier.fillMaxSize()
                .onGloballyPositioned { lc ->
                    val rootH = lc.findRootCoordinates().size.height
                    val gap = with(density) { (rootH - lc.boundsInRoot().bottom).coerceAtLeast(0f).toDp() }
                    if (gap != below) below = gap
                }
                .consumeWindowInsets(WindowInsets(bottom = below))
                .drawWithContent {
                drawContent()
                val w = Borders.width.toPx()
                if (layout == NavigationSuiteType.NavigationBar) {
                    drawLine(line, Offset(0f, size.height - w / 2), Offset(size.width, size.height - w / 2), w)
                } else if (layout != NavigationSuiteType.None) {
                    drawLine(line, Offset(w / 2, 0f), Offset(w / 2, size.height), w)
                }
            },
        ) {
            when (tab) {
                TAB_CHATS -> ChatsPane(container)
                TAB_MORE -> MoreScreen(
                    features = MoreLayout.ordered(Features.all, more.order).filter { it.key !in tabKeys },
                    more = more,
                    badges = badges + (MESSAGES to inboxCount),
                    onOpen = onOpenMore,
                    inlineCtx = moreCtx,
                    onOpenNotifications = onOpenNotifications,
                    onOpenMessages = onOpenMessages,
                    onSearch = onLongPressTab,
                    serverUrl = serverUrl,
                )
                else -> key(argSeq) {
                    val arg = remember { takeArg() }
                    LaunchedEffect(tab) { if (tab != "lookout") LastWindow.key = tab }
                    Features.byKey(tab)?.content?.invoke(ctxFor(arg))
                }
            }
        }
    }
}

private fun tabLabel(key: String): Pair<String, ImageVector> = when (key) {
    TAB_CHATS -> "Chats" to OutisIcons.Chat
    TAB_MORE -> "More" to OutisIcons.More
    else -> Features.byKey(key)?.let { it.label to it.icon } ?: (key to OutisIcons.More)
}

/** Width at which the shell shows list + detail side by side (design §3.5, material3-adaptive "expanded"). */
private val TWO_PANE_MIN = 840.dp

/** More-list groups, in order; a feature not named here lands in "Other". */
private val MORE_GROUPS = listOf(
    "Plan" to listOf("today", "tasks", "notes", "email", "messages"),
    "Knowledge" to listOf("library", "research", "projects", "memory", "entities", "gallery", "studio", "archive"),
    "Agent" to listOf("lookout", "running", "skills", "automations", "trust", "workspace", "vault"),
    "App" to listOf("theme", "settings"),
)

/** The More list as grouped cards: (group title, features) with empty groups dropped. */
internal fun moreGroups(features: List<FeatureEntry>): List<Pair<String, List<FeatureEntry>>> {
    val named = MORE_GROUPS.flatMap { it.second }.toSet()
    val groups = MORE_GROUPS.map { (title, keys) -> title to keys.mapNotNull { k -> features.firstOrNull { it.key == k } } }
    val other = features.filter { it.key !in named }
    return (groups + ("Other" to other)).filter { it.second.isNotEmpty() }
}

@Composable
private fun MoreScreen(
    features: List<FeatureEntry>,
    onOpen: (String) -> Unit,
    inlineCtx: (String) -> FeatureContext,
    onOpenNotifications: () -> Unit,
    onOpenMessages: () -> Unit,
    onSearch: () -> Unit,
    serverUrl: String,
    more: MoreState,
    badges: Map<String, Int>,
) {
    var selected by rememberSaveable { mutableStateOf<String?>(null) }
    var editing by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val unseen by dev.outis.app.core.platform.ToastLog.unseen.collectAsState()
    val waiting by NeedsBadges.total.collectAsState()
    val unreadMessages by dev.outis.app.feature.messages.MessagesUnread.count.collectAsState()
    val shown = features.filter { it.key !in more.hidden }
    val groups = remember(shown, more.order) { if (more.order.isEmpty()) moreGroups(shown) else listOf("Windows" to shown) }
    BoxWithConstraints(Modifier.fillMaxSize()) {
        val twoPane = maxWidth >= TWO_PANE_MIN
        val list: @Composable (Modifier) -> Unit = { mod ->
            Scaffold(
                modifier = mod,
                containerColor = MaterialTheme.colorScheme.background,
                topBar = {
                    OutisTopBar("More") {
                        OutisIconButton(ShellIcons.Search, contentDescription = "Search", onClick = onSearch)
                        Box {
                            OutisIconButton(ShellNotifyIcons.Messages, contentDescription = InboxLogic.messagesLabel(unreadMessages), onClick = onOpenMessages)
                            if (unreadMessages > 0) dev.outis.app.core.ui.components.CountBadge(unreadMessages, modifier = Modifier.align(Alignment.TopEnd))
                        }
                        Box {
                            OutisIconButton(ShellNotifyIcons.Bell, contentDescription = InboxLogic.bellLabel(waiting, unseen), onClick = onOpenNotifications)
                            if (waiting > 0) dev.outis.app.core.ui.components.CountBadge(waiting, modifier = Modifier.align(Alignment.TopEnd))
                        }
                        OutisIconButton(MoreIcons.Edit, contentDescription = "Edit More", onClick = { editing = true })
                    }
                },
            ) { pad ->
                LazyColumn(Modifier.fillMaxSize().padding(pad), contentPadding = PaddingValues(bottom = Space.xl)) {
                    groups.forEach { (title, entries) ->
                        item(key = "h:$title") { SectionHeader(title) }
                        val rows = entries.map { it.key }
                        if (rows.isEmpty()) return@forEach
                        cardItems(rows, key = { it }) { k ->
                            val f = entries.first { it.key == k }
                            MoreRow(f.icon, f.label, selected = twoPane && selected == f.key, badge = badges[f.key] ?: 0,
                                webUrl = if (serverUrl.isNotBlank()) "$serverUrl/#${f.key}" else null) {
                                if (twoPane) selected = f.key else onOpen(f.key)
                            }
                        }
                    }
                }
            }
        }
        if (editing) {
            MoreEditSheet(
                features, more.order, more.hidden,
                onMove = { keys -> scope.launch { more.setOrder(keys) } },
                onHide = { k, hide -> scope.launch { more.setHidden(k, hide) } },
                onReset = { scope.launch { more.setOrder(null) } },
                onDone = { editing = false },
            )
        }
        if (!twoPane) {
            list(Modifier.fillMaxSize())
        } else {
            Row(Modifier.fillMaxSize()) {
                list(Modifier.width(360.dp).fillMaxHeight())
                VerticalDivider(color = MaterialTheme.colorScheme.border)
                Box(Modifier.weight(1f).fillMaxHeight()) {
                    val key = selected ?: features.firstOrNull()?.key
                    val entry = key?.let { Features.byKey(it) }
                    if (entry != null) entry.content(inlineCtx(entry.key))
                }
            }
        }
    }
}

@Composable
private fun MoreRow(icon: ImageVector, label: String, selected: Boolean, webUrl: String?, badge: Int = 0, onClick: () -> Unit) {
    val ctx = LocalContext.current
    var menu by remember { mutableStateOf(false) }
    Box {
        ListRow(
            title = label,
            icon = icon,
            selected = selected,
            chevron = true,
            trailing = if (badge > 0) ({ dev.outis.app.core.ui.components.CountBadge(badge, accent = true) }) else null,
            onClick = onClick,
            onLongClick = { menu = true },
        )
        DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
            DropdownMenuItem(text = { Text("Open") }, onClick = { menu = false; onClick() })
            if (webUrl != null) DropdownMenuItem(text = { Text("Open in web") }, onClick = { menu = false; openInBrowser(ctx, webUrl) })
        }
    }
}

private object ShellIcons {
    val Search: ImageVector get() = OutisIcons.Search
}

/**
 * The item a tab should open on entry, taken once. [post] returns a new sequence number that re-keys the tab, so the
 * same link twice opens the item twice; [take] hands it to the first composition and leaves null behind.
 */
class TabArg(start: Long = 0L) {
    private var pending: String? = null
    private var seq = start

    fun post(arg: String?): Long {
        pending = arg
        return ++seq
    }

    fun take(): String? = pending.also { pending = null }

    fun clear() {
        pending = null
    }
}
