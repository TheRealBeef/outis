package dev.outis.app.feature.notes

import dev.outis.app.core.network.OutisJson
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.JsonObject
import org.junit.Assert.assertEquals
import org.junit.Test

/** Tree deltas, as editor.js `_applyTreeDelta` / tests/vault/test_vault_hot_paths.py `_apply`. */
class TreeDeltaTest {
    private fun page(p: String, tags: List<String> = emptyList()) = TreeItem("page", p, tags = tags)
    private fun folder(p: String) = TreeItem("folder", p)
    private fun obj(s: String) = OutisJson.parseToJsonElement(s) as JsonObject
    @Test fun deltaWithoutBaseRefetchesFull() = runBlocking {
        val asked = mutableListOf<Long?>()
        val replies = ArrayDeque(listOf(
            """{"version":2,"changed":[],"removed":[]}""",
            """{"version":2,"items":[{"type":"page","path":"x.md"}]}""",
        ))
        val sync = TreeSync { since -> asked += since; obj(replies.removeFirst()) }
        assertEquals(listOf("x.md"), sync.load().items.map { it.path })
        assertEquals(listOf<Long?>(null, null), asked)
    }
}
