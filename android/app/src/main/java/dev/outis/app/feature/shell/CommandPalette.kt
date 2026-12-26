package dev.outis.app.feature.shell

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.outis.app.AppContainer
import dev.outis.app.core.data.cache.CacheKeys
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.platform.AppShortcuts
import dev.outis.app.core.platform.DeepLink
import dev.outis.app.core.platform.PaletteItem
import dev.outis.app.core.platform.PaletteSearch
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisDivider
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.cardItems
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.ui.Alignment
import io.ktor.client.statement.bodyAsText
import kotlinx.coroutines.delay
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import kotlinx.coroutines.launch

/**
 * Command palette / quick switcher (the phone's Ctrl+K and `/open <key>`): windows, chats, and the
 * server's search over wiki pages, tasks, entities, documents, research, automations, projects, skills, email
 * and gallery images.
 * Opened by pulling down on the top bar (high threshold) or a long-press on a tab.
 */
private val PALETTE_ACTIONS = listOf(
    "Tidy library documents" to DeepLink.Feature("trash", "tidy:documents"),
    "Tidy old research" to DeepLink.Feature("trash", "tidy:research"),
    "System review" to DeepLink.Feature("lookout", "review"),
)

/**
 * `GET /api/search/all` groups in server order: [PaletteSearch.parseServer] per group, plus the kinds it has no
 * native link or label for (src/search/search_all.py): `project` (id = project id), `email`
 * (id = `<account>::<folder>:<uid>` or `<folder>:<uid>`, the Email arg), `skill` / `image` labels.
 */
internal object PaletteKinds {
    private val LABELS = mapOf("project" to "Projects", "skill" to "Skills", "email" to "Email", "image" to "Gallery")
    private val FEATURE = mapOf("project" to "projects", "email" to "email")

    fun parse(el: JsonElement, known: Set<String>): List<PaletteItem> {
        val groups = (el as? JsonObject)?.get("groups") as? JsonArray
            ?: return emptyList()
        return groups.flatMap { g ->
            val go = g as? JsonObject ?: return@flatMap emptyList()
            val kind = (go["kind"] as? JsonPrimitive)?.contentOrNull ?: return@flatMap emptyList()
            val label = LABELS[kind] ?: kind
            val feature = FEATURE[kind]
            if (feature == null) {
                PaletteSearch.parseServer(JsonObject(mapOf("groups" to
                    JsonArray(listOf(go)))), known)
                    .map { if (kind in LABELS) it.copy(group = label) else it }
            } else if (feature !in known) emptyList()
            else (go["items"] as? JsonArray).orEmpty().mapNotNull { item ->
                val o = item as? JsonObject ?: return@mapNotNull null
                fun str(k: String) = (o[k] as? JsonPrimitive)?.contentOrNull?.takeIf { s -> s.isNotBlank() }
                val id = str("id") ?: return@mapNotNull null
                PaletteItem(label, str("title") ?: "Untitled", str("snippet") ?: str("detail"), DeepLink.Feature(feature, id))
            }
        }
    }
}

@Composable
fun CommandPalette(
    container: AppContainer,
    windows: List<Pair<String, String>>,
    onOpen: (DeepLink) -> Unit,
    onClose: () -> Unit,
    onAttach: (Triple<String, String, String>) -> Unit = {},
    onToast: (String, DeepLink?) -> Unit = { _, _ -> },
) {
    BackHandler(onBack = onClose)
    var q by remember { mutableStateOf("") }
    var chats by remember { mutableStateOf<List<AppShortcuts.RecentChat>>(emptyList()) }
    var server by remember { mutableStateOf<List<PaletteItem>>(emptyList()) }
    var serverError by remember { mutableStateOf<String?>(null) }
    val focus = remember { FocusRequester() }
    var quickBusy by remember { mutableStateOf(false) }
    var quickError by remember { mutableStateOf<String?>(null) }
    val scope = androidx.compose.runtime.rememberCoroutineScope()
    /** search/palette.js `quickAdd`: save the typed text as the picked kind, close, toast "Added <kind>: <title>". */
    fun quickAdd(kind: dev.outis.app.feature.widgets.QuickAdd.Kind) {
        val text = q.trim()
        if (text.isEmpty() || quickBusy) return
        quickBusy = true
        quickError = null
        scope.launch {
            attempt { dev.outis.app.feature.widgets.QuickAdd.save(container.api, kind, text) }
                .onSuccess { r ->
                    val (key, arg) = dev.outis.app.feature.widgets.QuickAdd.openTarget(r)
                    onToast(r.toast, if (r.duplicate) null else DeepLink.Feature(key, arg))
                }
                .onFailure { quickError = "Could not add it: ${it.userText()}" }
            quickBusy = false
        }
    }

    LaunchedEffect(Unit) {
        attempt { focus.requestFocus() }
        container.cache.get(CacheKeys.CHATS, CacheKeys.LIST)?.let { chats = AppShortcuts.parseRecent(it, 200) }
    }
    LaunchedEffect(q) {
        server = emptyList(); serverError = null
        if (q.trim().length < 2) return@LaunchedEffect
        delay(250)
        try {
            val body = container.api.get("/api/search/all", mapOf("q" to q.trim(), "limit" to 5)).bodyAsText()
            server = PaletteKinds.parse(OutisJson.parseToJsonElement(body), container.featureKeys())
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e
        } catch (e: Exception) {
            serverError = "Search failed: ${e.userText()}"
        }
    }
    val newChat = PaletteItem("Actions", "New chat", null, DeepLink.Chat(null))
    val rows = buildList {
        if (q.isBlank() || "new chat".contains(q.trim().lowercase())) add(newChat)
        val ql = q.trim().lowercase()
        if (ql.length >= 2) PALETTE_ACTIONS.filter { (t, _) -> t.lowercase().contains(ql) }.forEach { (t, l) -> add(PaletteItem("Actions", t, null, l)) }
        addAll(PaletteSearch.matchFeatures(q, windows))
        addAll(PaletteSearch.matchChats(q, chats))
        addAll(server.filterNot { s -> s.link is DeepLink.Chat && chats.any { (s.link as DeepLink.Chat).sessionId == it.id && it.name.lowercase().contains(q.trim().lowercase()) } })
    }

    val groups = buildList<Pair<String, List<PaletteItem>>> {
        rows.forEach { r ->
            if (isNotEmpty() && last().first == r.group) set(size - 1, r.group to (last().second + r))
            else add(r.group to listOf(r))
        }
    }

    Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background).statusBarsPadding().imePadding()) {
        Row(Modifier.fillMaxWidth().padding(start = Space.xs, end = Space.gutter, top = Space.sm, bottom = Space.sm), verticalAlignment = Alignment.CenterVertically) {
            OutisIconButton(OutisIcons.Back, contentDescription = "Close", onClick = onClose)
            OutisTextField(
                value = q, onValueChange = { q = it },
                placeholder = "Search chats, wiki, tasks, windows",
                modifier = Modifier.weight(1f).focusRequester(focus),
            )
        }
        // Quick add (search/palette.js QUICK_KINDS): the kind is the chip you tap, never guessed from the text.
        if (q.isNotBlank()) {
            dev.outis.app.core.ui.components.PillRow {
                Text("Add as", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                dev.outis.app.feature.widgets.QuickAdd.Kind.entries.forEach { k ->
                    dev.outis.app.core.ui.components.Pill(k.label, onClick = { quickAdd(k) }, enabled = !quickBusy,
                        variant = dev.outis.app.core.ui.components.PillVariant.Add)
                }
            }
        }
        quickError?.let { Banner(it, tone = BannerTone.Error, modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.sm)) }
        OutisDivider()
        serverError?.let { Banner(it, tone = BannerTone.Error, modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.sm)) }
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xl)) {
            groups.forEachIndexed { gi, (g, list) ->
                item(key = "h:$gi") { SectionHeader(g) }
                cardItems(list.withIndex().toList(), key = { "r:$gi:${it.index}" }) { (_, row) ->
                    val ref = row.ref
                    ListRow(
                        title = row.title, subtitle = row.detail, subtitleLines = 1,
                        trailing = if (ref != null) ({ dev.outis.app.core.ui.components.LinkButton("Attach", onClick = { onAttach(ref) }) }) else null,
                        onClick = { onOpen(row.link) },
                        onLongClick = ref?.let { r -> { onAttach(r) } },
                    )
                }
            }
            if (rows.isEmpty()) item { EmptyState("No matches") }
        }
    }
}
