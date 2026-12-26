package dev.outis.app.feature.workspace

/**
 * Workspace-relative paths, normalised the way the server checks them
 * (src/workspace/path_policy.py:35 `clean_rel_path`): `/`-separated, `\` becomes `/`,
 * leading / trailing `/` dropped, empty parts collapsed. Refused (null): absolute drive
 * prefixes, `.` / `..`, dot-parts (hidden), control characters, parts with leading or trailing
 * spaces. `""` is the root.
 */
object WorkspacePath {
    /** Top-level folders of the default workspace (src/constants.py CHATS_WORKSPACE_FOLDER, PROJECTS_WORKSPACE_FOLDER, SHARED_WORKSPACE_FOLDER). */
    val ROOTS = listOf("Chats", "Projects", "Shared")

    fun normalize(raw: String): String? {
        val s = raw.replace('\\', '/')
        if (Regex("^[A-Za-z]:").containsMatchIn(s)) return null
        val parts = s.split('/').filter { it.isNotEmpty() }
        for (p in parts) {
            if (p == "." || p == "..") return null
            if (p.startsWith('.')) return null
            if (p != p.trim()) return null
            if (p.any { it.code < 0x20 || it.code == 0x7f }) return null
        }
        return parts.joinToString("/")
    }

    /** A single new name for rename / new folder: one valid part, no separators. */
    fun validName(name: String): Boolean =
        name.isNotEmpty() && '/' !in name && '\\' !in name && normalize(name) == name

    fun join(dir: String, name: String): String? {
        if (!validName(name)) return null
        val d = normalize(dir) ?: return null
        return if (d.isEmpty()) name else "$d/$name"
    }

    fun parent(path: String): String {
        val n = normalize(path) ?: return ""
        return n.substringBeforeLast('/', "")
    }

    fun name(path: String): String = path.trimEnd('/').substringAfterLast('/')

    /** Breadcrumbs: ("", "Workspace"), ("Chats", "Chats"), ("Chats/A", "A"), ... */
    fun crumbs(path: String): List<Pair<String, String>> {
        val n = normalize(path) ?: ""
        val out = mutableListOf("" to "Workspace")
        var acc = ""
        if (n.isNotEmpty()) for (p in n.split('/')) {
            acc = if (acc.isEmpty()) p else "$acc/$p"
            out += acc to p
        }
        return out
    }

    /** True when [path] is [dir] itself or inside it (a folder cannot move into itself). */
    fun isWithin(path: String, dir: String): Boolean {
        val p = normalize(path) ?: return false
        val d = normalize(dir) ?: return false
        return d.isEmpty() || p == d || p.startsWith("$d/")
    }

    /**
     * Folders offered by Move for [paths] (one or many): the top ("") and every folder, minus the folder they
     * are all in already and any folder inside one of them (a folder cannot move into itself).
     */
    fun moveTargets(folders: List<String>, paths: List<String>): List<String> {
        val parents = paths.map(::parent).toSet()
        return (listOf("") + folders).distinct().filter { f ->
            !(parents.size == 1 && f in parents) && paths.none { p -> f.isNotEmpty() && (f == p || isWithin(f, p)) }
        }
    }
}

/** The web file browser's client sort and find filters (workspace/files.js `sortEntries`, `FIND_KINDS`, `FIND_DAYS`). */
object WorkspaceSort {
    val KEYS = listOf("name" to "Name", "size" to "Size", "modified" to "Modified", "kind" to "Kind")
    val FIND_KINDS = listOf("" to "Any kind", "folder" to "Folders", "image" to "Images", "pdf" to "PDFs", "text" to "Text and code", "office" to "Documents", "other" to "Other")
    val FIND_DAYS: List<Pair<Int?, String>> = listOf(null to "Any time", 1 to "Last day", 7 to "Last 7 days", 30 to "Last 30 days", 365 to "Last year")

    /** Folders first, then [key] (name | size | modified | kind, ties by name); [desc] flips the order within each group. */
    fun sort(entries: List<WsEntry>, key: String, desc: Boolean): List<WsEntry> {
        val byName = compareBy<WsEntry, String>(String.CASE_INSENSITIVE_ORDER) { it.name }
        val primary: Comparator<WsEntry> = when (key) {
            "size" -> compareBy { it.size ?: -1L }
            "modified" -> compareBy { it.modified.orEmpty() }
            "kind" -> compareBy { it.kind }
            else -> Comparator { _, _ -> 0 }
        }
        val within = (primary then byName).let { if (desc) it.reversed() else it }
        return entries.sortedWith(compareBy<WsEntry> { if (it.isFolder) 0 else 1 } then within)
    }
}
