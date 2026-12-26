package dev.outis.app.feature.library

import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.TrashRef
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.restoreTrash
import io.ktor.http.encodeURLPathPart
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import java.time.Instant
import kotlin.math.ceil

/** One archived item, `GET /api/archive` (src/data/archived.py `list_items`). */
@Serializable
data class ArchiveItem(
    val kind: String = "",
    val id: String = "",
    val title: String = "",
    val detail: String = "",
    @SerialName("archived_at") val archivedAt: String? = null,
    /** Projects: when the archived project goes to the Trash. */
    @SerialName("expires_at") val expiresAt: String? = null,
    val href: String = "",
)

/** A kind chip: server key, label and count (after search, before the kind filter). */
@Serializable
data class ArchiveKind(val key: String = "", val label: String = "", val count: Int = 0)

@Serializable
data class ArchiveList(
    val items: List<ArchiveItem> = emptyList(),
    val kinds: List<ArchiveKind> = emptyList(),
    val total: Int = 0,
)

@Serializable
data class ArchiveTrashed(val trashed: Boolean = false, val undo: TrashRef? = null)

/**
 * The one archive list (src/data/routes/archive.py; web data/archive.js): every archived kind the
 * server registers (chats, projects, research, notes, entities, memories). Restore / Undo / Move to Trash per item.
 */
class ArchiveApi(private val api: OutisApi) {
    private fun path(kind: String, id: String, action: String) =
        "/api/archive/${kind.encodeURLPathPart()}/${id.encodeURLPathPart()}/$action"

    /** `GET /api/archive?kind=&q=`; newest archived first. */
    suspend fun list(kind: String? = null, query: String? = null): ArchiveList =
        api.get("/api/archive", mapOf(
            "kind" to kind?.takeIf { it.isNotBlank() }, "q" to query?.trim()?.takeIf { it.isNotEmpty() },
        )).decode(ArchiveList.serializer())

    /** `POST /api/archive/{kind}/{id}/restore`; brings the item's parked work back too. */
    suspend fun restore(kind: String, id: String) { api.postJson(path(kind, id, "restore")) }

    /** `POST /api/archive/{kind}/{id}/archive`: Undo of Restore. */
    suspend fun archive(kind: String, id: String) { api.postJson(path(kind, id, "archive")) }

    /** `POST /api/archive/{kind}/{id}/trash` -> the Trash ref Undo restores. */
    suspend fun trash(kind: String, id: String): TrashRef? =
        api.postJson(path(kind, id, "trash")).decode(ArchiveTrashed.serializer()).undo?.takeIf { it.valid }

    suspend fun undoTrash(ref: TrashRef) = api.restoreTrash(ref)
}

/** Where an archived item opens: a chat, or a feature with its arg. */
sealed interface ArchiveTarget {
    data class Chat(val id: String) : ArchiveTarget
    data class Feature(val key: String, val arg: String?) : ArchiveTarget
}

/** Archive rows, chips and openers, pure for tests. */
object ArchiveLogic {
    /** Kinds as served, in server order; counts from the loaded rows when [query] narrows them. */
    fun chips(list: ArchiveList, query: String): List<ArchiveKind> {
        val q = query.trim()
        if (q.isEmpty()) return list.kinds
        val rows = visible(list.items, null, q)
        return list.kinds.map { k -> k.copy(count = rows.count { it.kind == k.key }) }
    }

    /** Same match as the server's `q`: title + detail, case-insensitive. [kind] null = all. */
    fun visible(items: List<ArchiveItem>, kind: String?, query: String): List<ArchiveItem> {
        val q = query.trim().lowercase()
        return items.filter { i -> (kind == null || i.kind == kind) && (q.isEmpty() || "${i.title} ${i.detail}".lowercase().contains(q)) }
    }

    /** "3 messages · 2 days ago · to Trash in 12 days". */
    fun meta(i: ArchiveItem, whenText: (String?) -> String, now: Instant = Instant.now()): String =
        listOf(i.detail, whenText(i.archivedAt), expiryText(i.expiresAt, now)).filter { it.isNotBlank() }.joinToString(" · ")

    fun expiryText(iso: String?, now: Instant = Instant.now()): String {
        val t = dev.outis.app.core.ui.RelTime.parse(iso) ?: return ""
        val days = ceil((t.toEpochMilli() - now.toEpochMilli()) / 86_400_000.0).toLong()
        return if (days <= 0) "to Trash soon" else "to Trash in $days day${if (days == 1L) "" else "s"}"
    }

    fun target(i: ArchiveItem): ArchiveTarget = when (i.kind) {
        "chats" -> ArchiveTarget.Chat(i.id)
        "projects" -> ArchiveTarget.Feature("projects", i.id)
        "research" -> ArchiveTarget.Feature("research", "run:${i.id}")
        "entities" -> ArchiveTarget.Feature("entities", i.id)
        "memories" -> ArchiveTarget.Feature("memory", i.id)
        else -> ArchiveTarget.Feature("library", "archive")
    }

    /** Singular noun for snackbars ("Chat moved to Trash"). */
    fun noun(kind: String): String = when (kind) {
        "chats" -> "Chat"; "projects" -> "Project"; "research" -> "Research report"
        "entities" -> "Entity"; "memories" -> "Memory"; else -> "Item"
    }

    /** `library` arg `archive:<kind>` -> kind; plain `archive` -> null. */
    fun kindArg(arg: String?): String? = arg?.takeIf { it.startsWith("archive:") }?.substringAfter(':')?.trim()?.ifEmpty { null }
}
