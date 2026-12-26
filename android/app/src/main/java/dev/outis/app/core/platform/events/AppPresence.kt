package dev.outis.app.core.platform.events

import dev.outis.app.core.ui.attempt
import android.app.Activity
import android.app.Application
import android.os.Bundle
import dev.outis.app.AppContainer
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.launch
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/**
 * The app is in the foreground (an activity started), for [NotifyRules.delivery]. Counted from the activity
 * callbacks so leaving the app counts at once: ProcessLifecycleOwner waits 700 ms before ON_STOP, and an
 * approval landing in that gap became an in-app alert nobody saw (e2e approvalAllowOnceResumesTheTurn).
 */
object AppForeground {
    private val _on = MutableStateFlow(false)
    val on: StateFlow<Boolean> = _on.asStateFlow()
    private var started = 0

    fun set(foreground: Boolean) {
        _on.value = foreground
    }

    /** Call once (EventsController.watch). A rotation stops and restarts the activity without leaving. */
    fun watch(app: Application) {
        app.registerActivityLifecycleCallbacks(object : Application.ActivityLifecycleCallbacks {
            override fun onActivityStarted(activity: Activity) {
                started++
                set(true)
            }

            override fun onActivityStopped(activity: Activity) {
                started = (started - 1).coerceAtLeast(0)
                if (started == 0 && !activity.isChangingConfigurations) set(false)
            }

            override fun onActivityCreated(activity: Activity, state: Bundle?) = Unit
            override fun onActivityResumed(activity: Activity) = Unit
            override fun onActivityPaused(activity: Activity) = Unit
            override fun onActivitySaveInstanceState(activity: Activity, state: Bundle) = Unit
            override fun onActivityDestroyed(activity: Activity) = Unit
        })
    }
}

/**
 * Tells the server when the app comes to the foreground / goes to the background (`POST /api/events/presence
 * {foreground}`, src/notify/routes/events.py; feature `app_presence`), so the server knows what the app shows on
 * screen. Battery: only on those transitions and on a stream (re)connect while open ([NotifyRules.presenceReport]);
 * never a keepalive. The server forgets the device when its stream closes.
 */
object AppPresence {
    const val PATH = "/api/events/presence"
    const val FEATURE = "app_presence"

    /** Call once on the main thread (EventsController.watch, from OutisApp.onCreate). */
    fun watch(c: AppContainer, scope: CoroutineScope) {
        (c.appContext as? Application)?.let(AppForeground::watch)
        scope.launch {
            var was = false
            AppForeground.on.collect { fg ->
                if (was && !fg) EventDispatcher.flushUnseenAlerts(c.appContext, c)
                was = fg
            }
        }
        scope.launch {
            var prev: Pair<Boolean, Boolean>? = null
            combine(AppForeground.on, LiveEvents.state) { fg, s -> fg to (s is ConnectionState.Connected) }
                .distinctUntilChanged()
                .collect { now ->
                    val report = NotifyRules.presenceReport(prev, now)
                    prev = now
                    if (report != null) send(c, report)
                }
        }
    }

    private suspend fun send(c: AppContainer, foreground: Boolean) {
        val features = attempt { c.api.serverFeaturesOrNull() }.getOrNull() ?: c.shellPrefs.featuresNow()
        if (FEATURE !in features) return
        attempt { c.api.postJson(PATH, buildJsonObject { put("foreground", foreground) }) }
    }
}
