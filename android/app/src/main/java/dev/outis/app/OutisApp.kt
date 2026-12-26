package dev.outis.app

import dev.outis.app.core.ui.attempt
import android.app.Application
import androidx.lifecycle.DefaultLifecycleObserver
import androidx.lifecycle.LifecycleOwner
import androidx.lifecycle.ProcessLifecycleOwner
import kotlinx.coroutines.launch
import dev.outis.app.core.data.cache.OutboxWorker
import dev.outis.app.core.platform.AppLock
import dev.outis.app.core.platform.Notifier
import dev.outis.app.core.platform.NotifyPollWorker
import dev.outis.app.core.platform.events.EventsController
import dev.outis.app.core.platform.events.EventsService

class OutisApp : Application() {
    lateinit var container: AppContainer
        private set

    override fun onCreate() {
        super.onCreate()
        // starts the platform's background loads, so first-frame reads (theme, lock, chat view) don't block Main
        for (n in EARLY_PREFS) getSharedPreferences(n, MODE_PRIVATE)
        container = AppContainer(this)
        Notifier.ensureChannels(this)
        EventsService.ensureChannel(this)
        container.connectivity.start()
        appScope.launch { dev.outis.app.core.platform.AppSpecStore.follow(container) }
        attempt {
            NotifyPollWorker.schedule(this)
            OutboxWorker.kick(this)
        }
        EventsController.watch(this, container)
        ProcessLifecycleOwner.get().lifecycle.addObserver(object : DefaultLifecycleObserver {
            override fun onStop(owner: LifecycleOwner) {
                AppLock.onBackground()
                container.network.release()
            }

            override fun onStart(owner: LifecycleOwner) {
                container.network.acquire()
                container.connectivity.retry()
                // In the foreground a start is always allowed: restart a connection Android refused earlier.
                appScope.launch { EventsController.onForeground(this@OutisApp, container) }
                appScope.launch { dev.outis.app.core.platform.AppSpecStore.refresh(container) }
            }
        })
    }

    private companion object {
        val EARLY_PREFS = arrayOf("outis_theme_cache", "outis_lock_cache", "outis_chat_view")
    }

    private val appScope = kotlinx.coroutines.CoroutineScope(kotlinx.coroutines.SupervisorJob() + kotlinx.coroutines.Dispatchers.IO)
}
