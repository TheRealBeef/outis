package dev.outis.app.core.platform

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow

/**
 * The toast history (the web's bell, static/js/ui/widgets/toastCenter.js): every snackbar shown through
 * `OutisSnackbarHost` lands here (in memory, this app run, newest first, at most [MAX]). An entry with a [link]
 * can be opened again from the history (the web's "replay" of open-page toasts).
 */
object ToastLog {
    const val MAX = 50

    data class Entry(val text: String, val action: String?, val atMs: Long, val link: DeepLink? = null)

    private val _entries = MutableStateFlow<List<Entry>>(emptyList())
    val entries: StateFlow<List<Entry>> = _entries

    /** Shown since the history was last opened (the badge on the bell). */
    private val _unseen = MutableStateFlow(0)
    val unseen: StateFlow<Int> = _unseen

    private var last: Pair<String, Long>? = null

    fun record(text: String, action: String? = null, link: DeepLink? = null, nowMs: Long = System.currentTimeMillis()) {
        if (text.isBlank()) return
        val prev = last
        if (prev != null && prev.first == text && nowMs - prev.second < 1000 && link == null) return
        last = text to nowMs
        _entries.value = (listOf(Entry(text, action, nowMs, link)) + _entries.value).take(MAX)
        _unseen.value = _unseen.value + 1
    }

    fun markSeen() { _unseen.value = 0 }

    fun clear() { _entries.value = emptyList(); _unseen.value = 0 }
}
