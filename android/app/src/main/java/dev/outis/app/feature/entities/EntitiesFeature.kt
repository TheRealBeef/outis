package dev.outis.app.feature.entities

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import androidx.compose.ui.graphics.vector.ImageVector
import dev.outis.app.core.ui.components.OutisTopBar
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Text
import androidx.compose.material3.VerticalDivider
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.PillVariant
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.core.ui.muted
import dev.outis.app.core.network.Seen
import dev.outis.app.core.ui.components.NewSinceBar
import dev.outis.app.core.ui.components.SeenBadge
import dev.outis.app.core.ui.components.SeenDiffBlock
import dev.outis.app.core.ui.components.markAllSeen
import dev.outis.app.feature.memory.OutsideContentLine
import dev.outis.app.feature.research.ActionSheet
import dev.outis.app.feature.research.ChoicePicker
import dev.outis.app.feature.research.RefreshList
import dev.outis.app.feature.research.SheetAction
import dev.outis.app.feature.shell.FeatureContext
import dev.outis.app.feature.shell.FeatureEntry
import dev.outis.app.feature.workspace.ui.downloadToUri
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * Entities: people and organisations, list -> detail. `ctx.arg` = an entity id.
 * Web: static/js/entities/index.js, static/js/entities/api.js; server src/entities/routes.py.
 */
val entitiesFeature = FeatureEntry(
    key = "entities",
    label = "Entities",
    icon = OutisIcons.Entities,
    content = { ctx -> EntitiesScreen(ctx) },
)

/** Entities arg that opens the map (`map` or `map:<entity id>`). */
internal const val MAP_ARG = "map"
/** Opens Entities > Questions (merge suggestions, not confirmed yet). */
internal const val QUESTIONS_ARG = "questions"

internal object EntityIcons {
    val More: ImageVector get() = OutisIcons.More
    val Person: ImageVector get() = OutisIcons.UserRound
    val Org: ImageVector get() = OutisIcons.Building2
    val Place: ImageVector get() = OutisIcons.MapPin
    val Edit: ImageVector get() = OutisIcons.Edit
    val Phone: ImageVector get() = OutisIcons.Phone
    val Mail: ImageVector get() = OutisIcons.Mail
}

@Composable
private fun EntitiesScreen(ctx: FeatureContext) {
    val vm: EntitiesViewModel = viewModel { EntitiesViewModel(ctx.container) }
    val s by vm.state.collectAsState()
    val forgetting by vm.forgetting.collectAsState()
    val snack = remember { SnackbarHostState() }
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var argHandled by rememberSaveable { mutableStateOf(false) }
    var showAdd by remember { mutableStateOf(false) }
    var rowMenu by remember { mutableStateOf<Entity?>(null) }
    var mergeFrom by remember { mutableStateOf<Entity?>(null) }
    var portMenu by remember { mutableStateOf(false) }
    val tidy = remember { dev.outis.app.feature.trash.TidyState() }
    var tidySteps by remember { mutableStateOf<List<dev.outis.app.feature.memory.TidyStep>>(emptyList()) }
    LaunchedEffect(Unit) {
        attempt { dev.outis.app.feature.memory.HousekeepingApi(ctx.container.api).tidyWindows()["entities"]?.steps.orEmpty() }
            .onSuccess { tidySteps = it }
    }
    fun runEntitiesTidy(step: String = "") = scope.launch {
        val params = kotlinx.serialization.json.buildJsonObject {
            if (step.isNotBlank()) put("steps", kotlinx.serialization.json.JsonArray(listOf(kotlinx.serialization.json.JsonPrimitive(step))))
        }
        dev.outis.app.feature.trash.runTidy(ctx.container.api, tidy, "entities_tidy", params, "Tidying") { m -> scope.launch { snack.showSnackbar(m) } }
        vm.refresh(quiet = true)
    }
    var phoneOpen by remember { mutableStateOf(false) }
    var exportReq by remember { mutableStateOf<Pair<String, Map<String, Any?>>?>(null) }
    var mapOpen by rememberSaveable { mutableStateOf(false) }
    var mapFocus by rememberSaveable { mutableStateOf<String?>(null) }
    var questionsOpen by rememberSaveable { mutableStateOf(false) }
    var timelineOpen by rememberSaveable { mutableStateOf(false) }
    LaunchedEffect(s.selectedId) { s.selectedId?.let(vm::markSeen) }

    LaunchedEffect(Unit) {
        val arg = ctx.arg
        if (!argHandled && !arg.isNullOrBlank()) {
            if (arg == MAP_ARG || arg.startsWith("$MAP_ARG:")) { mapFocus = arg.substringAfter(':', "").ifBlank { null }; mapOpen = true }
            else if (arg == QUESTIONS_ARG) questionsOpen = true
            else if (arg == TIMELINE_ARG) timelineOpen = true
            else vm.select(arg)
            argHandled = true
        }
        vm.notices.collect { n ->
            val r = snack.showSnackbar(n.text, actionLabel = if (n.undo != null) "Undo" else null,
                duration = if (n.undo != null) SnackbarDuration.Long else SnackbarDuration.Short)
            if (r == SnackbarResult.ActionPerformed) {
                attempt { n.undo?.invoke() }.onFailure { snack.showSnackbar("Undo failed: " + it.userText()) }
            }
        }
    }
    fun exportTo(mime: String) = ActivityResultContracts.CreateDocument(mime)
    val jsonSaver = rememberLauncherForActivityResult(exportTo("application/json")) { uri ->
        val req = exportReq ?: return@rememberLauncherForActivityResult
        exportReq = null
        if (uri != null) scope.launch {
            attempt { downloadToUri(context, ctx.container.api, req.first, req.second, uri) }
                .onSuccess { snack.showSnackbar("Exported") }.onFailure { snack.showSnackbar("Not exported: " + it.userText()) }
        }
    }
    val vcfSaver = rememberLauncherForActivityResult(exportTo("text/vcard")) { uri ->
        val req = exportReq ?: return@rememberLauncherForActivityResult
        exportReq = null
        if (uri != null) scope.launch {
            attempt { downloadToUri(context, ctx.container.api, req.first, req.second, uri) }
                .onSuccess { snack.showSnackbar("Exported") }.onFailure { snack.showSnackbar("Not exported: " + it.userText()) }
        }
    }
    val importer = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri == null) return@rememberLauncherForActivityResult
        scope.launch {
            val name = dev.outis.app.feature.workspace.ui.queryUri(context, uri).first
            val text = attempt {
                withContext(Dispatchers.IO) { context.contentResolver.openInputStream(uri)?.use { it.readBytes().decodeToString() } }
            }.getOrNull()
            if (text == null) snack.showSnackbar("Could not read that file") else vm.importText(name, text)
        }
    }
    fun exportVcard(e: Entity) {
        exportReq = vm.api.exportPath(vcf = true) to mapOf("id" to e.id)
        vcfSaver.launch("${e.name.ifBlank { "contact" }}.vcf")
    }

    if (mapOpen) {
        BackHandler { mapOpen = false }
        EntityMapScreen(vm.api, ctx.container.api, mapFocus, onBack = { mapOpen = false },
            onOpenEntity = { id -> mapOpen = false; vm.select(id) }, onOpenPage = { path -> ctx.openFeature("notes", path) })
        return
    }

    if (timelineOpen && s.selectedId == null) {
        BackHandler { timelineOpen = false }
        EntityTimelineAllScreen(vm.timeline, onBack = { timelineOpen = false }, onOpenEntity = { id -> vm.select(id) })
        return
    }

    if (questionsOpen && s.selectedId == null) {
        BackHandler { questionsOpen = false }
        EntityQuestionsScreen(vm, onBack = { questionsOpen = false }, onOpen = { id -> vm.select(id) })
        return
    }

    val reviewPicked = dev.outis.app.feature.projects.rememberReviewPicked(ctx.container.api) { ctx.openFeature("projects", "$it/overview") }
    val reviewEntities: (Collection<String>) -> Unit = { ids -> reviewPicked("entities", ids) }
    BoxWithConstraints(Modifier.fillMaxSize()) {
        val wide = maxWidth >= 840.dp
        val showDetail = s.selectedId != null
        if (!wide && showDetail) BackHandler { vm.select(null) }

        Row(Modifier.fillMaxSize()) {
            if (wide || !showDetail) {
                Box(if (wide) Modifier.width(380.dp).fillMaxHeight() else Modifier.fillMaxSize()) {
                    Scaffold(
                        topBar = {
                            OutisTopBar("Entities", onBack = ctx.onBack) {
                                if (s.view != EntityView.Archived && s.view != EntityView.New) {
                                    OutisIconButton(OutisIcons.Plus, contentDescription = "Add", onClick = { showAdd = true })
                                }
                                dev.outis.app.feature.projects.ListReviewButton("entities", ctx.container.api, openProject = { ctx.openFeature("projects", "$it/overview") })
                                OutisIconButton(EntityIcons.More, contentDescription = "More actions", onClick = { portMenu = true })
                            }
                        },
                        snackbarHost = { if (!showDetail || wide) OutisSnackbarHost(snack) },
                        containerColor = MaterialTheme.colorScheme.background,
                    ) { pad -> EntityList(vm, s, Modifier.padding(pad),
                        onMarkAll = { scope.launch { markAllSeen(vm.seen, Seen.ENTITIES, snack) { vm.refresh(quiet = true) } } }, onMenu = { rowMenu = it }, onMerge = { mergeFrom = it }, onMap = { mapFocus = null; mapOpen = true },
                        onQuestions = { questionsOpen = true }, onTimeline = { timelineOpen = true }, reviewPicked = reviewEntities) }
                }
            }
            if (wide) VerticalDivider(color = MaterialTheme.colorScheme.outline)
            if (showDetail) {
                Box(Modifier.weight(1f).fillMaxHeight()) {
                    EntityDetailPane(
                        vm = vm,
                        ctx = ctx,
                        state = s,
                        snack = if (wide) null else snack,
                        onBack = { vm.select(null) },
                        onMerge = { mergeFrom = it },
                        onExportVcard = ::exportVcard,
                        onMap = { e -> mapFocus = e.id; mapOpen = true },
                    )
                }
            } else if (wide) {
                Box(Modifier.weight(1f).fillMaxHeight(), contentAlignment = Alignment.Center) {
                    Text("Pick an entity.", color = MaterialTheme.colorScheme.muted)
                }
            }
        }
    }

    if (portMenu) {
        ActionSheet("More actions", listOf(
            SheetAction(if (tidy.running != null) "Tidying…" else "Tidy", OutisIcons.Sparkles) { if (tidy.running == null) runEntitiesTidy() },
        ) + tidySteps.map { st -> SheetAction("Tidy, only: ${st.label}", OutisIcons.Sparkles) { if (tidy.running == null) runEntitiesTidy(st.key) } } + listOf(
            SheetAction("Export all (JSON)", dev.outis.app.feature.workspace.ui.FileIcons.Download) { exportReq = vm.api.exportPath(vcf = false) to emptyMap(); jsonSaver.launch("entities.json") },
            SheetAction("Export people (vCard)", dev.outis.app.feature.workspace.ui.FileIcons.Download) { exportReq = vm.api.exportPath(vcf = true) to emptyMap(); vcfSaver.launch("people.vcf") },
            SheetAction("Import JSON or vCard…", dev.outis.app.feature.workspace.ui.FileIcons.Upload) { importer.launch(arrayOf("application/json", "text/vcard", "text/x-vcard", "text/*", "*/*")) },
            SheetAction("Phone contacts (CardDAV)…", EntityIcons.Phone) { phoneOpen = true },
            SheetAction("Entities settings", OutisIcons.Settings) { ctx.openFeature("settings", "entities") },
        ), onDismiss = { portMenu = false })
    }
    tidy.result?.let { r ->
        dev.outis.app.feature.trash.HousekeepingRunSheet(ctx.container.api, r, onClose = { tidy.result = null; vm.refresh(quiet = true) },
            onOpenAutomations = { ctx.openFeature("automations", it) }, onUndone = { vm.refresh(quiet = true) },
            onMessage = { m -> scope.launch { snack.showSnackbar(m) } })
    }
    if (phoneOpen) {
        PhoneContactsSheet(ctx.container.api, ctx.account.serverUrl.orEmpty(), onDismiss = { phoneOpen = false }) { text, undo ->
            scope.launch {
                val r = snack.showSnackbar(text, actionLabel = if (undo != null) "Undo" else null,
                    duration = if (undo != null) SnackbarDuration.Long else SnackbarDuration.Short)
                if (r == SnackbarResult.ActionPerformed) attempt { undo?.invoke() }
            }
        }
    }
    if (showAdd) {
        AddEntitySheet(
            defaultKind = (s.view as? EntityView.Kind)?.kind?.takeUnless { it.legacy } ?: EntityKind.PERSON,
            onDismiss = { showAdd = false },
            onAdd = { name, kind -> showAdd = false; vm.create(name, kind) },
        )
    }
    rowMenu?.let { e ->
        ActionSheet(
            title = e.name,
            actions = entityActions(e, vm, ctx, onMerge = { mergeFrom = e }, onExportVcard = { exportVcard(e) }, onMap = { mapFocus = e.id; mapOpen = true }),
            onDismiss = { rowMenu = null },
        )
    }
    mergeFrom?.let { drop ->
        MergeFlow(vm, drop, onDone = { mergeFrom = null })
    }
    s.confirmTrash?.let { e ->
        OutisDialog(
            onDismiss = vm::cancelDelete,
            title = EntityTrashConfirm.TITLE,
            text = { Text(EntityTrashConfirm.message(e.name)) },
            confirmButton = { DangerButton(EntityTrashConfirm.CONFIRM, onClick = vm::confirmDelete, small = true) },
            dismissButton = { GhostButton("Cancel", onClick = vm::cancelDelete, small = true) },
        )
    }
    s.confirmToWiki?.let { e ->
        OutisDialog(
            onDismiss = vm::cancelToWiki,
            title = EntityToWikiConfirm.TITLE,
            text = { Text(EntityToWikiConfirm.message(e.name)) },
            confirmButton = { PrimaryButton(EntityToWikiConfirm.CONFIRM, onClick = vm::confirmToWiki, small = true) },
            dismissButton = { GhostButton("Cancel", onClick = vm::cancelToWiki, small = true) },
        )
    }
    forgetting?.let { p -> ForgetFlow(p, onDismiss = { vm.forgetting.value = null }, onForget = { also -> vm.forget(p, also) }) }
}

/**
 * Forget… (entities/index.js:704-727): confirm with what goes, then (when memories mention it) "Delete memories
 * too" / "Keep memories". Deleted for good; the web offers no Undo.
 */
@Composable
private fun ForgetFlow(p: ForgetPreview, onDismiss: () -> Unit, onForget: (Boolean) -> Unit) {
    var step by remember(p.id) { mutableStateOf(0) }
    if (step == 0) {
        OutisDialog(
            onDismiss = onDismiss,
            title = "Forget entity",
            text = { Text(EntityPortText.forgetConfirm(p)) },
            confirmButton = { DangerButton("Forget", small = true, onClick = { if (p.memories.isEmpty()) onForget(false) else step = 1 }) },
            dismissButton = { GhostButton("Cancel", onClick = onDismiss, small = true) },
        )
    } else {
        OutisDialog(
            onDismiss = onDismiss,
            title = "Delete memories too?",
            text = { Text(EntityPortText.memoriesConfirm(p)) },
            confirmButton = { DangerButton("Delete memories too", small = true, onClick = { onForget(true) }) },
            dismissButton = { GhostButton("Keep memories", small = true, onClick = { onForget(false) }) },
        )
    }
}

/** The web's row / detail menu (entities/index.js `_entityMenuItems`, 812-826), minus the web-only parts. */
internal fun entityActions(e: Entity, vm: EntitiesViewModel, ctx: FeatureContext, onMerge: () -> Unit, onExportVcard: () -> Unit,
                            onMap: (() -> Unit)? = null): List<SheetAction> = buildList {
    add(SheetAction("Open") { vm.select(e.id) })
    if (onMap != null) add(SheetAction("Show on map", dev.outis.app.core.ui.graph.GraphIcons.Map) { onMap() })
    if (e.pagePath.isNotBlank()) add(SheetAction("Open as page") { ctx.openFeature("notes", e.pagePath) })
    if (e.kind == "person") add(SheetAction("Export vCard") { onExportVcard() })
    add(SheetAction("Merge into…") { onMerge() })
    add(SheetAction("Move to wiki…") { vm.requestToWiki(e) })
    if (e.isArchived) add(SheetAction("Restore") { vm.restore(e) }) else add(SheetAction("Archive") { vm.archive(e) })
    add(SheetAction("Move to Trash", danger = true) { vm.requestDelete(e) })
    add(SheetAction("Forget…", danger = true) { vm.requestForget(e) })
}

@Composable
private fun EntityList(vm: EntitiesViewModel, s: EntitiesState, modifier: Modifier, onMarkAll: () -> Unit, onMenu: (Entity) -> Unit, onMerge: (Entity) -> Unit, onMap: () -> Unit,
                       onQuestions: () -> Unit = {}, onTimeline: () -> Unit = {}, reviewPicked: ((Collection<String>) -> Unit)? = null) {
    val c = s.counts
    var selecting by rememberSaveable { mutableStateOf(false) }
    var picked by remember { mutableStateOf(setOf<String>()) }
    val canSelect = reviewPicked != null && s.view != EntityView.New
    if (!canSelect && selecting) { selecting = false; picked = emptySet() }
    val views = EntityNav.views(c)
    val kinds = EntityNav.kinds(c, s.view)
    RefreshList(
        loading = s.loading,
        error = s.error,
        isEmpty = s.items.isEmpty(),
        emptyText = when {
            s.query.isNotBlank() -> "Nothing matches."
            s.view == EntityView.New -> "Nothing new since you looked."
            s.view == EntityView.Archived -> "Nothing archived."
            else -> "No entities yet."
        },
        onRefresh = vm::refresh,
        modifier = modifier,
        header = {
            item {
                PillRow {
                    views.forEach { (v, n) ->
                        Pill(EntityNav.label(v), selected = s.view == v, count = n?.takeIf { it > 0 }, onClick = { vm.setView(v) })
                    }
                    Pill("Map", icon = dev.outis.app.core.ui.graph.GraphIcons.Map, onClick = onMap)
                    Pill("Timeline", icon = OutisIcons.Milestone, onClick = onTimeline)
                    Pill("Questions", icon = OutisIcons.CircleHelp, count = EntityQuestionsText.badge(s.counts), onClick = onQuestions)
                    if (canSelect) Pill(if (selecting) "Cancel" else "Select", variant = PillVariant.Toggle, selected = selecting,
                        onClick = { selecting = !selecting; picked = emptySet() })
                }
                if (kinds.isNotEmpty()) PillRow {
                    Text(EntityNav.KINDS, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    kinds.forEach { (v, n) ->
                        Pill(EntityNav.label(v), selected = s.view == v, count = n?.takeIf { it > 0 }, onClick = { vm.setView(if (s.view == v) EntityView.All else v) })
                    }
                }
            }
            if (selecting) item {
                Row(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs), verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    Text("${picked.size} selected", Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
                    GhostButton("Review picked", { reviewPicked?.invoke(picked); selecting = false; picked = emptySet() },
                        enabled = picked.isNotEmpty(), small = true)
                }
            }
            item {
                SearchField(s.query, vm::setQuery, Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs))
            }
            item {
                SectionHeader(s.view.title, count = s.items.size.takeIf { it > 0 })
            }
            if (s.view == EntityView.New) item { NewSinceBar(s.seenSince, c?.new ?: 0, onMarkAll) }
        },
    ) {
        cardItems(s.items, key = { it.id }) { e ->
            EntityRow(
                e = e,
                selected = if (selecting) e.id in picked else e.id == s.selectedId,
                untrusted = s.trust.isUntrusted(EntitiesViewModel.STORE, e.id),
                onOpen = { if (selecting) picked = if (e.id in picked) picked - e.id else picked + e.id else vm.select(e.id) },
                onMenu = { onMenu(e) },
                onMergeDup = { d -> vm.merge(d.id, e) },
                onMarkTrusted = { vm.markTrusted(e) },
                onReview = { vm.select(e.id) },
            )
        }
    }
}

/** Kind icon from the kind's Lucide name (EntityKinds.kt, [OutisIcons.byName]); unknown kinds draw the person. */
internal fun kindIcon(kind: String): ImageVector = OutisIcons.byName(EntityKind.of(kind)?.icon) ?: EntityIcons.Person

@Composable
private fun EntityRow(
    e: Entity,
    selected: Boolean,
    untrusted: Boolean,
    onOpen: () -> Unit,
    onMenu: () -> Unit,
    onMergeDup: (EntityDuplicate) -> Unit,
    onMarkTrusted: () -> Unit,
    onReview: () -> Unit,
) {
    var confirmDup by remember { mutableStateOf<EntityDuplicate?>(null) }
    Column {
        ListRow(
            title = e.name,
            icon = kindIcon(e.kind),
            iconTint = MaterialTheme.colorScheme.muted,
            subtitle = listOf(e.metaLine(), e.summary.take(160)).filter { it.isNotBlank() }.joinToString("\n"),
            subtitleLines = 3,
            selected = selected,
            trailing = {
                SeenBadge(e.seen)
                OutisIconButton(EntityIcons.More, contentDescription = "More actions", onClick = onMenu)
            },
            onClick = onOpen,
            onLongClick = onMenu,
        )
        if (e.possibleDuplicates.isNotEmpty()) {
            Column(Modifier.padding(start = Space.md + 20.dp + Space.md, end = Space.md, bottom = Space.sm), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                val src = entitySourceLabel(e.origin)
                if (src.isNotEmpty()) Text(src, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.muted)
                e.possibleDuplicates.take(3).forEach { d ->
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("Maybe the same as ${d.name}", Modifier.weight(1f), style = MaterialTheme.typography.bodySmall)
                        GhostButton("Merge", onClick = { confirmDup = d }, small = true)
                    }
                }
            }
        }
        if (e.seen.isChanged) SeenDiffBlock(e.seen.diff, Modifier.padding(horizontal = Space.md, vertical = Space.xs))
        if (untrusted) OutsideContentLine(onReview, onMarkTrusted, Modifier.padding(horizontal = Space.md, vertical = Space.xs))
    }
    confirmDup?.let { d ->
        MergeConfirm(dropName = e.name, keepName = d.name, onConfirm = { confirmDup = null; onMergeDup(d) }, onDismiss = { confirmDup = null })
    }
}

/** The web confirms a merge (entities/index.js:727-731): it folds one entity into another. */
@Composable
internal fun MergeConfirm(dropName: String, keepName: String, onConfirm: () -> Unit, onDismiss: () -> Unit) {
    OutisDialog(
        onDismiss = onDismiss,
        title = "Merge entities",
        text = { Text("Merge \"$dropName\" into \"$keepName\"? \"$dropName\" becomes an alias of \"$keepName\"; facts, relations and links move over.") },
        confirmButton = { PrimaryButton("Merge", onClick = onConfirm, small = true) },
        dismissButton = { GhostButton("Cancel", onClick = onDismiss, small = true) },
    )
}

/** Merge into…: pick the entity to keep, confirm, merge. */
@Composable
internal fun MergeFlow(vm: EntitiesViewModel, drop: Entity, onDone: () -> Unit) {
    var keep by remember { mutableStateOf<Entity?>(null) }
    val k = keep
    if (k == null) {
        EntityPickerSheet(vm, title = "Merge \"${drop.name}\" into…", exclude = setOf(drop.id), onDismiss = onDone, onPick = { keep = it })
    } else {
        MergeConfirm(drop.name, k.name, onConfirm = { onDone(); vm.merge(k.id, drop) }, onDismiss = onDone)
    }
}

/** Search entities and pick one (web `attachEntityPicker`, static/js/entities/chips.js). */
@Composable
internal fun EntityPickerSheet(
    vm: EntitiesViewModel,
    title: String,
    exclude: Set<String>,
    onDismiss: () -> Unit,
    extra: (@Composable () -> Unit)? = null,
    onPick: (Entity) -> Unit,
) {
    var q by remember { mutableStateOf("") }
    var results by remember { mutableStateOf<List<Entity>>(emptyList()) }
    var error by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(q) {
        kotlinx.coroutines.delay(200)
        attempt { vm.search(q) }.onSuccess { results = it.filterNot { e -> e.id in exclude }; error = null }
            .onFailure { error = it.userText() }
    }
    OutisSheet(onDismiss = onDismiss, title = title) {
        Column(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            extra?.invoke()
            SearchField(q, { q = it }, Modifier.fillMaxWidth(), placeholder = "Search entities")
            error?.let { Text(it, color = MaterialTheme.colorScheme.error) }
        }
        results.take(30).forEach { e ->
            ListRow(
                title = e.name,
                subtitle = EntityKind.one(e.kind),
                icon = kindIcon(e.kind),
                iconTint = MaterialTheme.colorScheme.muted,
                modifier = Modifier.padding(horizontal = Space.xs),
                onClick = { onPick(e) },
            )
        }
        if (results.isEmpty() && error == null) Text("Nothing matches.", Modifier.padding(horizontal = Space.gutter), color = MaterialTheme.colorScheme.muted)
    }
}

/** Quick add (entities/index.js quick-add "Add a person"): name + kind. */
@Composable
private fun AddEntitySheet(defaultKind: EntityKind, onDismiss: () -> Unit, onAdd: (String, String) -> Unit) {
    var name by rememberSaveable { mutableStateOf("") }
    var kind by rememberSaveable { mutableStateOf(defaultKind.id) }
    val noun = EntityKind.one(kind).lowercase()
    OutisSheet(onDismiss = onDismiss, title = "Add ${if (noun.firstOrNull() in "aeiou".toList()) "an" else "a"} $noun") {
        Column(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm), verticalArrangement = Arrangement.spacedBy(Space.md)) {
            OutisTextField(name, { name = it }, Modifier.fillMaxWidth(), label = "Name")
            ChoicePicker("Kind", EntityKind.entries.map { it.id to it.one }, kind, { kind = it })
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(Space.sm, Alignment.End)) {
                GhostButton("Cancel", onClick = onDismiss)
                PrimaryButton("Add", enabled = name.isNotBlank(), onClick = { onAdd(name, kind) })
            }
        }
    }
}

/** The list's views (All / New / Archived) and its Kinds filter row, kept apart (web list kit `group: 'Kinds'`). */
internal object EntityNav {
    const val KINDS = "Kinds"

    fun views(c: EntityCounts?): List<Pair<EntityView, Int?>> =
        listOf(EntityView.All to c?.all, EntityView.New to c?.new, EntityView.Archived to c?.archived)

    /** Kinds with entities (all of them before counts arrive); the picked kind always; old kinds only while used. */
    fun kinds(c: EntityCounts?, current: EntityView, kinds: List<EntityKind> = EntityKind.entries,
              legacy: List<EntityKind> = EntityKind.LEGACY): List<Pair<EntityView.Kind, Int?>> = buildList {
        kinds.forEach { k ->
            val n = c?.byKind?.get(k.id)
            if (c == null || (n ?: 0) > 0 || current == EntityView.Kind(k)) add(EntityView.Kind(k) to n)
        }
        legacy.forEach { k ->
            val n = c?.byKind?.get(k.id) ?: 0
            if (n > 0 || current == EntityView.Kind(k)) add(EntityView.Kind(k) to n)
        }
    }

    fun label(v: EntityView): String = when (v) {
        EntityView.All -> "All"
        EntityView.New -> "New"
        EntityView.Archived -> "Archived"
        is EntityView.Kind -> v.kind.label
    }
}
