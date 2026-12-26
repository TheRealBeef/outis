package dev.outis.app.core.ui.components

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.Stable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import dev.outis.app.core.network.ApiException
import dev.outis.app.core.network.userText
import kotlinx.coroutines.flow.first

/** Screen data: loading, loaded, or failed with a message (always shown with Retry). */
sealed interface Load<out T> {
    data object Loading : Load<Nothing>
    data class Ok<T>(val value: T) : Load<T>
    data class Err(val message: String, val status: Int? = null) : Load<Nothing>
}

/** Runs [block] into a [Load] ([errorText] of a failure); cancellation propagates. */
suspend fun <T> loadOf(errorText: (Throwable) -> String = { it.userText() }, block: suspend () -> T): Load<T> = try {
    Load.Ok(block())
} catch (e: kotlinx.coroutines.TimeoutCancellationException) {
    Load.Err(errorText(e))
} catch (e: kotlinx.coroutines.CancellationException) {
    throw e
} catch (e: Exception) {
    Load.Err(errorText(e), (e as? ApiException)?.status)
}

/**
 * One screen read with loading / error / data and reload triggers: the app's one load helper ([rememberLoad]).
 * A reload keeps the shown data (or error) until the new read lands; [refresh] also marks pull-to-refresh.
 */
@Stable
class LoadState<T>(private val errorText: (Throwable) -> String = { it.userText() }) {
    /** What the screen shows ([LoadBox] takes it as is). */
    var state: Load<T> by mutableStateOf(Load.Loading)
        private set

    /** A read is in flight. */
    var loading by mutableStateOf(true)
        private set

    /** Pull-to-refresh spinner: set by [refresh], cleared when the read lands. */
    var refreshing by mutableStateOf(false)
        private set

    /** Bumped by [reload] / [refresh]; [rememberLoad] reads again on each change. */
    var generation by mutableIntStateOf(0)
        private set

    /** The last loaded value, kept through a failed reload; setting it shows a local change (null = loading). */
    var data: T?
        get() = (state as? Load.Ok)?.value ?: kept
        set(v) { kept = v; state = if (v == null) Load.Loading else Load.Ok(v) }

    private var kept: T? by mutableStateOf(null)

    val error: String? get() = (state as? Load.Err)?.message
    val status: Int? get() = (state as? Load.Err)?.status

    /** Reads again; [quiet] (live pings, polls, return to the screen): no spinner, a failure keeps what is shown. */
    fun reload(quiet: Boolean = false) {
        if (quiet) quietAsked = true else loudGen = generation + 1
        generation++
    }

    fun refresh() { refreshing = true; loudGen = generation + 1; generation++ }

    /**
     * Quiet [reload] that never cancels a read in flight (bursts of live events): while one is pending, one more
     * quiet read runs after it lands.
     */
    fun nudge() { if (landed != generation) dirty = true else reload(quiet = true) }

    private var quietAsked = false
    /** Generation of the last loud request (reload / refresh); it stays loud until a read at or after it lands. */
    private var loudGen = -1
    private var dirty = false
    private var keys: List<Any?>? = null

    /** Generation of the last read that landed ([PollQuietly] waits for it). */
    var landed by mutableIntStateOf(-1)
        private set

    /**
     * [rememberLoad]'s keys are now [next]: on a change, drops the old key's data (loading again, no poll mid-read)
     * and bumps [generation]. True when it reset.
     */
    fun keysChanged(next: List<Any?>): Boolean {
        val was = keys
        keys = next
        if (was == null || was == next) return false
        kept = null
        state = Load.Loading
        quietAsked = false
        dirty = false
        loudGen = generation + 1
        generation++
        return true
    }

    /** Runs [fetch] into [state]; cancellation propagates (a cancelled read does not land). */
    suspend fun run(fetch: suspend () -> T) {
        val gen = generation
        val quiet = quietAsked && loudGen <= landed && !refreshing && state !is Load.Loading
        quietAsked = false
        if (!quiet) loading = true
        var done = false
        try {
            val next = loadOf(errorText, fetch)
            if (next is Load.Ok) kept = next.value
            if (!quiet || next is Load.Ok) state = next
            done = true
        } finally {
            loading = false
            if (done) {
                landed = gen
                if (loudGen <= gen) refreshing = false
                if (dirty) { dirty = false; reload(quiet = true) }
            }
        }
    }
}

/**
 * [LoadState] read by [fetch] now and on every reload / refresh (the shown data stays until the new read lands);
 * a [keys] change starts over from loading (the old key's data is not shown). [fetch] may change between compositions: the latest one runs.
 */
@Composable
fun <T> rememberLoad(vararg keys: Any?, errorText: (Throwable) -> String = { it.userText() }, fetch: suspend () -> T): LoadState<T> {
    val st = remember { LoadState<T>(errorText) }
    val latest by rememberUpdatedState(fetch)
    val keyList = keys.toList()
    LaunchedEffect(st, st.generation, *keys) { if (!st.keysChanged(keyList)) st.run { latest() } }
    return st
}

/**
 * Quiet [LoadState.reload] [everyMs] after each read lands (the [LoadState.data] then shown), only while the app is
 * in front and, with [lifecycle], that screen resumed; skipped while [paused]. Call it only while polling is wanted.
 */
@Composable
fun <T> LoadState<T>.PollQuietly(
    lifecycle: androidx.lifecycle.Lifecycle? = null,
    paused: () -> Boolean = { false },
    everyMs: (T?) -> Long,
) {
    val next by rememberUpdatedState(everyMs)
    val hold by rememberUpdatedState(paused)
    LaunchedEffect(this, lifecycle) { pollQuietly(lifecycle, { hold() }, { next(it) }) }
}

/** [PollQuietly]'s loop (JVM-tested); runs until cancelled. */
suspend fun <T> LoadState<T>.pollQuietly(
    lifecycle: androidx.lifecycle.Lifecycle? = null,
    paused: () -> Boolean = { false },
    everyMs: (T?) -> Long,
    appVisible: suspend () -> Unit = { dev.outis.app.core.platform.events.awaitAppVisible() },
) {
    while (true) {
        androidx.compose.runtime.snapshotFlow { landed == generation }.first { it }
        kotlinx.coroutines.delay(everyMs(data))
        appVisible()
        lifecycle?.currentStateFlow?.first { it.isAtLeast(androidx.lifecycle.Lifecycle.State.RESUMED) }
        if (paused()) continue
        reload(quiet = true)
    }
}


/**
 * Loading / error (Retry) / empty / content with pull-to-refresh. [isEmpty] picks the [emptyText] state.
 * Content must scroll itself (LazyColumn / grid) for pull-to-refresh to work.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun <T> LoadBox(
    state: Load<T>,
    refreshing: Boolean,
    onRefresh: () -> Unit,
    emptyText: String = "",
    isEmpty: (T) -> Boolean = { false },
    modifier: Modifier = Modifier,
    content: @Composable (T) -> Unit,
) {
    PullToRefreshBox(isRefreshing = refreshing, onRefresh = onRefresh, modifier = modifier.fillMaxSize()) {
        when (state) {
            Load.Loading -> Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { LoadingState() }
            is Load.Err -> Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.Center) {
                ErrorState(state.message, onRefresh, Modifier.fillMaxWidth())
            }
            is Load.Ok -> if (isEmpty(state.value)) {
                Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.Center) {
                    Box(Modifier.fillMaxSize().height(240.dp), contentAlignment = Alignment.Center) { EmptyState(emptyText) }
                }
            } else {
                content(state.value)
            }
        }
    }
}
