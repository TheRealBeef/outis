package dev.outis.app.core.data.cache

import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.toList
import kotlinx.coroutines.test.runTest
import kotlinx.serialization.Serializable
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Test

/** In-memory twin of the Room DAO. */
class MapCacheBackend : CacheBackend {
    val rows = MutableStateFlow<Map<Pair<String, String>, CacheEntry>>(emptyMap())
    override suspend fun get(feature: String, key: String) = rows.value[feature to key]
    override fun observe(feature: String, key: String): Flow<CacheEntry?> = rows.map { it[feature to key] }
    override suspend fun put(entry: CacheEntry) { rows.value = rows.value + ((entry.feature to entry.key) to entry) }
    override suspend fun delete(feature: String, key: String) { rows.value = rows.value - (feature to key) }
    override suspend fun clear() { rows.value = emptyMap() }
}

class CacheStoreTest {
    private var clock = 1_000L
    private val backend = MapCacheBackend()
    private val store = CacheStore(backend) { clock }

    @Serializable data class Item(val id: String)

    @Test fun swrFailureKeepsCachedCopy() = runTest {
        store.put("tasks", "today", "kept")
        clock = 10_000L
        val out = store.swrRaw("tasks", "today") { error("offline") }.toList()
        val last = out.last() as Cached.Data
        assertEquals("kept", last.value)
        assertFalse(last.fresh)
        assertEquals("offline", last.error!!.message)
    }
}
