package dev.outis.app.feature.trash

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
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** One deleted item, `src/data/trash.py:289` `_item`. [source] is the source key ("documents", "chats", ...). */
@Serializable
data class TrashItem(
    val source: String,
    @SerialName("source_label") val sourceLabel: String? = null,
    val id: String,
    val title: String = "Untitled",
    val detail: String = "",
    @SerialName("deleted_at") val deletedAt: String? = null,
)

/** A source of the shared Trash (`src/data/routes/trash.py:39`), in the server's order. */
@Serializable
data class TrashSource(val key: String, val label: String = "")

/** `GET /api/trash` (src/data/routes/trash.py:34-40): newest first; [keepDays] 0 = kept until emptied. */
@Serializable
data class TrashList(
    val items: List<TrashItem> = emptyList(),
    @SerialName("keep_days") val keepDays: Int = 0,
    val sources: List<TrashSource> = emptyList(),
)

/** `POST /api/trash/{source}/{id}/restore` answer (src/data/trash.py:347). */
@Serializable
data class RestoreResult(val restored: Boolean = true, val replaced: TrashRef? = null)

/** The recorded Housekeeping run of an Empty (src/data/routes/trash.py:49-55; src/data/housekeeping_runs.py:331). */
@Serializable
data class EmptyRun(val result: String? = null)

/** `POST /api/trash/empty` answer (src/data/routes/trash.py:42-57). */
@Serializable
data class EmptyResult(val purged: Int = 0, val run: EmptyRun? = null)

/** The one Trash across every area (src/data/routes/trash.py; web static/js/data/trash.js). */
class TrashApi(internal val api: OutisApi) {
    private fun url(source: String, id: String) = "/api/trash/${source.encodeURLPathPart()}/${id.encodeURLPathPart()}"

    /** `GET /api/trash` (src/data/routes/trash.py:34). */
    suspend fun list(): TrashList = api.get("/api/trash").decode(TrashList.serializer())

    /** `POST /api/trash/{source}/{id}`: move one item to the Trash (src/data/routes/trash.py:59). */
    suspend fun moveToTrash(source: String, id: String) { api.postJson(url(source, id)) }

    /** `POST /api/trash/{source}/{id}/restore` (src/data/routes/trash.py:67). */
    suspend fun restore(source: String, id: String): RestoreResult =
        api.postJson("${url(source, id)}/restore").decode(RestoreResult.serializer())

    /** `DELETE /api/trash/{source}/{id}`: delete for good (src/data/routes/trash.py:75). */
    suspend fun purge(source: String, id: String) { api.delete(url(source, id)) }

    /** `POST /api/trash/empty[?source=]` (src/data/routes/trash.py:42); null = every source. */
    suspend fun empty(source: String?): EmptyResult = emptyWithRun(source).first

    /** [empty] plus the recorded run's full view for the after-action sheet (data/trash.js:366 `showHousekeepingResult`). */
    suspend fun emptyWithRun(source: String?): Pair<EmptyResult, HkRun?> {
        val res = api.send(HttpMethod.Post, "/api/trash/empty", params = mapOf("source" to source?.takeIf { it.isNotBlank() }))
        val o = res.json()
        return OutisJson.decodeFromJsonElement(EmptyResult.serializer(), o) to o["run"]?.let { HkParse.run(it) }
    }
}
