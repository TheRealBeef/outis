package dev.outis.app.feature.automations

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import dev.outis.app.core.network.ApiException
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.RadioRow
import dev.outis.app.core.ui.muted

/**
 * A pull-to-refresh lazy list that always shows a state: loading on first load, an error with
 * Retry, the empty state, or the rows. [header] stays above (filters, search).
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun AutoList(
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
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xxl)) {
            header?.invoke(this)
            if (error != null) item { ErrorState(error, onRefresh) }
            if (isEmpty) {
                when {
                    loading -> item { LoadingState() }
                    error == null -> item { CardGroup(null) { EmptyState(emptyText) } }
                }
            } else {
                rows()
            }
        }
    }
}

/** A labelled single choice: the current value as a ghost button; a sheet of radio rows to change it. */
@Composable
internal fun ChoiceField(
    label: String,
    options: List<Pair<String, String>>,
    value: String,
    onChange: (String) -> Unit,
    modifier: Modifier = Modifier,
    placeholder: String? = null,
    enabled: Boolean = true,
    help: String? = null,
) {
    var open by remember { mutableStateOf(false) }
    val current = options.firstOrNull { it.first == value }?.second ?: value.ifEmpty { placeholder.orEmpty() }
    Column(modifier, verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        Text(label, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.muted)
        GhostButton(current, onClick = { open = true }, icon = OutisIcons.ChevronDown, modifier = Modifier.fillMaxWidth(), enabled = enabled)
        if (!help.isNullOrBlank()) Text(help, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
    }
    if (open) {
        OutisSheet(onDismiss = { open = false }, title = label, fullHeight = false) {
            options.forEachIndexed { i, (v, l) ->
                RadioRow(l, selected = v == value, onClick = { open = false; onChange(v) }, divider = i < options.lastIndex)
            }
        }
    }
}

/** Padding of a detail section inside a lazy list. */
internal val SectionPad = Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs)
