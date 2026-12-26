package dev.outis.app.feature.settings

import dev.outis.app.core.ui.components.rememberLoad
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.ui.draw.clip
import dev.outis.app.core.ui.Borders
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.card
import dev.outis.app.core.ui.components.scrollEdgeFade
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontFamily
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import dev.outis.app.AppContainer
import dev.outis.app.BuildConfig
import dev.outis.app.core.network.Compatibility
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.warn
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.components.SwitchRow
import kotlinx.coroutines.delay

/**
 * Settings > System > Terminal logs (settings/admin.js:2231-2354): line count, level filter (client side,
 * " - LEVEL - "), search, Refresh and Auto-refresh every 3 s while the screen is open.
 */
@Composable
fun LogsScreen(container: AppContainer, onBack: () -> Unit) {
    val api = remember { AdminApi(container.api) }
    val scope = rememberCoroutineScope()
    var limit by rememberSaveable { mutableStateOf(200) }
    var level by rememberSaveable { mutableStateOf<String?>(null) }
    var query by rememberSaveable { mutableStateOf("") }
    var auto by rememberSaveable { mutableStateOf(false) }
    val logs = rememberLoad(errorText = ::adminErrorText) { api.logs(limit) }
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(auto, limit) {
        if (!auto) return@LaunchedEffect
        lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
            dev.outis.app.core.platform.events.pollWhileResumed(3000) {
                logs.data = api.logs(limit)
                true
            }
        }
    }
    val list = rememberLazyListState()
    Scaffold(
        topBar = { OutisTopBar("Terminal logs", onBack = onBack) { LinkButton("Refresh", onClick = logs::reload) } },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        Column(Modifier.fillMaxSize().padding(pad)) {
            SearchField(query, { query = it }, placeholder = "Search the log", modifier = Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm))
            PillRow {
                listOf(null, "INFO", "WARNING", "ERROR", "DEBUG").forEach { l -> Pill(l ?: "All Levels", selected = level == l, onClick = { level = l }) }
            }
            PillRow {
                listOf(100, 200, 500, 1000).forEach { n -> Pill("$n lines", selected = limit == n, onClick = { limit = n; logs.reload() }) }
            }
            SwitchRow("Auto-refresh", auto, { auto = it }, Modifier.padding(horizontal = Space.gutter - Space.md), subtitle = "Every 3 seconds while this screen is open")
            val lines = logs.data
            when {
                lines == null && logs.error != null -> ErrorState(logs.error!!, logs::reload)
                lines == null -> LoadingState(label = "Loading logs")
                else -> {
                    val shown = AdminParse.filterLogs(lines, level, query)
                    if (shown.isEmpty()) EmptyState("No log lines match.")
                    LaunchedEffect(shown.size) { if (shown.isNotEmpty()) list.scrollToItem(shown.size - 1) }
                    val h = rememberScrollState()
                    val pane = MaterialTheme.colorScheme
                    LazyColumn(
                        Modifier.fillMaxSize().padding(start = Space.gutter, end = Space.gutter, bottom = Space.md)
                            .clip(OutisShapes.card).background(pane.card).border(Borders.width, pane.border, OutisShapes.card)
                            .scrollEdgeFade(h).horizontalScroll(h),
                        state = list, contentPadding = PaddingValues(Space.md),
                    ) {
                        items(shown) { l ->
                            val c = MaterialTheme.colorScheme
                            Text(
                                l, fontFamily = FontFamily.Monospace, style = MaterialTheme.typography.bodySmall, softWrap = false,
                                color = when {
                                    " - ERROR - " in l || " - CRITICAL - " in l -> c.error
                                    " - WARNING - " in l -> c.warn
                                    else -> c.onSurface
                                },
                            )
                        }
                    }
                }
            }
        }
    }
}

/** Settings > System > About (cardDefs.js:1656, `GET /api/version`): the server's and the app's versions. */
@Composable
fun AboutCard(container: AppContainer) {
    val api = remember { AdminApi(container.api) }
    val scope = rememberCoroutineScope()
    val v = rememberLoad(errorText = ::adminErrorText) { api.version() }
    CardGroup("About") {
        val s = v.data
        when {
            s == null && v.error != null -> ErrorState(v.error!!, v::reload)
            s == null -> LoadingState()
            else -> {
                ListRow(s.name + " server", subtitle = listOf(s.version, s.build, s.commit.take(10)).filter(String::isNotBlank).joinToString(" · "), divider = true)
                ListRow("This app", subtitle = "${BuildConfig.VERSION_NAME} · API level ${Compatibility.APP_API_LEVEL}" + (s.apiLevel?.let { " (server $it)" } ?: ""), divider = s.sourceUrl.isNotBlank())
                if (s.sourceUrl.isNotBlank()) ListRow("Source", subtitle = s.sourceUrl)
            }
        }
    }
}
