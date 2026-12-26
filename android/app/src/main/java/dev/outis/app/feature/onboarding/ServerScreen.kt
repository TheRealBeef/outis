package dev.outis.app.feature.onboarding

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import dev.outis.app.AppContainer
import dev.outis.app.core.network.Compatibility
import dev.outis.app.core.network.ProbeResult
import dev.outis.app.core.network.ServerUrl
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.PrimaryButton
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.PaddingValues
import dev.outis.app.core.ui.warn
import kotlinx.coroutines.launch

/** Onboarding step 1: server address, probe `/api/version` + `/api/health` (design §3.3). */
@Composable
fun ServerScreen(container: AppContainer) {
    var input by rememberSaveable { mutableStateOf("") }
    var probing by remember { mutableStateOf(false) }
    var result by remember { mutableStateOf<ProbeResult?>(null) }
    var inputError by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()

    fun probe() {
        when (val n = ServerUrl.normalise(input)) {
            is ServerUrl.Result.Invalid -> { inputError = n.reason; result = null }
            is ServerUrl.Result.Ok -> {
                inputError = null
                probing = true
                result = null
                scope.launch {
                    result = container.probe.probe(n.url)
                    probing = false
                }
            }
        }
    }

    Column(
        Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background).safeDrawingPadding().imePadding()
            .verticalScroll(rememberScrollState()).padding(horizontal = Space.xl, vertical = Space.xl),
        verticalArrangement = Arrangement.spacedBy(Space.lg),
    ) {
        Spacer(Modifier.height(Space.xxl))
        OnboardingHeader("Outis", "Connect to your server")
        OutisCard(contentPadding = PaddingValues(Space.lg)) {
            Column(verticalArrangement = Arrangement.spacedBy(Space.md)) {
                Text(
                    "Enter the address of your Outis server, for example https://outis.example.com or http://100.x.y.z:7011.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                OutisTextField(
                    value = input,
                    onValueChange = { input = it; inputError = null },
                    label = "Server address",
                    placeholder = "https://",
                    errorText = inputError,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, imeAction = ImeAction.Go, autoCorrectEnabled = false),
                    keyboardActions = KeyboardActions(onGo = { probe() }),
                    modifier = Modifier.fillMaxWidth(),
                )
                PrimaryButton("Check server", onClick = { probe() }, enabled = input.isNotBlank(), loading = probing, modifier = Modifier.fillMaxWidth())
            }
        }
        when (val r = result) {
            null -> Unit
            is ProbeResult.Ok -> ServerFound(r, onContinue = { scope.launch { container.store.setServer(r.url) } })
            is ProbeResult.Unreachable -> Problem(
                icon = OutisIcons.Warning,
                title = "Can't reach server — is Tailscale on?",
                body = "${r.url}\n${r.message}",
                action = "Retry",
                onAction = { probe() },
            )
            is ProbeResult.NotOutis -> Problem(OutisIcons.Warning, "Not an Outis server", "${r.url}\n${r.message}", "Retry") { probe() }
            is ProbeResult.ServerTooOld -> Problem(
                OutisIcons.Warning,
                "Server too old — update the stack",
                "${r.version.name ?: "Server"} ${r.version.version.orEmpty()} has no app API (api_level). Update Outis on the server, then retry.",
                "Retry",
            ) { probe() }
            is ProbeResult.AppTooOld -> Problem(
                OutisIcons.Warning,
                "This app is too old for the server",
                "The server needs app API level ${r.version.minAppApiLevel}; this app speaks ${Compatibility.APP_API_LEVEL}. Install the newer app build.",
                "Retry",
            ) { probe() }
        }
    }
}

@Composable
private fun ServerFound(r: ProbeResult.Ok, onContinue: () -> Unit) {
    val exposure = ServerUrl.classify(r.url)
    OutisCard(
        title = "${r.version.name ?: "Outis"} ${r.version.version.orEmpty()}",
        icon = OutisIcons.Check,
    ) {
        Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            Text(r.url, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Badge(
                when (exposure) {
                    ServerUrl.Exposure.HTTPS -> "HTTPS"
                    ServerUrl.Exposure.TAILNET -> "HTTP over the tailnet (WireGuard encrypts it)"
                    ServerUrl.Exposure.PRIVATE_LAN -> "HTTP on a private network"
                    ServerUrl.Exposure.PUBLIC_HTTP -> "HTTP, not encrypted"
                },
                tone = when (exposure) {
                    ServerUrl.Exposure.HTTPS, ServerUrl.Exposure.TAILNET -> BadgeTone.Success
                    ServerUrl.Exposure.PRIVATE_LAN -> BadgeTone.Neutral
                    ServerUrl.Exposure.PUBLIC_HTTP -> BadgeTone.Error
                },
                icon = if (r.https) OutisIcons.Lock else OutisIcons.Warning,
            )
            if (!r.healthy) {
                Text("Health check did not answer \"healthy\".", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.warn)
            }
        }
    }
    if (ServerUrl.needsHttpWarning(r.url)) {
        Banner(
            "Warning: this is a plain http address outside your tailnet and private network. Your password, device token " +
                "and chats would cross the network unencrypted. Use the https or tailnet (*.ts.net / 100.x) address instead.",
            tone = BannerTone.Error,
        )
    }
    PrimaryButton("Continue", onClick = onContinue, modifier = Modifier.fillMaxWidth())
}

@Composable
private fun Problem(icon: ImageVector, title: String, body: String, action: String, onAction: () -> Unit) {
    Banner(body, title = title, icon = icon, tone = BannerTone.Warn, actionLabel = action, onAction = onAction)
}

/** The onboarding title: the accent wordmark and a muted line under it. */
@Composable
internal fun OnboardingHeader(title: String, subtitle: String) {
    Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        Text(title, style = MaterialTheme.typography.headlineLarge, color = MaterialTheme.colorScheme.primary)
        Text(subtitle, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}
