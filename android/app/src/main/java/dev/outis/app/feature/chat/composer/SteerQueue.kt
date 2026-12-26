package dev.outis.app.feature.chat.composer

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull

/**
 * One queued steer message, `public()` in src/chat/steer.py:189-195:
 * `{id, text, created_at, status: "queued"|"taken", back?, round?}`.
 */
data class SteerItem(val id: String, val text: String, val status: String = "queued", val back: Boolean = false) {
    val editable: Boolean get() = status == "queued"

    companion object {
        fun from(el: JsonElement?): SteerItem? {
            val o = el as? JsonObject ?: return null
            val id = (o["id"] as? JsonPrimitive)?.contentOrNull ?: return null
            return SteerItem(
                id = id,
                text = (o["text"] as? JsonPrimitive)?.contentOrNull.orEmpty(),
                status = (o["status"] as? JsonPrimitive)?.contentOrNull ?: "queued",
                back = (o["back"] as? JsonPrimitive)?.booleanOrNull ?: false,
            )
        }

        fun list(el: JsonElement?): List<SteerItem> = ((el as? JsonObject)?.get("items") as? JsonArray)?.mapNotNull(::from).orEmpty()
    }
}

/**
 * The composer's view of the server queue (`/api/chat/queue/{sid}`, src/chat/routes/steer.py).
 * The server is the truth: every change replaces [items] with what it answered.
 */
data class SteerQueueState(val items: List<SteerItem> = emptyList()) {
    /** Chips shown above the field: everything still waiting (taken ones have reached the agent). */
    val chips: List<SteerItem> get() = items.filter { it.status == "queued" }

    fun added(item: SteerItem): SteerQueueState = copy(items = items.filterNot { it.id == item.id } + item)
    fun edited(item: SteerItem): SteerQueueState = copy(items = items.map { if (it.id == item.id) item else it })
    fun removed(id: String): SteerQueueState = copy(items = items.filterNot { it.id == id })
    fun replaced(list: List<SteerItem>): SteerQueueState = copy(items = list)

    /**
     * What the turn's end does with what is still queued (static/js/chat/index.js:1838-1871, `_drainQueuedAgentRequests`):
     * - any `back` item (a Stop's text): claim all and put it back in the composer, nothing sent;
     * - a card waits for an answer: leave the queue alone (the chips stay);
     * - otherwise claim and send them as the next message.
     */
    fun drainAction(cardPending: Boolean): DrainAction = when {
        items.none { it.status == "queued" } -> DrainAction.NOTHING
        items.any { it.status == "queued" && it.back } -> DrainAction.TO_COMPOSER
        cardPending -> DrainAction.HOLD
        else -> DrainAction.SEND
    }

    companion object {
        /** Claimed texts for the next message: oldest first, a blank line between (chat/index.js:1870). */
        fun sendText(claimed: List<SteerItem>): String? = claimed.map { it.text.trim() }.filter { it.isNotEmpty() }
            .takeIf { it.isNotEmpty() }?.joinToString("\n\n")

        /**
         * Turn-end drain of [claimed]: [trySend] gets the joined text; the items it could not send (a turn already
         * running) come back to go into the chat's queue again, so a claimed message is never dropped (web queue.js `_sendClaimed`).
         */
        fun drainSend(claimed: List<SteerItem>, trySend: (String) -> Boolean): List<SteerItem> {
            val text = sendText(claimed) ?: return emptyList()
            return if (trySend(text)) emptyList() else claimed.filter { it.text.isNotBlank() }
        }

        /** Claimed texts going back to the composer, before what is typed (chat/index.js:1736-1739). */
        fun intoComposer(claimed: List<SteerItem>, typed: String): String {
            val joined = claimed.map { it.text.trim() }.filter { it.isNotEmpty() }.joinToString("\n")
            val t = typed.trim()
            return when {
                joined.isEmpty() -> typed
                t.isEmpty() -> joined
                else -> "$joined\n$t"
            }
        }
    }
}

enum class DrainAction { NOTHING, TO_COMPOSER, HOLD, SEND }
