package dev.outis.app.core.platform

import dev.outis.app.core.ui.attempt
import android.content.Context
import android.content.Intent
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import dev.outis.app.core.ui.components.LinkButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import dev.outis.app.core.platform.events.AppForeground
import dev.outis.app.core.platform.events.ConnectionState
import dev.outis.app.core.platform.events.LiveEvents
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.warn
import kotlinx.coroutines.delay

/** Banner text for a state, or null when nothing should show. Pure, unit-tested. */
fun bannerText(state: NetState): String? = when (state) {
    is NetState.Unreachable -> "Can't reach ${state.serverName} — is Tailscale on?"
    NetState.NoNetwork -> "No network connection"
    else -> null
}

fun tailscaleInstalled(context: Context): Boolean =
    context.packageManager.getLaunchIntentForPackage(ConnectivityMonitor.TAILSCALE_PACKAGE) != null

fun openTailscale(context: Context) {
    val i = context.packageManager.getLaunchIntentForPackage(ConnectivityMonitor.TAILSCALE_PACKAGE) ?: return
    attempt { context.startActivity(i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
}

/** "Can't reach <server> — is Tailscale on?" with Retry and Open Tailscale. The cached UI stays usable below it. */
@Composable
fun ConnectivityBanner(monitor: ConnectivityMonitor, modifier: Modifier = Modifier) {
    val state by monitor.state.collectAsState()
    val text = bannerText(state) ?: return
    val ctx = LocalContext.current
    Column(modifier.fillMaxWidth().background(MaterialTheme.colorScheme.errorContainer).padding(horizontal = 12.dp, vertical = 6.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Icon(OutisIcons.Warning, null, tint = MaterialTheme.colorScheme.onErrorContainer)
            Spacer(Modifier.width(8.dp))
            Text(text, color = MaterialTheme.colorScheme.onErrorContainer, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
        }
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
            if (state is NetState.Unreachable && tailscaleInstalled(ctx)) {
                LinkButton("Open Tailscale", onClick = { openTailscale(ctx) })
            }
            LinkButton("Retry", onClick = { monitor.retry() })
        }
    }
}

private const val LOST_AFTER_MS = 5_000L

/** Sets [LiveEvents.lost]: only a stream that was up counts, and only while the app is in front. */
@Composable
fun ConnectionLostWatch() {
    val live by LiveEvents.state.collectAsState()
    val front by AppForeground.on.collectAsState()
    var wasUp by remember { mutableStateOf(false) }
    if (live is ConnectionState.Connected) wasUp = true
    val away = wasUp && front && (live is ConnectionState.Reconnecting || live is ConnectionState.Connecting)
    LaunchedEffect(away) {
        if (away) delay(LOST_AFTER_MS)
        LiveEvents.setLost(away)
    }
}

/** The small line while [LiveEvents.lost]. */
@Composable
fun ConnectionLostLine(modifier: Modifier = Modifier) {
    Row(modifier.fillMaxWidth().padding(vertical = 4.dp), horizontalArrangement = Arrangement.Center, verticalAlignment = Alignment.CenterVertically) {
        Icon(OutisIcons.Warning, null, Modifier.size(14.dp), tint = MaterialTheme.colorScheme.warn)
        Spacer(Modifier.width(6.dp))
        Text("Connection lost, trying again", style = MaterialTheme.typography.bodySmall)
    }
}
