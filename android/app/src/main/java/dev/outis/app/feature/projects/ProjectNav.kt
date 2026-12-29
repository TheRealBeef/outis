package dev.outis.app.feature.projects

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.ServerPrefs
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillVariant
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.entities.EntitiesApi
import dev.outis.app.feature.entities.EntityView
import dev.outis.app.feature.shell.FeatureContext
import kotlinx.coroutines.launch
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonArray


/** One link, both sides resolved: kind project | entity; dir out | in | both; entity status = its kind. */
@Serializable
data class NavLink(val kind: String = "project", val id: String = "", val name: String = "", val dir: String = "out",
                   val note: String = "", val status: String = "")

@Serializable
data class CardNav(val tags: List<String> = emptyList(), val pinned: Boolean = false, val topic: String = "",
                   @SerialName("pinned_at") val pinnedAt: String = "", val links: List<NavLink> = emptyList(),
                   val activity: List<Int> = emptyList(), val progress: List<Int> = emptyList(),
                   val review: ReviewRhythm = ReviewRhythm())

@Serializable
data class PlaceRef(val id: String = "", val name: String = "")

@Serializable
data class LinksResp(val links: List<NavLink> = emptyList())

/** A saved board view (the web's Views menu): name + the board prefs it sets; [raw] = as stored, sent back untouched;
 * [was] = the stored view this one replaces: its fields unknown here are kept. */
data class BoardView(val name: String, val prefs: BoardPrefs, val raw: JsonObject? = null, val was: JsonObject? = null) {
    /** Prefs after picking it; a layout / detail it does not name stays as in [cur]. */
    fun on(cur: BoardPrefs): BoardPrefs = prefs.copy(layout = if (raw != null && "layout" !in raw) cur.layout else prefs.layout,
        detail = if (raw != null && "detail" !in raw) cur.detail else prefs.detail)
}

/** Pure navigation logic (JVM-tested; mirror of boardFilters.js). */
object ProjectNavLogic {
    val STATUSES = listOf("open" to "Open", "active" to "Active", "paused" to "Paused", "done" to "Done",
        "archived" to "Archived", "all" to "All")
    val STATUS_WORDS = mapOf("active" to "Active", "paused" to "Paused", "done" to "Done", "archived" to "Archived")
    val GROUPS = listOf("" to "No grouping", "category" to "Category", "type" to "Type", "status" to "Status")
    private val SECTION_ORDER = SECTION_KEYS
    private val NOT_A_TYPE = setOf("steps", "log")

    fun statusOf(p: BoardProject): String {
        if (p.status == "archived") return "archived"
        val s = p.boardStatus
        return if (s in STATUS_WORDS) s else "active"
    }

    fun sectionsOf(p: BoardProject): List<String> = p.sections.filter { it !in NOT_A_TYPE }
        .sortedBy { SECTION_ORDER.indexOf(it).let { i -> if (i < 0) 99 else i } }

    fun typeKey(p: BoardProject): String = sectionsOf(p).joinToString("+")
    fun typeLabel(key: String, words: Map<String, String> = SECTION_WORDS): String = if (key.isEmpty()) "General"
        else key.split("+").joinToString(" + ") { sectionWord(it, words) }

    fun sectionWord(key: String, words: Map<String, String> = SECTION_WORDS): String = words[key] ?: SECTION_WORDS[key] ?: key

    /** A nested category rolls up: "Games" matches Games and Games/Skyrim. */
    fun inCategory(p: BoardProject, category: String): Boolean =
        category.isEmpty() || p.category.equals(category, ignoreCase = true) || p.category.lowercase().startsWith(category.lowercase() + "/")

    /** "Games/Skyrim" -> ["Games", "Games/Skyrim"]. */
    fun categoryPaths(category: String): List<String> {
        val parts = category.split('/').filter { it.isNotBlank() }
        return parts.indices.map { parts.subList(0, it + 1).joinToString("/") }
    }

    /** Sort key: a parent sorts right before its children. */
    private fun pathKey(category: String): String = category.lowercase().replace('/', '\u0000')

    /** Depth of a category path (0 = top level): indents nested ones in menus and group headers. */
    fun categoryDepth(category: String): Int = (categoryPaths(category).size - 1).coerceAtLeast(0)

    fun placeOf(p: BoardProject): String = p.place?.let { it.name.ifBlank { it.id } }.orEmpty()

    /** Every word in name, TLDR, tags, category or place. */
    fun matches(p: BoardProject, q: String): Boolean {
        val words = q.trim().lowercase().split(Regex("\\s+")).filter { it.isNotEmpty() }.map { it.removePrefix("#") }
        if (words.isEmpty()) return true
        val hay = (listOf(p.name, p.code?.summary?.tldr.orEmpty(), p.category, placeOf(p)) + p.nav.tags).joinToString("\n").lowercase()
        return words.all { it in hay }
    }

    /** Rows passing every filter but status. */
    fun filter(rows: List<BoardProject>, prefs: BoardPrefs, q: String): List<BoardProject> = rows.filter { p ->
        (if (prefs.type == "general") sectionsOf(p).isEmpty() else prefs.type.isEmpty() || prefs.type in sectionsOf(p)) &&
            inCategory(p, prefs.category) &&
            (prefs.place.isEmpty() || placeOf(p) == prefs.place) &&
            (prefs.tag.isEmpty() || p.nav.tags.any { it.equals(prefs.tag, ignoreCase = true) }) &&
            matches(p, q)
    }

    private fun statusOk(p: BoardProject, status: String) = when (status) {
        "all" -> true
        "open" -> statusOf(p) in setOf("active", "paused")
        else -> statusOf(p) == status
    }

    /** Chosen sort (machine / size / stale filters included), pinned first. */
    fun sorted(rows: List<BoardProject>, prefs: BoardPrefs): List<BoardProject> =
        ProjectCardsLogic.filterSort(rows, prefs).sortedByDescending { it.nav.pinned }

    data class Split(val main: List<BoardProject>, val done: List<BoardProject>?, val archived: List<BoardProject>?)

    /** main = the chosen status; with "open", done and archived go to folds (still filtered and searched). */
    fun split(rows: List<BoardProject>, prefs: BoardPrefs, q: String): Split {
        val hit = filter(rows, prefs, q)
        if (prefs.status != "open") return Split(sorted(hit.filter { statusOk(it, prefs.status) }, prefs), null, null)
        return Split(sorted(hit.filter { statusOk(it, "open") }, prefs),
            sorted(hit.filter { statusOf(it) == "done" }, prefs), sorted(hit.filter { statusOf(it) == "archived" }, prefs))
    }

    /** Nested category path as read: "Games/Skyrim" -> "Games › Skyrim". */
    fun categoryLabel(path: String): String = path.split('/').filter { it.isNotBlank() }.joinToString(" › ")

    /** (label, rows) in a stable order; the '' group ("No category" / "General") last. */
    fun group(rows: List<BoardProject>, group: String, words: Map<String, String> = SECTION_WORDS): List<Pair<String, List<BoardProject>>> {
        if (group.isEmpty()) return listOf("" to rows)
        val keyOf: (BoardProject) -> String = when (group) {
            "category" -> { p -> p.category }
            "type" -> ::typeKey
            "status" -> ::statusOf
            else -> { _ -> "" }
        }
        val label: (String) -> String = { k ->
            when (group) {
                "category" -> categoryLabel(k).ifEmpty { "No category" }
                "type" -> typeLabel(k, words)
                else -> STATUS_WORDS[k] ?: k
            }
        }
        val map = LinkedHashMap<String, MutableList<BoardProject>>()
        rows.forEach { map.getOrPut(keyOf(it)) { mutableListOf() }.add(it) }
        val order = listOf("active", "paused", "done", "archived")
        val keys = map.keys.sortedWith(when (group) {
            "status" -> compareBy { order.indexOf(it) }
            "category" -> compareBy<String> { it.isEmpty() }.thenBy(::pathKey)
            else -> compareBy<String> { it.isEmpty() }.thenBy { label(it).lowercase() }
        })
        return keys.map { label(it) to map.getValue(it) }
    }

    data class Options(val types: List<String>, val categories: List<String>, val places: List<String>, val tags: List<String>)

    fun options(rows: List<BoardProject>) = Options(
        types = rows.flatMap(::sectionsOf).distinct().sortedBy { SECTION_ORDER.indexOf(it) },
        categories = rows.flatMap { categoryPaths(it.category) }.distinctBy { it.lowercase() }
            .sortedBy(::pathKey),
        places = rows.map(::placeOf).filter { it.isNotBlank() }.distinct().sortedBy { it.lowercase() },
        tags = rows.flatMap { it.nav.tags }.groupingBy { it.lowercase() }.eachCount().entries
            .sortedWith(compareByDescending<Map.Entry<String, Int>> { it.value }.thenBy { it.key }).map { it.key },
    )

    /** Filters away from the defaults (the phone Filters count). */
    fun active(p: BoardPrefs): Int = listOf(p.type, p.category, p.place, p.tag, p.machine, p.size).count { it.isNotEmpty() } +
        (if (p.stale) 1 else 0) + (if (p.waiting) 1 else 0) + (if (p.status != "open") 1 else 0)

    /** Tags typed as "a, b c" (comma or space separated, # dropped, case kept, no repeats). */
    fun tagsFromField(text: String): List<String> =
        text.split(Regex("[,\\s]+")).map { it.trim().removePrefix("#") }.filter { it.isNotEmpty() }
            .distinctBy { it.lowercase() }

    fun viewsFrom(value: JsonElement?): List<BoardView> = (value as? JsonArray).orEmpty().mapNotNull { v ->
        val o = v as? JsonObject ?: return@mapNotNull null
        val name = o["name"]?.jsonPrimitive?.contentOrNull?.trim().orEmpty().ifEmpty { return@mapNotNull null }
        val f = o["filters"] as? JsonObject ?: JsonObject(emptyMap())
        fun s(k: String) = (f[k] as? JsonPrimitive)?.contentOrNull.orEmpty()
        val sort = (o["sort"] as? JsonPrimitive)?.contentOrNull.orEmpty()
        BoardView(name, BoardPrefs(sort = sort.ifBlank { "updated" }, machine = s("machine"), size = s("size"),
            stale = (f["stale"] as? JsonPrimitive)?.booleanOrNull == true, waiting = (f["waiting"] as? JsonPrimitive)?.booleanOrNull == true, type = s("type"), category = s("category"),
            status = s("status").ifBlank { "open" }, place = s("place"), tag = s("tag"),
            group = (o["group"] as? JsonPrimitive)?.contentOrNull.orEmpty(),
            layout = (o["layout"] as? JsonPrimitive)?.contentOrNull ?: "cards", detail = (o["detail"] as? JsonPrimitive)?.contentOrNull ?: "simple",
            pictures = (o["pictures"] as? JsonPrimitive)?.booleanOrNull != false), raw = o)
    }

    /** [all] with [prefs] saved as [name], in place of a view of that name. */
    fun saveView(all: List<BoardView>, name: String, prefs: BoardPrefs): List<BoardView> {
        val (same, rest) = all.partition { it.name.equals(name, ignoreCase = true) }
        return rest + BoardView(name, prefs, was = same.firstOrNull()?.raw)
    }

    private val VIEW_FILTERS = setOf("type", "category", "machine", "place", "size", "tag", "status", "stale", "waiting")

    fun viewsJson(views: List<BoardView>): JsonElement = JsonArray(views.map { v ->
        v.raw ?: buildJsonObject {
            v.was?.forEach { (k, x) -> put(k, x) }
            put("name", v.name)
            put("filters", buildJsonObject {
                (v.was?.get("filters") as? JsonObject)?.forEach { (k, x) -> if (k !in VIEW_FILTERS) put(k, x) }
                listOf("type" to v.prefs.type, "category" to v.prefs.category, "machine" to v.prefs.machine,
                    "place" to v.prefs.place, "size" to v.prefs.size, "tag" to v.prefs.tag)
                    .filter { it.second.isNotEmpty() }.forEach { (k, x) -> put(k, x) }
                put("status", v.prefs.status)
                if (v.prefs.stale) put("stale", true)
                if (v.prefs.waiting) put("waiting", true)
            })
            put("group", v.prefs.group)
            put("sort", v.prefs.sort)
            put("layout", v.prefs.layout)
            put("detail", v.prefs.detail)
            put("pictures", v.prefs.pictures)
        }
    })
}

/** Tags / pins (PUT /api/projects/{pid}/nav), links both sides, saved views. */
class ProjectNavApi(private val api: OutisApi) {
    suspend fun setTags(pid: String, tags: List<String>): CardNav = api.putJson("/api/projects/$pid/nav",
        buildJsonObject { putJsonArray("tags") { tags.forEach { add(JsonPrimitive(it)) } } }).decode(CardNav.serializer())

    suspend fun setPinned(pid: String, pinned: Boolean): CardNav =
        api.putJson("/api/projects/$pid/nav", buildJsonObject { put("pinned", pinned) }).decode(CardNav.serializer())

    suspend fun links(pid: String): List<NavLink> = api.get("/api/projects/$pid/links").decode(LinksResp.serializer()).links

    suspend fun link(pid: String, kind: String, id: String): List<NavLink> = api.postJson("/api/projects/$pid/links",
        buildJsonObject { put("kind", kind); put("id", id) }).decode(LinksResp.serializer()).links

    suspend fun unlink(pid: String, kind: String, id: String): List<NavLink> = api.delete("/api/projects/$pid/links",
        buildJsonObject { put("kind", kind); put("id", id) }).decode(LinksResp.serializer()).links

    suspend fun views(): List<BoardView> = ProjectNavLogic.viewsFrom(ServerPrefs(api).get(VIEWS_KEY, maxAgeMs = 0))
    /** Fresh read, [change], write; a failed read throws before anything is written. */
    suspend fun changeViews(change: (List<BoardView>) -> List<BoardView>): List<BoardView> =
        change(views()).also { ServerPrefs(api).put(VIEWS_KEY, ProjectNavLogic.viewsJson(it)) }

    companion object { const val VIEWS_KEY = "project_board_views" }
}

/** A pill that opens a menu of choices; [value] '' = the first ("All …") choice. */
@Composable
internal fun MenuPill(label: String, value: String, choices: List<Pair<String, String>>, onPick: (String) -> Unit) {
    var open by remember { mutableStateOf(false) }
    val picked = choices.firstOrNull { it.first == value && value.isNotEmpty() }?.second
    Box {
        Pill(picked ?: label, selected = picked != null, icon = OutisIcons.ChevronDown, variant = PillVariant.Input,
            onClick = { open = true })
        DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            choices.forEach { (k, l) -> DropdownMenuItem(text = { Text(l) }, onClick = { open = false; onPick(k) }) }
        }
    }
}

/** Status / type / category / place / tag / group pickers and the Views menu (above BoardFilters' machine / size / sort). */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun BoardNavFilters(rows: List<BoardProject>, prefs: BoardPrefs, views: List<BoardView>, onChange: (BoardPrefs) -> Unit,
                             onSaveView: (String) -> Unit, onDeleteView: (String) -> Unit, words: Map<String, String> = SECTION_WORDS) {
    val o = ProjectNavLogic.options(rows)
    var naming by remember { mutableStateOf(false) }
    var name by remember { mutableStateOf("") }
    FlowRow(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs),
        horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        MenuPill("Open", prefs.status.takeIf { it != "open" }.orEmpty(), ProjectNavLogic.STATUSES) { onChange(prefs.copy(status = it)) }
        MenuPill("All types", prefs.type, listOf("" to "All types") + o.types.map { it to ProjectNavLogic.sectionWord(it, words) } +
            ("general" to "General")) { onChange(prefs.copy(type = it)) }
        if (o.categories.isNotEmpty() || prefs.category.isNotEmpty())
            MenuPill("All categories", prefs.category, listOf("" to "All categories") + o.categories.map { it to "\u00a0\u00a0".repeat(ProjectNavLogic.categoryDepth(it)) + ProjectNavLogic.categoryLabel(it) }) { onChange(prefs.copy(category = it)) }
        if (o.places.isNotEmpty() || prefs.place.isNotEmpty())
            MenuPill("All places", prefs.place, listOf("" to "All places") + o.places.map { it to it }) { onChange(prefs.copy(place = it)) }
        if (o.tags.isNotEmpty() || prefs.tag.isNotEmpty())
            MenuPill("All tags", prefs.tag, listOf("" to "All tags") + o.tags.map { it to "#$it" }) { onChange(prefs.copy(tag = it)) }
        listOf("cards" to OutisIcons.LayoutGrid, "list" to OutisIcons.List, "wall" to OutisIcons.Grid3x3).forEach { (k, icon) ->
            Pill(k.replaceFirstChar(Char::uppercase), selected = prefs.layout == k, icon = icon, onClick = { onChange(prefs.copy(layout = k)) })
        }
        if (prefs.layout == "cards") Pill("Detailed", selected = prefs.detail == "detailed",
            onClick = { onChange(prefs.copy(detail = if (prefs.detail == "detailed") "simple" else "detailed")) })
        if (prefs.layout == "wall") Pill("Pictures", selected = prefs.pictures, onClick = { onChange(prefs.copy(pictures = !prefs.pictures)) })
        MenuPill("Group", prefs.group, ProjectNavLogic.GROUPS) { onChange(prefs.copy(group = it)) }
        var viewsOpen by remember { mutableStateOf(false) }
        Box {
            Pill("Views", icon = OutisIcons.ChevronDown, variant = PillVariant.Input, selected = views.any { it.on(prefs) == prefs },
                onClick = { viewsOpen = true })
            DropdownMenu(expanded = viewsOpen, onDismissRequest = { viewsOpen = false }) {
                views.forEach { v ->
                    DropdownMenuItem(text = { Text(v.name) }, onClick = { viewsOpen = false; onChange(v.on(prefs)) },
                        trailingIcon = {
                            androidx.compose.material3.IconButton(onClick = { viewsOpen = false; onDeleteView(v.name) }) {
                                androidx.compose.material3.Icon(OutisIcons.X, "Delete view ${v.name}")
                            }
                        })
                }
                DropdownMenuItem(text = { Text("Save this view…") }, onClick = { viewsOpen = false; naming = true; name = "" })
            }
        }
        if (ProjectNavLogic.active(prefs) > 0)
            Pill("Clear", icon = OutisIcons.X, onClick = { onChange(BoardPrefs(sort = prefs.sort, group = prefs.group, layout = prefs.layout, detail = prefs.detail, pictures = prefs.pictures)) })
    }
    if (naming) {
        androidx.compose.material3.AlertDialog(onDismissRequest = { naming = false },
            title = { Text("Save view") },
            text = { OutisTextField(name, { name = it.take(60) }, Modifier.fillMaxWidth(), label = "Name") },
            confirmButton = { androidx.compose.material3.TextButton(enabled = name.isNotBlank(),
                onClick = { naming = false; onSaveView(name.trim()) }) { Text("Save") } },
            dismissButton = { androidx.compose.material3.TextButton(onClick = { naming = false }) { Text("Cancel") } })
    }
}

/** One bar per week (oldest first): height = talk and work, coloured = progress marked that week.
 * [share]: [progress] is part of [counts]; only that part is coloured, from the bottom. */
@Composable
internal fun WeekBars(counts: List<Int>, progress: List<Int>, modifier: Modifier = Modifier, share: Boolean = false) {
    if (counts.isEmpty()) return
    fun moved(i: Int) = progress.getOrElse(i) { 0 } > 0
    val max = counts.max().coerceAtLeast(1)
    val on = MaterialTheme.colorScheme.accent
    val off = MaterialTheme.colorScheme.muted
    Canvas(modifier.width(84.dp).height(14.dp).semantics {
        contentDescription = "Progress in ${counts.indices.count { moved(it) }} of the last ${counts.size} weeks"
    }) {
        val w = size.width / counts.size
        counts.forEachIndexed { i, n ->
            val h = if (n <= 0) 1.dp.toPx() else (size.height * n / max).coerceAtLeast(2.dp.toPx())
            fun bar(color: androidx.compose.ui.graphics.Color, high: Float) = drawRect(color, Offset(i * w + w * 0.15f, size.height - high), Size(w * 0.7f, high))
            bar(if (moved(i) && !share) on else off.copy(alpha = if (n <= 0) 0.3f else 0.7f), h)
            if (share && n > 0 && moved(i)) bar(on, h * (progress[i].toFloat() / n).coerceAtMost(1f))
        }
    }
}

/** Card meta: status (when not active), type chips, category, place, #tags; each picks its filter. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun CardMeta(p: BoardProject, onPick: (BoardPrefs.() -> BoardPrefs) -> Unit, words: Map<String, String> = SECTION_WORDS) {
    val st = ProjectNavLogic.statusOf(p)
    val types = ProjectNavLogic.sectionsOf(p)
    val place = ProjectNavLogic.placeOf(p)
    if (st == "active" && types.isEmpty() && p.category.isBlank() && place.isBlank() && p.nav.tags.isEmpty()) return
    FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xxs)) {
        if (st != "active") Pill(ProjectNavLogic.STATUS_WORDS[st] ?: st, onClick = { onPick { copy(status = st) } })
        types.forEach { t -> Pill(ProjectNavLogic.sectionWord(t, words), onClick = { onPick { copy(type = t) } }) }
        if (p.category.isNotBlank()) Pill(ProjectNavLogic.categoryLabel(p.category), icon = OutisIcons.Folder, onClick = { onPick { copy(category = p.category) } })
        if (place.isNotBlank()) Pill(place, icon = OutisIcons.MapPin, onClick = { onPick { copy(place = place) } })
        p.nav.tags.forEach { t -> Pill("#$t", onClick = { onPick { copy(tag = t) } }) }
    }
}

/** Linked projects / entities on a card: a tap opens the other side. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun CardLinks(p: BoardProject, onOpenProject: (String) -> Unit, onOpenEntity: (String) -> Unit) {
    if (p.nav.links.isEmpty()) return
    FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xxs)) {
        p.nav.links.take(6).forEach { l ->
            Pill(l.name, icon = if (l.kind == "entity") OutisIcons.Link else dirIcon(l.dir),
                onClick = { if (l.kind == "entity") onOpenEntity(l.id) else onOpenProject(l.id) })
        }
        if (p.nav.links.size > 6) Text("+${p.nav.links.size - 6}", style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.muted)
    }
}

private fun dirIcon(dir: String) = when (dir) {
    "in" -> OutisIcons.ArrowLeft
    "both" -> OutisIcons.Link
    else -> OutisIcons.ArrowRight
}

/** Overview "Tags and links" (web links.js): tags, linked projects (both sides), linked entities. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun ProjectLinksCard(ctx: FeatureContext, pid: String, readOnly: Boolean, notify: (String) -> Unit) {
    val api = remember { ProjectNavApi(ctx.container.api) }
    val projectsApi = remember { ProjectsApi(ctx.container.api) }
    val ents = remember { EntitiesApi(ctx.container.api) }
    val scope = rememberCoroutineScope()
    var tags by remember(pid) { mutableStateOf("") }
    var links by remember(pid) { mutableStateOf<List<NavLink>>(emptyList()) }
    var others by remember(pid) { mutableStateOf<List<Pair<String, String>>>(emptyList()) }
    var bump by remember { mutableIntStateOf(0) }
    var entQ by remember(pid) { mutableStateOf("") }
    var entHits by remember(pid) { mutableStateOf<List<Pair<String, String>>>(emptyList()) }
    LaunchedEffect(pid, bump) {
        try {
            val p = projectsApi.get(pid)
            tags = p.nav.tags.joinToString(", ")
            links = api.links(pid)
            others = projectsApi.list("all").projects.filter { it.id != pid }.map { it.id to it.name }
        } catch (e: Exception) { notify(e.userText("Links not read")) }
    }
    LaunchedEffect(entQ) {
        entHits = if (entQ.trim().length < 2) emptyList()
            else try { ents.list(EntityView.All, entQ).take(6).map { it.id to it.name } } catch (_: Exception) { emptyList() }
    }
    fun run(block: suspend () -> Unit) { scope.launch { try { block() } catch (e: Exception) { notify(e.userText("Not saved")) } } }
    val projectLinks = links.filter { it.kind == "project" }
    val entityLinks = links.filter { it.kind == "entity" }
    val sub = listOfNotNull(tags.takeIf { it.isNotBlank() }?.let { t -> ProjectNavLogic.tagsFromField(t).joinToString(" ") { "#$it" } },
        projectLinks.size.takeIf { it > 0 }?.let { "$it linked project${if (it == 1) "" else "s"}" }).joinToString(" · ")
    CardGroup("Tags and links", footer = sub.ifBlank { null }) {
        Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            if (readOnly) {
                if (tags.isNotBlank()) Text(tags, style = MaterialTheme.typography.bodyMedium)
            } else {
                OutisTextField(tags, { tags = it.take(400) }, Modifier.fillMaxWidth(), label = "Tags",
                    placeholder = "electronics, arduino", trailing = {
                        androidx.compose.material3.TextButton(onClick = { run { tags = api.setTags(pid, ProjectNavLogic.tagsFromField(tags)).tags.joinToString(", "); notify("Tags saved.") } }) { Text("Save") }
                    })
            }
            Text("Projects", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.muted)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xxs)) {
                projectLinks.forEach { l ->
                    Pill(l.name, icon = dirIcon(l.dir), onClick = { ctx.openFeature("projects", "${l.id}/overview") },
                        onRemove = if (readOnly) null else ({ run { links = api.unlink(pid, "project", l.id) } }))
                }
                val free = others.filter { o -> projectLinks.none { it.id == o.first } }
                if (!readOnly && free.isNotEmpty()) MenuPill("Link a project", "", free) { id -> run { links = api.link(pid, "project", id) } }
                if (projectLinks.isEmpty() && readOnly) Text("None", color = MaterialTheme.colorScheme.muted, style = MaterialTheme.typography.bodySmall)
            }
            Text("Entities", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.muted)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xxs)) {
                entityLinks.forEach { l ->
                    Pill(l.name, icon = OutisIcons.Link, onClick = { ctx.openFeature("entities", l.id) },
                        onRemove = if (readOnly) null else ({ run { links = api.unlink(pid, "entity", l.id) } }))
                }
            }
            if (!readOnly) {
                OutisTextField(entQ, { entQ = it.take(80) }, Modifier.fillMaxWidth(), placeholder = "Link an entity…",
                    leadingIcon = OutisIcons.Search)
                if (entHits.isNotEmpty()) FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                    entHits.filter { h -> entityLinks.none { it.id == h.first } }.forEach { (id, n) ->
                        Pill(n, icon = OutisIcons.Plus, onClick = { run { links = api.link(pid, "entity", id); entQ = "" } })
                    }
                }
            }
        }
    }
}
