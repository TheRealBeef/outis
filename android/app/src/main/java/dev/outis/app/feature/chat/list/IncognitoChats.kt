package dev.outis.app.feature.chat.list

import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/**
 * "Nobody" (incognito) chats of this process. The web keeps their ids in sessionStorage
 * (`ody-incognito-sessions`, static/js/chat/sessions.js:52, 2843-2845): never saved, never in the list,
 * every send carries `incognito=true` (static/js/chat/index.js:2848-2850), and `/api/sessions` gets
 * `active_incognito_id` so the live one is not purged (src/chat/routes/sessions.py:355-390).
 */
object IncognitoChats {
    /** The server hides chats by this name (src/chat/routes/sessions.py:321-328). */
    const val NAME = "Nobody"

    private val ids = MutableStateFlow<Set<String>>(emptySet())
    val all: StateFlow<Set<String>> = ids.asStateFlow()

    @Volatile var current: String? = null
        private set

    fun add(id: String) {
        ids.value = ids.value + id
        current = id
    }

    fun remove(id: String) {
        ids.value = ids.value - id
        if (current == id) current = null
    }

    fun contains(id: String?): Boolean = id != null && id in ids.value
}

/**
 * The chat the Chats tab shows (null = a new chat), kept while other screens are open, so a workspace
 * "Ask the agent: In this chat" or an upload's "Add to chat" knows which chat that is (the web's `_currentSid()`).
 */
object OpenChat {
    val id = MutableStateFlow<String?>(null)
    /** That chat's model as (endpoint id, model) from the composer; the shell's Model settings opens its page. */
    val model = MutableStateFlow<Pair<String, String>?>(null)
}

/** Asks the chat list to reload now (a chat made off screen: Send later as a new chat), not at the next poll. */
object ChatListRefresh {
    val requests = MutableSharedFlow<Unit>(extraBufferCapacity = 1)
}
