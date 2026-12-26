package dev.outis.app.feature.chat.drawer

import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.serialization.json.JsonObject
import java.util.concurrent.ConcurrentHashMap

/** Last `/api/plans` and `/api/lookout` body per chat, shared by the drawer tabs and the chat header (plan chip,
 * Lookout badge), so an open tab and the chat poll do not fetch the same thing twice. */
object HeaderFeed {
    const val PLANS = "plans"
    const val LOOKOUT = "lookout"
    /** `/api/autonomy/chat` of the chat poll; the Goal tab shows it (written by the chat VM only). */
    const val AUTONOMY = "autonomy"

    /** A body this young counts as fresh for the chat poll. */
    const val FRESH_MS = 10_000L

    data class Update(val kind: String, val sid: String, val body: JsonObject)

    private class Entry(val at: Long, val body: JsonObject)
    private val last = ConcurrentHashMap<String, Entry>()
    private val _updates = MutableSharedFlow<Update>(extraBufferCapacity = 16)
    val updates: SharedFlow<Update> = _updates

    fun put(kind: String, sid: String, body: JsonObject, nowMs: Long) {
        last["$kind:$sid"] = Entry(nowMs, body)
        _updates.tryEmit(Update(kind, sid, body))
    }

    fun fresh(kind: String, sid: String, nowMs: Long, maxAgeMs: Long = FRESH_MS): JsonObject? =
        last["$kind:$sid"]?.takeIf { nowMs - it.at in 0..maxAgeMs }?.body

    fun clear() = last.clear()
}
