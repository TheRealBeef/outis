package dev.outis.app.core.platform.events

import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/** State of the events connection, for Settings and for screens that poll only when it is down. */
sealed interface ConnectionState {
    /** Mode Never, signed out, or the server has no `events_stream`. */
    data class Off(val reason: String) : ConnectionState
    data object Connecting : ConnectionState
    data class Connected(val sinceMs: Long) : ConnectionState
    data class Reconnecting(val attempt: Int, val inMs: Long, val error: String?) : ConnectionState
    /** Wanted but paused by the mode's rule (screen off, not on Wi-Fi) or no network. */
    data class Paused(val reason: String) : ConnectionState
}

/**
 * App-wide live events: [sessions] drive the chat list's running / waiting dots,
 * Today and the chat drawer's Background tab; [messages] refresh an open chat without a live stream.
 */
object LiveEvents {
    private val _sessions = MutableSharedFlow<AppEvent.Session>(extraBufferCapacity = 64)
    val sessions: SharedFlow<AppEvent.Session> = _sessions

    private val _projects = MutableSharedFlow<AppEvent.Project>(extraBufferCapacity = 64)
    /** `project` events: Projects screens, the chat's project strip and the list's project roles reload. */
    val projects: SharedFlow<AppEvent.Project> = _projects

    private val _areas = MutableSharedFlow<AppEvent.Live>(extraBufferCapacity = 64)
    /** `live` events: open screens of that area reload (LiveRefresh / [OnLive]). */
    val areas: SharedFlow<AppEvent.Live> = _areas

    private val _messages = MutableSharedFlow<AppEvent>(extraBufferCapacity = 32)
    /** `message`, `approval`, `ask_user` and chat notifications (anything that changes a chat). */
    val messages: SharedFlow<AppEvent> = _messages

    private val _state = MutableStateFlow<ConnectionState>(ConnectionState.Off("Not started"))
    val state: StateFlow<ConnectionState> = _state.asStateFlow()

    private val _lost = MutableStateFlow(false)
    /** The stream was up and is gone for some seconds while the app shows: nothing on screen counts as running. */
    val lost: StateFlow<Boolean> = _lost.asStateFlow()

    fun setLost(on: Boolean) {
        _lost.value = on
    }

    /** Wall-clock time of the last event received (pings included); 0 = none yet. */
    private val _lastEventAt = MutableStateFlow(0L)
    val lastEventAt: StateFlow<Long> = _lastEventAt.asStateFlow()

    /** The stream is up: screens may skip their own polling. */
    val streamUp: Boolean get() = _state.value is ConnectionState.Connected

    /** EventsService is alive (set in its onCreate / onDestroy). */
    @Volatile var serviceRunning: Boolean = false

    private val _wakes = MutableSharedFlow<Unit>(extraBufferCapacity = 1)
    /** "Check liveness now": the poll worker and other wakes ask the service to look at its watchdog. */
    val wakes: SharedFlow<Unit> = _wakes

    fun wake() {
        _wakes.tryEmit(Unit)
    }

    fun setState(s: ConnectionState) {
        _state.value = s
    }

    fun touched(nowMs: Long) {
        _lastEventAt.value = nowMs
    }

    fun publish(e: AppEvent) {
        if (e !is AppEvent.Ping && (e !is AppEvent.Live || e.area == "needs_you" || e.area == "*")) dev.outis.app.core.network.NeedsYouShared.read.invalidate()
        when (e) {
            is AppEvent.Session -> _sessions.tryEmit(e)
            is AppEvent.Project -> _projects.tryEmit(e)
            is AppEvent.Live -> _areas.tryEmit(e)
            is AppEvent.Message, is AppEvent.Approval, is AppEvent.AskUser -> _messages.tryEmit(e)
            is AppEvent.Notification -> if (!e.item.chatId.isNullOrBlank()) _messages.tryEmit(e)
            else -> Unit
        }
    }
}

/** The chat shown on screen right now (ChatScreen sets it while resumed), for the suppression rule. */
object VisibleChat {
    private val _id = MutableStateFlow<String?>(null)
    val id: StateFlow<String?> = _id.asStateFlow()

    fun set(chatId: String?) {
        _id.value = chatId
    }

    /** Clears only when [chatId] is still the one shown (a newer screen may have set its own). */
    fun clear(chatId: String?) {
        if (_id.value == chatId) _id.value = null
    }
}
