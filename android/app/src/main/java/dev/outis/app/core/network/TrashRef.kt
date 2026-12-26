package dev.outis.app.core.network

import io.ktor.http.encodeURLPathPart
import kotlinx.serialization.Serializable

/**
 * `{source, id}` of one Trash entry: the `undo` of every delete and a restore's `replaced`
 * (src/data/routes/trash.py). Restore = `POST /api/trash/{source}/{id}/restore`.
 */
@Serializable
data class TrashRef(val source: String = "", val id: String = "") {
    val valid: Boolean get() = source.isNotBlank() && id.isNotBlank()
    val restorePath: String get() = "/api/trash/${source.encodeURLPathPart()}/${id.encodeURLPathPart()}/restore"
}

/** Restores [ref] from the Trash (no-op for an empty ref). */
suspend fun OutisApi.restoreTrash(ref: TrashRef) {
    if (ref.valid) postJson(ref.restorePath)
}
