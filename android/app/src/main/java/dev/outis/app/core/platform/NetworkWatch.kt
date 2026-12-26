package dev.outis.app.core.platform

import dev.outis.app.core.ui.attempt
import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/**
 * The default network as the app cares about it. Bandwidth and signal changes are not in here, so a
 * StateFlow of it changes only on real network or validation changes.
 */
data class NetSnapshot(
    val hasNetwork: Boolean = false,
    /** `Network.networkHandle` of the default network (changes on Wi-Fi <-> mobile and VPN up / down). */
    val networkKey: Long? = null,
    val validated: Boolean = false,
    val vpn: Boolean = false,
    /** `NET_CAPABILITY_NOT_METERED` ("Unmetered" connection mode; no SSID, no location permission). */
    val unmetered: Boolean = false,
) {
    /** What warrants re-probing the server URLs. */
    val probeKey: List<Any?> get() = listOf(hasNetwork, networkKey, validated, vpn)

    companion object {
        fun of(network: Network?, caps: NetworkCapabilities?): NetSnapshot {
            if (network == null || caps == null) return NetSnapshot()
            return NetSnapshot(
                hasNetwork = caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET),
                networkKey = network.networkHandle,
                validated = caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED),
                vpn = caps.hasTransport(NetworkCapabilities.TRANSPORT_VPN),
                unmetered = caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_METERED),
            )
        }
    }
}

/**
 * The one default-network callback of the app, shared by [ConnectivityMonitor] (banner + failover) and the
 * events connection service. Registered only while someone holds it ([acquire] / [release]): the app in the
 * foreground, or the connection service running. Otherwise nothing listens.
 */
class NetworkWatch(private val context: Context) {
    private val _snapshot = MutableStateFlow(NetSnapshot())
    val snapshot: StateFlow<NetSnapshot> = _snapshot.asStateFlow()
    private var holders = 0
    private var callback: ConnectivityManager.NetworkCallback? = null

    private val cm: ConnectivityManager? get() = context.getSystemService(ConnectivityManager::class.java)

    /** Reads the current default network now (also when nobody holds the watch). */
    fun current(): NetSnapshot {
        val m = cm ?: return NetSnapshot(hasNetwork = true)
        val n = m.activeNetwork
        return NetSnapshot.of(n, n?.let { m.getNetworkCapabilities(it) })
    }

    @Synchronized
    fun acquire() {
        holders++
        if (callback != null) return
        _snapshot.value = current()
        val cb = object : ConnectivityManager.NetworkCallback() {
            override fun onCapabilitiesChanged(network: Network, caps: NetworkCapabilities) {
                _snapshot.value = NetSnapshot.of(network, caps)
            }

            override fun onLost(network: Network) {
                if (_snapshot.value.networkKey == network.networkHandle) _snapshot.value = NetSnapshot()
            }
        }
        attempt { cm?.registerDefaultNetworkCallback(cb) }.onSuccess { callback = cb }
    }

    @Synchronized
    fun release() {
        holders = (holders - 1).coerceAtLeast(0)
        if (holders > 0) return
        callback?.let { cb -> attempt { cm?.unregisterNetworkCallback(cb) } }
        callback = null
    }
}
