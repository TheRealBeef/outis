package dev.outis.app.feature.chat

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelStore
import androidx.lifecycle.ViewModelStoreOwner
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.drop
import kotlinx.coroutines.flow.filter
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch

/** Which chat view models to clear: everything but the shown chat and chats with a turn this app follows. */
object ChatVmEviction {
    fun evictable(keys: Set<String>, current: String?, running: Set<String>): Set<String> =
        keys.filterTo(LinkedHashSet()) { it != current && it !in running }
}

/**
 * One [ViewModelStore] per opened chat, so a chat's [ChatViewModel] can be cleared on its own (design §4.3).
 * Kept: the shown chat, and chats whose turn is running here (their stream keeps reading). A running chat
 * left in the background is cleared when its turn ends. A cleared chat reattaches on reopen through
 * `stream_status` / `resume` ([ChatViewModel.reattachIfRunning]), since the run lives on the server.
 */
class ChatVmSlots : ViewModel() {
    private class Slot : ViewModelStoreOwner {
        override val viewModelStore = ViewModelStore()
        var vm: ChatViewModel? = null
        var watch: Job? = null
    }

    private val slots = LinkedHashMap<String, Slot>()
    private var current: String? = null

    /** The store owner for [key]; created on first use. */
    fun owner(key: String): ViewModelStoreOwner = slots.getOrPut(key) { Slot() }

    /**
     * The key of a kept slot that already shows [sessionId] (e.g. a new chat, keyed "new-N", that got this id
     * while its turn runs), so reopening it from the list does not start a second stream for the same chat.
     */
    fun keyShowing(sessionId: String): String? {
        fun shows(k: String?) = k != null && slots[k]?.vm?.state?.value?.sessionId == sessionId
        // The shown slot first, so the key of the open chat never flips.
        if (shows(current)) return current
        if (shows("chat-$sessionId")) return "chat-$sessionId"
        return slots.keys.firstOrNull { shows(it) }
    }

    /** Records the view model of [key]; a turn that ends while the chat is not shown clears it. */
    fun bind(key: String, vm: ChatViewModel) {
        val slot = slots[key] ?: return
        if (slot.vm === vm) return
        slot.vm = vm
        slot.watch?.cancel()
        slot.watch = viewModelScope.launch {
            vm.state.map { it.running }.distinctUntilChanged().drop(1).filter { !it }.collect { prune() }
        }
    }

    /** [key] is now shown: clear the others that have no running turn. */
    fun show(key: String) {
        current = key
        prune()
    }

    private fun prune() {
        val running = slots.filterValues { it.vm?.state?.value?.running == true }.keys
        for (k in ChatVmEviction.evictable(slots.keys, current, running)) {
            slots.remove(k)?.let { s ->
                s.watch?.cancel()
                s.viewModelStore.clear()
            }
        }
    }

    override fun onCleared() {
        slots.values.forEach { it.watch?.cancel(); it.viewModelStore.clear() }
        slots.clear()
    }
}
