package dev.outis.app.core.network

/**
 * Server address handling for onboarding. Pure Kotlin (no android.net) so it is unit-tested on the JVM.
 */
object ServerUrl {

    sealed interface Result {
        data class Ok(val url: String) : Result
        data class Invalid(val reason: String) : Result
    }

    /**
     * Normalise what the user typed into a base URL with no trailing slash.
     * - Adds `https://` when no scheme is given, except for bare IPs / `host:port`, which get `http://`
     *   (the usual `http://100.x.y.z:7011` tailnet / LAN setups).
     * - Lower-cases scheme and host, drops a trailing `/`, query and fragment.
     * - Keeps a path prefix (reverse proxy under `/outis`).
     */
    fun normalise(input: String): Result {
        var s = input.trim()
        if (s.isEmpty()) return Result.Invalid("Enter the server address")
        if (s.any { it.isWhitespace() }) return Result.Invalid("The address cannot contain spaces")

        val schemeMatch = Regex("^([a-zA-Z][a-zA-Z0-9+.-]*)://").find(s)
        val scheme: String
        if (schemeMatch != null) {
            scheme = schemeMatch.groupValues[1].lowercase()
            s = s.substring(schemeMatch.range.last + 1)
            if (scheme != "http" && scheme != "https") return Result.Invalid("Use an http:// or https:// address")
        } else {
            val hostPart = s.substringBefore('/').substringBefore('?')
            val host = hostOf(hostPart)
            scheme = if (isIpLiteral(host) || host == "localhost" || hostPart.contains(':') && !hostPart.startsWith("[")) {
                "http"
            } else {
                "https"
            }
        }

        s = s.substringBefore('#').substringBefore('?')
        val authority = s.substringBefore('/')
        var path = if (s.contains('/')) s.substring(s.indexOf('/')) else ""
        path = path.trimEnd('/')
        if (authority.isEmpty()) return Result.Invalid("Missing host name")
        if (authority.contains('@')) return Result.Invalid("Do not put a user name in the address")

        val host = hostOf(authority).lowercase()
        if (host.isEmpty()) return Result.Invalid("Missing host name")
        val portPart = portOf(authority)
        if (portPart != null) {
            val port = portPart.toIntOrNull()
            if (port == null || port !in 1..65535) return Result.Invalid("Invalid port")
        }
        if (!host.startsWith("[") && !Regex("^[a-z0-9.-]+$").matches(host)) {
            return Result.Invalid("Invalid host name")
        }
        val hostOut = host
        val portOut = portPart?.let { ":$it" } ?: ""
        return Result.Ok("$scheme://$hostOut$portOut$path")
    }

    /** Host of an authority. */
    fun hostOf(authority: String): String {
        if (authority.startsWith("[")) {
            val end = authority.indexOf(']')
            return if (end > 0) authority.substring(0, end + 1) else authority
        }
        return authority.substringBefore(':')
    }

    private fun portOf(authority: String): String? {
        if (authority.startsWith("[")) {
            val end = authority.indexOf(']')
            val rest = if (end >= 0) authority.substring(end + 1) else ""
            return if (rest.startsWith(":")) rest.substring(1) else null
        }
        return if (authority.contains(':')) authority.substringAfter(':') else null
    }

    fun isHttps(url: String): Boolean = url.startsWith("https://")

    /** Host of a normalised URL. */
    fun hostOfUrl(url: String): String = hostOf(url.substringAfter("://").substringBefore('/')).lowercase()

    enum class Exposure {
        /** https: encrypted by TLS. */
        HTTPS,
        /** http to a Tailscale name (`*.ts.net`) or CGNAT address (100.64.0.0/10): WireGuard encrypts. */
        TAILNET,
        /** http to loopback or a private LAN range: readable on that LAN only. */
        PRIVATE_LAN,
        /** http to anything else: token and chats cross the internet in plain text. Warn. */
        PUBLIC_HTTP,
    }

    fun classify(url: String): Exposure {
        if (isHttps(url)) return Exposure.HTTPS
        val host = hostOfUrl(url).removePrefix("[").removeSuffix("]")
        if (host.endsWith(".ts.net")) return Exposure.TAILNET
        val v4 = parseIpv4(host)
        if (v4 != null) {
            val (a, b) = v4[0] to v4[1]
            return when {
                a == 100 && b in 64..127 -> Exposure.TAILNET
                a == 10 -> Exposure.PRIVATE_LAN
                a == 172 && b in 16..31 -> Exposure.PRIVATE_LAN
                a == 192 && b == 168 -> Exposure.PRIVATE_LAN
                a == 127 -> Exposure.PRIVATE_LAN
                a == 169 && b == 254 -> Exposure.PRIVATE_LAN
                else -> Exposure.PUBLIC_HTTP
            }
        }
        if (host.contains(':')) {
            val h = host.lowercase()
            return when {
                h.startsWith("fd7a:115c:a1e0:") -> Exposure.TAILNET
                h == "::1" -> Exposure.PRIVATE_LAN
                h.startsWith("fc") || h.startsWith("fd") -> Exposure.PRIVATE_LAN
                h.startsWith("fe8") || h.startsWith("fe9") || h.startsWith("fea") || h.startsWith("feb") -> Exposure.PRIVATE_LAN
                else -> Exposure.PUBLIC_HTTP
            }
        }
        if (host == "localhost" || host.endsWith(".local") || host.endsWith(".lan") || host.endsWith(".home.arpa")) {
            return Exposure.PRIVATE_LAN
        }
        if (!host.contains('.')) return Exposure.PRIVATE_LAN
        return Exposure.PUBLIC_HTTP
    }

    fun needsHttpWarning(url: String): Boolean = classify(url) == Exposure.PUBLIC_HTTP

    private fun isIpLiteral(host: String): Boolean = parseIpv4(host) != null || host.startsWith("[")

    private fun parseIpv4(host: String): IntArray? {
        val parts = host.split('.')
        if (parts.size != 4) return null
        val out = IntArray(4)
        for ((i, p) in parts.withIndex()) {
            if (p.isEmpty() || p.length > 3 || !p.all { it.isDigit() }) return null
            val n = p.toInt()
            if (n > 255) return null
            out[i] = n
        }
        return out
    }
}
