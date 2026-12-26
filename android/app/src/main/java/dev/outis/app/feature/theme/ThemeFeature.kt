package dev.outis.app.feature.theme

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import android.os.Build
import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarResult
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.ui.ActionSheet
import dev.outis.app.core.ui.SheetAction
import dev.outis.app.core.ui.ThemeTokens
import dev.outis.app.core.ui.parseHex
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisDivider
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.PrimaryButton
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import dev.outis.app.core.ui.Borders
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.SwitchRow
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.OutisThemeState
import dev.outis.app.feature.settings.AppPrefs
import dev.outis.app.feature.shell.FeatureContext
import dev.outis.app.feature.shell.FeatureEntry
import kotlinx.coroutines.launch

val themeFeature = FeatureEntry(
    key = "theme",
    label = "Theme",
    icon = ThemeIcons.Palette,
    content = { ctx -> ThemeScreen(ctx) },
)

object ThemeIcons {
    val Palette: androidx.compose.ui.graphics.vector.ImageVector get() = OutisIcons.Palette
}

/**
 * Theme picker (§5.8): built-ins and the user's presets, preset management (Rename, Export, Delete
 * with Undo, Import, Export all; static/js/ui/theme/index.js:140-310) and the colour editor (Colors tab: the
 * five base colours with per-colour reset, Save as preset, Reset to Default).
 */
@Composable
fun ThemeScreen(ctx: FeatureContext) {
    val context = LocalContext.current
    val repo = remember { ThemeRepository.get(context) }
    val prefs = remember { AppPrefs.get(context) }
    val record by repo.record.collectAsState()
    val customs by repo.customs.collectAsState()
    val raw by repo.customsRaw.collectAsState()
    val dynamic by OutisThemeState.dynamicColor.collectAsState()
    val follow by OutisThemeState.followSystem.collectAsState()
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    var editing by rememberSaveable { mutableStateOf(false) }
    var menu by remember { mutableStateOf<ThemeChoice?>(null) }
    var renaming by remember { mutableStateOf<ThemeChoice?>(null) }
    var exportNames by remember { mutableStateOf<List<String>?>(null) }
    LaunchedEffect(Unit) { repo.start(); repo.refresh() }
    val active = repo.activeName(record)
    fun pick(t: ThemeChoice) {
        scope.launch { repo.pick(t).onFailure { snack.showSnackbar("Theme not saved: ${it.userText()}") } }
    }
    val exporter = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("application/json")) { uri: Uri? ->
        val names = exportNames
        exportNames = null
        if (uri != null && names != null) scope.launch {
            attempt {
                val json = if (names.size == 1) ThemePresets.themeFromEntry(names[0], raw[names[0]] as JsonObject) else ThemePresets.exportBundle(raw, names)
                withContext(Dispatchers.IO) { context.contentResolver.openOutputStream(uri)?.use { it.write(PrettyJson.encodeToString(JsonElement.serializer(), json).toByteArray()) } }
            }.onSuccess { snack.showSnackbar("Exported") }.onFailure { snack.showSnackbar("Export failed: ${it.userText()}") }
        }
    }
    val importer = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri: Uri? ->
        if (uri != null) scope.launch {
            val text = attempt { withContext(Dispatchers.IO) { context.contentResolver.openInputStream(uri)?.use { it.readBytes().decodeToString() } } }.getOrNull()
            val data = text?.let { attempt { OutisJson.parseToJsonElement(it) }.getOrNull() }
            if (data == null) { snack.showSnackbar("That file is not JSON."); return@launch }
            val plan = ThemePresets.planImport(data, raw)
            if (plan.add.isEmpty()) { snack.showSnackbar(plan.error); return@launch }
            var next = raw
            plan.add.forEach { (n, e) -> next = ThemePresets.with(next, n, ThemePresets.entryFor(e, null)) }
            repo.saveCustoms(next).onFailure { snack.showSnackbar("Not saved: ${it.userText()}"); return@launch }
            val names = plan.add.map { it.first }
            val label = (if (names.size == 1) "Preset \"${names[0]}\" imported" else "${names.size} presets imported") +
                if (plan.skipped.isNotEmpty()) ". Skipped: " + plan.skipped.joinToString("; ") else ""
            if (snack.showSnackbar(label, actionLabel = "Undo", duration = SnackbarDuration.Long) == SnackbarResult.ActionPerformed) {
                repo.saveCustoms(JsonObject(repo.customsRaw.value.filterKeys { it !in names }))
            }
        }
    }
    fun delete(t: ThemeChoice) = scope.launch {
        val before = repo.customsRaw.value
        val entry = before[t.name] ?: return@launch
        val index = before.keys.indexOf(t.name)
        val wasActive = active == t.name
        repo.saveCustoms(ThemePresets.without(before, t.name)).onFailure { snack.showSnackbar("Not deleted: ${it.userText()}"); return@launch }
        if (wasActive) ThemeCatalog.builtIn(ThemeCatalog.DEFAULT)?.let { repo.pick(it) }
        if (snack.showSnackbar("Preset \"${t.name}\" deleted", actionLabel = "Undo", duration = SnackbarDuration.Long) == SnackbarResult.ActionPerformed) {
            val now = repo.customsRaw.value
            val name = if (now.containsKey(t.name)) ThemePresets.uniqueName(t.name, now) else t.name
            repo.saveCustoms(ThemePresets.insert(now, name, entry, index))
            if (wasActive) ThemeCatalog.customs(repo.customsRaw.value).firstOrNull { it.name == name }?.let { repo.pick(it) }
        }
    }

    if (editing) {
        BackHandler { editing = false }
        ColorEditor(repo, record, customs, raw, active, snack) { editing = false }
        return
    }

    Scaffold(
        topBar = { OutisTopBar("Theme", onBack = ctx.onBack, icon = ThemeIcons.Palette) },
        snackbarHost = { OutisSnackbarHost(snack) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        LazyVerticalGrid(
            columns = GridCells.Adaptive(150.dp),
            modifier = Modifier.fillMaxSize().padding(pad),
            contentPadding = PaddingValues(start = Space.gutter, end = Space.gutter, bottom = Space.xl),
            horizontalArrangement = Arrangement.spacedBy(Space.md),
            verticalArrangement = Arrangement.spacedBy(Space.md),
        ) {
            item(span = { GridItemSpan(maxLineSpan) }) {
                Text(
                    "The app follows the theme picked here or on the web. Built-in themes stay fixed; edit the colours and save them as a preset to keep them.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(top = Space.md),
                )
            }
            item(span = { GridItemSpan(maxLineSpan) }) { SectionHeader("Built-in", count = ThemeCatalog.builtIns.size, gutter = 0.dp) }
            items(ThemeCatalog.builtIns, key = { "b:" + it.name }) { t -> Swatch(t, selected = t.name == active, onClick = { pick(t) }) }
            item(span = { GridItemSpan(maxLineSpan) }) {
                SectionHeader("Your presets", count = customs.size.takeIf { it > 0 }, gutter = 0.dp, action = {
                    LinkButton("Import", onClick = { importer.launch(arrayOf("application/json", "text/plain", "application/octet-stream")) })
                    if (customs.isNotEmpty()) LinkButton("Export all", onClick = { exportNames = customs.map { it.name }; exporter.launch("outis-theme-presets.json") })
                })
            }
            if (customs.isEmpty()) {
                item(span = { GridItemSpan(maxLineSpan) }) {
                    OutisCard(contentPadding = PaddingValues(0.dp)) {
                        EmptyState("No custom presets yet.", body = "Edit colours, then Save as preset, or import a theme file.")
                    }
                }
            } else {
                items(customs, key = { "c:" + it.name }) { t -> Swatch(t, selected = t.name == active, onClick = { pick(t) }, onLongClick = { menu = t }) }
                item(span = { GridItemSpan(maxLineSpan) }) {
                    Text("Long-press a preset to rename, export or delete it.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            item(span = { GridItemSpan(maxLineSpan) }) {
                OutisCard(contentPadding = PaddingValues(0.dp)) {
                    SwitchRow(
                        "Follow system",
                        follow,
                        { on -> scope.launch { prefs.setFollowSystemTheme(on) } },
                        subtitle = "This phone only: light or dark with the phone's dark mode (the theme's light / dark variant, else the built-in one).",
                    )
                }
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                item(span = { GridItemSpan(maxLineSpan) }) {
                    OutisCard(contentPadding = PaddingValues(0.dp)) {
                        SwitchRow(
                            "Material You colours",
                            dynamic,
                            { on -> scope.launch { prefs.setDynamicColor(on) } },
                            subtitle = "Use the phone's wallpaper colours instead of the Outis theme.",
                        )
                    }
                }
            }
            item(span = { GridItemSpan(maxLineSpan) }) {
                GhostButton("Edit colours", icon = ThemeIcons.Palette, onClick = { editing = true }, modifier = Modifier.fillMaxWidth())
            }
            item(span = { GridItemSpan(maxLineSpan) }) {
                Column { StyleCard(record, active, raw, repo, snack) }
            }
        }
    }
    menu?.let { t ->
        ActionSheet(t.label, listOf(
            SheetAction("Apply") { menu = null; pick(t) },
            SheetAction("Rename") { menu = null; renaming = t },
            SheetAction("Export") { menu = null; exportNames = listOf(t.name); exporter.launch("outis-theme-${t.name}.json") },
            SheetAction("Delete", danger = true) { menu = null; delete(t) },
        ), { menu = null })
    }
    renaming?.let { t ->
        var v by remember(t.name) { mutableStateOf(t.name) }
        val to = ThemePresets.slug(v)
        val problem = if (to == t.name) "" else ThemePresets.nameProblem(to, raw, except = t.name)
        OutisDialog(
            onDismiss = { renaming = null },
            title = "Rename preset",
            text = { OutisTextField(v, { v = it.take(ThemePresets.NAME_MAX) }, label = "New name for this preset.", errorText = problem.ifEmpty { null }, modifier = Modifier.fillMaxWidth()) },
            confirmButton = {
                LinkButton("Rename", enabled = problem.isEmpty() && to.isNotEmpty(), onClick = {
                    renaming = null
                    if (to != t.name) scope.launch {
                        repo.saveCustoms(ThemePresets.rename(repo.customsRaw.value, t.name, to)).onFailure { snack.showSnackbar("Not renamed: ${it.userText()}"); return@launch }
                        if (active == t.name) ThemeCatalog.customs(repo.customsRaw.value).firstOrNull { it.name == to }?.let { repo.pick(it) }
                    }
                })
            },
            dismissButton = { LinkButton("Cancel", onClick = { renaming = null }) },
        )
    }
}

/**
 * Style tab (ui/theme/index.js, ui/theme/tokens.js STYLE_DEFAULTS): font, density, text size and corners of the theme,
 * stored on the theme record (and the active preset) like the web. The app follows `worksans` (Work Sans + Figtree)
 * and draws Fira Code for the rest, at its own sizes; the web (and every browser) uses all of these.
 */
@Composable
private fun StyleCard(record: JsonElement?, active: String, raw: JsonObject, repo: ThemeRepository, snack: SnackbarHostState) {
    val scope = rememberCoroutineScope()
    val rec = record as? JsonObject
    val font = ThemeCatalog.fontOfRecord(rec ?: JsonObject(mapOf("name" to JsonPrimitive(active))))
    val density = (rec?.get("density") as? JsonPrimitive)?.content ?: "comfortable"
    val style = (rec?.get("style") as? JsonObject) ?: JsonObject(emptyMap())
    val radius = (style["radius"] as? JsonPrimitive)?.content?.toDoubleOrNull() ?: 1.0
    val size = (style["fontSize"] as? JsonPrimitive)?.content?.toDoubleOrNull()?.toInt() ?: 0
    fun save(look: Map<String, JsonElement>) = scope.launch {
        val colors = (rec?.get("colors") as? JsonObject) ?: (ThemeCatalog.builtIn(active)?.colors ?: JsonObject(emptyMap()))
        repo.saveRecord(rec?.let { (it["name"] as? JsonPrimitive)?.content } ?: active, colors, look).onFailure { snack.showSnackbar("Not saved: ${it.userText()}") }
        (raw[active] as? JsonObject)?.let { e -> repo.saveCustoms(ThemePresets.with(raw, active, JsonObject(e + look))) }
    }
    fun styleWith(k: String, v: JsonElement) = mapOf("style" to JsonObject(ThemeStyle.defaults + style + (k to v)))
    // Inside the grid, which already has the gutter: header and card at gutter 0 (CardGroup would inset them
    // twice).
    SectionHeader("Style", gutter = 0.dp)
    OutisCard(contentPadding = PaddingValues(0.dp)) {
        Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            Text("Font", style = MaterialTheme.typography.bodyMedium)
            dev.outis.app.core.ui.components.SegmentedTabs(ThemeStyle.FONTS.map { dev.outis.app.core.ui.components.TabItem(it.second) }, ThemeStyle.FONTS.indexOfFirst { it.first == font }.coerceAtLeast(0), { save(mapOf("font" to JsonPrimitive(ThemeStyle.FONTS[it].first))) })
            Text("Density", style = MaterialTheme.typography.bodyMedium)
            dev.outis.app.core.ui.components.SegmentedTabs(ThemeStyle.DENSITIES.map { dev.outis.app.core.ui.components.TabItem(it.second) }, ThemeStyle.DENSITIES.indexOfFirst { it.first == density }.coerceAtLeast(0), { save(mapOf("density" to JsonPrimitive(ThemeStyle.DENSITIES[it].first))) })
            Text("Text size", style = MaterialTheme.typography.bodyMedium)
            dev.outis.app.core.ui.components.SegmentedTabs(ThemeStyle.SIZES.map { dev.outis.app.core.ui.components.TabItem(if (it == 0) "Auto" else "$it") }, ThemeStyle.SIZES.indexOf(size).coerceAtLeast(0), { save(styleWith("fontSize", JsonPrimitive(ThemeStyle.SIZES[it]))) })
            Text("Corners", style = MaterialTheme.typography.bodyMedium)
            dev.outis.app.core.ui.components.SegmentedTabs(ThemeStyle.CORNERS.map { dev.outis.app.core.ui.components.TabItem(it.second) }, ThemeStyle.CORNERS.indexOfFirst { it.first == radius }.coerceAtLeast(0), { save(styleWith("radius", JsonPrimitive(ThemeStyle.CORNERS[it].first))) })
        }
    }
    Text(
        "Font, spacing and corners of the web app. This app follows Work Sans and draws Fira Code for the other fonts, at its own sizes.",
        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = Modifier.padding(start = Space.xs, top = Space.xs + Space.xxs),
    )
}

/** ui/theme/tokens.js STYLE_DEFAULTS / DENSITIES and ui/theme/index.js FONT_MAP, as pickers. */
object ThemeStyle {
    val FONTS = listOf("worksans" to "Work Sans", "mono" to "Mono", "sans" to "Sans", "serif" to "Serif", "opendyslexic" to "Dyslexic")
    val DENSITIES = listOf("compact" to "Compact", "comfortable" to "Comfortable", "spacious" to "Roomy")
    val SIZES = listOf(0, 13, 14, 15, 16, 18)
    val CORNERS = listOf(0.0 to "Sharp", 1.0 to "Default", 2.0 to "Round")
    val defaults: Map<String, JsonElement> = mapOf(
        "fontSize" to JsonPrimitive(0), "lineHeight" to JsonPrimitive(1.5), "fontWeight" to JsonPrimitive(400), "radius" to JsonPrimitive(1),
        "borderWidth" to JsonPrimitive(1), "shadow" to JsonPrimitive("soft"), "motion" to JsonPrimitive("on"),
    )
}

private val PrettyJson = kotlinx.serialization.json.Json { prettyPrint = true }

/**
 * Colors tab: the five base colours of the theme on screen, each with a hex field and a reset to the
 * theme's own value. Apply saves them as the active theme (a preset saves into itself, a built-in as
 * the "custom" slot, as ui/theme/index.js does); Save as preset stores a named copy; Reset to Default picks the
 * default theme.
 */
@Composable
private fun ColorEditor(
    repo: ThemeRepository,
    record: JsonElement?,
    customs: List<ThemeChoice>,
    raw: JsonObject,
    active: String,
    snack: SnackbarHostState,
    onBack: () -> Unit,
) {
    val scope = rememberCoroutineScope()
    val base: ThemeChoice? = customs.firstOrNull { it.name == active } ?: ThemeCatalog.builtIn(active)
    val current = ((record as? JsonObject)?.get("colors") as? JsonObject) ?: base?.colors ?: JsonObject(emptyMap())
    val draft = remember(record) {
        androidx.compose.runtime.mutableStateMapOf<String, String>().apply {
            ThemePresets.COLOR_KEYS.forEach { k -> put(k, (current[k] as? JsonPrimitive)?.content.orEmpty()) }
        }
    }
    var saveAs by remember { mutableStateOf(false) }
    val valid = ThemePresets.COLOR_KEYS.all { ThemePresets.isHex(draft[it]) }
    val labels = mapOf("bg" to "Background", "fg" to "Text", "panel" to "Panels", "border" to "Borders", "red" to "Accent")
    fun colors(): JsonObject {
        val out = LinkedHashMap<String, JsonElement>()
        ThemePresets.COLOR_KEYS.forEach { out[it] = JsonPrimitive(draft[it]!!) }
        current["advanced"]?.let { out["advanced"] = it }
        return JsonObject(out)
    }
    Scaffold(
        topBar = { OutisTopBar("Colours", onBack = onBack, subtitle = base?.label ?: active) },
        snackbarHost = { OutisSnackbarHost(snack) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        Column(Modifier.fillMaxSize().padding(pad).verticalScroll(rememberScrollState()).padding(bottom = Space.xl)) {
            val preview = ThemeTokens.fromHex(draft["bg"], draft["fg"], draft["panel"], draft["border"], draft["red"])
            if (preview != null) Swatch(ThemeChoice("preview", "Preview", preview, false, JsonObject(emptyMap())), selected = false, onClick = {}, modifier = Modifier.padding(Space.gutter))
            CardGroup("Base colours", footer = "Hex colours like #1c2a38. Apply shows them everywhere, the web too.") {
                ThemePresets.COLOR_KEYS.forEachIndexed { i, k ->
                    val orig = (base?.colors?.get(k) as? JsonPrimitive)?.content
                    Row(Modifier.fillMaxWidth().padding(horizontal = Space.md, vertical = Space.sm), verticalAlignment = Alignment.CenterVertically) {
                        Box(Modifier.size(Dimens.icon).clip(OutisShapes.pill).background(parseHex(draft[k]) ?: MaterialTheme.colorScheme.background).border(Borders.width, MaterialTheme.colorScheme.border, OutisShapes.pill))
                        Spacer(Modifier.width(Space.md))
                        OutisTextField(
                            draft[k].orEmpty(), { draft[k] = it.trim().take(7) }, label = labels[k], modifier = Modifier.weight(1f),
                            errorText = if (ThemePresets.isHex(draft[k])) null else "#rrggbb",
                            trailing = { if (orig != null && !orig.equals(draft[k], true)) LinkButton("Reset", onClick = { draft[k] = orig }) },
                        )
                    }
                    if (i < ThemePresets.COLOR_KEYS.size - 1) OutisDivider()
                }
            }
            Row(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.md), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                PrimaryButton("Apply", enabled = valid, small = true, onClick = {
                    scope.launch {
                        val isPreset = raw.containsKey(active)
                        val name = if (isPreset) active else "custom"
                        if (isPreset) repo.saveCustoms(ThemePresets.with(raw, active, ThemePresets.entryFor(JsonObject((raw[active] as JsonObject) + colors()), raw[active] as? JsonObject)))
                        repo.saveRecord(name, colors()).onSuccess { snack.showSnackbar(if (isPreset) "Saved to \"$active\"" else "Applied; Save as preset to keep it") }
                            .onFailure { snack.showSnackbar("Not saved: ${it.userText()}") }
                    }
                })
                GhostButton("Save as preset", enabled = valid, small = true, onClick = { saveAs = true })
                GhostButton("Reset to Default", small = true, onClick = {
                    scope.launch { ThemeCatalog.builtIn(ThemeCatalog.DEFAULT)?.let { repo.pick(it) } }
                })
            }
        }
    }
    if (saveAs) {
        var v by remember { mutableStateOf("") }
        val slug = ThemePresets.slug(v)
        val problem = when {
            v.isEmpty() -> ""
            raw.size >= ThemePresets.MAX_PRESETS && !raw.containsKey(slug) -> "Preset limit (${ThemePresets.MAX_PRESETS}) reached."
            else -> ThemePresets.nameProblem(slug, raw)
        }
        OutisDialog(
            onDismiss = { saveAs = false },
            title = "Save as preset",
            text = { OutisTextField(v, { v = it.take(ThemePresets.NAME_MAX) }, label = "Name", errorText = problem.ifEmpty { null }, modifier = Modifier.fillMaxWidth()) },
            confirmButton = {
                LinkButton("Save", enabled = slug.isNotEmpty() && problem.isEmpty(), onClick = {
                    saveAs = false
                    scope.launch {
                        val look = (record as? JsonObject)?.filterKeys { it in listOf("font", "density", "style", "bgPattern") }.orEmpty()
                        val entry = ThemePresets.entryFor(JsonObject(colors() + look), null)
                        repo.saveCustoms(ThemePresets.with(repo.customsRaw.value, slug, entry)).onFailure { snack.showSnackbar("Not saved: ${it.userText()}"); return@launch }
                        ThemeCatalog.customs(repo.customsRaw.value).firstOrNull { it.name == slug }?.let { repo.pick(it) }
                        snack.showSnackbar("Preset \"$slug\" saved")
                    }
                })
            },
            dismissButton = { LinkButton("Cancel", onClick = { saveAs = false }) },
        )
    }
}

@OptIn(androidx.compose.foundation.ExperimentalFoundationApi::class)
@Composable
private fun Swatch(t: ThemeChoice, selected: Boolean, onClick: () -> Unit, modifier: Modifier = Modifier, onLongClick: (() -> Unit)? = null) {
    val shape = OutisShapes.card
    val ring = if (selected) MaterialTheme.colorScheme.primary else t.tokens.border
    Column(
        modifier
            .clip(shape)
            .border(if (selected) Borders.focused else Borders.width, ring, shape)
            .combinedClickable(onClick = onClick, onLongClick = onLongClick)
            .background(t.tokens.bg)
            .padding(Space.md)
            .semantics { this.selected = selected },
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(Dimens.iconSmall).clip(OutisShapes.pill).background(t.tokens.red))
            Spacer(Modifier.width(Space.sm))
            Text(
                t.label,
                color = t.tokens.fg,
                style = MaterialTheme.typography.labelLarge,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.weight(1f),
            )
            if (selected) Icon(OutisIcons.Check, contentDescription = "Active", tint = t.tokens.fg, modifier = Modifier.size(Dimens.iconSmall))
        }
        Spacer(Modifier.height(Space.sm))
        Box(
            Modifier.fillMaxWidth().height(Dimens.controlSmall).clip(OutisShapes.control).background(t.tokens.panel)
                .border(Borders.width, t.tokens.border, OutisShapes.control).padding(Space.xs + Space.xxs),
        ) {
            Text("Aa", color = t.tokens.fg, style = MaterialTheme.typography.bodySmall)
        }
    }
}
