package dev.outis.app.core.platform

import dev.outis.app.core.ui.attempt
import dev.outis.app.AppContainer
import dev.outis.app.core.network.AppSpec
import dev.outis.app.core.network.AppSpecs
import dev.outis.app.core.network.OutisJson
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock

/**
 * Keeps [AppSpecs.current]: the DataStore copy of the paired server (ShellPrefs `app_spec@<server>` +
 * `app_spec_etag@<server>`), then that server's `GET /api/app/spec` revalidated by ETag. Read again at sign-in,
 * on a server change and on each return to the foreground. Unreachable server or no route: the kept copy / fallback stays.
 */
object AppSpecStore {
    @Volatile private var loader: AppSpecLoader? = null

    private fun loader(c: AppContainer): AppSpecLoader = loader ?: synchronized(this) {
        loader ?: AppSpecLoader(c.shellPrefs::getString, c.shellPrefs::putString, c.api::appSpec).also { loader = it }
    }

    /** Foreground: revalidate the served copy. */
    suspend fun refresh(c: AppContainer) {
        val a = c.store.current()
        loader(c).refresh(a.serverUrl, a.isSignedIn)
    }

    /** Runs for the process: on start, sign-in and server change, the kept copy of that server, then the served one. */
    suspend fun follow(c: AppContainer) {
        val l = loader(c)
        c.store.account.map { it.serverUrl to it.isSignedIn }.distinctUntilChanged().collect { (server, signedIn) ->
            l.loadCached(server)
            l.refresh(server, signedIn)
        }
    }

    internal fun parse(raw: String): AppSpec? =
        attempt { OutisJson.parseToJsonElement(raw) }.getOrNull()?.let { AppSpec.parse(it) }
}

/**
 * [AppSpecStore]'s ordered core (JVM-tested): one lock, so a cached copy read late never replaces the copy the
 * server just sent; copies are kept per server.
 */
internal class AppSpecLoader(
    private val get: suspend (String) -> String?,
    private val put: suspend (String, String?) -> Unit,
    private val fetch: suspend (etag: String?) -> Pair<String, String?>?,
    private val publish: (AppSpec) -> Unit = { AppSpecs.current = it },
) {
    private val lock = Mutex()
    private var shownServer: String? = null
    private var shownBody = false
    private var shownServed = false

    /** The kept copy of [server] (fallback when none), unless that server's served copy is shown already. */
    suspend fun loadCached(server: String?) = lock.withLock { showKept(server) }

    private suspend fun showKept(server: String?) {
        if (server == shownServer && shownServed) return
        val spec = server?.let { get(bodyKey(it)) }?.let(AppSpecStore::parse)
        publish(spec ?: AppSpec.FALLBACK)
        shownServer = server
        shownBody = spec != null
        shownServed = false
    }

    /** The served copy of [server] (ETag-revalidated); a failure keeps what is shown. */
    suspend fun refresh(server: String?, signedIn: Boolean) = lock.withLock {
        if (server.isNullOrBlank() || !signedIn) return@withLock
        if (server != shownServer) showKept(server)
        val etag = if (shownBody) get(etagKey(server)) else null
        val got = try {
            fetch(etag)
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            return@withLock
        }
        if (got == null) { shownServed = true; return@withLock }
        val spec = AppSpecStore.parse(got.first) ?: return@withLock
        publish(spec)
        shownBody = true
        shownServed = true
        put(bodyKey(server), got.first)
        put(etagKey(server), got.second)
    }

    companion object {
        fun bodyKey(server: String) = "app_spec@$server"
        fun etagKey(server: String) = "app_spec_etag@$server"
    }
}
