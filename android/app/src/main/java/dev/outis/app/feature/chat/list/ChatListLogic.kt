package dev.outis.app.feature.chat.list

import dev.outis.app.core.ui.DateText
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull
import java.time.OffsetDateTime

/**
 * One chat-list row, read loosely from a `GET /api/sessions` item (src/chat/routes/sessions.py:352-494)
 * so fields the server adds later (`running`, `waiting`, `persona`, `project_*`, `unread`) are picked
 * up when present and ignored when not.
 */
data class ChatRow(
    val id: String,
    val name: String,
    val model: String? = null,
    val folder: String? = null,
    val tags: List<String> = emptyList(),
    val pinned: Boolean = false,
    val createdAt: String? = null,
    val updatedAt: String? = null,
    val lastMessageAt: String? = null,
    val mode: String? = null,
    val persona: String? = null,
    val projectId: String? = null,
    /** Page review chat: the wiki page it is bound to (`page_review.path`); lives under the page. */
    val reviewPage: String? = null,
    val messageCount: Int = 0,
    val automationChat: Boolean = false,
    val running: Boolean = false,
    val waiting: Boolean = false,
    val unread: Boolean = false,
    /** The chat turn's status record words (`status {state, reason, label}`); null from an older server. */
    val status: dev.outis.app.feature.status.StatusBrief? = null,
) {
    /** Badge words: the server's label while the turn runs or waits for you, else null. */
    val statusBadge: String?
        get() = status?.takeIf { it.isLive() }?.text() ?: when {
            running -> dev.outis.app.core.network.AppSpecs.current.status.label("running")
            waiting -> dev.outis.app.core.network.AppSpecs.current.status.label("waiting_you")
            else -> null
        }

    /** The time a row shows and sorts by (the server falls back the same way). */
    val activityAt: String? get() = lastMessageAt ?: updatedAt ?: createdAt

    companion object {
        fun from(o: JsonObject): ChatRow? {
            val id = o.s("id") ?: return null
            return ChatRow(
                id = id,
                name = o.s("name")?.ifBlank { null } ?: "Untitled",
                model = o.s("model"),
                folder = o.s("folder")?.ifBlank { null },
                tags = (o["tags"] as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull?.ifBlank { null } }.orEmpty(),
                pinned = o.b("is_important"),
                createdAt = o.s("created_at"),
                updatedAt = o.s("updated_at"),
                lastMessageAt = o.s("last_message_at"),
                mode = o.s("mode"),
                persona = o.s("persona") ?: o.s("persona_id"),
                projectId = o.s("project_id"),
                reviewPage = (o["page_review"] as? JsonObject)?.s("path"),
                messageCount = (o["message_count"] as? JsonPrimitive)?.intOrNull ?: 0,
                automationChat = o.b("automation_chat"),
                running = o.b("running"),
                waiting = when (val w = o["waiting"]) {
                    is JsonPrimitive -> w.booleanOrNull ?: !w.contentOrNull.isNullOrBlank()
                    else -> false
                },
                unread = o.b("unread"),
                status = dev.outis.app.feature.status.StatusBrief.from(o["status"] as? JsonObject),
            )
        }
    }
}

internal fun JsonObject.s(key: String): String? = (this[key] as? JsonPrimitive)?.contentOrNull
internal fun JsonObject.b(key: String): Boolean = (this[key] as? JsonPrimitive)?.let { it.booleanOrNull ?: (it.contentOrNull == "1") } ?: false

fun parseChatRows(el: JsonElement): List<ChatRow> =
    (el as? JsonArray)?.mapNotNull { (it as? JsonObject)?.let(ChatRow::from) }.orEmpty()

/**
 * Sort modes of the chat list, the web's (static/index.html:1069-1071, static/js/chat/sessions.js:1597-1618):
 * `active` by last activity, `newest` by creation, `group` by folder (last activity inside a folder).
 * Favorites (`is_important`) always form a block on top. The web keeps the choice in localStorage;
 * the app keeps it in DataStore.
 */
enum class ChatSort(val key: String, val label: String) {
    ACTIVE("active", "Last active"),
    NEWEST("newest", "Newest first"),
    FOLDER("group", "By folder");

    companion object {
        fun of(key: String?): ChatSort = entries.firstOrNull { it.key == key } ?: ACTIVE
    }
}

/** A folder heading and its chats; [name] null = chats without a folder. */
data class ChatGroup(val name: String?, val rows: List<ChatRow>)

object ChatListLogic {
    /** A live `session` event on [row]: running / waiting and the turn's record words (none from an older server). */
    fun applySession(row: ChatRow, running: Boolean, waiting: Boolean, status: dev.outis.app.feature.status.StatusBrief?): ChatRow =
        row.copy(running = running, waiting = waiting, status = status)

    private fun epoch(iso: String?): Long =
        dev.outis.app.core.ui.RelTime.millis(iso) ?: 0L

    /** Rows with an unread finished turn (server `unread`), the chat on screen excepted. */
    fun unreadIds(rows: List<ChatRow>, openId: String?): Set<String> =
        rows.asSequence().filter { it.unread && !it.running && it.id != openId }.map { it.id }.toSet()

    fun sort(rows: List<ChatRow>, sort: ChatSort): List<ChatRow> {
        val inner: Comparator<ChatRow> = when (sort) {
            ChatSort.ACTIVE, ChatSort.FOLDER -> compareByDescending<ChatRow> { epoch(it.activityAt) }
            ChatSort.NEWEST -> compareByDescending { epoch(it.createdAt) }
        }
        return rows.sortedWith(compareByDescending<ChatRow> { it.pinned }.then(inner).thenBy { it.id })
    }

    /** Rows with every tag in [tags] (empty = all). */
    fun filterTags(rows: List<ChatRow>, tags: Set<String>): List<ChatRow> =
        if (tags.isEmpty()) rows else rows.filter { r -> tags.all { t -> r.tags.any { it.equals(t, ignoreCase = true) } } }

    fun allTags(rows: List<ChatRow>): List<String> =
        rows.flatMap { it.tags }.distinctBy { it.lowercase() }.sortedWith(String.CASE_INSENSITIVE_ORDER)

    /**
     * Folder groups. Known folders come first in [folderOrder] (server prefs), then any other folder a
     * chat names, alphabetically; chats without a folder, last. Empty known folders are kept so a user
     * can see (and move chats into) them. Rows keep their sort order inside a group.
     */
    fun group(rows: List<ChatRow>, folderOrder: List<String>): List<ChatGroup> {
        val byFolder = rows.groupBy { it.folder }
        val extra = byFolder.keys.filterNotNull().filter { it !in folderOrder }.sortedWith(String.CASE_INSENSITIVE_ORDER)
        val named = (folderOrder.distinct() + extra).filter { it != dev.outis.app.core.network.SyncPrefShapes.AUTOMATIONS_FOLDER }.map { ChatGroup(it, byFolder[it].orEmpty()) }
        val loose = byFolder[null].orEmpty()
        return named + (if (loose.isNotEmpty()) listOf(ChatGroup(null, loose)) else emptyList())
    }

    /** An automation's own chat (web chat/chatNav.js `isAutomationChat`). */
    fun isAutomationChat(r: ChatRow): Boolean = r.automationChat || r.folder == dev.outis.app.core.network.SyncPrefShapes.AUTOMATIONS_FOLDER

    /**
     * `/chats switch name` (static/js/chat/slashCommands.js `_resolveSession`): an exact name (any case), then an id
     * prefix, then the first name that contains it.
     */
    fun findByName(rows: List<ChatRow>, q: String): ChatRow? {
        val n = q.trim()
        if (n.isEmpty()) return null
        return rows.firstOrNull { it.name.equals(n, ignoreCase = true) }
            ?: rows.firstOrNull { it.id.startsWith(n) }
            ?: rows.firstOrNull { it.name.contains(n, ignoreCase = true) }
    }

    /** Chats list: a project's chats live under the project, a page review chat under its page, an automation's
     *  under Automations (web chat/chatNav.js `plainChats`). */
    fun plainChats(rows: List<ChatRow>, projectChatIds: Set<String>): List<ChatRow> =
        rows.filter { it.projectId.isNullOrBlank() && it.id !in projectChatIds && it.reviewPage.isNullOrBlank() && !isAutomationChat(it) }

    /** One run of the list under a heading: "Favourites" or a date bucket. */
    data class Section(val label: String, val rows: List<ChatRow>)

    /**
     * Favorites first, then date buckets in list order (static/js/chat/sessions.js:1426-1525
     * `_dateBucketLabel`, `_appendSessionItemsWithDateHeaders`): Today, Yesterday, the weekday for the last
     * week, the day for this month, then "N days ago", "6 months ago", "N years ago". [byCreated]: the
     * Newest-first sort buckets by creation.
     */
    fun sections(rows: List<ChatRow>, byCreated: Boolean, today: java.time.LocalDate = java.time.LocalDate.now(), zone: java.time.ZoneId = java.time.ZoneId.systemDefault()): List<Section> {
        val out = mutableListOf<Section>()
        val fav = rows.filter { it.pinned }
        if (fav.isNotEmpty()) out += Section("Favourites", fav)
        var cur: String? = null
        var acc = mutableListOf<ChatRow>()
        for (r in rows.filterNot { it.pinned }) {
            val label = dateBucket(if (byCreated) r.createdAt else r.activityAt, today, zone)
            if (label != cur) {
                if (cur != null) out += Section(cur, acc)
                cur = label
                acc = mutableListOf()
            }
            acc += r
        }
        if (cur != null) out += Section(cur, acc)
        return out
    }

    fun dateBucket(iso: String?, today: java.time.LocalDate, zone: java.time.ZoneId): String {
        val d = dev.outis.app.core.ui.RelTime.parse(iso)?.atZone(zone)?.toLocalDate() ?: return "Older"
        val diff = java.time.temporal.ChronoUnit.DAYS.between(d, today)
        return when {
            diff <= 0L -> "Today"
            diff == 1L -> "Yesterday"
            diff < 7 -> DateText.weekday(d)
            diff >= 365 -> (diff / 365).let { y -> "$y ${if (y == 1L) "year" else "years"} ago" }
            diff >= 180 -> "6 months ago"
            diff >= 30 -> "${(diff / 30) * 30} days ago"
            else -> DateText.shortDate(d, today)
        }
    }

    /**
     * Library > Chats rows (documents/library.js:2494-2511 `_renderChatsGrid`): name, model or `#tag` matches the query,
     * the folder chip filters (null = all), then Recent / Oldest (by `updated_at`), Most messages or A-Z.
     */
    fun manageRows(rows: List<ChatRow>, m: ManageState): List<ChatRow> {
        val q = m.query.trim().lowercase()
        val tq = q.trimStart('#')
        var out = rows.filter { r ->
            q.isEmpty() || r.name.lowercase().contains(q) || r.model.orEmpty().lowercase().contains(q) || (tq.isNotEmpty() && r.tags.any { it.lowercase().contains(tq) })
        }
        if (m.folder != null) out = out.filter { (it.folder ?: "") == m.folder }
        return when (m.sort) {
            "oldest" -> out.sortedBy { it.updatedAt.orEmpty() }
            "most-messages" -> out.sortedByDescending { it.messageCount }
            "alpha" -> out.sortedWith(compareBy(String.CASE_INSENSITIVE_ORDER) { it.name })
            else -> out.sortedByDescending { it.updatedAt.orEmpty() }
        }
    }

    /** Every folder name: from prefs, then the ones chats carry. */
    fun folders(rows: List<ChatRow>, folderOrder: List<String>): List<String> =
        (folderOrder + rows.mapNotNull { it.folder }.sortedWith(String.CASE_INSENSITIVE_ORDER)).distinct()
}


/** One row of a project's Chats tab (chat ids): lead first, its workers beneath, other chats, finished workers folded. */
sealed interface RoleEntry {
    data class Lead(val id: String, val status: String) : RoleEntry
    data class Worker(val id: String, val w: LeadWorkerRow) : RoleEntry
    data class Done(val count: Int, val open: Boolean) : RoleEntry
    data class Member(val id: String) : RoleEntry
}

/** Role order of a project's chats. */
object ProjectRoles {
    private val FINISHED = setOf("done", "stopped", "failed")

    /** [ids] already sorted; [showDone] = the "N done" fold is open. */
    fun order(ids: List<String>, lead: ProjectLeadRow?, showDone: Boolean): List<RoleEntry> {
        if (lead == null) return ids.map { RoleEntry.Member(it) }
        val out = mutableListOf<RoleEntry>()
        val leads = lead.leads.distinctBy { it.sessionId }
        leads.forEach { l -> if (l.sessionId in ids) out += RoleEntry.Lead(l.sessionId, l.status) }
        val leadIds = leads.map { it.sessionId }.toSet()
        val active = lead.leads.filter { it.status == "active" }.map { it.runId }.toSet()
        val workers = lead.workers.filter { it.sessionId in ids && it.sessionId !in leadIds }.distinctBy { it.sessionId }
        val (live, done) = workers.partition { it.status !in FINISHED && (it.runId.isBlank() || it.runId in active) }
        live.forEach { out += RoleEntry.Worker(it.sessionId, it) }
        if (done.isNotEmpty()) {
            out += RoleEntry.Done(done.size, showDone)
            if (showDone) done.forEach { out += RoleEntry.Worker(it.sessionId, it) }
        }
        val taken = leadIds + workers.map { it.sessionId }
        ids.filter { it !in taken }.forEach { out += RoleEntry.Member(it) }
        return out
    }
}
