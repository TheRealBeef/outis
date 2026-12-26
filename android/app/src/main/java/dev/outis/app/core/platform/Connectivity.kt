package dev.outis.app.core.platform

import android.content.Context
import dev.outis.app.core.data.SessionStore
import dev.outis.app.core.network.ServerUrl
import dev.outis.app.core.network.outisHeaders
import io.ktor.client.HttpClient
import io.ktor.client.plugins.timeout
import io.ktor.client.request.get
import io.ktor.http.isSuccess
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock

/** What the connectivity banner shows. */
sealed interface NetState {
    data object Unknown : NetState
    data object Checking : NetState
    data class Online(val url: String) : NetState
    /** The phone has no network at all. */
    data object NoNetwork : NetState
    /** The phone is online but no server URL answers (usually Tailscale is off). */
    data class Unreachable(val serverName: String) : NetState
}

/**
 * Watches the network and picks the server URL to use (primary, then safe alternates; see
 * [ServerFailover]). `OutisApi` reads [activeUrl] per call through AppContainer, so a failover
 * takes effect on the next request.
 */
class ConnectivityMonitor(
    private val context: Context,
    private val httpLazy: Lazy<HttpClient>,
    private val store: SessionStore,
    private val prefs: ShellPrefs,
    private val network: NetworkWatch,
) {
    private val http: HttpClient get() = httpLazy.value
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val _state = MutableStateFlow<NetState>(NetState.Unknown)
    val state: StateFlow<NetState> = _state.asStateFlow()
    private val lock = Mutex()
    private var pending: Job? = null
    private var running: Job? = null
    private var again = false
    @Volatile private var netKey: List<Any?>? = null
    private var keyAtRun: List<Any?>? = null

    /** (primary, chosen) so a stale choice is ignored after the primary changes. */
    @Volatile private var chosen: Pair<String, String>? = null

    /** The URL calls should go to now, or null to use the primary. */
    fun activeUrl(primary: String?): String? {
        val c = chosen ?: return null
        return if (primary != null && c.first == primary.trimEnd('/')) c.second else null
    }

    /**
     * Re-probes on real network changes only: [NetworkWatch] snapshots exclude bandwidth / signal updates,
     * [NetSnapshot.probeKey] drops validation-unrelated changes, and [recheckSoon] debounces bursts.
     * The watch itself is registered only while the app is in the foreground or the events connection runs.
     */
    fun start() {
        scope.launch {
            var last: List<Any?>? = null
            network.snapshot.collect { snap ->
                val key = snap.probeKey
                netKey = key
                if (key != last) {
                    val first = last == null
                    last = key
                    recheckSoon(if (first) 0 else 800)
                }
            }
        }
    }

    private fun recheckSoon(delayMs: Long = 800): Unit = synchronized(this) {
        if (running?.isActive == true) { again = true; return@synchronized }
        pending?.cancel()
        pending = scope.launch {
            delay(delayMs)
            val me = coroutineContext[Job]
            synchronized(this@ConnectivityMonitor) { running = me; again = false; keyAtRun = netKey }
            try {
                check()
            } finally {
                val rerun = synchronized(this@ConnectivityMonitor) {
                    running = null
                    ProbeGate.rerun(again, keyAtRun, netKey)
                }
                if (rerun) recheckSoon(0)
            }
        }
    }

    /** Re-pick the server now (Retry button, app foreground). */
    fun retry() = recheckSoon(0)

    private fun hasNetwork(): Boolean = network.current().hasNetwork

    suspend fun check(): NetState = lock.withLock {
        val primary = store.current().serverUrl
        if (primary.isNullOrBlank()) {
            _state.value = NetState.Unknown
            return NetState.Unknown
        }
        if (!hasNetwork()) {
            _state.value = NetState.NoNetwork
            return NetState.NoNetwork
        }
        if (_state.value !is NetState.Online) _state.value = NetState.Checking
        val candidates = ServerFailover.candidates(primary, prefs.serverUrlsNow())
        val url = ServerFailover.choose(candidates) { healthy(it) }
        val next = if (url != null) {
            chosen = primary.trimEnd('/') to url
            NetState.Online(url)
        } else {
            NetState.Unreachable(serverName(primary))
        }
        _state.value = next
        next
    }

    private suspend fun healthy(url: String): Boolean {
        val resp = http.get("$url/api/health") {
            outisHeaders(null)
            timeout { requestTimeoutMillis = HEALTH_TIMEOUT_MS; connectTimeoutMillis = HEALTH_TIMEOUT_MS }
        }
        return resp.status.isSuccess()
    }

    companion object {
        const val HEALTH_TIMEOUT_MS = 4_000L
        const val TAILSCALE_PACKAGE = "com.tailscale.ipn"

        fun serverName(url: String): String {
            val host = ServerUrl.hostOfUrl(url)
            return if (host.endsWith(".ts.net")) host.substringBefore('.') else host
        }
    }
}

/** Pure: a probe that was asked for again while running reruns only when the network changed during it. */
internal object ProbeGate {
    fun rerun(askedAgain: Boolean, keyAtStart: List<Any?>?, keyNow: List<Any?>?): Boolean = askedAgain && keyAtStart != keyNow
}
