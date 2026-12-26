package dev.outis.app.feature.gallery

import dev.outis.app.core.ui.components.loadOf
import dev.outis.app.core.ui.components.Load
import dev.outis.app.core.network.userText
import android.graphics.BitmapFactory
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.input.KeyboardType
import coil3.compose.AsyncImage
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.ui.Borders
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.card
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.SegmentedTabs
import dev.outis.app.core.ui.components.SwitchRow
import dev.outis.app.core.ui.components.TabItem
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.toast
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.rememberAuthImageLoader
import dev.outis.app.feature.shell.FeatureContext
import dev.outis.app.feature.workspace.ui.FileIcons
import dev.outis.app.feature.workspace.ui.downloadToCache
import dev.outis.app.feature.workspace.ui.shareFile
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject

private val THEMES = listOf("dark" to "Dark", "light" to "Light", "both" to "Both")

private fun decode(bytes: ByteArray): ImageBitmap? = dev.outis.app.core.ui.attempt { BitmapFactory.decodeByteArray(bytes, 0, bytes.size)?.asImageBitmap() }.getOrNull()

/** A rendered PNG preview (or its error) inside a bordered box. */
@Composable
private fun PreviewBox(state: Load<ImageBitmap>?, label: String? = null) {
    val c = MaterialTheme.colorScheme
    Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        label?.let { Text(it, style = MaterialTheme.typography.labelSmall, color = c.muted) }
        Box(Modifier.fillMaxWidth().heightIn(min = Space.xxl * 4).clip(OutisShapes.card).background(c.card).border(Borders.width, c.border, OutisShapes.card),
            contentAlignment = Alignment.Center) {
            when (state) {
                null, Load.Loading -> LoadingState(label = "Drawing…")
                is Load.Err -> Text(state.message, color = c.error, style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(Space.md))
                is Load.Ok -> Image(state.value, contentDescription = "Preview", contentScale = ContentScale.FillWidth, modifier = Modifier.fillMaxWidth())
            }
        }
    }
}

// ── Create tab ──────────────────────────────────────────────────

/**
 * Create tab (gallery/create.js): an image from a prompt through the Image role (size, quality, style, seed as the
 * model takes them; gallery/create.js:280-360) and the chart / card / diagram maker.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun CreateTab(ctx: FeatureContext, api: GalleryApi, st: GalleryState, onTemplates: () -> Unit, onOpenImage: (String) -> Unit, onLayered: () -> Unit) {
    val scope = rememberCoroutineScope()
    val loader = rememberAuthImageLoader(ctx.container)
    var backend by remember { mutableStateOf<Load<ImageBackend>>(Load.Loading) }
    var attempt by remember { mutableStateOf(0) }
    var prompt by remember { mutableStateOf("") }
    var size by remember { mutableStateOf<String?>(null) }
    var custom by remember { mutableStateOf("") }
    var quality by remember { mutableStateOf<String?>(null) }
    var style by remember { mutableStateOf("") }
    var seed by remember { mutableStateOf("") }
    var running by remember { mutableStateOf(false) }
    var status by remember { mutableStateOf<String?>(null) }
    var result by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(attempt) {
        backend = loadOf { api.backend() }
        (backend as? Load.Ok)?.value?.let { b ->
            size = b.sizes.firstOrNull { it == "1024x1024" } ?: b.sizes.firstOrNull()
            quality = b.qualities.firstOrNull { it == "medium" } ?: b.qualities.firstOrNull()
        }
    }
    fun roles() = ctx.openFeature("settings", "roles")

    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).imePadding()) {
        SectionHeader("Charts, cards and diagrams")
        CardGroup(null, footer = "No model needed: pick a template, fill the fields, save to the Gallery.") {
            ListRow("Pick a template", subtitle = "Key figures, timelines, flowcharts, bar / line / pie charts…", icon = GalleryIcons.Chart, chevron = true, onClick = onTemplates)
        }
        SectionHeader("Image from a prompt")
        when (val b = backend) {
            Load.Loading -> LoadingState()
            is Load.Err -> ErrorState(b.message, onRetry = { attempt++ })
            is Load.Ok -> {
                val be = b.value
                if (!be.enabled || !be.available) {
                    EmptyState(
                        if (!be.enabled) "Image generation is off." else "No image model set.",
                        body = (if (!be.enabled) "Turn it on with the Image role (the \"Allow image generation\" switch) and pick its model."
                            else "To make pictures from a prompt, pick an image model for the Image role (an OpenAI image model, DALL-E, or a local diffusion server).") +
                            " Charts, diagrams and cards need no model: pick a template above.",
                        icon = FileIcons.Sparkle, actionLabel = "Open Settings > Roles", onAction = ::roles,
                    )
                } else OutisCard(Modifier.fillMaxWidth().padding(horizontal = Space.gutter)) {
                    Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text("Uses ${if (be.model == "auto") "your image endpoint" else be.model} (Image role).", style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.muted, modifier = Modifier.weight(1f))
                            LinkButton("Change", onClick = ::roles)
                        }
                        OutisTextField(prompt, { prompt = it.take(4000) }, Modifier.fillMaxWidth(), label = "Prompt", placeholder = "A lighthouse on a cliff at dusk, watercolour",
                            supportingText = "Say what is in the picture, the setting and the look (photo, watercolour, flat icon...).", singleLine = false, minLines = 3)
                        if (be.sizes.isNotEmpty()) {
                            Text("Size", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.muted)
                            FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                                be.sizes.forEach { s -> Pill(s, selected = size == s, onClick = { size = s }) }
                                if (be.freeSize) Pill("Custom...", selected = size == "custom", onClick = { size = "custom" })
                            }
                            if (size == "custom") OutisTextField(custom, { custom = it }, Modifier.fillMaxWidth(), label = "Width x height", placeholder = "896x1152")
                        }
                        if (be.qualities.isNotEmpty()) {
                            Text("Quality", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.muted)
                            FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                                be.qualities.forEach { q -> Pill(q, selected = quality == q, onClick = { quality = q }) }
                            }
                        }
                        if (be.styles.isNotEmpty()) {
                            Text("Style", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.muted)
                            FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                                Pill("Model default", selected = style.isEmpty(), onClick = { style = "" })
                                be.styles.forEach { s -> Pill(s, selected = style == s, onClick = { style = s }) }
                            }
                        }
                        if (be.seed) OutisTextField(seed, { seed = it.filter { ch -> ch.isDigit() || ch == '-' } }, Modifier.fillMaxWidth(), label = "Seed", placeholder = "random",
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number))
                        Text((if (be.seed) "Same seed and prompt give the same picture." else "This model does not take a seed.") +
                            if (be.styles.isEmpty()) " Style presets are not offered by this model; describe the look in the prompt." else "",
                            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                        status?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = if (running) MaterialTheme.colorScheme.muted else MaterialTheme.colorScheme.error) }
                        PrimaryButton("Generate", enabled = !running, loading = running, onClick = {
                            if (prompt.isBlank()) { status = "Describe the image first."; return@PrimaryButton }
                            running = true; status = "Generating... (this can take a minute)"; result = null
                            scope.launch {
                                try {
                                    val sz = if (size == "custom") custom.trim() else size
                                    val r = api.generate(prompt.trim(), sz, quality, style, seed)
                                    if (r.ok && r.imageId != null) { result = r.imageId; status = null; st.refresh() } else status = r.error ?: "Generation failed"
                                } catch (e: CancellationException) { throw e } catch (e: Exception) { status = e.userText() } finally { running = false }
                            }
                        })
                        result?.let { id ->
                            AsyncImage(GalleryImage(id).image, prompt, imageLoader = loader, contentScale = ContentScale.FillWidth,
                                modifier = Modifier.fillMaxWidth().clip(OutisShapes.card))
                            GhostButton("Open in Gallery", small = true, onClick = { onOpenImage(id) })
                        }
                    }
                }
            }
        }
        SectionHeader("Layered editor")
        CardGroup(null, footer = "Layers, canvases and saved editor projects are a desktop editor; single-photo edits are native (open a photo, then Edit).") {
            ListRow("Layered editor (web)", icon = FileIcons.Web, chevron = true, onClick = onLayered)
        }
    }
}

// ── template gallery + form ─────────────────────────────────────

/**
 * The visual maker (gallery/create.js): template gallery (All / Cards / Diagrams / Charts; Dark / Light / Both;
 * style chips; variants), then the form with a live preview, Fill with LLM, Edit as JSON and the saves.
 * [editId] re-opens a saved visual (Save changes / Save as new).
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun VisualMaker(ctx: FeatureContext, api: GalleryApi, st: GalleryState, editId: String?, onClose: () -> Unit, onOpenImage: (String) -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    var catalog by remember { mutableStateOf<Load<VisualCatalog>>(Load.Loading) }
    var attempt by remember { mutableStateOf(0) }
    var group by remember { mutableStateOf("all") }
    var theme by remember { mutableStateOf("dark") }
    var style by remember { mutableStateOf<String?>(null) }
    var tpl by remember { mutableStateOf<VisualTemplate?>(null) }
    val texts = remember { mutableStateMapOf<String, String>() }
    var jsonMode by remember { mutableStateOf(false) }
    var jsonText by remember { mutableStateOf("") }
    var describe by remember { mutableStateOf("") }
    var filling by remember { mutableStateOf(false) }
    var fillStatus by remember { mutableStateOf<String?>(null) }
    var preview by remember { mutableStateOf<Load<ImageBitmap>?>(null) }
    var previewLight by remember { mutableStateOf<Load<ImageBitmap>?>(null) }
    var formError by remember { mutableStateOf<String?>(null) }
    var currentId by remember { mutableStateOf(editId) }
    var saving by remember { mutableStateOf(false) }
    var saved by remember { mutableStateOf<VisualSaved?>(null) }
    var pickPage by remember { mutableStateOf(false) }
    var pickDoc by remember { mutableStateOf<VisualSaved?>(null) }
    var tick by remember { mutableStateOf(0) }

    fun load(t: VisualTemplate, fields: JsonObject) {
        tpl = t
        texts.clear()
        (t.common + t.fields).forEach { f -> texts[f.name] = GalleryLogic.fieldText(GalleryLogic.editorOf(f), fields[f.name]) }
        jsonText = OutisJson.encodeToString(JsonElement.serializer(), fields)
        tick++
    }
    fun collect(): JsonObject {
        val t = tpl ?: return JsonObject(emptyMap())
        if (jsonMode) {
            return (dev.outis.app.core.ui.attempt { OutisJson.parseToJsonElement(jsonText) }.getOrNull() as? JsonObject) ?: throw IllegalArgumentException("Edit as JSON: not a JSON object")
        }
        val out = LinkedHashMap<String, JsonElement>()
        (t.common + t.fields).forEach { f ->
            val v = try { GalleryLogic.fieldValue(GalleryLogic.editorOf(f), texts[f.name].orEmpty()) } catch (e: IllegalArgumentException) {
                throw IllegalArgumentException("${f.name}: ${e.message}")
            }
            if (v != null) out[f.name] = v
        }
        return JsonObject(out)
    }
    fun spec(themeOverride: String? = null): VisualSpec {
        val c = (catalog as? Load.Ok)?.value
        return VisualSpec(tpl!!.name, collect(), themeOverride ?: if (theme == "both") "dark" else theme, style ?: c?.defaultStyle ?: "classic")
    }

    LaunchedEffect(attempt) {
        catalog = loadOf { api.templates() }
        val c = (catalog as? Load.Ok)?.value ?: return@LaunchedEffect
        if (style == null) style = c.defaultStyle
        if (editId != null && tpl == null) {
            dev.outis.app.core.ui.attempt { api.visualSpec(editId) }.onSuccess { row ->
                val s = row.spec ?: return@onSuccess
                theme = s.theme; style = s.style
                c.templates.firstOrNull { it.name == s.template }?.let { load(it, s.fields) }
            }.onFailure { snack.showSnackbar("This image has no visual spec to edit") }
        }
    }
    LaunchedEffect(tpl?.name, tick, theme, style, jsonMode) {
        if (tpl == null) return@LaunchedEffect
        delay(600)
        val s = dev.outis.app.core.ui.attempt { spec() }
        if (s.isFailure) { formError = s.exceptionOrNull()?.message; return@LaunchedEffect }
        formError = null
        preview = Load.Loading
        preview = loadOf { decode(api.preview(s.getOrThrow().copy(theme = if (theme == "light") "light" else "dark"))) ?: error("No preview") }
        previewLight = if (theme == "both") loadOf { decode(api.preview(s.getOrThrow().copy(theme = "light"))) ?: error("No preview") } else null
    }

    fun save(mode: String, page: WikiPage? = null) = scope.launch {
        val s = dev.outis.app.core.ui.attempt { spec() }.getOrElse { formError = it.userText(); return@launch }
        saving = true
        try {
            val out = api.saveVisual(s, replaceId = currentId.takeIf { mode != "new" }, wikiPage = page?.path, albumId = st.query.album)
            saved = out
            currentId = out.imageId
            st.refresh()
            when {
                out.wikiError != null -> snack.toast(scope, "Saved, but the wiki insert failed: ${out.wikiError}")
                page != null -> snack.showSnackbar("Saved and added to ${page.title}")
                else -> snack.showSnackbar(if (mode == "gallery" && editId != null) "Visual updated" else "Saved to the Gallery")
            }
            if (mode == "doc") pickDoc = out
        } catch (e: CancellationException) { throw e } catch (e: Exception) {
            snack.toast(scope, e.userText().ifBlank { "Save failed" })
        } finally { saving = false }
    }
    fun export(fmt: String) = scope.launch {
        val id = currentId ?: return@launch
        dev.outis.app.core.ui.attempt {
            val f = downloadToCache(context, ctx.container.api, api.exportPath(id), mapOf("fmt" to fmt), "visual-$id.$fmt")
            shareFile(context, f, if (fmt == "png") "image/png" else "image/svg+xml")
        }.onFailure { snack.toast(scope, it.userText()) }
    }

    val t = tpl
    Scaffold(
        topBar = { OutisTopBar(t?.label ?: "Create a visual", onBack = { if (t != null && editId == null) { tpl = null; saved = null; currentId = null } else onClose() }, accentTitle = false) },
        snackbarHost = { OutisSnackbarHost(snack) },
    ) { pad ->
        Box(Modifier.fillMaxSize().padding(pad).imePadding()) {
            when (val c = catalog) {
                Load.Loading -> LoadingState(Modifier.fillMaxSize())
                is Load.Err -> ErrorState(c.message, onRetry = { attempt++ })
                is Load.Ok -> if (t == null) {
                    val cat = c.value
                    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())) {
                        PillRow {
                            Pill("All", selected = group == "all", onClick = { group = "all" })
                            cat.groups.forEach { g -> Pill(g.label, selected = group == g.id, onClick = { group = g.id }) }
                        }
                        SegmentedTabs(THEMES.map { TabItem(it.second) }, THEMES.indexOfFirst { it.first == theme }.coerceAtLeast(0), { theme = THEMES[it].first },
                            Modifier.padding(horizontal = Space.gutter, vertical = Space.xs))
                        if (cat.styles.isNotEmpty()) PillRow { cat.styles.forEach { s -> Pill(s.label.ifBlank { s.id }, selected = style == s.id, onClick = { style = s.id }) } }
                        GalleryLogic.inGroup(cat.templates, group).groupBy { it.group }.forEach { (g, list) ->
                            SectionHeader(cat.groups.firstOrNull { it.id == g }?.label ?: g, count = list.size)
                            CardGroup(null) {
                                list.forEachIndexed { i, tp ->
                                    Column {
                                        ListRow(tp.label.ifBlank { tp.name }, subtitle = tp.summary.ifBlank { null }, icon = GalleryIcons.Chart, chevron = true,
                                            divider = tp.variants.size <= 1 && i < list.lastIndex, onClick = { load(tp, GalleryLogic.variantFields(tp, "default")) })
                                        if (tp.variants.size > 1) {
                                            PillRow { tp.variants.forEach { v -> Pill(v.label, onClick = { load(tp, GalleryLogic.variantFields(tp, v.id)) }) } }
                                            if (i < list.lastIndex) dev.outis.app.core.ui.components.OutisDivider()
                                        }
                                    }
                                }
                            }
                        }
                    }
                } else {
                    val cat = c.value
                    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(bottom = Space.xl)) {
                        Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                            PreviewBox(preview, if (theme == "both") "Dark" else null)
                            if (theme == "both") PreviewBox(previewLight, "Light")
                            formError?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
                        }
                        SectionHeader("Describe it")
                        Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                            OutisTextField(describe, { describe = it }, Modifier.fillMaxWidth(), placeholder = "What should it show? Your utility model fills the fields below.", singleLine = false, minLines = 2)
                            fillStatus?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted) }
                            GhostButton("Fill with LLM", icon = FileIcons.Sparkle, small = true, loading = filling, enabled = describe.isNotBlank() && !filling, onClick = {
                                filling = true; fillStatus = "Filling…"
                                scope.launch {
                                    try {
                                        val cur = dev.outis.app.core.ui.attempt { collect() }.getOrDefault(JsonObject(emptyMap()))
                                        val out = api.fill(t.name, describe.trim(), cur)
                                        if (out.ok && out.fields != null) { load(t, out.fields); fillStatus = "Filled; check the preview." } else fillStatus = out.error ?: "Could not fill the fields"
                                    } catch (e: CancellationException) { throw e } catch (e: Exception) { fillStatus = e.userText() } finally { filling = false }
                                }
                            })
                        }
                        SectionHeader("Fields", action = {
                            LinkButton(if (jsonMode) "Edit as form" else "Edit as JSON", onClick = {
                                if (!jsonMode) { jsonText = dev.outis.app.core.ui.attempt { OutisJson.encodeToString(JsonElement.serializer(), collect()) }.getOrDefault(jsonText); jsonMode = true }
                                else dev.outis.app.core.ui.attempt { (OutisJson.parseToJsonElement(jsonText) as JsonObject) }.onSuccess { load(t, it); jsonMode = false }.onFailure { formError = "Edit as JSON: not a JSON object" }
                            })
                        })
                        Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                            if (jsonMode) {
                                OutisTextField(jsonText, { jsonText = it; tick++ }, Modifier.fillMaxWidth(), singleLine = false, minLines = 8,
                                    textStyle = MaterialTheme.typography.bodySmall.copy(fontFamily = FontFamily.Monospace))
                            } else (t.common + t.fields).forEach { f -> FieldInput(f, texts[f.name].orEmpty()) { texts[f.name] = it; tick++ } }
                        }
                        SectionHeader("Look")
                        SegmentedTabs(THEMES.map { TabItem(it.second) }, THEMES.indexOfFirst { it.first == theme }.coerceAtLeast(0), { theme = THEMES[it].first },
                            Modifier.padding(horizontal = Space.gutter, vertical = Space.xs))
                        if (cat.styles.isNotEmpty()) PillRow { cat.styles.forEach { s -> Pill(s.label.ifBlank { s.id }, selected = style == s.id, onClick = { style = s.id }) } }
                        SectionHeader("Save")
                        Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                            PrimaryButton(if (currentId != null) "Save changes" else "Save to Gallery", loading = saving, enabled = !saving, onClick = { save("gallery") }, modifier = Modifier.fillMaxWidth())
                            if (currentId != null) GhostButton("Save as new", enabled = !saving, onClick = { save("new") }, modifier = Modifier.fillMaxWidth())
                            GhostButton("Save and insert into wiki page...", enabled = !saving, onClick = { pickPage = true }, modifier = Modifier.fillMaxWidth())
                            GhostButton("Save and attach to document...", enabled = !saving, onClick = { save("doc") }, modifier = Modifier.fillMaxWidth())
                            Text(if (theme == "both") "Saving uses the dark version; pick Light to save that one."
                                else "Saved into the wiki media folder (Settings > Library & Wiki); the Gallery shows it. Edit on the photo reopens this form.",
                                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                            if (currentId != null) Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                                GhostButton("Export SVG", small = true, onClick = { export("svg") })
                                GhostButton("Export PNG", small = true, onClick = { export("png") })
                                GhostButton("Open in Gallery", small = true, onClick = { currentId?.let(onOpenImage) })
                            }
                        }
                    }
                }
            }
        }
    }
    if (pickPage) PagePicker(api, onDismiss = { pickPage = false }) { p -> pickPage = false; save("wiki", p) }
    pickDoc?.let { out ->
        DocPicker(api, onDismiss = { pickDoc = null }) { d ->
            pickDoc = null
            scope.launch {
                dev.outis.app.core.ui.attempt { api.attachToDocument(d.id, t?.label ?: "Image", out.imageUrl ?: return@launch) }
                    .onSuccess { snack.showSnackbar("Added to ${d.title}") }
                    .onFailure { snack.toast(scope, it.userText().ifBlank { "Could not add the image to the document" }) }
            }
        }
    }
}

/** One form field by its editor (catalog.py `_editor`); lists of rows / trees / any edit as JSON. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun FieldInput(f: VisualField, value: String, onChange: (String) -> Unit) {
    val ed = GalleryLogic.editorOf(f)
    val label = f.name.replace('_', ' ').replaceFirstChar { it.uppercase() } + if (f.required) " *" else ""
    when (ed) {
        "bool" -> CardGroup(null) { SwitchRow(label, checked = value == "true", onCheckedChange = { onChange(it.toString()) }, subtitle = f.help) }
        "choice" -> Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
            Text(label, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.muted)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                if (!f.required) Pill("Default", selected = value.isBlank(), onClick = { onChange("") })
                f.choices.forEach { ch -> Pill(ch, selected = value == ch, onClick = { onChange(ch) }) }
            }
            f.help?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted) }
        }
        "text", "number" -> OutisTextField(value, onChange, Modifier.fillMaxWidth(), label = label, supportingText = f.help,
            keyboardOptions = if (ed == "number") KeyboardOptions(keyboardType = KeyboardType.Decimal) else KeyboardOptions.Default)
        "textarea", "lines", "numbers" -> OutisTextField(value, onChange, Modifier.fillMaxWidth(), label = label,
            supportingText = f.help ?: if (ed == "lines") "One per line." else if (ed == "numbers") "Numbers, comma separated; - for a gap." else null,
            singleLine = false, minLines = if (ed == "textarea") 2 else 3)
        else -> OutisTextField(value, onChange, Modifier.fillMaxWidth(), label = "$label (JSON)", supportingText = f.help, singleLine = false, minLines = 3,
            textStyle = MaterialTheme.typography.bodySmall.copy(fontFamily = FontFamily.Monospace))
    }
}

// ── Edit with agent ─────────────────────────────────────────────

/**
 * "Edit with agent" for a saved visual (vault/blockEdit.js:377 `openAgentEdit`, visual kind): an instruction goes to
 * `/api/visuals/fill` with the current fields, the proposal is previewed, Replace re-renders in place, Undo puts it back.
 */
@Composable
internal fun AgentEditScreen(api: GalleryApi, img: GalleryImage, snack: SnackbarHostState, outer: kotlinx.coroutines.CoroutineScope, onClose: () -> Unit, onChanged: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var original by remember { mutableStateOf<Load<VisualSpec>>(Load.Loading) }
    var proposal by remember { mutableStateOf<VisualSpec?>(null) }
    var current by remember { mutableStateOf<Load<ImageBitmap>?>(null) }
    var proposed by remember { mutableStateOf<Load<ImageBitmap>?>(null) }
    var input by remember { mutableStateOf("") }
    val log = remember { mutableStateListOf<Pair<String, String>>() }
    var working by remember { mutableStateOf(false) }
    var replacing by remember { mutableStateOf(false) }
    var status by remember { mutableStateOf("Nothing changes until you tap Replace.") }
    LaunchedEffect(img.id) {
        original = loadOf { api.visualSpec(img.id).spec ?: error("This image has no visual spec to edit") }
        (original as? Load.Ok)?.value?.let { s -> current = loadOf { decode(api.preview(s)) ?: error("No preview") } }
    }
    fun ask() {
        val text = input.trim()
        val base = (original as? Load.Ok)?.value ?: return
        if (text.isEmpty() || working) return
        input = ""
        log.add("user" to text)
        working = true
        status = "The agent is working…"
        scope.launch {
            try {
                val cur = proposal ?: base
                val out = api.fill(cur.template, text, cur.fields)
                if (!out.ok || out.fields == null) error(out.error ?: "The model gave no fields.")
                val p = cur.copy(fields = out.fields)
                proposal = p
                log.add("agent" to "Updated the fields.")
                proposed = Load.Loading
                proposed = loadOf { decode(api.preview(p)) ?: error("No preview") }
                status = "Check the preview, then Replace or ask for more changes."
            } catch (e: CancellationException) { throw e } catch (e: Exception) {
                log.add("error" to (e.userText("The agent could not answer.")))
                status = "Nothing changed."
            } finally { working = false }
        }
    }
    Scaffold(
        topBar = { OutisTopBar("Edit with agent: visual", onBack = onClose) },
        snackbarHost = { OutisSnackbarHost(snack) },
    ) { pad ->
        when (val o = original) {
            Load.Loading -> LoadingState(Modifier.fillMaxSize().padding(pad))
            is Load.Err -> ErrorState(o.message, onRetry = null, modifier = Modifier.padding(pad))
            is Load.Ok -> Column(Modifier.fillMaxSize().padding(pad).imePadding().verticalScroll(rememberScrollState()).padding(Space.gutter),
                verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                PreviewBox(current, "Current")
                if (proposal != null) PreviewBox(proposed, "Proposed")
                log.forEach { (role, text) ->
                    Text((if (role == "user") "You: " else if (role == "agent") "Agent: " else "") + text, style = MaterialTheme.typography.bodySmall,
                        color = if (role == "error") MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurface)
                }
                OutisTextField(input, { input = it }, Modifier.fillMaxWidth(), placeholder = "What should change?", singleLine = false, minLines = 2,
                    trailing = { dev.outis.app.core.ui.components.OutisIconButton(dev.outis.app.core.ui.OutisIcons.Send, "Send", onClick = ::ask, enabled = input.isNotBlank() && !working) })
                Text(status, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    GhostButton("Discard", onClick = onClose)
                    PrimaryButton("Replace", enabled = proposal != null && !replacing, loading = replacing, onClick = {
                        val p = proposal ?: return@PrimaryButton
                        replacing = true; status = "Replacing…"
                        scope.launch {
                            try {
                                api.saveVisual(p, replaceId = img.id)
                                onChanged()
                                onClose()
                                outer.launch {
                                    val r = snack.showSnackbar("Replaced the visual", actionLabel = "Undo", duration = SnackbarDuration.Long)
                                    if (r == SnackbarResult.ActionPerformed) {
                                        dev.outis.app.core.ui.attempt { api.saveVisual(o.value, replaceId = img.id) }
                                            .onSuccess { onChanged(); snack.showSnackbar("Put the visual back") }
                                            .onFailure { snack.showSnackbar("Undo failed") }
                                    }
                                }
                            } catch (e: CancellationException) { throw e } catch (e: Exception) {
                                status = e.userText().ifBlank { "Could not replace it." }
                                snack.toast(scope, status)
                            } finally { replacing = false }
                        }
                    })
                }
            }
        }
    }
}
