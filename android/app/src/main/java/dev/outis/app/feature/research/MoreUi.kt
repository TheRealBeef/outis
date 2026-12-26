package dev.outis.app.feature.research

import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.LoadingState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.platform.LocalContext
import dev.outis.app.core.network.ApiException
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.size
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import dev.outis.app.core.ui.Borders
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.card
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.openInBrowser
import io.ktor.client.statement.bodyAsText
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonPrimitive


/**
 * A pull-to-refresh list that always shows a state: spinner on first load, error line with Retry,
 * empty text, or the rows. [header] stays above the rows (filters, search).
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun RefreshList(
    loading: Boolean,
    error: String?,
    isEmpty: Boolean,
    emptyText: String,
    onRefresh: () -> Unit,
    modifier: Modifier = Modifier,
    header: (LazyListScope.() -> Unit)? = null,
    rows: LazyListScope.() -> Unit,
) {
    PullToRefreshBox(isRefreshing = loading && !isEmpty, onRefresh = onRefresh, modifier = modifier.fillMaxSize()) {
        LazyColumn(Modifier.fillMaxSize()) {
            header?.invoke(this)
            if (error != null) item { ErrorState(error, onRefresh) }
            if (isEmpty) {
                when {
                    loading -> item { LoadingState() }
                    error == null -> item { dev.outis.app.core.ui.components.CardGroup(null) { EmptyState(emptyText) } }
                }
            } else {
                rows()
            }
        }
    }
}


/** The shared action sheet (core/ui/CommonUi.kt). */
typealias SheetAction = dev.outis.app.core.ui.SheetAction

@Composable
fun ActionSheet(title: String?, actions: List<SheetAction>, onDismiss: () -> Unit) = dev.outis.app.core.ui.ActionSheet(title, actions, onDismiss)

/** A labelled single-choice picker: a bordered control (the web's select) + dropdown menu. */
@Composable
fun ChoicePicker(label: String, options: List<Pair<String, String>>, value: String, onChange: (String) -> Unit, modifier: Modifier = Modifier, enabled: Boolean = true) {
    var open by remember { mutableStateOf(false) }
    val current = options.firstOrNull { it.first == value }?.second ?: options.firstOrNull()?.second.orEmpty()
    val c = MaterialTheme.colorScheme
    Column(modifier.alpha(if (enabled) 1f else 0.5f), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        Text(label, style = MaterialTheme.typography.labelMedium, color = c.muted)
        Box {
            Row(
                Modifier.fillMaxWidth().heightIn(min = Dimens.control)
                    .clip(OutisShapes.control)
                    .border(Borders.width, c.border, OutisShapes.control)
                    .background(c.card)
                    .clickable(enabled = enabled, role = Role.DropdownList) { open = true }
                    .semantics { contentDescription = "$label: $current" }
                    .padding(horizontal = Space.md),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(current, Modifier.weight(1f), maxLines = 1, style = MaterialTheme.typography.bodyMedium)
                Icon(OutisIcons.ChevronDown, contentDescription = null, tint = c.muted, modifier = Modifier.size(Dimens.iconSmall))
            }
            androidx.compose.material3.DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
                options.forEach { (v, l) ->
                    androidx.compose.material3.DropdownMenuItem(text = { Text(l) }, onClick = { open = false; onChange(v) })
                }
            }
        }
    }
}

/** Opens a server path in the browser (stopgap for web-only parts). */
@Composable
fun OpenInWebButton(api: OutisApi, path: String, label: String = "Open in web") {
    val context = LocalContext.current
    var base by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(Unit) { base = api.baseUrlNow() }
    GhostButton(label, onClick = { base?.let { openInBrowser(context, it + path) } }, enabled = base != null, small = true)
}
