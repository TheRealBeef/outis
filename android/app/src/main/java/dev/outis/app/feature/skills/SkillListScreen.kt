package dev.outis.app.feature.skills

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import dev.outis.app.core.ui.ActionSheet
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.SheetAction
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PillVariant
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.RadioRow
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.components.SectionHeader
import androidx.compose.foundation.layout.PaddingValues
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.core.network.SeenMark
import dev.outis.app.core.ui.components.NewSinceBar
import dev.outis.app.core.ui.components.SeenBadge
import dev.outis.app.core.ui.components.SeenDiffBlock
import dev.outis.app.feature.library.KnowledgeSeen
import dev.outis.app.feature.library.rememberSeenList
import dev.outis.app.feature.memory.HintText
import dev.outis.app.feature.memory.MemoryIcons
import dev.outis.app.feature.memory.StateList
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.components.OutisSwitch
import dev.outis.app.core.ui.components.TabItem
import dev.outis.app.core.ui.components.UnderlineTabs
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import kotlinx.coroutines.launch

/** Sentinel key for the New skill editor (no stored skill yet). */
internal const val NEW_SKILL_KEY = ":new"

@Composable
internal fun SkillListScreen(model: SkillsModel, selected: String?, onBack: (() -> Unit)?, onOpen: (String) -> Unit,
                             reviewAction: (@Composable () -> Unit)? = null,
                             reviewPicked: ((Collection<String>) -> Unit)? = null) {
    var query by rememberSaveable { mutableStateOf("") }
    var filter by rememberSaveable { mutableStateOf(SkillFilter.ALL) }
    var sort by rememberSaveable { mutableStateOf<SkillSort?>(null) }
    var sheetFor by remember { mutableStateOf<Skill?>(null) }
    var sortSheet by remember { mutableStateOf(false) }
    var tab by rememberSaveable { mutableStateOf(0) }
    var confirmDelete by remember { mutableStateOf<Skill?>(null) }
    var testFor by remember { mutableStateOf<Skill?>(null) }
    var confMax by rememberSaveable { mutableStateOf<Int?>(null) }
    var selecting by rememberSaveable { mutableStateOf(false) }
    var picked by remember { mutableStateOf(setOf<String>()) }
    var auditAsk by remember { mutableStateOf<List<String>?>(null) }
    var auditAll by remember { mutableStateOf(false) }
    var settingsSheet by remember { mutableStateOf(false) }
    var previewFor by remember { mutableStateOf<Skill?>(null) }
    val clip = androidx.compose.ui.platform.LocalClipboardManager.current
    val scope = rememberCoroutineScope()
    androidx.compose.runtime.LaunchedEffect(Unit) { model.loadPrefs(); model.showActiveAudit() }
    val marks = rememberSeenList(model.api.outis, KnowledgeSeen.SKILLS, model.skills)
    var newOnly by rememberSaveable { mutableStateOf(false) }
    val all = filterSkills(model.skills, filter, query, sort, confMax)
    val rows = if (newOnly) KnowledgeSeen.newOnly(all, marks.marks) { listOf(it.id, it.key) } else all
    fun copySkill(s: Skill) {
        scope.launch { model.markdownOf(s)?.let { clip.setText(androidx.compose.ui.text.AnnotatedString(it)); model.toast("Copied") } }
    }
    fun endSelect() { selecting = false; picked = emptySet() }
    val counts = SkillFilter.entries.associateWith { f -> filterSkills(model.skills, f, "").size }

    Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
        OutisTopBar("Skills", onBack = onBack, icon = SkillsIcons.Skill) {
            reviewAction?.invoke()
            OutisIconButton(SkillsIcons.Gear, contentDescription = "Skills settings", onClick = { settingsSheet = true })
        }
        UnderlineTabs(
            items = listOf(TabItem("Skills", count = model.skills.count { !it.isBinned }), TabItem("Add", icon = OutisIcons.Plus)),
            selected = tab,
            onSelect = { tab = it },
        )
        if (tab == 1) AddSkillTab(model, onOpen = { tab = 0; onOpen(it) })
        else StateList(
            loading = model.loading || !model.loaded,
            error = model.error,
            isEmpty = rows.isEmpty(),
            emptyTitle = when {
                newOnly -> "Nothing new since you last looked"
                query.isNotBlank() -> "No skills match."
                filter == SkillFilter.ARCHIVED -> "No archived skills."
                filter != SkillFilter.ALL -> "No skills match."
                else -> "No skills yet."
            },
            onRefresh = { model.refresh() },
            header = {
                item {
                    SectionHeader("Skills", count = model.skills.count { !it.isBinned }, action = {
                        if (model.prefs.containsKey("skills_enabled")) {
                            val on = model.prefs["skills_enabled"] ?: true
                            Text(if (on) "Enabled" else "Disabled", style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
                            OutisSwitch(on, onCheckedChange = { model.setPref("skills_enabled", it) }, modifier = Modifier.padding(start = Space.xs))
                        }
                    })
                    HintText("Procedures the AI follows when a request matches. Built-in ones are read-only.")
                }
                item { model.auditRun?.let { AuditRunCard(model) } }
                item {
                    PillRow(contentPadding = PaddingValues(start = Space.gutter, end = Space.gutter, top = Space.sm, bottom = Space.xs)) {
                        Pill(listOfNotNull(sort?.label ?: "Sort", confMax?.let { "≤ $it%" }).joinToString(" · "), icon = SkillsIcons.Sort,
                            selected = confMax != null, variant = PillVariant.Input, onClick = { sortSheet = true })
                        Pill("Tidy", icon = MemoryIcons.Sparkle, variant = PillVariant.Input, onClick = { auditAll = true })
                        Pill(if (selecting) "Cancel" else "Select", icon = if (selecting) OutisIcons.Cross else MemoryIcons.Select,
                            variant = PillVariant.Toggle, selected = selecting, onClick = { if (selecting) endSelect() else selecting = true })
                        Pill("New skill", icon = OutisIcons.Plus, variant = PillVariant.Add, onClick = { onOpen(NEW_SKILL_KEY) })
                    }
                }
                item { SearchField(query, { query = it }, Modifier.padding(horizontal = Space.gutter, vertical = Space.xs), placeholder = "Search skills") }
                item {
                    PillRow {
                        SkillFilter.entries.forEach { f ->
                            Pill(f.label, selected = filter == f && !newOnly, count = counts[f]?.takeIf { it > 0 }, onClick = { filter = f; newOnly = false })
                        }
                        if (marks.count > 0 || newOnly) Pill("New", selected = newOnly, count = marks.count.takeIf { it > 0 }, onClick = { newOnly = !newOnly })
                    }
                }
                if (newOnly) item { NewSinceBar(marks.since, marks.count, onMarkAll = { marks.markAll(model.snackbar) }) }
                if (selecting) item {
                    SkillsBulkBar(rows, picked, onPicked = { picked = it }, onCancel = { endSelect() },
                        onReview = reviewPicked?.let { review -> { review(rows.filter { it.key in picked }.map { "skill:${it.key}" }); endSelect() } },
                        onAudit = { auditAsk = rows.map { it.key }.filter { it in picked } },
                        onTrashNonPassing = {
                            val targets = nonPassing(model.skills.filter { it.key in picked && !it.isBinned })
                            if (targets.isEmpty()) model.toast("No selected non-passing skills") else { model.binMany(targets.map { it.key }); endSelect() }
                        },
                        onTrash = { model.binMany(model.skills.filter { it.key in picked && !it.isBinned && !it.isBuiltin }.map { it.key }); endSelect() })
                }
                item { androidx.compose.foundation.layout.Spacer(Modifier.padding(top = Space.xs)) }
            },
        ) {
            cardItems(rows, key = { it.key }) { s ->
                if (selecting) {
                    dev.outis.app.core.ui.components.CheckRow(s.key, checked = s.key in picked, enabled = !s.isBuiltin, subtitle = s.description,
                        onCheckedChange = { on -> picked = if (on) picked + s.key else picked - s.key })
                } else SkillRow(s, selected = s.key == selected, mark = marks[s.id, s.key],
                    onOpen = { marks.opened(s.id, s.key); onOpen(s.key) }, onMenu = { sheetFor = s })
            }
        }
    }
    sheetFor?.let { s ->
        ActionSheet(
            s.key,
            skillActions(model, s, onOpen = { onOpen(s.key) }, onTest = { testFor = s }, onDeleteForever = { confirmDelete = s },
                onCopy = { copySkill(s) }, onPreview = { previewFor = s }, onSelect = { selecting = true; picked = setOf(s.key) }),
            onDismiss = { sheetFor = null },
        )
    }
    if (sortSheet) {
        OutisSheet(onDismiss = { sortSheet = false }, title = "Sort skills", fullHeight = false) {
            CardGroup(title = "Sort") {
                SkillSort.entries.forEachIndexed { i, o ->
                    RadioRow(o.label, selected = sort == o, onClick = { sort = o; sortSheet = false }, divider = i < SkillSort.entries.lastIndex)
                }
            }
            CardGroup(title = "Filter") {
                RadioRow("All skills", selected = confMax == null, onClick = { confMax = null; sortSheet = false }, divider = true)
                SKILL_CONF_CEILINGS.forEachIndexed { i, c ->
                    RadioRow("Confidence ≤ $c%", selected = confMax == c, onClick = { confMax = c; sortSheet = false }, divider = i < SKILL_CONF_CEILINGS.lastIndex)
                }
            }
        }
    }
    confirmDelete?.let { s -> DeleteForeverDialog(s, onDismiss = { confirmDelete = null }) { confirmDelete = null; model.deleteForever(s) } }
    testFor?.let { s -> SkillTestSheet(model, s, onDismiss = { testFor = null }, onEdit = { testFor = null; onOpen(s.key) }) }
    if (auditAll) AuditConfirm(null, onDismiss = { auditAll = false }) { auditAll = false; model.startAudit(null) }
    auditAsk?.let { names ->
        AuditConfirm(names, onDismiss = { auditAsk = null }) { auditAsk = null; endSelect(); model.startAudit(names) }
    }
    if (settingsSheet) SkillsSettingsSheet(model, onDismiss = { settingsSheet = false })
    previewFor?.let { s -> SkillPreviewSheet(model, s, onDismiss = { previewFor = null }, onCopy = { copySkill(s) }) }
}

/** Memory's bulk bar (memory/MemoryFeature.kt BulkBar; web `#skills-bulk-bar`): All · n selected · Cancel, then the verbs. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun SkillsBulkBar(rows: List<Skill>, picked: Set<String>, onPicked: (Set<String>) -> Unit, onCancel: () -> Unit,
                          onReview: (() -> Unit)?, onAudit: () -> Unit, onTrashNonPassing: () -> Unit, onTrash: () -> Unit) {
    val selectable = rows.filter { !it.isBuiltin }.map { it.key }
    val all = selectable.isNotEmpty() && picked.containsAll(selectable)
    Column(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            Pill("All", selected = all, variant = PillVariant.Toggle, onClick = { onPicked(if (all) emptySet() else selectable.toSet()) })
            Text("${picked.size} selected", Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
            GhostButton("Cancel", onCancel, small = true)
        }
        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
            if (onReview != null) GhostButton("Review picked", onReview, enabled = picked.isNotEmpty(), small = true)
            GhostButton("Audit selected", onAudit, enabled = picked.isNotEmpty(), small = true)
            DangerButton("Move non-passing to Trash", onTrashNonPassing, enabled = picked.isNotEmpty(), small = true)
            DangerButton("Move to Trash", onTrash, enabled = picked.isNotEmpty(), small = true)
        }
    }
}

@Composable
private fun AuditConfirm(names: List<String>?, onDismiss: () -> Unit, onConfirm: () -> Unit) {
    if (names != null && names.isEmpty()) { onDismiss(); return }
    val label = if (names != null) "${names.size} selected ${if (names.size == 1) "skill" else "skills"}"
        else "all your skills (built-ins and binned skills are skipped)"
    OutisDialog(
        onDismiss = onDismiss,
        title = null,
        text = { Text("Audit $label? Each is tested from top to bottom, then published or moved to draft using your auto-approve confidence threshold. Runs as the Skills Tidy automation.") },
        confirmButton = { PrimaryButton("Audit", onConfirm, small = true) },
        dismissButton = { GhostButton("Cancel", onDismiss, small = true) },
    )
}

/** The Skills card of Settings > Memory & Skills (index.html memory panel): Auto-extract / Auto-approve skills, per user. */
@Composable
private fun SkillsSettingsSheet(model: SkillsModel, onDismiss: () -> Unit) {
    OutisSheet(onDismiss = onDismiss, title = "Skills settings", closeButton = true, fullHeight = false) {
        CardGroup(title = "Skills") {
            dev.outis.app.core.ui.components.SwitchRow("Skills in chats", checked = model.prefs["skills_enabled"] ?: true,
                onCheckedChange = { model.setPref("skills_enabled", it) }, subtitle = "Skills index and how-tos whose When to use matches the request.", divider = true)
            dev.outis.app.core.ui.components.SwitchRow("Auto-extract skills", checked = model.prefs["auto_skills"] ?: true,
                onCheckedChange = { model.setPref("auto_skills", it) }, divider = true,
                subtitle = "Draft reusable skills from your workflows. The library can grow; cleanup retires weak or duplicate skills only after review.")
            dev.outis.app.core.ui.components.SwitchRow("Auto-approve skills", checked = model.prefs["auto_approve_skills"] ?: true,
                onCheckedChange = { model.setPref("auto_approve_skills", it) },
                subtitle = "On: the audit publishes skills at or above Minimum confidence. Off: they stay drafts and aren't picked automatically; skills you approve and publish still reach requests.")
        }
        CardGroup(title = "More settings") {
            ListRow("Skills in requests", subtitle = "How many skills, minimum confidence, semantic matching (Settings > Memory & skills)",
                chevron = true, onClick = { onDismiss(); model.openFeature("settings", "memory") })
        }
    }
}

/** The card preview (skills/index.js:835-865): the skill page with Copy. */
@Composable
private fun SkillPreviewSheet(model: SkillsModel, s: Skill, onDismiss: () -> Unit, onCopy: () -> Unit) {
    var md by remember { mutableStateOf<String?>(null) }
    androidx.compose.runtime.LaunchedEffect(s.key) { md = model.markdownOf(s) ?: "" }
    OutisSheet(onDismiss = onDismiss, title = s.key, closeButton = true, actions = {
        OutisIconButton(SkillsIcons.Copy, contentDescription = "Copy skill", onClick = onCopy)
    }) {
        val t = md
        if (t == null) dev.outis.app.core.ui.components.LoadingState()
        else androidx.compose.foundation.text.selection.SelectionContainer {
            Text(t, style = dev.outis.app.core.ui.OutisText.meta, modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.sm))
        }
    }
}

/** "Delete \"x\" for good? ..." (skills/editor.js:919-933). */
@Composable
internal fun DeleteForeverDialog(s: Skill, onDismiss: () -> Unit, onConfirm: () -> Unit) {
    OutisDialog(
        onDismiss = onDismiss,
        title = "Delete skill",
        text = { Text("Delete \"${s.key}\" for good? This removes its page and history and cannot be undone.") },
        confirmButton = { DangerButton("Delete forever", onConfirm, small = true) },
        dismissButton = { GhostButton("Cancel", onDismiss, small = true) },
    )
}

/**
 * The web's Add tab for skills (static/index.html:472-487): Import URL (GitHub / skills.sh, admin)
 * and New skill (the editor from the blank template).
 */
@Composable
private fun AddSkillTab(model: SkillsModel, onOpen: (String) -> Unit) {
    val scope = rememberCoroutineScope()
    var url by rememberSaveable { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())) {
        SectionHeader("Import")
        HintText("Import a skill from GitHub or skills.sh (folder with SKILL.md and optional templates).")
        Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            OutisTextField(url, { url = it }, placeholder = "Import URL — e.g. GitHub tree link to a skill folder", modifier = Modifier.fillMaxWidth())
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
                GhostButton("Import", {
                    busy = true
                    scope.launch {
                        val name = model.importUrl(url)
                        busy = false
                        if (name != null) { url = ""; onOpen(name) }
                    }
                }, enabled = url.isNotBlank() && !busy, loading = busy)
            }
        }
        SectionHeader("New skill")
        val hiddenWizards by dev.outis.app.feature.wizards.Wizards.hidden.collectAsState()
        HintText("Or write one by hand in the skill editor: see what the model will read, and check it before saving.")
        Row(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.sm, Alignment.End)) {
            if ("skill" !in hiddenWizards) GhostButton("New with assistant", { dev.outis.app.feature.wizards.Wizards.open("skill") })
            PrimaryButton("New skill", { onOpen(NEW_SKILL_KEY) }, icon = OutisIcons.Plus)
        }
    }
}

/** Row actions for the sheet (web card footer: Publish / Unpublish, Pin, Mark trusted, Test, Delete; skills/index.js:866-899). */
internal fun skillActions(
    model: SkillsModel,
    s: Skill,
    onOpen: (() -> Unit)?,
    onTest: (() -> Unit)? = null,
    onDeleteForever: (() -> Unit)? = null,
    afterTrash: () -> Unit = {},
    onCopy: (() -> Unit)? = null,
    onPreview: (() -> Unit)? = null,
    onSelect: (() -> Unit)? = null,
): List<SheetAction> {
    val out = mutableListOf<SheetAction>()
    if (onOpen != null) out += SheetAction("Open", run = onOpen)
    if (onPreview != null) out += SheetAction("Preview", run = onPreview)
    if (onCopy != null) out += SheetAction("Copy", run = onCopy)
    if (s.isBuiltin) return out
    if (onSelect != null && !s.isBinned) out += SheetAction("Select", run = onSelect)
    if (s.isBinned) {
        out += SheetAction("Restore") { model.restoreArchived(s) }
        if (onDeleteForever != null) out += SheetAction("Delete forever", danger = true, run = onDeleteForever)
        return out
    }
    if (onTest != null) out += SheetAction("Test", run = onTest)
    out += SheetAction(if (s.isPublished) "Unpublish" else "Publish") { model.togglePublish(s) }
    out += SheetAction(if (s.pinned) "Unpin" else "Pin") { model.togglePin(s) }
    if (s.fromOutside && !s.userTrusted) out += SheetAction("Mark trusted") { model.toggleTrust(s) }
    if (s.userTrusted) out += SheetAction("Mark untrusted") { model.toggleTrust(s) }
    out += SheetAction("Move to Trash", danger = true) { model.trash(s, afterTrash) }
    return out
}

@Composable
private fun SkillRow(s: Skill, selected: Boolean, mark: SeenMark?, onOpen: () -> Unit, onMenu: () -> Unit) {
    Column {
        ListRow(
            title = s.key,
            subtitle = s.description?.takeIf { it.isNotBlank() },
            selected = selected,
            leading = if (s.pinned) ({
                Icon(SkillsIcons.Pin, contentDescription = "Pinned", tint = MaterialTheme.colorScheme.accent, modifier = Modifier.size(Dimens.iconSmall))
            }) else null,
            trailing = { SeenBadge(mark); OutisIconButton(SkillsIcons.Kebab, contentDescription = "More actions", onClick = onMenu, size = Dimens.controlSmall) },
            onClick = onOpen,
            onLongClick = onMenu,
        )
        SkillChips(s, Modifier.padding(start = Space.md, end = Space.md, bottom = Space.sm))
        if (mark?.isChanged == true) SeenDiffBlock(mark.diff, Modifier.padding(horizontal = Space.md, vertical = Space.xs))
    }
}

@OptIn(ExperimentalLayoutApi::class)
/** Status / origin chips (web skills/index.js:350-360 status pill; manual "Chip from outside"). */
@Composable
internal fun SkillChips(s: Skill, modifier: Modifier = Modifier) {
    val chips = buildList {
        when {
            s.isBuiltin -> add("Built-in" to BadgeTone.Neutral)
            s.isBinned -> add("Archived" to BadgeTone.Neutral)
            s.isPublished -> add("Published" to BadgeTone.Success)
            else -> add("Draft" to BadgeTone.Neutral)
        }
        s.category?.takeIf { it.isNotBlank() }?.let { add(it to BadgeTone.Accent) }
        if (s.userTrusted) add("trusted by you" to BadgeTone.Neutral)
        else if (s.fromOutside) add("from outside" to BadgeTone.Warn)
        s.confidence?.let { add("${(it * 100).toInt()}%" to BadgeTone.Neutral) }
        if (s.uses > 0) add("${s.uses} uses" to BadgeTone.Neutral)
    }
    FlowRow(modifier, horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        chips.forEach { (label, tone) -> Badge(label, tone = tone) }
    }
}
