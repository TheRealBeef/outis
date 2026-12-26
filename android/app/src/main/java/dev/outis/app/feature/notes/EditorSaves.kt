package dev.outis.app.feature.notes

import kotlinx.coroutines.Job
import java.util.concurrent.ConcurrentHashMap

/**
 * Last saves of wiki pages still in flight, by path. An editor left by a tab switch, a notification or rotation
 * makes a last save on the app scope; a new editor of the page waits for it, so no edit is lost and no stale hash
 * causes a false conflict.
 */
object PageSaves {
    private val pending = ConcurrentHashMap<String, Job>()

    fun track(path: String, job: Job) {
        pending[path] = job
        job.invokeOnCompletion { pending.remove(path, job) }
    }

    /** Waits for a last save of [path] before the page is read again. */
    suspend fun await(path: String) { pending[path]?.join() }
}
