package dev.outis.app.core.ui.graph

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.ui.ActionSheet
import dev.outis.app.core.ui.Borders
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.SheetAction
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.card
import dev.outis.app.core.ui.divider
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PillVariant
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.SwitchRow
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonElement

/** Map control glyphs (graphView.js `ICON`). */
object GraphIcons {
    val Fit: androidx.compose.ui.graphics.vector.ImageVector get() = OutisIcons.Scan
    val Layout: androidx.compose.ui.graphics.vector.ImageVector get() = OutisIcons.RotateCcw
    val Tune: androidx.compose.ui.graphics.vector.ImageVector get() = OutisIcons.SlidersHorizontal
    val Minus: androidx.compose.ui.graphics.vector.ImageVector get() = OutisIcons.Minus
    val Clock: androidx.compose.ui.graphics.vector.ImageVector get() = OutisIcons.Clock
    val Play: androidx.compose.ui.graphics.vector.ImageVector get() = OutisIcons.PlayFilled
    val Up: androidx.compose.ui.graphics.vector.ImageVector get() = OutisIcons.ChevronUp
    val Pin: androidx.compose.ui.graphics.vector.ImageVector get() = OutisIcons.Pin
    val Map: androidx.compose.ui.graphics.vector.ImageVector get() = OutisIcons.Graph
}

/**
 * A map's state + its per-device prefs: [prefsKey] stores display prefs; a new [GraphMapState] when the data, layout
 * key, focus, groups or tag nodes change, live updates otherwise. [data] is drawn as given ([prefs] tagNodes adds tags).
 */
class GraphPrefsHolder(private val store: GraphStore, private val key: String) {
    var prefs by mutableStateOf(store.prefs(key))
        private set

    fun set(p: GraphPrefs) {
        prefs = p.normalised()
        store.savePrefs(key, prefs)
    }
}

@Composable
fun rememberGraphStore(): GraphStore {
    val context = LocalContext.current
    return remember { GraphStore(context) }
}

@Composable
fun rememberGraphPrefs(store: GraphStore, prefsKey: String): GraphPrefsHolder = remember(prefsKey) { GraphPrefsHolder(store, prefsKey) }

@Composable
fun rememberGraphState(data: MapData, config: GraphConfig, prefs: GraphPrefs, store: GraphStore): GraphMapState {
    val state = remember(data, config.key, config.focusId, prefs.groups, prefs.tagNodes) {
        GraphMapState(if (prefs.tagNodes) GraphQuery.withTagNodes(data) else data, config, prefs, store)
    }
    LaunchedEffect(state, prefs) { state.update(prefs) }
    return state
}

/**
 * The full map pane: canvas, the control column (zoom, fit, reset layout, timelapse, settings), the legend
 * (tap a group to hide it), the timelapse strip and the selection card. [onSettings] opens [GraphSettingsSheet].
 */
@Composable
fun GraphPane(
    state: GraphMapState,
    holder: GraphPrefsHolder,
    modifier: Modifier = Modifier,
    onSettings: (() -> Unit)? = null,
    onOpen: (MapNode) -> Unit,
) {
    Column(modifier) {
        Box(Modifier.weight(1f).fillMaxWidth()) {
            GraphMap(state, Modifier.fillMaxSize(), onOpen)
            GraphButtons(state, onSettings)
            SelectionCard(state, onOpen)
        }
        state.timelapse?.let { TimelapseStrip(state, it) }
        if (!state.config.compact && (state.legend.size > 1 || state.legend.singleOrNull()?.id?.isNotEmpty() == true)) {
            PillRow(contentPadding = androidx.compose.foundation.layout.PaddingValues(horizontal = Space.gutter, vertical = Space.xs)) {
                state.legend.forEach { g ->
                    Pill(g.label.ifEmpty { "Other" }, selected = !g.hidden, variant = PillVariant.Toggle, count = g.count,
                        leading = { Swatch(g.token, Modifier.padding(start = Space.sm)) },
                        onClick = { holder.set(state.toggledGroup(holder.prefs, g.id)) })
                }
            }
        }
    }
}

@Composable
private fun BoxScope.GraphButtons(state: GraphMapState, onSettings: (() -> Unit)?) {
    val c = MaterialTheme.colorScheme
    Column(
        Modifier.align(Alignment.TopEnd).padding(Space.sm).background(c.background.copy(alpha = 0.85f), MaterialTheme.shapes.medium)
            .border(Borders.width, c.border, MaterialTheme.shapes.medium),
    ) {
        val size = 40.dp
        OutisIconButton(OutisIcons.Plus, "Zoom in", onClick = { state.zoomBy(1.4f) }, size = size)
        OutisIconButton(GraphIcons.Minus, "Zoom out", onClick = { state.zoomBy(1 / 1.4f) }, size = size)
        OutisIconButton(GraphIcons.Fit, "Fit to view", onClick = { state.fit() }, size = size)
        if (!state.config.compact) {
            OutisIconButton(GraphIcons.Layout, "Reset layout", onClick = { state.resetLayout() }, size = size)
            if (state.hasTimes) OutisIconButton(GraphIcons.Clock, "Timelapse", onClick = { state.openTimelapse(state.timelapse == null) },
                selected = state.timelapse != null, size = size)
        }
        if (onSettings != null) OutisIconButton(GraphIcons.Tune, "Filters, groups, display, forces", onClick = onSettings, size = size)
    }
}

/** A group's colour dot. */
@Composable
fun Swatch(token: String, modifier: Modifier = Modifier) {
    val c = MaterialTheme.colorScheme
    Box(modifier.size(10.dp).background(GraphColors.of(token, c), CircleShape))
}

/** The tapped node (title, where, links; Open, Pin) or link (what it says). */
@Composable
private fun BoxScope.SelectionCard(state: GraphMapState, onOpen: (MapNode) -> Unit) {
    val i = state.selected
    val k = state.selectedEdge
    if (i < 0 && k < 0) return
    val c = MaterialTheme.colorScheme
    Column(
        Modifier.align(Alignment.BottomStart).padding(Space.sm).fillMaxWidth(0.86f)
            .background(c.card, MaterialTheme.shapes.medium).border(Borders.width, c.border, MaterialTheme.shapes.medium)
            .padding(Space.md),
        verticalArrangement = Arrangement.spacedBy(Space.xs),
    ) {
        if (i >= 0) {
            val n = state.nodes[i]
            val links = state.linksOf(i)
            Text(n.title, style = MaterialTheme.typography.titleSmall, color = c.accent, maxLines = 2)
            Text(listOf(state.config.sub(n), "$links link${if (links == 1) "" else "s"}").filter { it.isNotBlank() }.joinToString(" · "),
                style = MaterialTheme.typography.bodySmall, color = c.muted)
            Row(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalAlignment = Alignment.CenterVertically) {
                PrimaryButton("Open", onClick = { onOpen(n) }, small = true)
                GhostButton(if (state.isPinned(i)) "Unpin" else "Pin", onClick = { state.togglePin(i) }, icon = GraphIcons.Pin, small = true)
                OutisIconButton(OutisIcons.Cross, "Clear selection", onClick = { state.clearSelection() }, size = 36.dp)
            }
        } else {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(state.edgeText(k), Modifier.weight(1f), style = MaterialTheme.typography.bodySmall)
                OutisIconButton(OutisIcons.Cross, "Clear selection", onClick = { state.clearSelection() }, size = 36.dp)
            }
        }
    }
}

/** Timelapse: play / pause, position, speed, the day shown, close. */
@Composable
private fun TimelapseStrip(state: GraphMapState, tl: Timelapse) {
    val c = MaterialTheme.colorScheme
    Row(Modifier.fillMaxWidth().padding(horizontal = Space.sm), verticalAlignment = Alignment.CenterVertically) {
        OutisIconButton(if (tl.playing) OutisIcons.Pause else GraphIcons.Play, if (tl.playing) "Pause" else "Play the map growing in creation order",
            onClick = { state.play(!tl.playing) }, size = 40.dp)
        Slider(tl.t, { state.setTime(it, playing = false) }, Modifier.weight(1f).semantics { contentDescription = "Timelapse position" },
            colors = SliderDefaults.colors(thumbColor = c.accent, activeTrackColor = c.accent, inactiveTrackColor = c.divider))
        val speeds = listOf(0.5f, 1f, 2f, 4f)
        Pill("${tl.speed.toString().removeSuffix(".0")}x", onClick = { state.setSpeed(speeds[(speeds.indexOf(tl.speed) + 1) % speeds.size]) })
        Text(" ${state.timeLabel()} · ${state.shownCount}", style = MaterialTheme.typography.labelSmall, color = c.muted)
        OutisIconButton(OutisIcons.Cross, "Close timelapse", onClick = { state.openTimelapse(false) }, size = 40.dp)
    }
}

/** In / Out / Between pills of a local graph. */
@Composable
fun LocalLinksPills(links: LocalLinks, onChange: (LocalLinks) -> Unit) {
    Pill("In", selected = links.incoming, variant = PillVariant.Toggle, onClick = { onChange(links.toggled(LocalLinks.IN)) })
    Pill("Out", selected = links.outgoing, variant = PillVariant.Toggle, onClick = { onChange(links.toggled(LocalLinks.OUT)) })
    Pill("Between", selected = links.siblings, variant = PillVariant.Toggle, onClick = { onChange(links.toggled(LocalLinks.BETWEEN)) })
}

@Composable
private fun PrefSlider(label: String, value: Float, range: ClosedFloatingPointRange<Float>, onChange: (Float) -> Unit) {
    val c = MaterialTheme.colorScheme
    var v by remember(value) { mutableStateOf(value) }
    Column(Modifier.fillMaxWidth().padding(horizontal = Space.gutter)) {
        Text(label, style = MaterialTheme.typography.labelMedium, color = c.muted)
        Slider(v, { v = it }, Modifier.fillMaxWidth().semantics { contentDescription = label }, valueRange = range,
            onValueChangeFinished = { onChange(v) },
            colors = SliderDefaults.colors(thumbColor = c.accent, activeTrackColor = c.accent, inactiveTrackColor = c.divider))
    }
}

/**
 * Filters, groups, display, forces and saved views (the web's side panel, as a bottom sheet). [viewsGraph] =
 * `wiki` / `entities` (the shared `graph_views` pref), null hides saved views. [hasTags] offers Tags as nodes.
 */
@Composable
fun GraphSettingsSheet(
    holder: GraphPrefsHolder,
    api: OutisApi?,
    viewsGraph: String?,
    hasTags: Boolean,
    directed: Boolean,
    onDismiss: () -> Unit,
) {
    val p = holder.prefs
    val c = MaterialTheme.colorScheme
    val scope = rememberCoroutineScope()
    var query by remember { mutableStateOf(p.query) }
    var colorFor by remember { mutableStateOf<Int?>(null) }
    var views by remember { mutableStateOf<JsonElement?>(null) }
    var viewsLoaded by remember { mutableStateOf(false) }
    var viewsError by remember { mutableStateOf<String?>(null) }
    var viewName by remember { mutableStateOf("") }
    LaunchedEffect(query) {
        kotlinx.coroutines.delay(300)
        if (query != holder.prefs.query) holder.set(holder.prefs.copy(query = query))
    }
    LaunchedEffect(viewsGraph) {
        if (viewsGraph != null && api != null) {
            attempt { GraphStore.loadViews(api) }.onSuccess { views = it; viewsError = null }.onFailure { viewsError = "Saved views unavailable: ${it.userText()}" }
            viewsLoaded = true
        }
    }
    fun saveViews(next: kotlinx.serialization.json.JsonObject, done: () -> Unit) {
        val a = api ?: return
        scope.launch {
            attempt { GraphStore.saveViews(a, next) }.onSuccess { views = next; viewsError = null; done() }
                .onFailure { viewsError = it.userText("Could not save the view") }
        }
    }
    OutisSheet(onDismiss = onDismiss, title = "Map settings", icon = GraphIcons.Tune) {
        SectionHeader("Filters")
        OutisTextField(query, { query = it }, Modifier.fillMaxWidth().padding(horizontal = Space.gutter), placeholder = "path:Projects tag:home -draft")
        Text("Words match titles; path: tag: kind: fields; - excludes.", Modifier.padding(horizontal = Space.gutter, vertical = Space.xs),
            style = MaterialTheme.typography.bodySmall, color = c.muted)
        if (hasTags || p.tagNodes) SwitchRow("Tags as nodes", p.tagNodes, { holder.set(holder.prefs.copy(tagNodes = it)) })

        SectionHeader("Groups", count = p.groups.size.takeIf { it > 0 })
        if (p.groups.isEmpty()) Text("Colours follow folders / kinds. Add a group to colour matching nodes; the first match wins.",
            Modifier.padding(horizontal = Space.gutter), style = MaterialTheme.typography.bodySmall, color = c.muted)
        p.groups.forEachIndexed { i, g ->
            GroupRow(i, g, onQuery = { q -> holder.set(holder.prefs.copy(groups = holder.prefs.groups.mapIndexed { j, x -> if (j == i) x.copy(query = q) else x })) },
                onColor = { colorFor = i },
                onUp = if (i > 0) { { holder.set(holder.prefs.copy(groups = holder.prefs.groups.toMutableList().also { l -> val t = l[i - 1]; l[i - 1] = l[i]; l[i] = t })) } } else null,
                onRemove = { holder.set(holder.prefs.copy(groups = holder.prefs.groups.filterIndexed { j, _ -> j != i })) })
        }
        GhostButton("Add group", onClick = { holder.set(holder.prefs.copy(groups = holder.prefs.groups + GraphGroup("", GraphTokens.nextColor(holder.prefs.groups)))) },
            icon = OutisIcons.Plus, small = true, modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.xs))

        SectionHeader("Display")
        PrefSlider("Node size", p.nodeSize, GraphPrefs.NODE_SIZE) { holder.set(holder.prefs.copy(nodeSize = it)) }
        PrefSlider("Link thickness", p.linkWidth, GraphPrefs.LINK_WIDTH) { holder.set(holder.prefs.copy(linkWidth = it)) }
        PrefSlider("Text fade", p.labels, GraphPrefs.LABELS) { holder.set(holder.prefs.copy(labels = it)) }
        if (directed) SwitchRow("Arrows", p.arrows, { holder.set(holder.prefs.copy(arrows = it)) })

        SectionHeader("Forces")
        PrefSlider("Link distance", p.link, Forces.LINK) { holder.set(holder.prefs.copy(link = it)) }
        PrefSlider("Repel", p.repel, Forces.REPEL) { holder.set(holder.prefs.copy(repel = it)) }
        PrefSlider("Centre pull", p.center, Forces.CENTER) { holder.set(holder.prefs.copy(center = it)) }
        Text("Drag a node to move it; Pin keeps it there.", Modifier.padding(horizontal = Space.gutter, vertical = Space.xs),
            style = MaterialTheme.typography.bodySmall, color = c.muted)

        if (viewsGraph != null && api != null) {
            SectionHeader("Saved views")
            val list = GraphViewsPref.views(views, viewsGraph)
            if (!viewsLoaded) Text("Loading…", Modifier.padding(horizontal = Space.gutter), style = MaterialTheme.typography.bodySmall, color = c.muted)
            else if (list.isEmpty()) Text("No saved views. Views are shared with the web.", Modifier.padding(horizontal = Space.gutter),
                style = MaterialTheme.typography.bodySmall, color = c.muted)
            list.forEach { v ->
                Row(Modifier.fillMaxWidth().padding(horizontal = Space.gutter), verticalAlignment = Alignment.CenterVertically) {
                    Text(v.name, Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
                    GhostButton("Load", onClick = { holder.set(GraphViewsPref.prefsOf(GraphViewsPref.viewOf(v.prefs), holder.prefs)); query = v.prefs.query }, small = true)
                    OutisIconButton(OutisIcons.Cross, "Delete view ${v.name}", onClick = { saveViews(GraphViewsPref.withoutView(views, viewsGraph, v.name)) {} }, size = 36.dp)
                }
            }
            Row(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs), verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                OutisTextField(viewName, { viewName = it.take(GraphViewsPref.NAME_MAX) }, Modifier.weight(1f), placeholder = "Name this view")
                PrimaryButton("Save", small = true, enabled = viewsLoaded, onClick = {
                    val problem = GraphViewsPref.problem(views, viewsGraph, viewName)
                    if (problem != null) viewsError = problem
                    else saveViews(GraphViewsPref.withView(views, viewsGraph, viewName, holder.prefs)) { viewName = "" }
                })
            }
            viewsError?.let { Text(it, Modifier.padding(horizontal = Space.gutter), style = MaterialTheme.typography.bodySmall, color = c.error) }
        }
        GhostButton("Restore defaults", onClick = { holder.set(GraphPrefs()); query = "" }, small = true,
            modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.md))
    }
    colorFor?.let { i ->
        ActionSheet("Group colour", GraphTokens.GROUP_COLORS.map { (token, name) ->
            SheetAction(name) { holder.set(holder.prefs.copy(groups = holder.prefs.groups.mapIndexed { j, x -> if (j == i) x.copy(color = token) else x })) }
        }, onDismiss = { colorFor = null })
    }
}

@Composable
private fun GroupRow(i: Int, g: GraphGroup, onQuery: (String) -> Unit, onColor: () -> Unit, onUp: (() -> Unit)?, onRemove: () -> Unit) {
    var q by remember(i, g.query) { mutableStateOf(g.query) }
    LaunchedEffect(q) {
        kotlinx.coroutines.delay(450)
        if (q != g.query) onQuery(q)
    }
    Row(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xxs), verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
        Box(Modifier.size(Dimens.touch).semantics { contentDescription = "Group ${i + 1} colour" }, contentAlignment = Alignment.Center) {
            Pill("", leading = { Swatch(g.color, Modifier.padding(start = Space.sm)) }, onClick = onColor)
        }
        OutisTextField(q, { q = it }, Modifier.weight(1f), placeholder = "path: tag: kind: or words")
        if (onUp != null) OutisIconButton(GraphIcons.Up, "Move group up", onClick = onUp, size = 36.dp)
        OutisIconButton(OutisIcons.Cross, "Remove group", onClick = onRemove, size = 36.dp)
    }
}
