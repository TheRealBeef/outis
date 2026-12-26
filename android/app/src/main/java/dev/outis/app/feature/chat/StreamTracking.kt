package dev.outis.app.feature.chat

import dev.outis.app.core.network.HttpTimeouts
import dev.outis.app.core.network.SeqEvent
import dev.outis.app.core.network.StreamEvent
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.flowOn

/**
 * Where this client stands in the chat's server run: the run id (`X-Outis-Run-Id`) and the last SSE
 * `id:` read from it. They only make sense together: `resume?after=<seq>&run_id=<run>` replays the
 * events after that seq of that run (src/chat/routes/chat.py:4496-4515). A new run id drops the seq.
 */
class RunCursor {
    var runId: String? = null
        private set
    var lastSeq: String? = null
        private set

    /** The stream answered with [id] (null when the server sent no run id header). */
    fun started(id: String?) {
        if (id.isNullOrBlank()) return
        if (id != runId) lastSeq = null
        runId = id
    }

    fun seq(s: String) { lastSeq = s }

    /** `after` and `run_id` for a resume; both null without `resume_after` or before any seq. */
    fun resumeParams(resumeAfter: Boolean): Pair<String?, String?> {
        val seq = lastSeq
        return if (resumeAfter && seq != null) seq to runId else null to null
    }

    /** The turn ended (or a new one starts): nothing to resume from. */
    fun clear() {
        runId = null
        lastSeq = null
    }
}

/**
 * Reads [flow] (network, SSE split, JSON decode) on [parse]; [apply] runs in the caller's context (Main).
 * The seq is recorded only after its event is applied, in the same step: a cancel drops buffered
 * events and the cursor, so `resume?after=` replays them instead of skipping.
 */
suspend fun collectStream(
    flow: Flow<SeqEvent>,
    cursor: RunCursor,
    parse: CoroutineDispatcher = Dispatchers.Default,
    apply: (StreamEvent) -> Unit,
) {
    flow.flowOn(parse).collect { (ev, seq) ->
        currentCoroutineContext().ensureActive()
        apply(ev)
        if (seq != null) cursor.seq(seq)
    }
}

/**
 * Coalesces live-turn publishes to one per [frameMs]: a replayed run of thousands of events copies the
 * block list once per frame, not once per event. [mark] after each applied event; [flush] before any
 * step that reads or replaces the published state; [cancel] drops a pending publish.
 */
class FrameBatch(private val scope: CoroutineScope, private val frameMs: Long = FRAME_MS, private val publish: () -> Unit) {
    private var job: Job? = null

    fun mark() {
        if (job?.isActive == true) return
        job = scope.launch {
            delay(frameMs)
            job = null
            publish()
        }
    }

    fun flush() {
        if (job?.isActive != true) return
        cancel()
        publish()
    }

    fun cancel() {
        job?.cancel()
        job = null
    }

    companion object {
        const val FRAME_MS = 16L
    }
}

/** A stream read is stale when nothing came for longer than the stream socket timeout. */
object StreamWatch {
    const val STALE_AFTER_MS = HttpTimeouts.STREAM_SOCKET_MS

    fun isStale(lastEventAt: Long, now: Long, limitMs: Long = STALE_AFTER_MS): Boolean = now - lastEventAt > limitMs
}

/** Turn still being prepared on the server (no run yet, so `resume` would 404): poll `stream_status` this often, this many times. */
object PreparingWait {
    const val POLL_MS = 2_000L
    const val MAX_POLLS = 150
}

/** Wait before reattaching after the [failures]-th stream error in a row: 1 s, 2 s, 4 s ... up to 30 s. */
object StreamBackoff {
    const val BASE_MS = 1_000L
    const val MAX_MS = 30_000L

    fun delayMs(failures: Int): Long {
        if (failures <= 0) return 0
        val shift = (failures - 1).coerceAtMost(15)
        return (BASE_MS shl shift).coerceAtMost(MAX_MS)
    }
}

/**
 * Form fields of a send the chat view model starts by itself (resend, edit, regenerate, Continue,
 * an ask_user answer, a plan's carry-out, a card resume): the composer's current fields (Web / Shell
 * toggles, persona, workspace, model; no one-shot chips) with the send's own [extra] fields on top.
 */
object VmSendFields {
    fun merge(composer: Map<String, String>, extra: Map<String, String> = emptyMap()): Map<String, String> =
        LinkedHashMap(composer).apply { putAll(extra) }
}
