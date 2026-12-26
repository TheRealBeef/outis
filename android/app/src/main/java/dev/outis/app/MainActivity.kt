package dev.outis.app

import dev.outis.app.core.ui.attempt
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.toArgb
import androidx.fragment.app.FragmentActivity
import dev.outis.app.core.platform.AppShortcuts
import dev.outis.app.core.platform.DeepLink
import dev.outis.app.core.platform.DeepLinkBus
import dev.outis.app.core.platform.DeepLinks
import dev.outis.app.core.ui.AppLockGate
import dev.outis.app.core.ui.LockOverlay
import dev.outis.app.core.ui.OutisThemeState
import dev.outis.app.core.ui.ThemeTokens
import dev.outis.app.core.ui.OutisTheme
import dev.outis.app.feature.onboarding.LoginScreen
import dev.outis.app.feature.onboarding.ServerScreen
import dev.outis.app.feature.shell.MainShell

/**
 * The one full-app activity. Edge-to-edge, predictive back (manifest
 * `enableOnBackInvokedCallback`), deep links from `outis://` URIs, notifications and shortcuts
 * (cold start and [onNewIntent]), and the optional biometric lock.
 * A FragmentActivity because BiometricPrompt needs one.
 */
class MainActivity : FragmentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val repo = dev.outis.app.feature.theme.ThemeRepository.get(this)
        val night = (resources.configuration.uiMode and android.content.res.Configuration.UI_MODE_NIGHT_MASK) == android.content.res.Configuration.UI_MODE_NIGHT_YES
        applySystemBars(
            if (OutisThemeState.followSystem.value) dev.outis.app.feature.theme.ThemeCatalog.forSystem(repo.record.value, repo.customs.value, night)
            else OutisThemeState.tokens.value,
        )
        val container = (application as OutisApp).container
        AppLockGate.watch(this, container)
        if (savedInstanceState == null) handleIntent(intent)
        setContent {
            OutisTheme {
                val tokens by OutisThemeState.applied.collectAsState()
                LaunchedEffect(tokens.isLight, tokens.bg) { applySystemBars(tokens) }
                Box(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
                    LockOverlay(this@MainActivity) { OutisRoot(container) }
                }
            }
        }
    }

    private var barsApplied: Pair<Boolean, Int>? = null

    private fun applySystemBars(t: ThemeTokens) {
        val scrim = t.bg.toArgb()
        if (barsApplied == (t.isLight to scrim)) return
        barsApplied = t.isLight to scrim
        val style = if (t.isLight) SystemBarStyle.light(scrim, scrim) else SystemBarStyle.dark(scrim)
        enableEdgeToEdge(statusBarStyle = style, navigationBarStyle = style)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handleIntent(intent)
    }

    override fun onResume() {
        super.onResume()
        AppLockGate.onResume(this, (application as OutisApp).container)
    }

    private fun handleIntent(intent: Intent?) {
        intent?.getStringExtra(dev.outis.app.core.platform.events.EventNotifier.EXTRA_FEED_ID)?.let { id ->
            intent.removeExtra(dev.outis.app.core.platform.events.EventNotifier.EXTRA_FEED_ID)
            attempt { dev.outis.app.core.platform.events.MarkReadWorker.enqueue(this, id) }
        }
        val link = linkFor(intent) ?: return
        DeepLinkBus.post(link)
    }

    private fun linkFor(intent: Intent?): DeepLink? {
        intent ?: return null
        val container = (application as OutisApp).container
        AppShortcuts.chatIdFromShortcut(intent.getStringExtra(androidx.core.content.pm.ShortcutManagerCompat.EXTRA_SHORTCUT_ID))
            ?.let { return DeepLink.Chat(it) }
        val data: Uri = intent.data ?: return null
        return DeepLinks.parse(data.toString(), container.featureKeys())
    }
}

/** Account state decides the top level: server URL -> login -> main shell. */
@Composable
fun OutisRoot(container: AppContainer) {
    val account by container.store.account.collectAsState(initial = null)
    val acc = account ?: return
    when {
        acc.serverUrl.isNullOrBlank() -> ServerScreen(container)
        acc.token.isNullOrBlank() -> LoginScreen(container, acc)
        else -> MainShell(container, acc)
    }
}

fun openInBrowser(context: android.content.Context, url: String) {
    attempt {
        context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }
}
