package dev.outis.app.feature.shell

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.OutisTopBar
import android.Manifest
import android.content.Intent
import android.os.Build
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.LifecycleResumeEffect
import dev.outis.app.AppContainer
import dev.outis.app.core.platform.Notifier
import dev.outis.app.core.platform.NotifyPollWorker
import dev.outis.app.core.platform.ServerFeatures
import dev.outis.app.core.platform.events.ConnectionMode
import dev.outis.app.core.platform.events.ConnectionState
import dev.outis.app.core.platform.events.EventDispatcher
import dev.outis.app.core.platform.events.EventsController
import dev.outis.app.core.platform.events.EventsService
import dev.outis.app.core.platform.events.LiveEvents
import androidx.compose.foundation.layout.Arrangement
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.success
import dev.outis.app.core.ui.warn
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisDivider
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.RadioRow
import kotlinx.coroutines.launch

/**
 * Settings > Notifications: the permission, the app's own connection to Outis (mode, status, battery
 * exemption) and the 15-minute check. No relay, no Google services.
 */
@Composable
fun NotificationSetupScreen(container: AppContainer, onBack: () -> Unit) {
    val ctx = LocalContext.current
    var allowed by remember { mutableStateOf(Notifier.canPost(ctx)) }
    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { allowed = Notifier.canPost(ctx) }
    LifecycleResumeEffect(Unit) {
        allowed = Notifier.canPost(ctx)
        onPauseOrDispose { }
    }

    Scaffold(topBar = { OutisTopBar("Notifications", onBack = onBack) }, containerColor = MaterialTheme.colorScheme.background) { pad ->
        Column(Modifier.fillMaxSize().padding(pad).verticalScroll(rememberScrollState()).padding(bottom = Space.xl)) {
            CardGroup("Permission") {
                ListRow(
                    title = if (allowed) "Outis may show notifications." else "Notifications are off for Outis.",
                    icon = if (allowed) OutisIcons.Check else OutisIcons.Warning,
                    iconTint = if (allowed) MaterialTheme.colorScheme.success else MaterialTheme.colorScheme.warn,
                    divider = true,
                )
                Row(Modifier.padding(Space.md), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    if (!allowed) {
                        PrimaryButton("Allow notifications", onClick = {
                            if (Build.VERSION.SDK_INT >= 33) permission.launch(Manifest.permission.POST_NOTIFICATIONS)
                            else ctx.startActivity(Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, ctx.packageName))
                        }, small = true)
                    }
                    GhostButton("Channels in Android settings", onClick = {
                        ctx.startActivity(Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, ctx.packageName))
                    }, small = true)
                }
            }

            ConnectionSection(container)

            CardGroup("Background check") {
                Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.md)) {
                    Text("Every 15 minutes the app checks the connection and, when it is not live, reads the server's " +
                        "notification feed (or the Needs-you counts on older servers) and refreshes the widgets.",
                        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                    GhostButton("Check now", onClick = { NotifyPollWorker.runOnce(ctx) }, small = true)
                }
            }
        }
    }
}

/**
 * The connection to Outis: status, mode picker with each mode's cost, battery exemption (explained first) and
 * the ongoing notification's channel. Also shown in Settings > App.
 */
@Composable
fun ConnectionSection(container: AppContainer) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    val state by LiveEvents.state.collectAsState()
    val lastAt by LiveEvents.lastEventAt.collectAsState()
    val mode by EventDispatcher.modeFlow(container).collectAsState(initial = null)
    var features by remember { mutableStateOf<Set<String>?>(null) }
    var exempt by remember { mutableStateOf(EventsController.ignoringBatteryOptimizations(ctx)) }
    var explain by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { features = attempt { ServerFeatures.refresh(container) }.getOrDefault(emptySet()) }
    LifecycleResumeEffect(Unit) {
        exempt = EventsController.ignoringBatteryOptimizations(ctx)
        onPauseOrDispose { }
    }

    val offered = features?.contains(ServerFeatures.EVENTS_STREAM)
    val status = when {
        offered == false -> "This server has no live connection yet. The app checks every 15 minutes."
        else -> when (val s = state) {
            is ConnectionState.Connected -> "Connected"
            ConnectionState.Connecting -> "Connecting"
            is ConnectionState.Reconnecting -> "Reconnecting (try ${s.attempt})" + (s.error?.let { ": $it" } ?: "")
            is ConnectionState.Paused -> s.reason
            is ConnectionState.Off -> "Off: ${s.reason}"
        }
    }
    val tone = when (state) {
        is ConnectionState.Connected -> BadgeTone.Success
        ConnectionState.Connecting, is ConnectionState.Reconnecting -> BadgeTone.Warn
        else -> BadgeTone.Neutral
    }
    CardGroup(
        "Connection to Outis",
        footer = "The app keeps its own connection to your server for notifications, messages and approvals: no relay, no Google services.",
    ) {
        ListRow(
            title = "Status: $status",
            subtitle = if (lastAt > 0) "Last event " + dev.outis.app.core.ui.RelTime.ofMillis(lastAt) else null,
            trailing = if (offered != false && state is ConnectionState.Connected) {
                { Badge("Live", tone = tone) }
            } else null,
        )
    }

    CardGroup("Stay connected for notifications") {
        ConnectionMode.entries.forEachIndexed { i, m ->
            RadioRow(
                title = m.label,
                subtitle = m.cost,
                selected = m == mode,
                divider = i < ConnectionMode.entries.size - 1,
                onClick = {
                    scope.launch {
                        EventDispatcher.setMode(container, m)
                        EventsController.onForeground(ctx, container)
                    }
                },
            )
        }
    }

    CardGroup("Battery") {
        Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.md)) {
            Text(
                if (exempt) "Battery optimisation is off for Outis: the connection is allowed to start and stay up in the background."
                else "Optional, for reliability: with battery optimisation on, Android may refuse to restart the connection in the background " +
                    "and new things then wait for the 15-minute check.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.muted,
            )
            Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                if (!exempt) {
                    GhostButton("Allow background use", onClick = { explain = true }, small = true)
                } else {
                    GhostButton("Battery settings", onClick = { attempt { ctx.startActivity(EventsController.batterySettingsIntent()) } }, small = true)
                }
            }
        }
        OutisDivider()
        ListRow(
            title = "Hide the \"Connected\" notification",
            chevron = true,
            onClick = { attempt { ctx.startActivity(EventsService.channelSettingsIntent(ctx)) } },
        )
    }

    if (explain) {
        OutisDialog(
            onDismiss = { explain = false },
            title = "Allow background use?",
            text = {
                Text("Outis gets its notifications over its own connection to your server instead of Google's push service. " +
                    "Android's battery optimisation can stop that connection from restarting in the background. " +
                    "Turning it off for Outis lets the connection start at any time. The app sends nothing of its own while idle; " +
                    "it only listens.")
            },
            confirmButton = {
                LinkButton("Continue", onClick = {
                    explain = false
                    attempt { ctx.startActivity(EventsController.batteryExemptionIntent(ctx)) }
                        .onFailure { attempt { ctx.startActivity(EventsController.batterySettingsIntent()) } }
                })
            },
            dismissButton = { LinkButton("Not now", onClick = { explain = false }) },
        )
    }
}
