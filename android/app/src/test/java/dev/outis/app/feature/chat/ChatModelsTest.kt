package dev.outis.app.feature.chat

import dev.outis.app.core.network.OutisJson
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class ChatModelsTest {

    @Test fun splitHistoryShowsThinkingPerRoundAndForPersonasToo() {
        val json = """
        {"history":[
          {"role":"assistant","content":"done","metadata":{"_db_id":"a1","thinking_split":true,"thinking":"one\n\ntwo",
            "round_texts":["checking",""],"round_thinking":["one","two"],
            "tool_events":[{"round":1,"tool":"bash","command":"ls","exit_code":0}]}},
          {"role":"assistant","content":"Hi","metadata":{"_db_id":"a2","character_name":"Ada","thinking":"pondering"}}
        ],"total":2}
        """
        val items = HistoryMapper.mapRows(HistoryChunk.parse(OutisJson.parseToJsonElement(json) as kotlinx.serialization.json.JsonObject).rows)
        val a = (items[0] as ChatItem.Assistant).blocks
        assertEquals(Block.Thinking("one", null), a[0])
        assertEquals(Block.Text("done"), a[1])
        assertTrue(a[2] is Block.Tool)
        assertEquals(Block.Thinking("two", null), a[3])
        assertEquals(4, a.size)
        assertEquals(listOf(Block.Thinking("pondering", null), Block.Text("Hi")), (items[1] as ChatItem.Assistant).blocks)
    }
}
