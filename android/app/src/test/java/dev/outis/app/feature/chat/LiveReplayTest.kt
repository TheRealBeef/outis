package dev.outis.app.feature.chat

import dev.outis.app.core.network.SeqEvent
import dev.outis.app.core.network.SseParser
import dev.outis.app.core.network.StreamEvent
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** Replaying a long run: batched publishes end in the same state as one publish per event. */
@OptIn(ExperimentalCoroutinesApi::class)
class LiveReplayTest {

    /** A long agent run: rounds of thinking, text, tool calls, retracts and final answers. */
    private fun events(n: Int): List<StreamEvent> {
        val lines = (0 until n).map { i ->
            when (i % 25) {
                0 -> """{"type":"agent_step","round":${i / 25}}"""
                1, 2, 3 -> """{"delta":"th$i ","thinking":true}"""
                15 -> """{"type":"tool_start","tool":"bash","command":"c$i"}"""
                16 -> """{"type":"tool_output","tool":"bash","command":"c$i","output":"o$i","exit_code":${i % 2}}"""
                17 -> """{"type":"turn_status","state":"working","label":"L$i"}"""
                24 -> if (i % 100 == 24) """{"type":"final_response","content":"F$i"}""" else """{"type":"retract_round_text","text":"x$i"}"""
                else -> """{"delta":"t$i "}"""
            }
        }
        val msgs = SseParser.parseAll(lines.joinToString("") { "data: $it\n\n" })
        return msgs.map(StreamEvent::decode).also { assertEquals(n, it.size) }
    }

    private fun base() = ChatState(sessionId = "s")

    private fun oneByOne(evs: List<StreamEvent>): ChatState {
        val t = LiveTurn()
        var s = base()
        evs.forEach { if (t.apply(it)) s = s.withLive(t, 0) }
        return s
    }

    @Test fun batchedReplayEqualsOneByOne() = runTest {
        val evs = events(5_000)
        val expected = oneByOne(evs)
        assertTrue(expected.live.size > 100)

        val t = LiveTurn()
        var s = base()
        var publishes = 0
        val cursor = RunCursor()
        val frame = FrameBatch(this) { publishes++; s = s.withLive(t, 0) }
        val src = flow {
            emit(SeqEvent(StreamEvent.Started("run-1")))
            evs.forEachIndexed { i, ev ->
                if (i % 10 == 0) delay(1)
                emit(SeqEvent(ev, "${i + 1}"))
            }
        }
        collectStream(src, cursor, StandardTestDispatcher(testScheduler)) { ev ->
            if (ev is StreamEvent.Started) cursor.started(ev.runId) else if (t.apply(ev)) frame.mark()
        }
        frame.flush()

        assertEquals(expected, s)
        assertEquals("5000", cursor.lastSeq)
        assertTrue("publishes $publishes", publishes in 2..(5_000 / 10))
    }
}
