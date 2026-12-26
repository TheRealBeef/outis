package dev.outis.app.core.data.cache

import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ListOutboxBackend : OutboxBackend {
    val rows = mutableListOf<OutboxEntry>()
    private var next = 1L
    override suspend fun pending() = rows.filter { it.state == OutboxEntry.STATE_PENDING }.sortedBy { it.id }
    override suspend fun insert(entry: OutboxEntry): Long { val e = entry.copy(id = next++); rows += e; return e.id }
    override suspend fun update(entry: OutboxEntry) { rows.replaceAll { if (it.id == entry.id) entry else it } }
    override suspend fun delete(id: Long) { rows.removeAll { it.id == id } }
}

class OutboxTest {
    private val backend = ListOutboxBackend()
    private val outbox = Outbox(backend) { 42L }

    private suspend fun add(path: String, label: String = path) = outbox.enqueue("task.create", "POST", path, "{}", label)

    @Test fun chatSendsAreNeverQueued() = runTest {
        for (p in listOf("/api/chat_stream", "/api/chat/stop/s", "/api/CHAT_stream?x=1", "/api/auth/device/login")) {
            assertFalse(Outbox.isReplaySafe("POST", p))
            val r = runCatching { add(p) }
            assertTrue(r.exceptionOrNull() is IllegalArgumentException)
        }
        assertFalse(Outbox.isReplaySafe("GET", "/api/todos/items"))
        assertTrue(Outbox.isReplaySafe("patch", "/api/todos/items/1"))
        assertTrue(backend.rows.isEmpty())
    }

    @Test fun replaysInOrderAndDeletesSent() = runTest {
        add("/api/todos/items", "a"); add("/api/todos/items/1/complete", "b")
        val sent = mutableListOf<String>()
        val report = outbox.replay { sent += it.label; SendOutcome.Sent }
        assertEquals(listOf("a", "b"), sent)
        assertEquals(2, report.sent)
        assertFalse(report.retryLater)
        assertTrue(backend.rows.isEmpty())
    }

    @Test fun conflictIsKeptAndReportedAndReplayGoesOn() = runTest {
        add("/api/vault/page", "edit page"); add("/api/todos/items", "task")
        val report = outbox.replay { if (it.label == "edit page") SendOutcome.Conflict("changed elsewhere") else SendOutcome.Sent }
        assertEquals(1, report.sent)
        assertEquals(1, report.conflicts.size)
        val kept = backend.rows.single()
        assertEquals(OutboxEntry.STATE_CONFLICT, kept.state)
        assertEquals("changed elsewhere", kept.lastError)
        var calls = 0
        outbox.replay { calls++; SendOutcome.Sent }
        assertEquals(0, calls)
    }

    @Test fun refusedIsFailedNotRetried() = runTest {
        add("/api/todos/items", "bad")
        val r = outbox.replay { SendOutcome.Refused(422, "invalid") }
        assertEquals("422: invalid", r.failed.single().lastError)
    }
}
