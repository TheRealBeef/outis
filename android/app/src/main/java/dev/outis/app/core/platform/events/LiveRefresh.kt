package dev.outis.app.core.platform.events

import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.snapshotFlow
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.channelFlow
import kotlinx.coroutines.flow.filter
import kotlinx.coroutines.launch

/** `live` pings -> screen reloads (pure parts, JVM-tested). */
object LiveRefresh {
    /** Pings within this window after the first become one reload (bursts during agent runs). */
    const val WINDOW_MS = 400L

    /** Server areas of `live` events. */
    const val WIKI = "wiki"
    const val SKILLS = "skills"
    const val DOCUMENTS = "documents"
    const val MEMORY = "memory"
    const val ENTITIES = "entities"
    const val ENTITY_QUESTIONS = "entity_questions"
    /** Timeline entries changed (`timeline_index`, src/timeline/). */
    const val TIMELINE = "timeline"
    const val TASKS = "tasks"
    const val CALENDAR = "calendar"
    const val AUTOMATIONS = "automations"
    const val TRUST = "trust"
    const val RESEARCH = "research"
    const val NEEDS_YOU = "needs_you"
    const val SETTINGS = "settings"
    /** Status records changed (src/app/status.py): ids = record id + its chat + its project; `what` = kind. */
    const val STATUS = "status"
    /** The notification feed gained or changed rows (`notification_feed`). */
    const val NOTIFICATIONS = "notifications"
    /** Activity endings and run results (`activity_events`, seen list `activity`; `what` "seen" = marks). */
    const val ACTIVITY = "activity"
    /** Chat rows; only seen-mark pings (`what` "seen": a chat read on another device) reach the app. */
    const val CHATS = "chats"
    const val SEEN = "seen"
    const val CHAT_LIST = "chat_list"

    /** The chat list reloads: read marks changed (seen list `chats`), or a chat was archived, trashed or restored
     * (src/data/lifecycle.py). */
    fun chatListChanged(e: AppEvent.Live): Boolean =
        (e.area == CHATS && e.what?.contains(SEEN) == true) || (e.area == STATUS && e.what?.contains(CHAT_LIST) == true)

    /** A `status` ping that touches chat [sid] (or names no ids). */
    fun touchesChat(e: AppEvent.Live, sid: String?): Boolean = e.area == STATUS && touches(e.ids, sid)

    /** True when [ids] (null = whole area) names any of [keys]; blank keys never match. */
    fun touches(ids: List<String>?, vararg keys: String?): Boolean {
        if (ids == null) return true
        return keys.any { k -> !k.isNullOrBlank() && k in ids }
    }

    /** True when [e] is for one of [areas] and, when [keys] is given (non-null), touches one of them. */
    fun matches(e: AppEvent.Live, areas: Set<String>, keys: List<String?>? = null): Boolean =
        e.area in areas && (keys == null || touches(e.ids, *keys.toTypedArray()))

    /** One Unit per burst: the first item opens a [windowMs] window, items inside it fold into that one. */
    fun <T> Flow<T>.coalesced(windowMs: Long = WINDOW_MS): Flow<Unit> = channelFlow {
        val signal = Channel<Unit>(Channel.CONFLATED)
        launch {
            try { collect { signal.trySend(Unit) } } finally { signal.close() }
        }
        while (!signal.receiveCatching().isClosed) {
            delay(windowMs)
            signal.tryReceive()
            send(Unit)
        }
    }

    /** As [coalesced], but hands over the pings of each burst (screens that reload by `what`). */
    fun <T : Any> Flow<T>.batched(windowMs: Long = WINDOW_MS): Flow<List<T>> = channelFlow {
        val ch = Channel<T>(Channel.UNLIMITED)
        launch {
            try { collect { ch.send(it) } } finally { ch.close() }
        }
        while (true) {
            val first = ch.receiveCatching().getOrNull() ?: break
            delay(windowMs)
            val batch = mutableListOf(first)
            while (true) batch += ch.tryReceive().getOrNull() ?: break
            send(batch)
        }
    }

    /** Reloads of a screen showing [areas]: matching pings, coalesced. */
    fun reloads(source: Flow<AppEvent.Live>, areas: Set<String>, keys: () -> List<String?>? = { null }, windowMs: Long = WINDOW_MS): Flow<Unit> =
        source.filter { matches(it, areas, keys()) }.coalesced(windowMs)
}

/**
 * Runs [refresh] on `live` pings for [areas] while the screen is resumed. [keys]: ids this screen shows (null = any).
 * While [busy] (an edit, unsaved text) a ping is held and runs once [busy] turns false (read Compose state in it).
 */
@Composable
fun OnLive(vararg areas: String, keys: () -> List<String?>? = { null }, busy: () -> Boolean = { false }, refresh: () -> Unit) {
    val owner = LocalLifecycleOwner.current
    val latestRefresh = rememberUpdatedState(refresh)
    val latestKeys = rememberUpdatedState(keys)
    val latestBusy = rememberUpdatedState(busy)
    val set = areas.toSet()
    LaunchedEffect(owner, set) {
        owner.lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
            var held = false
            launch {
                snapshotFlow { latestBusy.value() }.collect { b -> if (!b && held) { held = false; latestRefresh.value() } }
            }
            LiveRefresh.reloads(LiveEvents.areas, set, { latestKeys.value() }).collect {
                if (latestBusy.value()) held = true else latestRefresh.value()
            }
        }
    }
}

/** As [OnLive], but [refresh] gets each burst's pings (one call per 400 ms window) to reload only what they name. */
@Composable
fun OnLiveEvents(vararg areas: String, refresh: (List<AppEvent.Live>) -> Unit) {
    val owner = LocalLifecycleOwner.current
    val latestRefresh = rememberUpdatedState(refresh)
    val set = areas.toSet()
    LaunchedEffect(owner, set) {
        owner.lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
            with(LiveRefresh) {
                LiveEvents.areas.filter { it.area in set }.batched().collect { latestRefresh.value(it) }
            }
        }
    }
}
