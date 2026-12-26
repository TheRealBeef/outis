package dev.outis.app.core.ui

import android.content.Context
import android.view.WindowManager
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.height
import dev.outis.app.core.ui.components.PrimaryButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.unit.dp
import androidx.fragment.app.FragmentActivity
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import dev.outis.app.AppContainer
import dev.outis.app.core.platform.AppLock
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking

/**
 * A synchronous mirror of the DataStore `biometric_lock` flag, so an activity can decide the lock
 * before its first frame (no flash of content). Kept in step by [AppLockGate.watch].
 */
object LockCache {
    private const val PREFS = "outis_lock_cache"
    private const val KEY = "biometric_lock"

    private fun prefs(ctx: Context) = ctx.applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    fun get(ctx: Context): Boolean? = prefs(ctx).let { if (it.contains(KEY)) it.getBoolean(KEY, false) else null }

    fun set(ctx: Context, on: Boolean) {
        if (get(ctx) != on) prefs(ctx).edit().putBoolean(KEY, on).apply()
    }
}

/**
 * The app lock for any activity that shows app content (MainActivity, ShareActivity,
 * QuickCaptureActivity). [AppLock] holds the process-wide state; this decides it on resume and
 * draws the lock over the content ([LockOverlay]) so the content keeps its state.
 */
object AppLockGate {
    /** From onCreate: keeps [LockCache] equal to the setting while the activity is started. */
    fun watch(activity: FragmentActivity, container: AppContainer) {
        activity.lifecycleScope.launch {
            activity.repeatOnLifecycle(Lifecycle.State.STARTED) {
                container.shellPrefs.biometricLock.collect { LockCache.set(activity, it) }
            }
        }
    }

    /**
     * From onResume: decides the lock now, from the cached flag (before the first frame), and asks
     * for the fingerprint when it just locked. The DataStore read only corrects a stale cache. The
     * first run after an update has no cache yet: then the setting is read once, blocking.
     */
    fun onResume(activity: FragmentActivity, container: AppContainer) {
        val cached = LockCache.get(activity)
            ?: dev.outis.app.core.ui.attemptBlocking { runBlocking { container.shellPrefs.biometricLockNow() } }.getOrDefault(false)
                .also { LockCache.set(activity, it) }
        val justLocked = AppLock.onForeground(cached, cached && AppLock.canAuthenticate(activity))
        if (justLocked) AppLock.prompt(activity)
        activity.lifecycleScope.launch {
            val enabled = attempt { container.shellPrefs.biometricLockNow() }.getOrDefault(cached)
            if (enabled != cached) {
                LockCache.set(activity, enabled)
                if (!enabled) AppLock.onForeground(enabled = false, canAuthenticate = false)
            }
        }
    }
}

/**
 * Draws [content] always (so screens keep their state, scroll and drafts) and, while [AppLock] is
 * locked, an opaque lock screen over it that takes every touch, the back key and accessibility focus.
 * FLAG_SECURE is set while locked, so the content does not show in screenshots or the recents list.
 */
@Composable
fun LockOverlay(activity: FragmentActivity, content: @Composable () -> Unit) {
    val locked by AppLock.locked.collectAsState()
    val focus = LocalFocusManager.current
    val keyboard = LocalSoftwareKeyboardController.current
    DisposableEffect(locked) {
        if (locked) activity.window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        else activity.window.clearFlags(WindowManager.LayoutParams.FLAG_SECURE)
        onDispose { }
    }
    LaunchedEffect(locked) {
        if (locked) {
            focus.clearFocus(force = true)
            keyboard?.hide()
        }
    }
    Box(Modifier.fillMaxSize()) {
        Box(Modifier.fillMaxSize().then(if (locked) Modifier.clearAndSetSemantics { } else Modifier)) { content() }
        if (locked) {
            // Composed after the content, so this back handler wins over the content's.
            BackHandler { activity.moveTaskToBack(true) }
            LockedScreen(
                modifier = Modifier
                    .fillMaxSize()
                    .background(MaterialTheme.colorScheme.background)
                    .pointerInput(Unit) {
                        awaitPointerEventScope {
                            while (true) awaitPointerEvent().changes.forEach { it.consume() }
                        }
                    },
                onUnlock = { AppLock.prompt(activity) },
            )
        }
    }
}

@Composable
private fun LockedScreen(modifier: Modifier, onUnlock: () -> Unit) {
    Column(
        modifier,
        verticalArrangement = Arrangement.Center,
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Text("Outis is locked", style = MaterialTheme.typography.titleLarge, color = MaterialTheme.colorScheme.onBackground)
        Spacer(Modifier.height(16.dp))
        PrimaryButton("Unlock", onClick = onUnlock)
    }
}
