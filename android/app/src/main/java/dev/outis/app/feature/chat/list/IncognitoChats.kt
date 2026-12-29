package dev.outis.app.feature.chat.list

import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/**
 * "Nobody" (incognito) chats of this process. The web keeps their ids in sessionStorage
 * (`ody-incognito-sessions`, static/js/chat/sessions.js:52, 2843-2845): never saved, never in the list,
 * created with `incognito=true` (the server then stores nothing of them), every send carries it too, and
 * `/api/sessions` gets `active_incognito_id`.
 */
object IncognitoChats {
    /** Their title; it decides nothing. */
    const val NAME = "Nobody"

    private val ids = MutableStateFlow<Set<String>>(emptySet())
    val all: StateFlow<Set<String>> = ids.asStateFlow()

    @Volatile var current: String? = null
        private set

    fun add(id: String) {
        ids.value = ids.value + id
        current = id
    }

    /** The chat was left; its id stays private here, so nothing typed in it is ever saved. */
    fun left(id: String) { if (current == id) current = null }

    /** Listed chats the server marks private (renamed ones stay in the list). */
    fun mark(listed: Collection<String>) { if (!ids.value.containsAll(listed)) ids.value = ids.value + listed }

    /** Private: no draft, recent message or queue entry keeps its text. */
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

/**
 * (chat, message) that did not reach the server ("" = no chat was made): the composer puts the text back. Each message
 * goes with an id the server remembers; the same text sent again keeps its id, so one that did arrive is never taken twice.
 */
object RefusedSends {
    val events = MutableSharedFlow<Pair<String, String>>(extraBufferCapacity = 4)
    private val unsent = java.util.concurrent.ConcurrentHashMap<String, Pair<String, String>>()

    fun idFor(chat: String, message: String): String =
        unsent[chat]?.takeIf { it.first == message }?.second ?: java.util.UUID.randomUUID().toString()

    fun keep(chat: String, message: String, id: String) { unsent[chat] = message to id }
    fun arrived(chat: String) { unsent.remove(chat) }
}

/** Asks the chat list to reload now (a chat made off screen: Send later as a new chat), not at the next poll. */
object ChatListRefresh {
    val requests = MutableSharedFlow<Unit>(extraBufferCapacity = 1)
}
