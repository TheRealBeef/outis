package dev.outis.app.feature.projects

import dev.outis.app.core.network.restoreTrash
import dev.outis.app.core.network.TrashRef
import dev.outis.app.core.network.s
import dev.outis.app.core.network.o
import dev.outis.app.core.network.json
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import io.ktor.client.statement.bodyAsText
import io.ktor.http.HttpMethod
import io.ktor.http.encodeURLPathPart
import kotlinx.serialization.KSerializer
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** Project P (src/projects/store.py:513 `to_dict`). status: active | archived | trashed. */
@Serializable
data class Project(
    val id: String,
    val name: String = "",
    val status: String = "active",
    @SerialName("created_at") val createdAt: String? = null,
    @SerialName("last_activity") val lastActivity: String? = null,
    @SerialName("archived_at") val archivedAt: String? = null,
    @SerialName("trashed_at") val trashedAt: String? = null,
    @SerialName("delete_days") val deleteDays: Int = 30,
    @SerialName("delete_days_override") val deleteDaysOverride: Int? = null,
    @SerialName("delete_on") val deleteOn: String? = null,
    val expiring: Boolean = false,
    @SerialName("chat_ids") val chatIds: List<String> = emptyList(),
    @SerialName("file_count") val fileCount: Int = 0,
    /** "" | wiki_structure | wiki_review (Review tab). */
    val kind: String = "",
    val stage: String = "active",
    @SerialName("board_status") val boardStatus: String = "active",
    val spot: String = "",
    val category: String = "",
    @SerialName("one_off") val oneOff: Boolean = false,
    val nav: CardNav = CardNav(),
    val chats: List<ProjectChat> = emptyList(),
    val files: List<ProjectFile> = emptyList(),
    val main: MainDoc? = null,
    val state: ProjectState? = null,
    val progress: ProjectProgress? = null,
    val waiting: ProjectWaiting? = null,
    val target: String = "",
    val picture: ProjectPicture? = null,
    val priority: String = "none",
    @SerialName("code_summary") val code: CardCode? = null,
) {
    /** The same project as a Board card. */
    fun card() = BoardProject(id, name, status, lastActivity, progress, waiting, priority, target, picture, code, stage = stage, boardStatus = boardStatus,
        category = category, spot = spot, nav = nav, oneOff = oneOff)

    val isActive: Boolean get() = status == "active"
}

/** Chat C (src/projects/store.py:470 `_chat_dict`). */
@Serializable
data class ProjectChat(
    val id: String,
    val name: String = "Untitled chat",
    @SerialName("last_message_at") val lastMessageAt: String? = null,
    @SerialName("message_count") val messageCount: Int = 0,
    val archived: Boolean = false,
    val trashed: Boolean = false,
)

/** File F (src/projects/store.py:398). kind: image | pdf | office | text | other; main = PROJECT.md (workspace notes). */
@Serializable
data class ProjectFile(
    val path: String,
    val name: String = "",
    val size: Long? = null,
    val modified: String? = null,
    val kind: String = "other",
    val main: Boolean = false,
)

/** PROJECT.md, workspace notes only (src/projects/store.py `read_main`). */
@Serializable
data class MainDoc(
    val content: String = "",
    val hash: String? = null,
    val updated: String? = null,
)

/** The project page's `## Goals` / `## Rules` / `## Related` + newest Log entries (src/vault/library.py `project_state`). */
@Serializable
data class ProjectState(
    val path: String = "",
    val page: String = "",
    val spot: String = "",
    val category: String = "",
    val goals: String = "",
    val rules: String = "",
    val related: String = "",
    val log: String = "",
    @SerialName("log_path") val logPath: String = "",
    val hash: String? = null,
    val updated: String? = null,
    /** One-off: goals and Log are on the project, no wiki page. */
    val local: Boolean = false,
)

@Serializable
data class RecapResult(val state: ProjectState? = null, val added: Int = 0)

@Serializable
data class LifecycleSettings(
    @SerialName("delete_days") val deleteDays: Int = 30,
    @SerialName("warn_days") val warnDays: Int = 5,
)

@Serializable
data class ProjectList(val projects: List<Project> = emptyList(), val settings: LifecycleSettings = LifecycleSettings())

@Serializable
data class ChatsResp(val chats: List<ProjectChat> = emptyList())

@Serializable
data class FilesResp(val files: List<ProjectFile> = emptyList())

/** `{trashed, undo:{source, id}}` from deletes; undo = `POST /api/trash/{source}/{id}/restore`. */
@Serializable
data class Trashed(val trashed: Boolean = false, val undo: TrashRef? = null)

/** `/api/projects` (src/projects/routes.py). Project ids match `^pj-[0-9a-f]{12}$`. */
class ProjectsApi(private val api: OutisApi) {

    /** Each segment URL-encoded, `/` kept (static/js/projects/index.js:113 `_enc`). */
    fun encPath(path: String): String = path.split('/').filter { it.isNotEmpty() }.joinToString("/") { it.encodeURLPathPart() }

    /** `GET /api/projects?status=` (src/projects/routes.py:76). */
    suspend fun list(status: String): ProjectList = api.get("/api/projects", mapOf("status" to status)).decode(ProjectList.serializer())

    /** `GET /api/projects/{pid}` -> P + chats, files, main (src/projects/routes.py:97). */
    suspend fun get(pid: String): Project = api.get("/api/projects/$pid").decode(Project.serializer())

    /** `GET /{pid}/glance`: tasks, next step, weekly bars and newest photos of the Overview top. */
    suspend fun glance(pid: String): ProjectGlance = api.get("/api/projects/$pid/glance").decode(ProjectGlance.serializer())

    /** `PATCH /api/projects/{pid}` `{name?, delete_days?}`; null days = use the setting (src/projects/routes.py). */
    /** One-off -> normal project (wiki folder made, goals and Log move there). */
    suspend fun keep(pid: String) { api.patchJson("/api/projects/$pid", buildJsonObject { put("one_off", false) }) }

    suspend fun update(pid: String, name: String?, deleteDays: Int?, setDays: Boolean): Project {
        val body = buildJsonObject {
            if (name != null) put("name", name)
            if (setDays) {
                if (deleteDays == null) put("delete_days", JsonNull) else put("delete_days", deleteDays)
            }
        }
        return api.patchJson("/api/projects/$pid", body).decode(Project.serializer())
    }

    /** `POST /{pid}/archive`: its files are kept first (sorted like the delete; 409 with the reason when a push,
     * copy or zip fails, the project stays active). */
    suspend fun archive(pid: String): Project = api.postJson("/api/projects/$pid/archive").decode(Project.serializer())

    /** `POST /{pid}/restore` archived -> active (src/projects/routes.py:112). */
    suspend fun restore(pid: String): Project = api.postJson("/api/projects/$pid/restore").decode(Project.serializer())

    /** `DELETE /{pid}` -> Trash (src/projects/routes.py:116). */
    suspend fun delete(pid: String): Trashed = api.delete("/api/projects/$pid").decode(Trashed.serializer())

    /** Undo a delete: `POST /api/trash/{source}/{id}/restore` (src/data/routes/trash.py:66). */
    suspend fun untrash(undo: TrashRef) = api.restoreTrash(undo)

    /** `POST /{pid}/chats {session_id}` (src/projects/routes.py:125). */
    suspend fun addChat(pid: String, sessionId: String): List<ProjectChat> =
        api.postJson("/api/projects/$pid/chats", buildJsonObject { put("session_id", sessionId) }).decode(ChatsResp.serializer()).chats

    /** `DELETE /{pid}/chats/{sid}`: the chat stays, only leaves the project (src/projects/routes.py:133). */
    suspend fun removeChat(pid: String, sessionId: String): List<ProjectChat> =
        api.delete("/api/projects/$pid/chats/${sessionId.encodeURLPathPart()}").decode(ChatsResp.serializer()).chats

    /** Path + params for the raw bytes, `GET /{pid}/files/{path}[?download=1]` (src/projects/routes.py:179). */
    fun filePath(pid: String, path: String) = "/api/projects/$pid/files/${encPath(path)}"

    /** Text of a file, as the web editor reads it (`?download=1`, projects/index.js:1162). */
    suspend fun readText(pid: String, path: String): String = api.get(filePath(pid, path), mapOf("download" to 1)).bodyAsText()

    /** `PUT /{pid}/files/{path}` `{content}` (src/projects/routes.py:202); no conflict check server-side. */
    suspend fun writeText(pid: String, path: String, content: String): ProjectFile =
        api.send(HttpMethod.Put, filePath(pid, path), buildJsonObject { put("content", content) }).decode(ProjectFile.serializer())

    /** `POST /{pid}/files/rename {path, to}` (src/projects/routes.py:169). */
    suspend fun rename(pid: String, path: String, to: String): ProjectFile =
        api.postJson("/api/projects/$pid/files/rename", buildJsonObject { put("path", path); put("to", to) }).decode(ProjectFile.serializer())

    /** `DELETE /{pid}/files/{path}` -> Trash (src/projects/routes.py:221). */
    suspend fun deleteFile(pid: String, path: String): Trashed = api.delete(filePath(pid, path)).decode(Trashed.serializer())

    /** `POST /{pid}/files/to-wiki {path}` -> `{page:{id, path}}` (src/projects/routes.py:174). */
    suspend fun toWiki(pid: String, path: String): String? {
        return api.postJson("/api/projects/$pid/files/to-wiki", buildJsonObject { put("path", path) }).json().o("page").s("path")
    }

    /** Upload path: multipart `files` (repeated) + `folder` (src/projects/routes.py:144). */
    fun uploadPath(pid: String) = "/api/projects/$pid/files"

    /** `GET /{pid}/main` (src/projects/routes.py:226). */
    suspend fun main(pid: String): MainDoc = api.get("/api/projects/$pid/main").decode(MainDoc.serializer())

    /** `PUT /{pid}/main {content, base_hash}`; 409 when someone saved in between (src/projects/routes.py:230). */
    suspend fun saveMain(pid: String, content: String, baseHash: String?): MainDoc =
        api.putJson("/api/projects/$pid/main", buildJsonObject {
            put("content", content)
            if (baseHash != null) put("base_hash", baseHash)
        }).decode(MainDoc.serializer())

    /** `GET /{pid}/state`: Goals of the project page + newest Log entries (src/projects/routes.py `get_state`). */
    suspend fun state(pid: String): ProjectState = api.get("/api/projects/$pid/state").decode(ProjectState.serializer())

    /** `PUT /{pid}/state {goals, base_hash}`: the Goals edit (history goes to the Log); 409 = changed. */
    suspend fun saveState(pid: String, goals: String, baseHash: String?): ProjectState =
        api.putJson("/api/projects/$pid/state", buildJsonObject {
            put("goals", goals)
            if (baseHash != null) put("base_hash", baseHash)
        }).decode(ProjectState.serializer())

    /** `POST /{pid}/recap {}` -> `{state, added}`: Update now (src/projects/routes.py:250-287, projects/index.js:996-1009). */
    suspend fun recap(pid: String): RecapResult =
        api.postJson("/api/projects/$pid/recap", buildJsonObject { }).decode(RecapResult.serializer())

}

/** Lifecycle line shown on cards and in the detail. */
object ProjectLifecycle {
    fun describe(p: Project): String = when (p.status) {
        "active" -> "Active"
        "archived" -> buildString {
            append("Archived")
            p.archivedAt?.let { append(" ").append(day(it)) }
            append(". Read-only. ")
            if (p.deleteOn != null) append("Moves to Trash on ${day(p.deleteOn)} (${p.deleteDays} days after archiving)") else append("Never deleted automatically")
            if (p.expiring) append(" - soon")
        }
        "trashed" -> "In Trash"
        else -> p.status
    }

    fun day(iso: String): String = dev.outis.app.core.ui.DateText.isoDate(iso)

    /** [RelTime] of [iso]; "" when unknown. */
    fun ago(iso: String?, nowMs: Long = System.currentTimeMillis()): String =
        dev.outis.app.core.ui.RelTime.of(iso, java.time.Instant.ofEpochMilli(nowMs))

    /** "Added 2 entries to the Log" / "Nothing new to add" (projects/index.js `_recapNow`). */
    fun recapMessage(added: Int): String = if (added > 0) "Added $added entr${if (added == 1) "y" else "ies"} to the Log" else "Nothing new to add"
}
