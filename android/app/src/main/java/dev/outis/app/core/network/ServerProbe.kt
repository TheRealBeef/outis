package dev.outis.app.core.network

import dev.outis.app.core.ui.attempt
import dev.outis.app.BuildConfig
import io.ktor.client.HttpClient
import io.ktor.client.call.body
import io.ktor.client.request.get
import io.ktor.http.isSuccess
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.withTimeout

/** Result of probing `/api/version` + `/api/health` before login (§3.3). */
sealed interface ProbeResult {
    data class Ok(val url: String, val version: VersionInfo, val healthy: Boolean) : ProbeResult {
        val https: Boolean get() = ServerUrl.isHttps(url)
    }
    /** Connection failed: DNS, refused, timeout. Usually Tailscale is off. */
    data class Unreachable(val url: String, val message: String) : ProbeResult
    /** Reached something, but it is not an Outis server (HTML, 404, no name). */
    data class NotOutis(val url: String, val message: String) : ProbeResult
    /** `api_level` missing: server predates the app API. */
    data class ServerTooOld(val url: String, val version: VersionInfo) : ProbeResult
    /** The server needs a newer app (`min_app_api_level` > APP_API_LEVEL). */
    data class AppTooOld(val url: String, val version: VersionInfo) : ProbeResult
}

object Compatibility {
    const val APP_API_LEVEL: Int = BuildConfig.APP_API_LEVEL

    enum class Verdict { OK, SERVER_TOO_OLD, APP_TOO_OLD }

    fun check(v: VersionInfo, appLevel: Int = APP_API_LEVEL): Verdict = when {
        v.apiLevel == null -> Verdict.SERVER_TOO_OLD
        (v.minAppApiLevel ?: 1) > appLevel -> Verdict.APP_TOO_OLD
        else -> Verdict.OK
    }
}

class ServerProbe(private val httpLazy: Lazy<HttpClient>) {
    constructor(http: HttpClient) : this(lazyOf(http))

    private val http: HttpClient get() = httpLazy.value

    suspend fun probe(url: String): ProbeResult = try {
        withTimeout(15_000) {
            coroutineScope {
                val versionCall = async { http.get("$url/api/version") { outisHeaders(null) } }
                val healthCall = async { attempt { http.get("$url/api/health") { outisHeaders(null) } }.getOrNull() }
                val resp = versionCall.await()
                if (!resp.status.isSuccess()) {
                    return@coroutineScope ProbeResult.NotOutis(url, "Server answered ${resp.status.value} for /api/version")
                }
                val info = attempt { resp.decode<VersionInfo>() }.getOrNull()
                    ?: return@coroutineScope ProbeResult.NotOutis(url, "Not an Outis server (no version info)")
                val health = healthCall.await()
                val healthy = health != null && health.status.isSuccess() &&
                    attempt { health.decode<HealthInfo>().status == "healthy" }.getOrDefault(false)
                when (Compatibility.check(info)) {
                    Compatibility.Verdict.SERVER_TOO_OLD -> ProbeResult.ServerTooOld(url, info)
                    Compatibility.Verdict.APP_TOO_OLD -> ProbeResult.AppTooOld(url, info)
                    Compatibility.Verdict.OK -> ProbeResult.Ok(url, info, healthy)
                }
            }
        }
    } catch (e: kotlinx.coroutines.TimeoutCancellationException) {
        ProbeResult.Unreachable(url, "Timed out")
    } catch (e: kotlinx.coroutines.CancellationException) {
        throw e
    } catch (e: Exception) {
        ProbeResult.Unreachable(url, e.userText())
    }
}
