package dev.outis.app.feature.chat.composer

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.update

/**
 * Reference chips other screens hand to the composer (the web's `contextRefs.addRef` from the workspace's
 * "Ask the agent" and an upload's "Add to chat", workspace/files.js:176 `addChip`). Each waits until the
 * composer of its chat ([Pending.sessionId], null = the new chat) takes it.
 */
object ComposerRefs {
    data class Pending(val sessionId: String?, val ref: Ref)

    val pending = MutableStateFlow<List<Pending>>(emptyList())

    fun post(sessionId: String?, ref: Ref) = pending.update { it + Pending(sessionId, ref) }

    /** Takes the refs meant for [sessionId]. */
    fun take(sessionId: String?): List<Ref> {
        var out: List<Ref> = emptyList()
        pending.update { all -> out = all.filter { it.sessionId == sessionId }.map { it.ref }; all.filterNot { it.sessionId == sessionId } }
        return out
    }
}
