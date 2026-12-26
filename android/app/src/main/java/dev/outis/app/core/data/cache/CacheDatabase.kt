package dev.outis.app.core.data.cache

import android.content.Context
import androidx.room.Dao
import androidx.room.Database
import androidx.room.Entity
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import androidx.room.Room
import androidx.room.RoomDatabase
import androidx.room.Update
import kotlinx.coroutines.flow.Flow

/** One cached JSON blob, keyed by (feature, key). */
@Entity(tableName = "cache_entries", primaryKeys = ["feature", "key"])
data class CacheEntry(
    val feature: String,
    val key: String,
    val json: String,
    /** Epoch millis of the last successful refresh. */
    val updatedAt: Long,
)

@Dao
interface CacheDao {
    @Query("SELECT * FROM cache_entries WHERE feature = :feature AND `key` = :key")
    suspend fun get(feature: String, key: String): CacheEntry?

    @Query("SELECT * FROM cache_entries WHERE feature = :feature AND `key` = :key")
    fun observe(feature: String, key: String): Flow<CacheEntry?>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun put(entry: CacheEntry)

    @Query("DELETE FROM cache_entries WHERE feature = :feature AND `key` = :key")
    suspend fun delete(feature: String, key: String)

    @Query("DELETE FROM cache_entries WHERE feature = :feature")
    suspend fun deleteFeature(feature: String)

    @Query("DELETE FROM cache_entries")
    suspend fun clear()

    @Query("DELETE FROM cache_entries WHERE updatedAt < :before")
    suspend fun deleteOlderThan(before: Long)
}

/** A replay-safe write waiting for the server (see [Outbox]). */
@Entity(tableName = "outbox")
data class OutboxEntry(
    @androidx.room.PrimaryKey(autoGenerate = true) val id: Long = 0,
    /** What the write is, for the conflict list ("task.create", "task.complete", "note.edit", ...). */
    val kind: String,
    val method: String,
    val path: String,
    val bodyJson: String?,
    /** Short words for the conflict / failure list ("Complete: Buy milk"). */
    val label: String,
    val createdAt: Long,
    val attempts: Int = 0,
    val state: String = STATE_PENDING,
    val lastError: String? = null,
) {
    companion object {
        const val STATE_PENDING = "pending"
        /** The server answered 409 / 412: the item changed elsewhere. Kept for the user to resolve. */
        const val STATE_CONFLICT = "conflict"
        /** The server refused it for another reason (4xx); kept so it is not silently lost. */
        const val STATE_FAILED = "failed"
    }
}

@Dao
interface OutboxDao {
    @Query("SELECT * FROM outbox WHERE state = 'pending' ORDER BY id")
    suspend fun pending(): List<OutboxEntry>

    @Query("SELECT * FROM outbox WHERE state != 'pending' ORDER BY id")
    fun problems(): Flow<List<OutboxEntry>>

    @Query("SELECT COUNT(*) FROM outbox WHERE state = 'pending'")
    fun pendingCount(): Flow<Int>

    @Insert
    suspend fun insert(entry: OutboxEntry): Long

    @Update
    suspend fun update(entry: OutboxEntry)

    @Query("DELETE FROM outbox WHERE id = :id")
    suspend fun delete(id: Long)

    @Query("DELETE FROM outbox")
    suspend fun clear()
}

@Database(entities = [CacheEntry::class, OutboxEntry::class], version = 1, exportSchema = false)
abstract class CacheDatabase : RoomDatabase() {
    abstract fun cache(): CacheDao
    abstract fun outbox(): OutboxDao

    companion object {
        fun create(context: Context): CacheDatabase =
            Room.databaseBuilder(context.applicationContext, CacheDatabase::class.java, "outis-cache.db")
                .fallbackToDestructiveMigration(dropAllTables = true)
                .build()
    }
}
