package dev.outis.app.feature.projects

import dev.outis.app.core.network.OutisJson
import org.junit.Assert.assertEquals
import org.junit.Test

class PurgeSortTest {
    private val body = """{"items":[
        {"path":"app","dir":true,"group":"code","why":"git repository","unclear":false,"repo":true,"chosen":false,"size":2048,"files":12},
        {"path":"photos","dir":true,"group":"knowledge","why":"photos","unclear":false,"repo":false,"chosen":true,"size":10,"files":3},
        {"path":"blob.bin","dir":false,"group":"other","why":"","unclear":true,"repo":false,"chosen":false,"size":0,"files":1}],
        "groups":[{"key":"knowledge","label":"Keep in its wiki folder"},{"key":"code","label":"Push to the forge"},
        {"key":"other","label":"Zip into the archive"},{"key":"rebuildable","label":"Remove"}],
        "wiki":"Projects/Robot arm/Files","archive":"Shared/Archive","forge":false}"""
    private val view = OutisJson.decodeFromString(PurgeSortView.serializer(), body)

    @Test fun userPicksWinOverAgentHints() {
        val hinted = view.copy(items = listOf(view.items[2].copy(group = "knowledge", suggested = true)))
        val merged = PurgeSortText.merge(view, hinted)
        assertEquals("knowledge", merged.items[2].group)
        assertEquals("code", merged.items[0].group)
        assertEquals(mapOf("app" to "other", "photos" to "knowledge", "blob.bin" to "knowledge"),
            PurgeSortText.plan(merged, mapOf("app" to "other")))
    }

    @Test fun removeChatsSkipsTheLiveLead() {
        val run = LeadRun(id = "r1", sessionId = "lead", status = "active", workers = listOf(
            LeadWorker(id = "w1", status = "running", sessionId = "w1s"), LeadWorker(id = "w2", status = "done", sessionId = "w2s")))
        val busy = RemoveChatsLogic.busy(run)
        assertEquals(setOf("lead", "w1s"), busy)
        assertEquals(listOf("w2s", "c1"), RemoveChatsLogic.removable(listOf("lead", "w1s", "w2s", "c1"), busy))
        assertEquals(emptySet<String>(), RemoveChatsLogic.busy(run.copy(status = "done")))
        assertEquals("2 chats moved to Trash, 1 not moved (favourites stay)", RemoveChatsLogic.done(3, 2, 1, "Arm"))
        assertEquals("1 chat left Arm", RemoveChatsLogic.done(1, 0, 0, "Arm"))
    }
}
