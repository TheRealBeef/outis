package dev.outis.app.core.platform

import dev.outis.app.core.network.ServerUrl

/** Server URL failover rules (design §3.3). Pure Kotlin, unit-tested. Alternates (DataStore `server_urls`, set in
 * Settings) are tried after it, in order, and only when they are safe on ANY network: - https, or - http to the
 * tailnet (`*.ts.net`, 100.64.0.0/10, Tailscale's IPv6 ULA): only reachable through WireGuard, so the token
 * never crosses another network in clear. Plain http to a LAN or public address is never used as a fallback: on
 * a foreign Wi-Fi the same private IP can be someone else's machine, which would receive the device token (Home
 * Assistant CVE-2026-55844). */
object ServerFailover {

    fun isSafeFallback(url: String): Boolean = when (ServerUrl.classify(url)) {
        ServerUrl.Exposure.HTTPS, ServerUrl.Exposure.TAILNET -> true
        ServerUrl.Exposure.PRIVATE_LAN, ServerUrl.Exposure.PUBLIC_HTTP -> false
    }

    /** Primary first, then the normalised, de-duplicated safe alternates, in the given order. */
    fun candidates(primary: String?, alternates: List<String>): List<String> {
        val out = LinkedHashSet<String>()
        primary?.takeIf { it.isNotBlank() }?.let { out += it.trimEnd('/') }
        for (raw in alternates) {
            val url = (ServerUrl.normalise(raw) as? ServerUrl.Result.Ok)?.url ?: continue
            if (isSafeFallback(url)) out += url
        }
        return out.toList()
    }

    /**
     * The first candidate whose health check passes, or null when none does.
     * [healthy] is a fast health probe (`GET /api/health`, a few seconds' timeout).
     */
    suspend fun choose(candidates: List<String>, healthy: suspend (String) -> Boolean): String? {
        for (url in candidates) {
            val ok = try {
                healthy(url)
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                false
            }
            if (ok) return url
        }
        return null
    }
}
