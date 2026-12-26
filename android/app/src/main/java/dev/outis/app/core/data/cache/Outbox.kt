package dev.outis.app.core.data.cache

import dev.outis.app.core.network.userText
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.flow.Flow

/** Storage behind [Outbox]: Room ([OutboxDao]) in the app, a list in tests. */
interface OutboxBackend {
    suspend fun pending(): List<OutboxEntry>
    suspend fun insert(entry: OutboxEntry): Long
    suspend fun update(entry: OutboxEntry)
    suspend fun delete(id: Long)
}

fun OutboxDao.asBackend(): OutboxBackend = object : OutboxBackend {
    override suspend fun pending() = this@asBackend.pending()
    override suspend fun insert(entry: OutboxEntry) = this@asBackend.insert(entry)
    override suspend fun update(entry: OutboxEntry) = this@asBackend.update(entry)
    override suspend fun delete(id: Long) = this@asBackend.delete(id)
}

/** What one replayed write got back. */
sealed interface SendOutcome {
    data object Sent : SendOutcome
    /** No answer (offline, timeout, 5xx): try again later. */
    data class Retry(val message: String) : SendOutcome
    /** 409 / 412: the item changed on the server; the user decides. */
    data class Conflict(val message: String) : SendOutcome
    /** Another 4xx: the write is refused; keep it visible, do not retry. */
    data class Refused(val status: Int, val message: String) : SendOutcome
}

/** Result of one replay pass. */
data class ReplayReport(val sent: Int, val conflicts: List<OutboxEntry>, val failed: List<OutboxEntry>, val retryLater: Boolean)

/**
 * Offline writes that are safe to replay (task create / complete, note edit with a version, email
 * draft), sent in order when the server is back (design §7).
 *
 * Chat sends are never queued: a turn needs the live server; the chat shows "Not sent — server
 * unreachable" with Retry instead. [enqueue] refuses `/api/chat*` paths outright.
 */
class Outbox(private val backend: OutboxBackend, private val now: () -> Long = System::currentTimeMillis) {

    /** Queue a write. Throws [IllegalArgumentException] for chat / turn endpoints. */
    suspend fun enqueue(kind: String, method: String, path: String, bodyJson: String?, label: String): Long {
        require(isReplaySafe(method, path)) { "Not replay-safe: $method $path" }
        return backend.insert(
            OutboxEntry(kind = kind, method = method.uppercase(), path = path, bodyJson = bodyJson, label = label, createdAt = now()),
        )
    }

    /**
     * Sends pending entries oldest first. A [SendOutcome.Retry] stops the pass (keeps order: a later
     * edit must not land before an earlier one) and asks the worker to retry with backoff.
     */
    suspend fun replay(maxAttempts: Int = MAX_ATTEMPTS, send: suspend (OutboxEntry) -> SendOutcome): ReplayReport {
        var sent = 0
        val conflicts = mutableListOf<OutboxEntry>()
        val failed = mutableListOf<OutboxEntry>()
        for (entry in backend.pending()) {
            val outcome = try {
                send(entry)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                SendOutcome.Retry(e.userText())
            }
            when (outcome) {
                SendOutcome.Sent -> { backend.delete(entry.id); sent++ }
                is SendOutcome.Conflict -> {
                    val e = entry.copy(state = OutboxEntry.STATE_CONFLICT, attempts = entry.attempts + 1, lastError = outcome.message)
                    backend.update(e); conflicts += e
                }
                is SendOutcome.Refused -> {
                    val e = entry.copy(state = OutboxEntry.STATE_FAILED, attempts = entry.attempts + 1,
                        lastError = "${outcome.status}: ${outcome.message}")
                    backend.update(e); failed += e
                }
                is SendOutcome.Retry -> {
                    val attempts = entry.attempts + 1
                    if (attempts >= maxAttempts) {
                        val e = entry.copy(state = OutboxEntry.STATE_FAILED, attempts = attempts, lastError = outcome.message)
                        backend.update(e); failed += e
                        continue
                    }
                    backend.update(entry.copy(attempts = attempts, lastError = outcome.message))
                    return ReplayReport(sent, conflicts, failed, retryLater = true)
                }
            }
        }
        return ReplayReport(sent, conflicts, failed, retryLater = false)
    }

    companion object {
        const val MAX_ATTEMPTS = 20

        /** Maps an HTTP status to an outcome (0 = no answer). */
        fun outcomeFor(status: Int, message: String): SendOutcome = when {
            status in 200..299 -> SendOutcome.Sent
            status == 409 || status == 412 -> SendOutcome.Conflict(message)
            status == 0 || status == 408 || status == 429 || status >= 500 -> SendOutcome.Retry(message)
            else -> SendOutcome.Refused(status, message)
        }

        fun isReplaySafe(method: String, path: String): Boolean {
            val p = path.substringBefore('?').lowercase()
            if (p.startsWith("/api/chat")) return false
            if (p.startsWith("/api/auth")) return false
            return method.uppercase() in setOf("POST", "PUT", "PATCH", "DELETE")
        }
    }
}

/** Read side for a conflict list (Settings / banner). */
interface OutboxProblems {
    val problems: Flow<List<OutboxEntry>>
    val pendingCount: Flow<Int>
}
