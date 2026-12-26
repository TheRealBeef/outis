package dev.outis.app.core.platform.events

import kotlinx.coroutines.flow.first

/** Screen polls that the events stream makes mostly redundant (pure, JVM-tested). Stream up = live pings refresh
 * the screen; the poll only backstops what has no ping. */
object PollPolicy {
    /** Idle chat backstop (helpers, wakeups, research jobs) while the stream is up; session / message events wake it early. */
    const val CHAT_IDLE_STREAM_MS = 60_000L
    /** Today backstop while the stream is up (day rollover, rows without a ping). */
    const val TODAY_STREAM_MS = 15 * 60_000L
    /** Automations queue, idle, stream up. */
    const val QUEUE_IDLE_STREAM_MS = 60_000L
    /** Settings change check while the stream is up (`live settings` pings cover the rest). */
    const val SETTINGS_STREAM_MS = 5 * 60_000L

    /** Chat status backstop while the stream is up and work runs (its `status` pings refresh it before that). */
    const val CHAT_BUSY_STREAM_MS = 15_000L

    /**
     * The chat screen's status read (autonomy snapshot): 3 s busy / 15 s idle with the stream down; with it up
     * `status` pings drive it and this is the backstop ([CHAT_BUSY_STREAM_MS] busy, [CHAT_IDLE_STREAM_MS] idle).
     */
    fun chatMs(busy: Boolean, streamUp: Boolean): Long = when {
        !streamUp -> if (busy) 3_000L else 15_000L
        busy -> CHAT_BUSY_STREAM_MS
        else -> CHAT_IDLE_STREAM_MS
    }

    /** Wait before the next poll: [busyMs] while work runs, else [idleMs], stretched to [streamMs] while the stream is up. */
    fun nextMs(busy: Boolean, streamUp: Boolean, busyMs: Long, idleMs: Long, streamMs: Long): Long = when {
        busy -> busyMs
        streamUp -> maxOf(idleMs, streamMs)
        else -> idleMs
    }

    /** Job follower pace: [baseMs] for 30 s, then 2x (at least 3 s) to 2 min, then 4x (at least 5 s). */
    fun jobMs(activeMs: Long, baseMs: Long): Long = when {
        activeMs < 30_000 -> baseMs
        activeMs < 120_000 -> maxOf(baseMs * 2, 3_000)
        else -> maxOf(baseMs * 4, 5_000)
    }

    /** A ticking loop polls now? [sinceMs] since the last poll; [pollMs] with the stream down, [streamMs] up. */
    fun due(streamUp: Boolean, sinceMs: Long, pollMs: Long, streamMs: Long): Boolean =
        sinceMs >= if (streamUp) maxOf(pollMs, streamMs) else pollMs
}

/**
 * Follows a server job: [baseMs] for the first 30 s, then slower ([PollPolicy.jobMs]). [expired] counts only
 * time spent polling, so a cap is not used up while the app sat in the background.
 */
class JobPoll(private val baseMs: Long, private val capMs: Long = Long.MAX_VALUE) {
    var activeMs = 0L
        private set
    val expired: Boolean get() = activeMs >= capMs
    fun nextMs(): Long = PollPolicy.jobMs(activeMs, baseMs)
    fun advance(ms: Long) { activeMs += ms }

    /** Waits for the app to be visible, then one step. */
    suspend fun pause() {
        awaitAppVisible()
        val ms = nextMs()
        kotlinx.coroutines.delay(ms)
        advance(ms)
    }

    companion object {
        const val RUN_CAP_MS = 15 * 60_000L
    }
}

/** Suspends while the whole app is in the background (no screen of ours started). */
suspend fun awaitAppVisible() {
    androidx.lifecycle.ProcessLifecycleOwner.get().lifecycle.currentStateFlow
        .first { it.isAtLeast(androidx.lifecycle.Lifecycle.State.STARTED) }
}

/** Wait of a repeating screen poll (pure): [everyMs] after a good tick, doubled per failure in a row, at most [maxMs]. */
class PollBackoff(private val everyMs: Long, private val maxMs: Long = everyMs * 8) {
    var failures = 0
        private set

    fun next(ok: Boolean): Long {
        failures = if (ok) 0 else failures + 1
        return (everyMs shl failures.coerceAtMost(16)).coerceAtMost(maxOf(maxMs, everyMs))
    }
}

/**
 * The one screen poll: [tick] every [everyMs], only while the app is in front ([awaitAppVisible]) and, with
 * [lifecycle], while that screen is resumed. A failed tick backs off ([PollBackoff]); [streamMs] > 0 stretches the
 * wait while the events stream is up (pings cover the rest). [tick] returns false to stop; cancellation propagates.
 */
suspend fun pollWhileResumed(
    everyMs: Long,
    maxMs: Long = everyMs * 8,
    streamMs: Long = 0,
    lifecycle: androidx.lifecycle.Lifecycle? = null,
    tickFirst: Boolean = false,
    tick: suspend () -> Boolean,
) {
    val backoff = PollBackoff(everyMs, maxMs)
    var wait = if (tickFirst) 0L else everyMs
    while (true) {
        if (wait > 0) kotlinx.coroutines.delay(if (streamMs > 0 && LiveEvents.streamUp) maxOf(wait, streamMs) else wait)
        awaitAppVisible()
        lifecycle?.currentStateFlow?.first { it.isAtLeast(androidx.lifecycle.Lifecycle.State.RESUMED) }
        val ok = try {
            if (!tick()) return
            true
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e
        } catch (e: Exception) {
            false
        }
        wait = backoff.next(ok)
    }
}
