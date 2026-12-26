package dev.outis.app.feature.settings

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.components.OutisTopBar
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import android.content.Context
import android.content.Intent
import android.os.Build
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import dev.outis.app.AppContainer
import dev.outis.app.core.data.Account
import dev.outis.app.core.network.outisHeaders
import dev.outis.app.core.platform.ServerFailover
import dev.outis.app.core.platform.ShellPrefs
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisDivider
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.SwitchRow
import dev.outis.app.feature.shell.Features
import io.ktor.client.request.get
import io.ktor.http.isSuccess
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import java.io.File

/**
 * Settings > App: settings kept on this phone. The shell / platform keys go to ShellPrefs
 * (`biometric_lock`, `server_urls`, `nav_slots`); the rest to [AppPrefs].
 * "Show content in notifications" is left out: the server has no such setting yet.
 */
@Composable
fun AppSettingsScreen(container: AppContainer, account: Account, onBack: () -> Unit) {
    val context = LocalContext.current
    val shell = remember { ShellPrefs(context.applicationContext) }
    val prefs = remember { AppPrefs.get(context) }
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }

    val alternates by shell.serverUrls.collectAsState(initial = emptyList())
    val biometric by shell.biometricLock.collectAsState(initial = false)
    val navRaw by shell.navSlots.collectAsState(initial = null)
    val slots = NavSlots.parse(navRaw)
    val deviceName by prefs.deviceName.collectAsState(initial = null)

    Scaffold(
        topBar = { OutisTopBar("App", onBack = onBack) },
        snackbarHost = { OutisSnackbarHost(snack) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        Column(Modifier.fillMaxSize().padding(pad).verticalScroll(rememberScrollState()).padding(bottom = Space.xl)) {
            // ── Server URLs ─────────────────────────────────────────────────
            ServerUrls(container, account, alternates, snack) { shell.setServerUrls(it) }

            // ── Device ──────────────────────────────────────────────────────
            CardGroup("This device") {
                DeviceNameRow(deviceName) { name ->
                    scope.launch {
                        prefs.setDeviceName(name)
                        val id = account.deviceId
                        if (name.isNotBlank() && !id.isNullOrBlank()) {
                            val r = attempt { SettingsApi(container.api).renameDevice(id, name.trim()) }
                            snack.showSnackbar(if (r.isSuccess) "Device renamed" else "Saved on this phone; the server rename failed (${r.exceptionOrNull()?.message})")
                        }
                    }
                }
                OutisDivider()
                SwitchRow(
                    "Biometric lock",
                    biometric,
                    { on -> scope.launch { shell.setBiometricLock(on) } },
                    subtitle = "Ask for your fingerprint or screen lock when the app opens.",
                )
            }

            // ── Notifications: the app's own connection to Outis ────────────
            dev.outis.app.feature.shell.ConnectionSection(container)
            Row(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm)) {
                GhostButton(
                    if (dev.outis.app.core.platform.Notifier.canPost(context)) "Notification channels" else "Notifications are off: allow them",
                    onClick = {
                        attempt {
                            context.startActivity(Intent(android.provider.Settings.ACTION_APP_NOTIFICATION_SETTINGS)
                                .putExtra(android.provider.Settings.EXTRA_APP_PACKAGE, context.packageName)
                                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                        }
                    },
                    small = true,
                )
            }

            // ── Bottom bar ──────────────────────────────────────────────────
            CardGroup(
                "Bottom bar",
                footer = "Chats and More stay in place; pick what sits in the three middle slots.",
                action = { LinkButton("Reset", onClick = { scope.launch { shell.setNavSlots(NavSlots.DEFAULT) } }) },
            ) {
                slots.forEachIndexed { i, key ->
                    SlotRow(NavSlots.SLOT_NAMES[i], key, divider = i < slots.size - 1) { picked ->
                        scope.launch { shell.setNavSlots(NavSlots.withSlot(slots, i, picked)) }
                    }
                }
            }

            // ── Storage and logs ────────────────────────────────────────────
            CardGroup("Storage and logs") {
                CacheRow(snack)
                OutisDivider()
                NavRow(null, "Export logs", "Share this app's log (logcat of its own process)") {
                    scope.launch {
                        val text = withContext(Dispatchers.IO) { readOwnLog() }
                        shareText(context, "Outis log", text)
                    }
                }
            }
        }
    }
}

@Composable
private fun ServerUrls(
    container: AppContainer,
    account: Account,
    alternates: List<String>,
    snack: SnackbarHostState,
    save: suspend (List<String>) -> Unit,
) {
    val scope = rememberCoroutineScope()
    var input by remember { mutableStateOf("") }
    var problem by remember { mutableStateOf<String?>(null) }
    var checking by remember { mutableStateOf(false) }
    var result by remember { mutableStateOf<String?>(null) }
    val primary = account.serverUrl.orEmpty()

    CardGroup(
        "Server URLs",
        footer = "Alternates are tried in order when the primary does not answer. Only https or tailnet addresses: a plain http address is never used as a fallback.",
    ) {
        ListRow(title = primary, subtitle = "Primary", icon = SettingsIcons.Server, divider = true)
        alternates.forEachIndexed { i, url ->
            ListRow(
                title = "${i + 1}. $url",
                divider = true,
                trailing = {
                    OutisIconButton(SettingsIcons.ArrowUp, contentDescription = "Move up", enabled = i > 0, size = 36.dp,
                        onClick = { scope.launch { save(AlternateUrls.move(alternates, i, i - 1)) } })
                    OutisIconButton(OutisIcons.Cross, contentDescription = "Remove", size = 36.dp, onClick = {
                        scope.launch {
                            val before = alternates
                            save(alternates - url)
                            if (snack.showSnackbar("Removed $url", actionLabel = "Undo") == SnackbarResult.ActionPerformed) save(before)
                        }
                    })
                },
            )
        }
        Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            Row(verticalAlignment = Alignment.Bottom, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                OutisTextField(
                    value = input,
                    onValueChange = { input = it; problem = null },
                    label = "Add an alternate URL",
                    placeholder = "https://...",
                    errorText = problem,
                    modifier = Modifier.weight(1f),
                )
            }
            Row(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalAlignment = Alignment.CenterVertically) {
                GhostButton("Add", small = true, onClick = {
                    when (val c = AlternateUrls.check(input, listOf(primary) + alternates)) {
                        is AlternateUrls.Check.Ok -> { scope.launch { save(alternates + c.url) }; input = "" }
                        is AlternateUrls.Check.Refused -> problem = c.reason
                    }
                })
                GhostButton(if (checking) "Checking" else "Check now", small = true, enabled = !checking, loading = checking, onClick = {
                    checking = true
                    scope.launch {
                        val list = ServerFailover.candidates(primary, alternates)
                        val ok = ServerFailover.choose(list) { url ->
                            withTimeoutOrNull(4_000) { container.http.get("$url/api/health") { outisHeaders(null) }.status.isSuccess() } ?: false
                        }
                        result = if (ok == null) "None of ${list.size} addresses answers. Is Tailscale on?" else "Answering now: $ok"
                        checking = false
                    }
                })
            }
            result?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant) }
        }
    }
}

@Composable
private fun DeviceNameRow(current: String?, save: (String) -> Unit) {
    var text by remember(current) { mutableStateOf(current ?: "") }
    Column(Modifier.fillMaxWidth().padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
        OutisTextField(
            value = text,
            onValueChange = { text = it },
            label = "Device name",
            placeholder = Build.MODEL ?: "Android",
            supportingText = "Renames this device on the server (Settings > Account > Devices) and is used at the next sign-in.",
            modifier = Modifier.fillMaxWidth(),
        )
        GhostButton("Save", onClick = { save(text) }, enabled = text != (current ?: ""), small = true)
    }
}

@Composable
private fun SlotRow(name: String, key: String, divider: Boolean, onPick: (String) -> Unit) {
    var open by remember { mutableStateOf(false) }
    Box {
        NavRow(Features.byKey(key)?.icon, name, Features.byKey(key)?.label ?: key, divider = divider) { open = true }
        DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            NavSlots.CHOOSABLE.forEach { k ->
                val f = Features.byKey(k) ?: return@forEach
                DropdownMenuItem(
                    text = { Text(f.label) },
                    leadingIcon = { Icon(f.icon, null) },
                    trailingIcon = { if (k == key) Icon(OutisIcons.Check, null) },
                    onClick = { open = false; onPick(k) },
                )
            }
        }
    }
}

@Composable
private fun CacheRow(snack: SnackbarHostState) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var size by remember { mutableLongStateOf(-1L) }
    LaunchedEffect(Unit) { size = withContext(Dispatchers.IO) { dirSize(context.cacheDir) } }
    ListRow(
        title = "Cache",
        subtitle = if (size < 0) "Measuring" else formatBytes(size),
        trailing = {
            GhostButton("Clear", small = true, onClick = {
                scope.launch {
                    withContext(Dispatchers.IO) { context.cacheDir.listFiles()?.forEach { it.deleteRecursively() } }
                    size = withContext(Dispatchers.IO) { dirSize(context.cacheDir) }
                    snack.showSnackbar("Cache cleared")
                }
            })
        },
    )
}

private fun dirSize(f: File): Long = if (f.isFile) f.length() else f.listFiles()?.sumOf(::dirSize) ?: 0L

internal fun formatBytes(n: Long): String = when {
    n < 1024 -> "$n B"
    n < 1024 * 1024 -> "%.1f KB".format(n / 1024.0)
    n < 1024L * 1024 * 1024 -> "%.1f MB".format(n / (1024.0 * 1024))
    else -> "%.2f GB".format(n / (1024.0 * 1024 * 1024))
}

/** Most of a share stays under the binder limit; the newest part of the log is kept. */
private const val LOG_SHARE_MAX_CHARS = 400_000

/** `logcat -d --pid=<own pid>`: only this app's own lines (apps may read their own log). */
private fun readOwnLog(): String = attempt {
    val pid = android.os.Process.myPid()
    val proc = ProcessBuilder("logcat", "-d", "-v", "threadtime", "--pid=$pid").redirectErrorStream(true).start()
    val text = proc.inputStream.bufferedReader().use { it.readText() }
    proc.waitFor()
    val head = "Outis ${dev.outis.app.BuildConfig.VERSION_NAME} on ${Build.MANUFACTURER} ${Build.MODEL}, Android ${Build.VERSION.RELEASE}\n\n"
    head + if (text.length > LOG_SHARE_MAX_CHARS) text.takeLast(LOG_SHARE_MAX_CHARS) else text
}.getOrElse { "Could not read the log: ${it.userText()}" }

private fun shareText(context: Context, subject: String, text: String) {
    val send = Intent(Intent.ACTION_SEND).apply {
        type = "text/plain"
        putExtra(Intent.EXTRA_SUBJECT, subject)
        putExtra(Intent.EXTRA_TEXT, text)
    }
    attempt { context.startActivity(Intent.createChooser(send, "Export logs").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
}
