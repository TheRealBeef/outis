package dev.outis.app.feature.chat

import dev.outis.app.core.network.SeqEvent
import dev.outis.app.core.network.StreamEvent
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** Parsing off Main must not let the resume cursor run ahead of the events actually applied. */
class StreamResumeOrderTest {
    private val total = 300

    /** A server run: Started, then seq 1..total after [after]; [produced] counts what the reader parsed. */
    private fun run(after: Int, produced: IntArray) = flow {
        emit(SeqEvent(StreamEvent.Started("run-1")))
        for (i in after + 1..total) {
            produced[0] = i
            emit(SeqEvent(StreamEvent.Delta("t$i", thinking = false, resetsTurn = false), "$i"))
        }
    }

    @Test fun cancelWithBufferedEventsThenResumeAfterSkipsNothing() = runBlocking {
        val cursor = RunCursor()
        val applied = mutableListOf<Int>()
        fun apply(ev: StreamEvent) {
            when (ev) {
                is StreamEvent.Started -> cursor.started(ev.runId)
                is StreamEvent.Delta -> applied += ev.text.removePrefix("t").toInt()
                else -> Unit
            }
        }
        val produced = IntArray(1)
        val first = launch {
            collectStream(run(0, produced), cursor, Dispatchers.Default) { ev ->
                apply(ev)
                if (applied.size == 50) {
                    while (produced[0] <= 50) Thread.sleep(1)
                    coroutineContext[kotlinx.coroutines.Job]!!.cancel()
                }
            }
        }
        first.join()
        assertTrue("reader parsed past the applied events", produced[0] > 50)
        assertEquals("50", cursor.lastSeq)
        val (after, runId) = cursor.resumeParams(resumeAfter = true)
        assertEquals("run-1", runId)
        collectStream(run(after!!.toInt(), IntArray(1)), cursor, Dispatchers.Default, ::apply)
        assertEquals((1..total).toList(), applied)
        assertEquals("$total", cursor.lastSeq)
    }
}
