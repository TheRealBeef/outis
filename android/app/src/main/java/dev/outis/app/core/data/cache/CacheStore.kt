package dev.outis.app.core.data.cache

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.OutisJson
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.flow.map
import kotlinx.serialization.KSerializer
import kotlinx.serialization.json.JsonElement

/** Storage behind [CacheStore]: Room in the app ([CacheDao]), a map in tests. */
interface CacheBackend {
    suspend fun get(feature: String, key: String): CacheEntry?
    fun observe(feature: String, key: String): Flow<CacheEntry?>
    suspend fun put(entry: CacheEntry)
    suspend fun delete(feature: String, key: String)
    suspend fun clear()
}

fun CacheDao.asBackend(): CacheBackend = object : CacheBackend {
    override suspend fun get(feature: String, key: String) = this@asBackend.get(feature, key)
    override fun observe(feature: String, key: String) = this@asBackend.observe(feature, key)
    override suspend fun put(entry: CacheEntry) = this@asBackend.put(entry)
    override suspend fun delete(feature: String, key: String) = this@asBackend.delete(feature, key)
    override suspend fun clear() = this@asBackend.clear()
}

/** What a stale-while-revalidate read emits. */
sealed interface Cached<out T> {
    /** Data to show. [fresh] is false while it is the cached copy and a refresh is running or failed. */
    data class Data<T>(val value: T, val updatedAt: Long, val fresh: Boolean, val error: Throwable? = null) : Cached<T>
    /** Nothing cached yet and the first fetch is running. */
    data object Loading : Cached<Nothing>
    /** Nothing cached and the fetch failed: show the error line with Retry. */
    data class Failed(val error: Throwable) : Cached<Nothing>
}

/**
 * Generic JSON-blob cache keyed by (feature, key), so a feature adopts offline reads without
 * schema work. Typical keys (see `CacheKeys`): ("chats", "list"), ("history", <sessionId>),
 * ("tasks", "range"), ("email", "<account>:<folder>"), ("needs_you", "all").
 *
 * ```
 * cacheStore.swr("tasks", "today", serializer, maxAgeMs = 60_000) { api.get("/api/todos/items").bodyAsText() }
 *     .collect { state -> ... }
 * ```
 */
class CacheStore(private val backend: CacheBackend, private val now: () -> Long = System::currentTimeMillis) {

    suspend fun get(feature: String, key: String): String? = backend.get(feature, key)?.json

    suspend fun entry(feature: String, key: String): CacheEntry? = backend.get(feature, key)

    suspend fun put(feature: String, key: String, json: String) =
        backend.put(CacheEntry(feature, key, json, now()))

    suspend fun delete(feature: String, key: String) = backend.delete(feature, key)

    /** Drop everything (sign out, server change). */
    suspend fun clear() = backend.clear()

    fun observe(feature: String, key: String): Flow<String?> = backend.observe(feature, key).map { it?.json }

    suspend fun getJson(feature: String, key: String): JsonElement? =
        get(feature, key)?.let { attempt { OutisJson.parseToJsonElement(it) }.getOrNull() }

    suspend fun <T> getAs(feature: String, key: String, serializer: KSerializer<T>): T? =
        get(feature, key)?.let { attempt { OutisJson.decodeFromString(serializer, it) }.getOrNull() }

    suspend fun <T> putAs(feature: String, key: String, serializer: KSerializer<T>, value: T) =
        put(feature, key, OutisJson.encodeToString(serializer, value))

    fun isStale(entry: CacheEntry?, maxAgeMs: Long): Boolean = entry == null || now() - entry.updatedAt > maxAgeMs

    /**
     * Stale-while-revalidate over raw JSON: emits the cached copy at once (if any), then fetches
     * when it is older than [maxAgeMs] (or [force]), stores the result and emits it fresh.
     * A failed fetch keeps the cached copy on screen with `error` set.
     */
    fun swrRaw(
        feature: String,
        key: String,
        maxAgeMs: Long = 0,
        force: Boolean = false,
        fetch: suspend () -> String,
    ): Flow<Cached<String>> = flow {
        val cached = backend.get(feature, key)
        if (cached != null) emit(Cached.Data(cached.json, cached.updatedAt, fresh = !isStale(cached, maxAgeMs)))
        else emit(Cached.Loading)
        if (!force && cached != null && !isStale(cached, maxAgeMs)) return@flow
        try {
            val json = fetch()
            val entry = CacheEntry(feature, key, json, now())
            backend.put(entry)
            emit(Cached.Data(json, entry.updatedAt, fresh = true))
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            if (cached != null) emit(Cached.Data(cached.json, cached.updatedAt, fresh = false, error = e))
            else emit(Cached.Failed(e))
        }
    }

    /** [swrRaw] decoded with [serializer]; an undecodable cached copy counts as missing. */
    fun <T> swr(
        feature: String,
        key: String,
        serializer: KSerializer<T>,
        maxAgeMs: Long = 0,
        force: Boolean = false,
        fetch: suspend () -> String,
    ): Flow<Cached<T>> = flow {
        swrRaw(feature, key, maxAgeMs, force, fetch).collect { c ->
            when (c) {
                is Cached.Data -> {
                    val v = attempt { OutisJson.decodeFromString(serializer, c.value) }.getOrNull()
                    if (v != null) emit(Cached.Data(v, c.updatedAt, c.fresh, c.error))
                    else if (c.fresh) emit(Cached.Failed(IllegalStateException("Unreadable server answer")))
                }
                Cached.Loading -> emit(Cached.Loading)
                is Cached.Failed -> emit(c)
            }
        }
    }
}

/** Shared cache keys, so features and the platform layer (widgets, palette) read the same rows. */
object CacheKeys {
    const val CHATS = "chats"
    const val HISTORY = "history"
    const val TASKS = "tasks"
    const val CALENDAR = "calendar"
    const val EMAIL = "email"
    const val NEEDS_YOU = "needs_you"
    const val WIDGETS = "widgets"
    const val LIST = "list"
    const val ALL = "all"
}
