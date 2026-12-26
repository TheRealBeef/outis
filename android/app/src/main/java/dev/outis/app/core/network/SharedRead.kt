package dev.outis.app.core.network

import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock

/** One in-flight read that concurrent callers share, reused for [freshMs] (pure, JVM-tested). A failed read is
 * not kept: the error goes to the caller that ran it, the next caller tries again. */
class SharedRead<T : Any>(private val freshMs: Long, private val clock: () -> Long = System::currentTimeMillis) {
    private val lock = Mutex()
    @Volatile private var value: T? = null
    @Volatile private var at = 0L
    @Volatile private var gen = 0

    /**
     * [maxAgeMs] = how old a kept value may be for this caller; [readSince] = only a value read at or after that
     * clock time (a forced refresh shares a read that landed while it waited, but no older one).
     */
    suspend fun get(maxAgeMs: Long = freshMs, readSince: Long = Long.MIN_VALUE, fetch: suspend () -> T): T = lock.withLock {
        value?.takeIf { clock() - at in 0..maxAgeMs && at >= readSince }?.let { return@withLock it }
        val g = gen
        val v = fetch()
        // a write that landed during the read made it stale: hand it out once, don't keep it
        if (g == gen) { value = v; at = clock() }
        v
    }

    /** The kept value when no older than [maxAgeMs]; never reads. */
    fun peek(maxAgeMs: Long = freshMs): T? = value?.takeIf { clock() - at in 0..maxAgeMs }

    /** Keep [v] as just read (another path fetched the same thing). */
    fun put(v: T) { value = v; at = clock() }

    fun invalidate() { gen++; value = null }
}
