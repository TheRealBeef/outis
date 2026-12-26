package dev.outis.app.feature.notes

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.LoadingState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.muted
import kotlinx.coroutines.launch

/** Move targets of the wiki folder picker (static/js/vault/folderPicker.js `moveRefusal`, `treeFolders`). */
object FolderPick {
    enum class Mode { PAGE, FOLDER }
    data class Refusal(val code: String, val text: String)
    data class Row(val path: String, val depth: Int, val hasKids: Boolean, val open: Boolean)

    fun parentOf(p: String) = p.substringBeforeLast('/', "")
    private fun within(p: String, base: String) = p.equals(base, true) || p.lowercase().startsWith(base.lowercase() + "/")
    private fun top(p: String) = p.substringBefore('/')

    /** Why [target] ("" = wiki root) can't take the move, or null. */
    fun refusal(target: String, mode: Mode, source: String, rules: FolderRules, folders: List<String>): Refusal? {
        val t = top(target)
        fun inList(l: List<String>) = l.any { it.equals(t, true) }
        if (mode == Mode.FOLDER) {
            val name = source.substringAfterLast('/')
            if (within(target, source)) return Refusal("self", "A folder can't move into itself")
            if (target.equals(parentOf(source), true)) return Refusal("here", "Already in this folder")
            if (target.isNotEmpty() && inList(rules.shipped)) return Refusal("manual", "The Manual is read-only; it stays where it ships")
            if (target.isNotEmpty() && inList(rules.internal)) return Refusal("internal", "$t/ is an internal folder; the app keeps its contents")
            val dest = listOf(target, name).filter { it.isNotEmpty() }.joinToString("/")
            if (folders.any { it.equals(dest, true) }) return Refusal("taken", "A folder $name/ is there already")
            return null
        }
        if (source.isNotEmpty() && target.equals(parentOf(source), true)) return Refusal("here", "Already in this folder")
        if (target.isEmpty() || rules.shippedOpen.any { within(target, it) }) return null
        if (inList(rules.shipped)) return Refusal("manual", "The Manual is read-only; it stays where it ships")
        if (inList(rules.noPages.ifEmpty { rules.internal })) return Refusal("internal", "$t/ is an internal folder; the app files its pages")
        return null
    }

    /** Folder paths of a tree item list, parents filled in, sorted. */
    fun folders(items: List<TreeItem>): List<String> {
        val out = linkedSetOf<String>()
        items.filter { it.type == "folder" }.forEach { f ->
            val parts = f.path.split('/')
            for (i in 1..parts.size) out += parts.take(i).joinToString("/")
        }
        return out.sortedWith(String.CASE_INSENSITIVE_ORDER)
    }

    /** Ancestors of [p] (not [p] itself), to open the way to it. */
    fun ancestors(p: String): List<String> {
        val parts = p.split('/').filter { it.isNotEmpty() }
        return (1 until parts.size).map { parts.take(it).joinToString("/") }
    }

    /** Rows shown: the root first, then the open folders (or, filtered, the matches and their parents, all open). */
    fun rows(folders: List<String>, hidden: List<String>, expanded: Set<String>, filter: String): List<Row> {
        val all = folders.filter { f -> hidden.none { it.equals(top(f), true) } }
        val q = filter.trim().lowercase()
        val shown: Set<String>? = if (q.isEmpty()) null else all.filter { it.lowercase().contains(q) }.flatMap { ancestors(it) + it }.toSet()
        val out = mutableListOf<Row>()
        if (q.isEmpty() || "wiki root".contains(q)) out += Row("", 0, false, true)
        fun level(dir: String, depth: Int) {
            all.filter { parentOf(it) == dir && (shown == null || it in shown) }.forEach { f ->
                val kids = all.any { parentOf(it) == f && (shown == null || it in shown) }
                val open = shown != null || f in expanded
                out += Row(f, depth, kids, open)
                if (open) level(f, depth + 1)
            }
        }
        level("", 1)
        return out
    }
}

/**
 * Wiki folder picker sheet: tree, filter, New folder here, refused targets greyed with the reason.
 * [onPick] gets the folder ("" = wiki root).
 */
@Composable
fun FolderPickerSheet(
    ui: NotesUi,
    title: String,
    mode: FolderPick.Mode,
    source: String,
    tree: TreeResponse? = null,
    hidden: List<String> = emptyList(),
    current: String = if (source.isEmpty()) "" else FolderPick.parentOf(source),
    noRoot: Boolean = false,
    confirm: String = "Move here",
    onDismiss: () -> Unit,
    onPick: (String) -> Unit,
) {
    var loaded by remember { mutableStateOf(tree) }
    var error by remember { mutableStateOf<String?>(null) }
    val made = remember { mutableStateListOf<String>() }
    val expanded = remember { mutableStateListOf<String>().apply { addAll(FolderPick.ancestors(current)); if (mode == FolderPick.Mode.FOLDER) addAll(FolderPick.ancestors(source)) } }
    var filter by remember { mutableStateOf("") }
    var sel by remember { mutableStateOf(current) }
    var adding by remember { mutableStateOf<String?>(null) }
    var newName by remember { mutableStateOf("") }
    LaunchedEffect(Unit) {
        if (loaded == null) attempt { ui.api.tree() }.onSuccess { loaded = it }.onFailure { error = "Couldn't load the folders. ${it.userText()}" }
    }
    val rules = FolderRules.of(loaded)
    val folders = (FolderPick.folders(loaded?.items.orEmpty()) + made).distinct().sortedWith(String.CASE_INSENSITIVE_ORDER)
    fun refusal(t: String) = if (noRoot && t.isEmpty()) FolderPick.Refusal("root", "Pick a folder") else FolderPick.refusal(t, mode, source, rules, folders)
    val selRefusal = refusal(sel)
    val canAdd = selRefusal == null || selRefusal.code == "here" || selRefusal.code == "root"

    OutisSheet(onDismiss = onDismiss, title = title, closeButton = true, scrollable = false) {
        SearchField(filter, { filter = it }, Modifier.padding(horizontal = Space.gutter), placeholder = "Filter folders")
        when {
            loaded == null && error != null -> ErrorState(error!!, onRetry = { error = null; ui.scope.launch { attempt { ui.api.tree() }.onSuccess { loaded = it } } })
            loaded == null -> LoadingState()
            else -> {
                val rows = FolderPick.rows(folders, hidden, expanded.toSet(), filter)
                LazyColumn(Modifier.fillMaxWidth().heightIn(max = Dimens.row * 12), contentPadding = PaddingValues(vertical = Space.sm)) {
                    items(rows, key = { "f:" + it.path }) { r ->
                        val why = refusal(r.path)
                        ListRow(
                            if (r.path.isEmpty()) "Wiki root" else r.path.substringAfterLast('/'),
                            modifier = Modifier.padding(start = Space.md * r.depth),
                            subtitle = why?.text,
                            subtitleLines = 1,
                            icon = NotesIcons.Folder,
                            meta = if (source.isNotEmpty() && r.path.equals(current, true)) "current" else null,
                            selected = sel.equals(r.path, true),
                            enabled = why == null || why.code == "here" || why.code == "root",
                            onClick = { sel = r.path; if (r.hasKids && r.path !in expanded) expanded += r.path },
                            trailing = if (r.hasKids && filter.isBlank()) {
                                {
                                    OutisIconButton(if (r.open) OutisIcons.ChevronDown else OutisIcons.ChevronRight, if (r.open) "Collapse" else "Expand",
                                        onClick = { if (r.open) expanded.remove(r.path) else expanded += r.path }, size = Dimens.controlSmall)
                                }
                            } else null,
                        )
                    }
                }
            }
        }
        if (adding != null) {
            Row(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs), verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                OutisTextField(newName, { newName = it }, label = "New folder in ${adding!!.ifEmpty { "the wiki root" }}", modifier = Modifier.weight(1f))
                PrimaryButton("Make", {
                    val parent = adding ?: ""
                    val path = listOf(parent, newName.trim().trim('/')).filter { it.isNotEmpty() }.joinToString("/")
                    ui.scope.launch {
                        attempt { ui.api.makeFolder(path) }.onSuccess { p ->
                            made += (FolderPick.ancestors(p) + p).filter { it !in made }
                            expanded += FolderPick.ancestors(p).filter { it !in expanded }
                            filter = ""; adding = null; newName = ""; sel = p
                        }.onFailure { ui.toast(it.userText()) }
                    }
                }, enabled = newName.isNotBlank(), small = true)
            }
        }
        Text(selRefusal?.text ?: "Into ${if (sel.isEmpty()) "the wiki root" else "$sel/"}", style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.xs))
        Row(Modifier.fillMaxWidth().padding(horizontal = Space.gutter), horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalAlignment = Alignment.CenterVertically) {
            GhostButton("New folder here", { adding = sel; newName = "" }, icon = NotesIcons.FolderNew, small = true, enabled = canAdd && adding == null && loaded != null)
            Spacer(Modifier.weight(1f))
            PrimaryButton(confirm, { onPick(sel) }, enabled = selRefusal == null && loaded != null, small = true)
        }
    }
}
