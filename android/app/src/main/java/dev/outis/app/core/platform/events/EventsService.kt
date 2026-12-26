package dev.outis.app.core.platform.events

import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.attempt
import android.annotation.SuppressLint
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.ServiceInfo
import android.net.Uri
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import android.os.SystemClock
import android.provider.Settings
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import dev.outis.app.AppContainer
import dev.outis.app.MainActivity
import dev.outis.app.OutisApp
import dev.outis.app.R
import dev.outis.app.core.network.SignedOutException
import dev.outis.app.core.platform.DeepLink
import dev.outis.app.core.platform.DeepLinks
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull
import java.net.URI
import kotlin.random.Random

/**
 * Holds the app's own connection to Outis (`GET /api/events/stream`, SSE), like Home Assistant's local push:
 * no FCM, no relay. A real foreground service (not a WorkManager foreground worker, which Android 16 job
 * quotas may cut) with an ongoing low-importance "Connected to <server>" notification.
 *
 * Foreground service type: `remoteMessaging` on Android 14+ (relays messages from the user's server; no time
 * limit; may start from BOOT_COMPLETED). On Android 9-13 it starts without a type: types are not enforced there
 * and none of the typed limits exist. Never `dataSync`: Android 15 caps it at 6 h per 24 h and forbids starting
 * it from BOOT_COMPLETED.
 *
 * Battery ([ConnectionPolicy]): the client sends nothing of its own; the server's comment heartbeat comes every
 * 5 min and a stream silent for 11 min is dead, checked lazily on wakes. No wakelock while idle; a <= 10 s
 * partial wakelock only while handling a received event. The FGS process state keeps network access in Doze and
 * incoming data wakes the CPU; if the socket still drops, the 15-minute poll and `?after=` catch up.
 */
class EventsService : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val policy = ConnectionPolicy()
    private val backoff = ReconnectBackoff(policy)

    /** Null until the account and the network have reported. */
    private val conditions = MutableStateFlow<ConnectionConditions?>(null)
    private val screenOn = MutableStateFlow(true)
    private val batterySaver = MutableStateFlow(false)
    /** Retry now (network change, screen on): cuts a backoff wait short. */
    private val kick = MutableSharedFlow<Unit>(extraBufferCapacity = 1)

    private var container: AppContainer? = null
    private var receiver: BroadcastReceiver? = null
    private var serverName: String = "Outis"
    @Volatile private var watchdog: StreamWatchdog? = null
    @Volatile private var connection: Job? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        LiveEvents.serviceRunning = true
        if (!goForeground("Connecting")) {
            stopSelf()
            return
        }
        val c = (application as? OutisApp)?.container ?: run { stopSelf(); return }
        container = c
        c.network.acquire()
        watchPower()
        scope.launch {
            combine(
                combine(c.store.account.map { it.isSignedIn to it.serverUrl }, EventsController.pausedFlow(c)) { a, p -> Triple(a.first, a.second, p) },
                EventDispatcher.modeFlow(c),
                c.network.snapshot,
                screenOn,
                batterySaver,
            ) { acc, mode, net, screen, saver ->
                serverName = acc.second?.let { attempt { URI(it).host }.getOrNull() } ?: "Outis"
                ConnectionConditions(
                    signedIn = acc.first, mode = mode, hasNetwork = net.hasNetwork, screenOn = screen,
                    unmetered = net.unmetered, vpnUp = net.vpn,
                    serverOnTailnet = ConnectionPolicy.isTailnet(acc.second), batterySaver = saver,
                    networkKey = net.networkKey, pausedByUser = acc.third,
                )
            }.distinctUntilChanged().collect { next ->
                val prev = conditions.value
                if (policy.resetsBackoff(prev, next)) onWake(networkChanged = prev?.networkKey != next.networkKey)
                conditions.value = next
            }
        }
        scope.launch { LiveEvents.wakes.collect { checkLiveness() } }
        scope.launch {
            while (true) {
                delay(policy.livenessTickMs)
                checkLiveness()
            }
        }
        scope.launch { run(c) }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_DISCONNECT) {
            scope.launch {
                container?.let { EventsController.setPaused(it, true) }
                stopSelf()
            }
        }
        return START_STICKY
    }

    override fun onDestroy() {
        scope.cancel()
        container?.network?.release()
        attempt { receiver?.let { unregisterReceiver(it) } }
        LiveEvents.serviceRunning = false
        LiveEvents.setState(ConnectionState.Off("Stopped"))
        super.onDestroy()
    }

    // ── connection ──────────────────────────────────────────────────

    private suspend fun run(c: AppContainer) {
        conditions.map { cond -> cond?.let { Triple(policy.wantsService(it), policy.shouldConnect(it), policy.pauseReason(it)) } }
            .distinctUntilChanged()
            .collectLatest { d ->
                val (wants, connect, why) = d ?: return@collectLatest
                when {
                    !wants -> {
                        LiveEvents.setState(ConnectionState.Off(why ?: "Off"))
                        stopSelf()
                    }
                    !connect -> setState(ConnectionState.Paused(why ?: "Paused"))
                    else -> loop(c)
                }
            }
    }

    private suspend fun loop(c: AppContainer) {
        while (true) {
            val features = c.api.serverFeaturesOrNull() ?: c.shellPrefs.featuresNow()
            if (features.isNotEmpty() && !EventDispatcher.streamOffered(features)) {
                setState(ConnectionState.Off("This server has no live connection yet; the app checks every 15 minutes"))
                stopSelf()
                return
            }
            val started = SystemClock.elapsedRealtime()
            var error: String? = null
            var cause: String? = null
            try {
                coroutineScope {
                    val job = launch { connectOnce(c, features) }
                    connection = job
                    job.join()
                    error = if (job.isCancelled) "Connection dropped" else "Server closed the connection"
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: SignedOutException) {
                LiveEvents.setState(ConnectionState.Off("Signed out"))
                stopSelf()
                return
            } catch (e: Exception) {
                error = e.userText("Connection lost")
                cause = e.toString()
            } finally {
                connection = null
            }
            Log.i(TAG, "events stream ended: ${cause ?: error}")
            if (SystemClock.elapsedRealtime() - started >= policy.stableAfterMs) backoff.reset()
            val wait = backoff.next(Random.nextDouble())
            setState(ConnectionState.Reconnecting(backoff.attempt, wait, error))
            withTimeoutOrNull(wait) { kick.first() }
        }
    }

    private class DeadStream : Exception("No data from the server for 11 minutes")

    private suspend fun connectOnce(c: AppContainer, features: Set<String>) {
        setState(ConnectionState.Connecting)
        val after = EventDispatcher.cursor(c)
        val wd = policy.watchdog(SystemClock::elapsedRealtime)
        watchdog = wd
        try {
            c.api.sse(
                "/api/events/stream",
                params = mapOf("after" to after),
                headers = after?.let { mapOf("Last-Event-ID" to it) }.orEmpty(),
                onOpen = {
                    wd.touch()
                    backoff.reset()
                    setState(ConnectionState.Connected(System.currentTimeMillis()))
                },
                onLine = { wd.touch() },
            ).collect { msg ->
                LiveEvents.touched(System.currentTimeMillis())
                val e = AppEvents.parse(msg) ?: return@collect
                if (e is AppEvent.Ping) return@collect
                withEventWakelock {
                    if (e is AppEvent.Unknown) EventDispatcher.advanceCursor(c, e.feedId)
                    else EventDispatcher.handle(applicationContext, c, e, features)
                }
            }
        } finally {
            watchdog = null
        }
    }

    /** A dead stream (no byte for [ConnectionPolicy.deadAfterMs]) is torn down; the loop reconnects. */
    private fun checkLiveness() {
        val wd = watchdog ?: return
        if (wd.isDead()) {
            Log.i(TAG, "events stream silent for ${wd.silentForMs() / 1000} s: reconnecting")
            connection?.cancel(CancellationException("dead stream", DeadStream()))
        }
    }

    /**
     * Network change or screen on: retry at once if waiting. With a live stream on a new network, one cheap
     * `/api/health` probe first: the tunnel often survives roaming, so tear down only when it fails.
     */
    private fun onWake(networkChanged: Boolean) {
        backoff.reset()
        kick.tryEmit(Unit)
        checkLiveness()
        val c = container ?: return
        val live = connection ?: return
        if (!networkChanged) return
        scope.launch {
            val ok = withTimeoutOrNull(policy.probeTimeoutMs) { attempt { c.api.get("/api/health") }.isSuccess } ?: false
            if (!ok && connection === live) live.cancel(CancellationException("network changed"))
        }
    }

    private suspend fun <T> withEventWakelock(block: suspend () -> T): T {
        val wl = attempt {
            getSystemService(PowerManager::class.java)?.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "outis:event")
                ?.apply { setReferenceCounted(false); acquire(policy.eventWakeMs) }
        }.getOrNull()
        try {
            return block()
        } finally {
            attempt { if (wl?.isHeld == true) wl.release() }
        }
    }

    private fun setState(s: ConnectionState) {
        LiveEvents.setState(s)
        val line = when (s) {
            is ConnectionState.Connected -> "Connected to $serverName"
            ConnectionState.Connecting -> "Connecting to $serverName"
            is ConnectionState.Reconnecting -> "Reconnecting to $serverName"
            is ConnectionState.Paused -> s.reason
            is ConnectionState.Off -> s.reason
        }
        updateForeground(line)
    }

    // ── platform signals ────────────────────────────────────────────

    private fun watchPower() {
        val pm = getSystemService(PowerManager::class.java)
        screenOn.value = pm?.isInteractive ?: true
        batterySaver.value = pm?.isPowerSaveMode ?: false
        val r = object : BroadcastReceiver() {
            override fun onReceive(context: Context, intent: Intent) {
                when (intent.action) {
                    Intent.ACTION_SCREEN_ON -> screenOn.value = true
                    Intent.ACTION_SCREEN_OFF -> screenOn.value = false
                    PowerManager.ACTION_POWER_SAVE_MODE_CHANGED -> batterySaver.value = pm?.isPowerSaveMode ?: false
                }
            }
        }
        val filter = IntentFilter().apply {
            addAction(Intent.ACTION_SCREEN_ON)
            addAction(Intent.ACTION_SCREEN_OFF)
            addAction(PowerManager.ACTION_POWER_SAVE_MODE_CHANGED)
        }
        ContextCompat.registerReceiver(this, r, filter, ContextCompat.RECEIVER_NOT_EXPORTED)
        receiver = r
    }

    // ── foreground notification ─────────────────────────────────────

    @SuppressLint("MissingPermission")
    private fun updateForeground(line: String) {
        attempt { NotificationManagerCompat.from(this).notify(NOTIFICATION_ID, build(line)) }
    }

    private fun goForeground(line: String): Boolean = try {
        ensureChannel(this)
        val n = build(line)
        if (Build.VERSION.SDK_INT >= 34) {
            startForeground(NOTIFICATION_ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_REMOTE_MESSAGING)
        } else {
            startForeground(NOTIFICATION_ID, n)
        }
        EventsController.clearRestricted(this)
        true
    } catch (e: Exception) {
        Log.w(TAG, "could not start the events connection: $e")
        EventsController.restricted(this)
        false
    }

    private fun build(line: String): Notification {
        val hide = PendingIntent.getActivity(this, 1, channelSettingsIntent(this),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val settings = PendingIntent.getActivity(this, 2,
            Intent(Intent.ACTION_VIEW, Uri.parse(DeepLinks.build(DeepLink.Feature("settings"))), this, MainActivity::class.java)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val disconnect = PendingIntent.getService(this, 3, Intent(this, EventsService::class.java).setAction(ACTION_DISCONNECT),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_stat_outis)
            .setContentTitle(line)
            .setContentText("Tap to hide this notification (turn its channel off); the connection stays")
            .setContentIntent(hide)
            .setOngoing(true)
            .setSilent(true)
            .setOnlyAlertOnce(true)
            .setShowWhen(false)
            .setPriority(NotificationCompat.PRIORITY_LOW)
            .setCategory(NotificationCompat.CATEGORY_SERVICE)
            .setForegroundServiceBehavior(NotificationCompat.FOREGROUND_SERVICE_DEFERRED)
            .addAction(0, "Settings", settings)
            .addAction(0, "Disconnect", disconnect)
            .build()
    }

    companion object {
        private const val TAG = "OutisEvents"
        const val CHANNEL_ID = "connection"
        const val ISSUES_CHANNEL_ID = "connection_issues"
        const val ACTION_DISCONNECT = "dev.outis.app.events.DISCONNECT"
        private const val NOTIFICATION_ID = 0x0C0C

        fun ensureChannel(context: Context) {
            val nm = context.getSystemService(NotificationManager::class.java) ?: return
            nm.createNotificationChannel(NotificationChannel(CHANNEL_ID, "Connection", NotificationManager.IMPORTANCE_LOW).apply {
                description = "Shown while the app holds its connection to Outis. Turn this channel off to hide it; the connection stays."
                setShowBadge(false)
            })
            nm.createNotificationChannel(NotificationChannel(ISSUES_CHANNEL_ID, "Connection problems", NotificationManager.IMPORTANCE_DEFAULT).apply {
                description = "Android refused to start the connection to Outis"
            })
        }

        /** System settings of the connection channel (where the user hides it). */
        fun channelSettingsIntent(context: Context): Intent =
            Intent(Settings.ACTION_CHANNEL_NOTIFICATION_SETTINGS)
                .putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName)
                .putExtra(Settings.EXTRA_CHANNEL_ID, CHANNEL_ID)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    }
}
