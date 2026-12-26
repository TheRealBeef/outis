package dev.outis.app

import android.content.Context
import dev.outis.app.core.data.SessionStore
import dev.outis.app.core.data.cache.CacheDatabase
import dev.outis.app.core.data.cache.CacheStore
import dev.outis.app.core.data.cache.Outbox
import dev.outis.app.core.data.cache.OutboxWorker
import dev.outis.app.core.data.cache.asBackend
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.ServerProbe
import dev.outis.app.core.network.buildHttpClient
import dev.outis.app.core.platform.ConnectivityMonitor
import dev.outis.app.core.platform.NetworkWatch
import dev.outis.app.core.platform.ShellPrefs
import dev.outis.app.feature.shell.Features

/**
 * Manual DI: one instance per process, created by [OutisApp]. Add a field here for a shared
 * service; keep construction cheap (lazy for anything that touches disk).
 */
class AppContainer(context: Context) {
    val appContext: Context = context.applicationContext
    private val httpLazy = lazy { buildHttpClient() }
    val http: io.ktor.client.HttpClient by httpLazy
    val store = SessionStore(appContext)
    val probe = ServerProbe(httpLazy)

    /** Process-lifetime scope for work that must outlive a screen (a last save on leaving an editor). */
    val appScope: kotlinx.coroutines.CoroutineScope =
        kotlinx.coroutines.CoroutineScope(kotlinx.coroutines.SupervisorJob() + kotlinx.coroutines.Dispatchers.Main.immediate)

    /** Shell / platform preferences: `biometric_lock`, `server_urls`, `nav_slots`, server features. */
    val shellPrefs = ShellPrefs(appContext)

    /** Network watch + server URL failover; `api` reads the chosen URL per call. */
    /** The one default-network callback (held while in the foreground or while the events connection runs). */
    val network = NetworkWatch(appContext)
    val connectivity = ConnectivityMonitor(appContext, httpLazy, store, shellPrefs, network)

    val api = OutisApi(
        httpLazy = httpLazy,
        baseUrl = { store.current().serverUrl?.let { primary -> connectivity.activeUrl(primary) ?: primary } },
        token = { store.current().token },
        onUnauthorized = { store.clearToken(byServer = true) },
    )

    private val db by lazy { CacheDatabase.create(appContext) }

    /** Offline JSON-blob cache keyed by (feature, key); see android/README.md "Shared components". */
    val cache by lazy { CacheStore(db.cache().asBackend()) }

    /** Replay-safe offline writes (never chat sends); call [queueWrite] to add one. */
    val outbox by lazy { Outbox(db.outbox().asBackend()) }
    val outboxProblems get() = db.outbox().problems()
    val outboxPending get() = db.outbox().pendingCount()

    /** Queue an offline write and start the replay as soon as the network is up. */
    suspend fun queueWrite(kind: String, method: String, path: String, bodyJson: String?, label: String): Long {
        val id = outbox.enqueue(kind, method, path, bodyJson, label)
        OutboxWorker.kick(appContext)
        return id
    }

    /** Native feature keys (for deep-link parsing). */
    fun featureKeys(): Set<String> = Features.all.map { it.key }.toSet()
}
