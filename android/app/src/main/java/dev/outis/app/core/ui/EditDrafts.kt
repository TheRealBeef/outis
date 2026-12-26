package dev.outis.app.core.ui

import java.util.concurrent.ConcurrentHashMap

/**
 * Unsaved editor state kept on Back (process lifetime), so leaving never asks "Discard?":
 * the editor puts its [base] (what it loaded) and [edited] state; reopening restores [edited] only
 * when the loaded base still equals [base] (else the server changed meanwhile and the draft is dropped).
 */
object EditDrafts {
    data class Entry<T>(val base: T, val edited: T)

    private val map = ConcurrentHashMap<String, Entry<*>>()

    fun <T> put(key: String, base: T, edited: T) { map[key] = Entry(base, edited) }

    fun clear(key: String) { map.remove(key) }

    /** The kept edits for [key] when [base] matches; a stale entry is removed and reported as [Restore.Stale]. */
    @Suppress("UNCHECKED_CAST")
    fun <T> restore(key: String, base: T): Restore<T> {
        val e = map[key] as Entry<T>? ?: return Restore.None
        if (e.base != base) { map.remove(key); return Restore.Stale }
        return Restore.Kept(e.edited)
    }

    sealed interface Restore<out T> {
        data object None : Restore<Nothing>
        data object Stale : Restore<Nothing>
        data class Kept<T>(val edited: T) : Restore<T>
    }
}
