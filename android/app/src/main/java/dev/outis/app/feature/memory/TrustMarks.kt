package dev.outis.app.feature.memory

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.parsed
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import io.ktor.client.statement.bodyAsText
import kotlinx.serialization.Serializable
import kotlinx.serialization.SerialName
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/**
 * The "outside content" marker the web puts on untrusted rows (static/js/trust/review.js:1409-1462,
 * decorateUntrusted / _inplaceLine): `GET /api/trust/keys` lists `store:id` keys of untrusted items
 * with the text fingerprint each was drawn with (src/trust/routes/trust.py:144-151).
 */
@Serializable
data class TrustKeys(val keys: List<String> = emptyList(), val fps: Map<String, String> = emptyMap()) {
    fun isUntrusted(store: String, id: String): Boolean = "$store:$id" in keys
    fun fp(store: String, id: String): String = fps["$store:$id"].orEmpty()
}

@Serializable
data class TrustMark(@SerialName("mark_id") val markId: String = "", val store: String = "", val id: String = "")

@Serializable
data class TrustMarkResult(val marked: List<TrustMark> = emptyList())

fun parseTrustKeys(text: String): TrustKeys = OutisJson.decodeFromString(TrustKeys.serializer(), text)

object TrustCalls {
    /** `GET /api/trust/keys` (src/trust/routes/trust.py:144-151). Empty on failure, like the web (trust/review.js:1416). */
    suspend fun keys(api: OutisApi): TrustKeys =
        attempt { api.get("/api/trust/keys").parsed { parseTrustKeys(it) } }.getOrDefault(TrustKeys())

    /**
     * `POST /api/trust/mark` `{items:[{store,id,fp}]}` (src/trust/routes/trust.py:275-290); the server compares the
     * fingerprint, so a rewritten text fails. Returns the mark ids for Undo.
     */
    suspend fun mark(api: OutisApi, store: String, id: String, fp: String): List<String> =
        api.postJson("/api/trust/mark", markBody(store, id, fp)).decode(TrustMarkResult.serializer())
            .marked.map { it.markId }.filter { it.isNotBlank() }

    /** `POST /api/trust/undo` `{mark_ids}` (src/trust/routes/trust.py:292-307). */
    suspend fun undo(api: OutisApi, markIds: List<String>) {
        api.postJson("/api/trust/undo", buildJsonObject { put("mark_ids", buildJsonArray { markIds.forEach { add(kotlinx.serialization.json.JsonPrimitive(it)) } }) })
    }
}

/** "outside content · Review · Mark trusted", the web's in-place line (trust/review.js:1446-1452). */
@Composable
fun OutsideContentLine(onReview: () -> Unit, onMarkTrusted: () -> Unit, modifier: Modifier = Modifier) {
    Row(modifier, verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
        Badge("outside content", tone = BadgeTone.Warn)
        LinkButton("Review", onReview)
        LinkButton("Mark trusted", onMarkTrusted)
    }
}
