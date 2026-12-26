package dev.outis.app.feature.notes

import dev.outis.app.core.ui.attempt
import android.content.Context

/**
 * What `FeatureContext.arg` opens on the Wiki tab (feature key `notes`):
 * - a vault path, relative to the vault root, e.g. `Plans/Trip plan abcd1234.md` or
 *   `Inbox/Kotlin.md` (anything with a `/` or ending in `.md`; the `.md` may be left off, a
 *   leading `/` and a trailing `#Heading` are dropped) -> the page view;
 * - `edit:<page path>` -> the page editor (a chat plan's Edit);
 * - `daily` or `daily:YYYY-MM-DD` -> that day's daily note (`/daily`, Wiki.kt `openDaily`);
 * - `graph` or `graph:<page path>` -> the wiki's link graph (WikiGraph.kt), focused on that page;
 * - `open-items` or `open-items:<project id>` -> the open items view (OpenItems.kt);
 * - otherwise a vault page id -> the page view.
 */
sealed interface NotesTarget {
    data class PagePath(val path: String, val edit: Boolean = false) : NotesTarget
    data class PageId(val id: String) : NotesTarget
    data class Daily(val day: java.time.LocalDate) : NotesTarget
    data class GraphOf(val focus: String?) : NotesTarget
    /** Open items (`open-items` or `open-items:<project id>`). */
    data class OpenItemsOf(val project: String) : NotesTarget

    companion object {
        private const val EDIT = "edit:"

        /** The arg that opens [path] in the page editor. */
        fun editArg(path: String): String = EDIT + path

        fun parse(arg: String?): NotesTarget? {
            val a = arg?.trim().orEmpty()
            if (a.isEmpty()) return null
            if (a.equals("daily", true) || a.startsWith("daily:", true)) {
                val d = a.substringAfter(':', "").trim()
                return Daily(if (d.isEmpty()) java.time.LocalDate.now() else attempt { java.time.LocalDate.parse(d) }.getOrNull() ?: java.time.LocalDate.now())
            }
            if (a.equals("graph", true) || a.startsWith("graph:", true)) return GraphOf(a.substringAfter(':', "").trim().ifEmpty { null })
            if (a.equals("open-items", true) || a.startsWith("open-items:", true)) return OpenItemsOf(a.substringAfter(':', "").trim())
            if (a.startsWith(EDIT)) return (parse(a.removePrefix(EDIT)) as? PagePath)?.copy(edit = true)
            if ('/' in a || a.lowercase().endsWith(".md")) {
                var p = a.trimStart('/')
                if ('#' in p) p = p.substringBefore('#')
                if (!p.lowercase().endsWith(".md")) p += ".md"
                return PagePath(p)
            }
            return PageId(a)
        }
    }
}

/** Per-device view prefs (not shared): the wiki's "Internal folders" switch (web: localStorage `outis-wiki-show-internal`). */
class NotesPrefs(context: Context) {
    private val sp = context.applicationContext.getSharedPreferences("outis_notes", Context.MODE_PRIVATE)
    var showInternal: Boolean
        get() = sp.getBoolean(SHOW_INTERNAL_KEY, false)
        set(v) { sp.edit().putBoolean(SHOW_INTERNAL_KEY, v).apply() }

    /** The page view's property card open / folded, remembered across pages (vault/propertyCard.js chevron). */
    var propsOpen: Boolean
        get() = sp.getBoolean("props_open", false)
        set(v) { sp.edit().putBoolean("props_open", v).apply() }

    /** The page view's local graph depth 0-3 (web localStorage `outis-vault-graph-depth`, vault/editor.js:1362). */
    var graphDepth: Int
        get() = sp.getInt("graph_depth", 0)
        set(v) { sp.edit().putInt("graph_depth", v).apply() }

    /** Open items: "question" / "task" as last picked, "" = never picked. */
    var openItemsKind: String
        get() = sp.getString("open_items_kind", "").orEmpty()
        set(v) { sp.edit().putString("open_items_kind", v).apply() }

    companion object {
        const val SHOW_INTERNAL_KEY = "outis-wiki-show-internal"
    }
}

/** Wiki files in the tree (any non-page file; an image's `.visual.json` spec stays hidden, it goes with its
 * image). Picked, renamed, moved and trashed like pages (web vault/editor.js file rows, vault/fileTrash.js). */
object WikiFiles {
    private const val SPEC_SUFFIX = ".visual.json"
    private const val USED_SHOWN = 8
    private const val PAGES_SHOWN = 4

    fun isFile(it: TreeItem): Boolean = it.type == "file" && !it.path.endsWith(SPEC_SUFFIX)

    fun pages(picked: Collection<String>): List<String> = picked.filter { it.endsWith(".md", ignoreCase = true) }

    fun files(picked: Collection<String>): List<String> = picked.filterNot { it.endsWith(".md", ignoreCase = true) }

    /** File name without its extension (the rename field; the extension stays). */
    fun stem(path: String): String = path.substringAfterLast('/').let { n -> n.lastIndexOf('.').let { if (it > 0) n.substring(0, it) else n } }

    fun ext(path: String): String = path.substringAfterLast('/').let { n -> n.lastIndexOf('.').let { if (it > 0) n.substring(it) else "" } }

    /** The delete confirm text: pages using the files, one line each ("" = no page uses them). */
    fun usageText(usage: Map<String, List<FileUser>>, paths: List<String>): String {
        val used = paths.filter { usage[it].orEmpty().isNotEmpty() }
        if (used.isEmpty()) return ""
        val lead = if (paths.size == 1) "Wiki pages embed or link this file." else "Wiki pages embed or link ${used.size} of these files."
        val lines = used.take(USED_SHOWN).map { p ->
            val pages = usage[p].orEmpty().map { it.title.ifBlank { it.path.substringAfterLast('/').removeSuffix(".md") } }
            val more = if (pages.size > PAGES_SHOWN) " and ${pages.size - PAGES_SHOWN} more" else ""
            "• ${p.substringAfterLast('/')}: used on ${pages.take(PAGES_SHOWN).joinToString(", ")}$more"
        } + listOfNotNull(if (used.size > USED_SHOWN) "and ${used.size - USED_SHOWN} more files" else null)
        return "$lead Those pages show a missing file until it is restored from the Trash.\n\n" + lines.joinToString("\n")
    }
}

/** Tree filtering the web's way (vault/libraryWiki.js hiddenFolders): internal top folders hidden unless shown. */
object WikiTree {
    fun isInternal(path: String, internal: Collection<String>): Boolean {
        val top = path.trim('/').substringBefore('/').lowercase()
        return top.isNotEmpty() && internal.any { it.lowercase() == top }
    }

    fun visible(items: List<TreeItem>, internal: Collection<String>, showInternal: Boolean): List<TreeItem> =
        if (showInternal) items else items.filter { !(isInternal(it.path, internal) && (it.type == "folder" || '/' in it.path)) }

    /** New pages with no area (VAULT_INBOX_FOLDER); filed nightly. */
    const val INBOX = "Inbox"

    /** Pages in Inbox/ (nested too): the "N to file" label. */
    fun toFile(items: List<TreeItem>): Int = items.count { it.type == "page" && it.path.startsWith("$INBOX/") }

    /** Direct children of [folder] ("" = root): folders first (Inbox/ leading at the root), then maps of contents, then pages, by name. */
    fun children(items: List<TreeItem>, folder: String): List<TreeItem> =
        items.filter { it.parent == folder && (it.type != "file" || WikiFiles.isFile(it)) }
            .sortedWith(compareBy<TreeItem>({ rank(it) }, { it.path != INBOX }, { !it.moc }, { it.name.lowercase() }))

    private fun rank(it: TreeItem) = when (it.type) { "folder" -> 0; "page" -> 1; else -> 2 }

    /** `[[Target|Label]]` / `[[Name]]` -> its label (summary lines). */
    private val LINK_RE = Regex("\\[\\[(?:[^\\]|\n]+\\|)?([^\\]\n]+)\\]\\]")
    fun plainLinks(text: String): String = LINK_RE.replace(text) { it.groupValues[1] }
}

/**
 * The wiki tree's Select mode (web vault/libraryWiki.js select: Tag…, Move…): pages only (folders open, read-only
 * pages are skipped), picked by path; the Bulk sheet runs on the picked paths.
 */
object WikiSelect {
    fun selectable(it: TreeItem): Boolean = (it.type == "page" && !it.readOnly) || WikiFiles.isFile(it)

    fun toggle(picked: Set<String>, item: TreeItem): Set<String> =
        if (!selectable(item)) picked else if (item.path in picked) picked - item.path else picked + item.path

    /** "All" over the shown rows: every selectable one, or none when all are already picked. */
    fun toggleAll(picked: Set<String>, shown: List<TreeItem>): Set<String> {
        val ids = shown.filter(::selectable).map { it.path }.toSet()
        return if (ids.isNotEmpty() && picked.containsAll(ids)) picked - ids else picked + ids
    }

    fun allPicked(picked: Set<String>, shown: List<TreeItem>): Boolean {
        val ids = shown.filter(::selectable).map { it.path }
        return ids.isNotEmpty() && picked.containsAll(ids)
    }

    /** Picked paths still in the tree (a page moved or removed by another writer drops out). */
    fun prune(picked: Set<String>, items: List<TreeItem>): Set<String> {
        if (picked.isEmpty()) return picked
        val live = items.asSequence().filter(::selectable).map { it.path }.toHashSet()
        return picked.filterTo(LinkedHashSet()) { it in live }
    }
}
