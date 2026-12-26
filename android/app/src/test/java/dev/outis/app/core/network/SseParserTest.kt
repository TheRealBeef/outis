package dev.outis.app.core.network

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class SseParserTest {

    private fun events(body: String) = SseParser.parseAll(body).map(StreamEvent::decode)

    @Test fun commentsHeartbeatsAndCrlf() {
        val msgs = SseParser.parseAll(": heartbeat 1\r\n\r\ndata: {\"delta\":\"a\"}\r\n\r\n")
        assertEquals(1, msgs.size)
        assertEquals("message", msgs[0].event)
    }

    @Test fun unterminatedFinalEventIsDispatched() {
        assertEquals(listOf(StreamEvent.Done), events("data: [DONE]"))
    }

    @Test fun terminalFailure() {
        val ev = events("data: {\"type\":\"agent_terminal\",\"data\":{\"failed\":true,\"failure\":{\"status\":500,\"message\":\"model down\"}}}\n\n").single()
        ev as StreamEvent.Terminal
        assertTrue(ev.failed)
        assertEquals("model down", ev.message)
    }
}
