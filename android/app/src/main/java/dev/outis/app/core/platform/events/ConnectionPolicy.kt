package dev.outis.app.core.platform.events

import dev.outis.app.core.network.ServerUrl

/**
 * When the app holds its own connection to Outis (`GET /api/events/stream`), modelled on Home Assistant's
 * local push setting. Stored in ShellPrefs `events_mode` by [key]. [cost] is the one-line price shown in Settings.
 */
enum class ConnectionMode(val key: String, val label: String, val cost: String) {
    NEVER("never", "Never", "No live connection: new things arrive with the 15-minute check."),
    SCREEN_ON("screen_on", "While the screen is on", "Delays up to 15 min while the screen is off."),
    UNMETERED("unmetered", "On unmetered networks", "Live on Wi-Fi and other unmetered networks; up to 15 min late elsewhere."),
    ALWAYS("always", "Always", "About 1-3% battery a day on mobile data, less on Wi-Fi."),
    ;

    companion object {
        /** Always: there is no FCM fallback (Home Assistant's minimal build does the same). */
        val DEFAULT = ALWAYS
        fun from(key: String?): ConnectionMode = entries.firstOrNull { it.key == key } ?: DEFAULT
    }
}

/** What the platform knows right now. */
data class ConnectionConditions(
    val signedIn: Boolean = false,
    val mode: ConnectionMode = ConnectionMode.DEFAULT,
    val hasNetwork: Boolean = false,
    /** `PowerManager.isInteractive`. */
    val screenOn: Boolean = true,
    /** `NET_CAPABILITY_NOT_METERED` on the default network (no SSID, no location permission). */
    val unmetered: Boolean = false,
    /** The default network has VPN transport (Tailscale up). */
    val vpnUp: Boolean = false,
    /** The server URL is a tailnet address: dial only with a VPN up. */
    val serverOnTailnet: Boolean = false,
    /** Battery Saver: behave as [ConnectionMode.SCREEN_ON]. */
    val batterySaver: Boolean = false,
    /** `Network.networkHandle` of the default network; a change resets the backoff. */
    val networkKey: Long? = null,
    /** "Disconnect" from the ongoing notification: off until the app is opened again. */
    val pausedByUser: Boolean = false,
)

/** Every interval and rule of the events connection (pure; ConnectionPolicyTest). Liveness is checked lazily on
 * wakes (screen on, network change, poll worker, incoming data) and on a coarse [livenessTickMs] coroutine
 * delay, never with alarms or wakelocks. */
data class ConnectionPolicy(
    /** src/constants.py EVENTS_HEARTBEAT_SECONDS (spec `events.heartbeat_seconds`). */
    val serverHeartbeatMs: Long = dev.outis.app.core.network.AppSpecs.current.heartbeatSeconds * 1000L,
    val deadAfterMs: Long = serverHeartbeatMs * 2 + 60_000,
    val livenessTickMs: Long = 120_000,
    /** Reconnect delays; the last one repeats. */
    val backoffStepsMs: List<Long> = listOf(2_000, 5_000, 10_000, 30_000, 60_000, 120_000, 300_000),
    val backoffMaxMs: Long = 300_000,
    /** +-20 % jitter. */
    val jitter: Double = 0.2,
    /** A connection that stayed up this long resets the backoff. */
    val stableAfterMs: Long = 60_000,
    /** The health probe on a network change (the tunnel IP often survives roaming). */
    val probeTimeoutMs: Long = 5_000,
    /** A partial wakelock while handling one received event, at most this long. */
    val eventWakeMs: Long = 10_000,
) {
    /** The mode in effect: Battery Saver turns Always / Unmetered into Screen on. */
    fun effectiveMode(c: ConnectionConditions): ConnectionMode =
        if (c.batterySaver && c.mode != ConnectionMode.NEVER) ConnectionMode.SCREEN_ON else c.mode

    /** Whether the connection should be open under [c]. */
    fun shouldConnect(c: ConnectionConditions): Boolean {
        if (!wantsService(c) || !c.hasNetwork) return false
        if (c.serverOnTailnet && !c.vpnUp) return false
        return when (effectiveMode(c)) {
            ConnectionMode.NEVER -> false
            ConnectionMode.SCREEN_ON -> c.screenOn
            ConnectionMode.UNMETERED -> c.unmetered
            ConnectionMode.ALWAYS -> true
        }
    }

    /** Whether the foreground service should run at all (it may sit paused, e.g. screen off). */
    fun wantsService(c: ConnectionConditions): Boolean = c.signedIn && c.mode != ConnectionMode.NEVER && !c.pausedByUser

    /** Why it is not connected, for the status line; null when it should be. */
    fun pauseReason(c: ConnectionConditions): String? = when {
        !c.signedIn -> "Signed out"
        c.mode == ConnectionMode.NEVER -> "Off"
        c.pausedByUser -> "Disconnected until you open the app"
        !c.hasNetwork -> "Waiting for a network"
        c.serverOnTailnet && !c.vpnUp -> "Waiting for Tailscale"
        effectiveMode(c) == ConnectionMode.SCREEN_ON && !c.screenOn ->
            if (c.batterySaver && c.mode != ConnectionMode.SCREEN_ON) "Battery Saver: paused while the screen is off" else "Paused while the screen is off"
        effectiveMode(c) == ConnectionMode.UNMETERED && !c.unmetered -> "Paused: metered network"
        else -> null
    }

    /** A new default network or the screen coming on resets the backoff and retries at once. */
    fun resetsBackoff(old: ConnectionConditions?, new: ConnectionConditions): Boolean =
        old != null && ((new.networkKey != null && new.networkKey != old.networkKey) || (new.screenOn && !old.screenOn) ||
            (new.vpnUp && !old.vpnUp))

    /** Delay before reconnect attempt [attempt] (0 = the first retry), [random] in [0, 1]: step +- [jitter]. */
    fun backoffMs(attempt: Int, random: Double): Long {
        val base = minOf(backoffMaxMs, backoffStepsMs[attempt.coerceIn(0, backoffStepsMs.lastIndex)])
        val factor = 1 + jitter * (2 * random.coerceIn(0.0, 1.0) - 1)
        return (base * factor).toLong()
    }

    fun watchdog(clock: () -> Long): StreamWatchdog = StreamWatchdog(deadAfterMs, clock)

    companion object {
        /** `*.ts.net`, 100.64.0.0/10 or Tailscale's IPv6 range, whatever the scheme. */
        fun isTailnet(url: String?): Boolean {
            if (url.isNullOrBlank()) return false
            val host = ServerUrl.hostOfUrl(url)
            if (host.endsWith(".ts.net")) return true
            return ServerUrl.classify("http://$host") == ServerUrl.Exposure.TAILNET
        }
    }
}

/** Retry counter over [ConnectionPolicy.backoffMs]. */
class ReconnectBackoff(private val policy: ConnectionPolicy) {
    var attempt: Int = 0
        private set

    fun next(random: Double): Long = policy.backoffMs(attempt, random).also { attempt++ }
    fun reset() {
        attempt = 0
    }
}

/**
 * Dead-stream check: every byte read calls [touch]; [isDead] once nothing came for [deadAfterMs].
 * [clock] must count deep sleep (`SystemClock.elapsedRealtime`), so a phone waking from doze sees the gap.
 */
class StreamWatchdog(private val deadAfterMs: Long, private val clock: () -> Long) {
    @Volatile var lastAt: Long = clock()
        private set

    fun touch() {
        lastAt = clock()
    }

    fun silentForMs(): Long = clock() - lastAt
    fun isDead(): Boolean = silentForMs() >= deadAfterMs
}
