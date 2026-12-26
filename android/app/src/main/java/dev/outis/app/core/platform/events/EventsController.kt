package dev.outis.app.core.platform.events

import dev.outis.app.core.ui.attempt
import android.annotation.SuppressLint
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.PowerManager
import android.provider.Settings
import android.util.Log
import androidx.core.content.ContextCompat
import dev.outis.app.AppContainer
import dev.outis.app.OutisApp
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull

/**
 * Starts and stops [EventsService]: on when signed in, the mode is not Never and the server offers
 * `events_stream` (or its features are not known yet); off on sign-out, a 401 (the token is cleared, so the
 * account flow says signed out), mode Never, or a server without the stream.
 */
object EventsController {
    private const val TAG = "OutisEvents"
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)

    private const val KEY_PAUSED = "events_paused"
    private const val RESTRICTED_ID = 0x0C0D

    /** Watches the account, the mode, "Disconnect" and the server features for the process lifetime (OutisApp). */
    fun watch(context: Context, c: AppContainer) {
        val app = context.applicationContext
        AppPresence.watch(c, scope)
        scope.launch {
            combine(
                c.store.account.map { it.isSignedIn },
                EventDispatcher.modeFlow(c),
                pausedFlow(c),
                c.shellPrefs.serverFeatures,
            ) { signedIn, mode, paused, features -> wanted(signedIn, mode, paused, features) }
                .distinctUntilChanged()
                .collect { on -> if (on) start(app) else stop(app) }
        }
    }

    fun wanted(signedIn: Boolean, mode: ConnectionMode, paused: Boolean, features: Set<String>): Boolean =
        ConnectionPolicy().wantsService(ConnectionConditions(signedIn = signedIn, mode = mode, pausedByUser = paused)) &&
            (features.isEmpty() || EventDispatcher.streamOffered(features))

    suspend fun wantedNow(c: AppContainer): Boolean =
        wanted(c.store.current().isSignedIn, EventDispatcher.mode(c), pausedFlow(c).first(), c.shellPrefs.featuresNow())

    /** "Disconnect" on the ongoing notification: off until the app is next opened. */
    fun pausedFlow(c: AppContainer) = c.shellPrefs.stringFlow(KEY_PAUSED).map { it == "1" }
    suspend fun setPaused(c: AppContainer, paused: Boolean) = c.shellPrefs.putString(KEY_PAUSED, if (paused) "1" else null)

    /** The app came to the foreground: clear "Disconnect" and (re)start; a start is always allowed now. */
    suspend fun onForeground(context: Context, c: AppContainer) {
        setPaused(c, false)
        ensure(context, c)
    }

    /** Starts the service if wanted (app start / foreground, boot, update, the 15-minute poll). */
    suspend fun ensure(context: Context, c: AppContainer) {
        if (wantedNow(c)) start(context.applicationContext)
    }

    /**
     * Android 12+ refuses a foreground service start from the background unless an exemption applies
     * (app visible, BOOT_COMPLETED / MY_PACKAGE_REPLACED, battery optimisation off). A refusal is fine:
     * the poll covers it until the app is next opened.
     */
    fun start(context: Context) {
        try {
            ContextCompat.startForegroundService(context, Intent(context, EventsService::class.java))
        } catch (e: Exception) {
            Log.w(TAG, "events connection not started: $e")
            restricted(context)
        }
    }

    /**
     * Android refused the foreground start (12+ background-start rule): say so once on the issues channel,
     * as Home Assistant does. The tap opens the battery settings, where turning optimisation off lifts it.
     */
    @SuppressLint("MissingPermission")
    fun restricted(context: Context) {
        LiveEvents.setState(ConnectionState.Off("Connection restricted by Android; open the app or allow background use"))
        if (!dev.outis.app.core.platform.Notifier.canPost(context)) return
        // Once a day at most (the 15-minute watchdog would otherwise repeat it).
        val sp = context.getSharedPreferences("outis_events_notice", Context.MODE_PRIVATE)
        val now = System.currentTimeMillis()
        if (now - sp.getLong("restricted_at", 0L) < 24 * 3_600_000L) return
        sp.edit().putLong("restricted_at", now).apply()
        EventsService.ensureChannel(context)
        val pi = android.app.PendingIntent.getActivity(context, RESTRICTED_ID, batterySettingsIntent(),
            android.app.PendingIntent.FLAG_IMMUTABLE or android.app.PendingIntent.FLAG_UPDATE_CURRENT)
        val n = androidx.core.app.NotificationCompat.Builder(context, EventsService.ISSUES_CHANNEL_ID)
            .setSmallIcon(dev.outis.app.R.drawable.ic_stat_outis)
            .setContentTitle("Connection restricted — open settings")
            .setContentText("Android stopped Outis from staying connected. Allow background use, or open the app.")
            .setContentIntent(pi)
            .setAutoCancel(true)
            .setOnlyAlertOnce(true)
            .build()
        attempt { androidx.core.app.NotificationManagerCompat.from(context).notify(RESTRICTED_ID, n) }
    }

    fun clearRestricted(context: Context) = attempt { androidx.core.app.NotificationManagerCompat.from(context).cancel(RESTRICTED_ID) }

    fun stop(context: Context) {
        attempt { context.stopService(Intent(context, EventsService::class.java)) }
        if (LiveEvents.state.value !is ConnectionState.Off) LiveEvents.setState(ConnectionState.Off("Off"))
    }

    // ── Battery optimisation (Doze) ─────────────────────────────────

    fun ignoringBatteryOptimizations(context: Context): Boolean =
        context.getSystemService(PowerManager::class.java)?.isIgnoringBatteryOptimizations(context.packageName) ?: false

    /**
     * The system dialog "Let app always run in background?". Allowed for this app: it holds a self-hosted
     * real-time connection instead of FCM (Android's "acceptable use cases" for the exemption), and it is not
     * on Google Play. Explain first; the caller shows the explanation.
     */
    @SuppressLint("BatteryLife")
    fun batteryExemptionIntent(context: Context): Intent =
        Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:${context.packageName}"))
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)

    /** The list of exempt apps, when the direct dialog is not available. */
    fun batterySettingsIntent(): Intent =
        Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
}

/** BOOT_COMPLETED and MY_PACKAGE_REPLACED: start the connection (both are exempt from the background-start limit). */
class EventsBootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != Intent.ACTION_BOOT_COMPLETED && intent.action != Intent.ACTION_MY_PACKAGE_REPLACED) return
        val c = (context.applicationContext as? OutisApp)?.container ?: return
        val pending = goAsync()
        CoroutineScope(Dispatchers.IO).launch {
            try {
                withTimeoutOrNull(8_000) { c.store.account.first() }
                EventsController.ensure(context, c)
                dev.outis.app.core.platform.NotifyPollWorker.schedule(context)
            } finally {
                pending.finish()
            }
        }
    }
}
