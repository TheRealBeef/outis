package dev.outis.app.feature.chat.composer

import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.components.InlineSpinner
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.network.PlanState
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.RadioRow
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.SwitchRow
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.core.ui.muted
import kotlinx.coroutines.launch

@Composable
private fun Picked(selected: Boolean) {
    if (selected) Icon(OutisIcons.Check, contentDescription = "Selected", tint = MaterialTheme.colorScheme.primary, modifier = Modifier.size(20.dp))
}

@Composable
private fun Note(text: String) {
    Text(text, Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
}

/**
 * The **+** popup: everything less common than the row's persona, Plan and send (static/index.html
 * `#overflow-menu` plus the app's attach and mention entries), grouped like the web's menu sections.
 */
@Composable
internal fun PlusSheet(
    s: ComposerState,
    onDismiss: () -> Unit,
    onFiles: () -> Unit,
    onPhotos: () -> Unit,
    onCamera: () -> Unit,
    onPaste: () -> Unit,
    onPicker: () -> Unit,
    onTrigger: (Char) -> Unit,
    onWeb: () -> Unit,
    onShell: () -> Unit,
    onResearch: () -> Unit,
    onGroup: () -> Unit,
    onWorkspace: () -> Unit,
    onOverrides: () -> Unit,
    onRecent: () -> Unit,
    onTemplates: () -> Unit,
    onWorkspaceUpload: () -> Unit,
    onDocuments: (() -> Unit)?,
) {
    fun go(f: () -> Unit): () -> Unit = { onDismiss(); f() }
    OutisSheet(onDismiss = onDismiss, title = "More tools", icon = OutisIcons.Plus) {
        CardGroup("Attach", footer = "Up to ${UploadRules.mb(UploadRules.MAX_BYTES)} per file, ${UploadRules.MAX_FILES} files per message") {
            ListRow("File", icon = ComposerIcons.File, divider = true, onClick = go(onFiles))
            ListRow("Photo", icon = ComposerIcons.Image, divider = true, onClick = go(onPhotos))
            ListRow("Camera", icon = ComposerIcons.Camera, divider = true, onClick = go(onCamera))
            ListRow("Paste image", icon = ComposerIcons.Paste, divider = true, onClick = go(onPaste))
            ListRow("Upload to workspace", subtitle = "Into this chat's upload folder; a chip tells the agent where", icon = ComposerIcons.Folder, onClick = go(onWorkspaceUpload))
        }
        CardGroup("Mention") {
            ListRow("# Wiki, tasks, documents", icon = ComposerIcons.Attach, divider = true, onClick = go { onTrigger('#') })
            ListRow("+ Workspace file", icon = ComposerIcons.File, divider = true, onClick = go { onTrigger('+') })
            ListRow("~ Chat", icon = ComposerIcons.History, divider = true, onClick = go { onTrigger('~') })
            ListRow("@ Entity", icon = ComposerIcons.Persona, divider = true, onClick = go { onTrigger('@') })
            ListRow("Browse everything", subtitle = "Wiki, tasks, docs, chats, memories, files or a web page", icon = ComposerIcons.Attach, chevron = true, onClick = go(onPicker))
        }
        CardGroup("Commands") {
            ListRow("/ Commands", subtitle = "Every slash command", icon = ComposerIcons.Sliders, divider = true, onClick = go { onTrigger('/') })
            ListRow("Prompt templates", subtitle = "/t: fill a template into the box", icon = ComposerIcons.Edit, onClick = go(onTemplates))
        }
        CardGroup("Tools") {
            SwitchRow("Web", checked = s.web, onCheckedChange = { onWeb() }, icon = ComposerIcons.Web, divider = true)
            SwitchRow("Shell", checked = s.shellOn, onCheckedChange = { onShell() }, icon = ComposerIcons.Shell, enabled = s.agentMode && s.privileges.bash,
                subtitle = when { !s.privileges.bash -> "Switched off for this account"; !s.agentMode -> "Agent personas only"; else -> null }, divider = true)
            ListRow("Group chat", subtitle = "Several models answer in turn", icon = ComposerIcons.Group, chevron = true, divider = true, onClick = go(onGroup))
            ListRow("Workspace", subtitle = s.workspace.ifBlank { "Not set" }, icon = ComposerIcons.Folder, chevron = true, onClick = go(onWorkspace))
        }
        CardGroup("Chat") {
            ListRow("Chat Overrides", subtitle = if (s.inject.first) "Inject on" else "Preset and inject", icon = ComposerIcons.Sliders, chevron = true, divider = true, onClick = go(onOverrides))
            ListRow("Recent messages", subtitle = "Or long-press the empty box", icon = ComposerIcons.History, chevron = true, divider = onDocuments != null, onClick = go(onRecent))
            if (onDocuments != null) ListRow("Documents", subtitle = "Open the document editor (Library)", icon = ComposerIcons.File, chevron = true, onClick = go(onDocuments))
        }
    }
}

/** Persona chooser (static/js/agent/personaChooser.js); the Plan toggle sits apart, Planner locks it on. */
@Composable
fun PersonaSheet(state: ComposerState, onPick: (Persona) -> Unit, onPlan: (PlanState) -> Unit, onDismiss: () -> Unit, onEdit: ((String?) -> Unit)? = null) {
    OutisSheet(onDismiss = onDismiss, title = "Persona", icon = ComposerIcons.Persona) {
        if (state.personas.isEmpty()) Note("Loading personas…")
        else CardGroup(null) {
            state.personas.forEachIndexed { i, p ->
                val blocked = p.agent && !state.privileges.agent
                val words = listOfNotNull(
                    if (p.agent) "uses tools" else "talk only",
                    when { p.planLocked -> "always plans first"; p.planDefault -> "plans first"; else -> null },
                ).joinToString(" · ")
                ListRow(
                    p.name,
                    subtitle = listOf(words, p.description).filter { it.isNotBlank() }.joinToString(" — "),
                    selected = p.id == state.personaId,
                    enabled = !blocked,
                    trailing = { Picked(p.id == state.personaId) },
                    divider = i < state.personas.lastIndex,
                    onClick = { onPick(p); onDismiss() },
                    onLongClick = onEdit?.let { e -> { onDismiss(); e(p.id) } },
                )
            }
        }
        CardGroup("Plan") {
            val locked = state.planLocked
            RadioRow(
                "Agent decides", selected = state.planState == PlanState.AUTO, onClick = { onPlan(PlanState.AUTO) }, enabled = !locked, divider = true,
                subtitle = "The agent proposes a plan when it judges one useful; you approve it",
            )
            RadioRow(
                "Plan first", selected = state.planState == PlanState.PLAN, onClick = { onPlan(PlanState.PLAN) }, enabled = !locked, divider = true,
                subtitle = if (locked) "${state.persona?.name} always plans first" else "The agent looks things up, proposes a plan card and stops",
            )
            RadioRow(
                "Automatic planning", selected = state.planState == PlanState.AUTOPLAN, onClick = { onPlan(PlanState.AUTOPLAN) }, enabled = !locked, divider = true,
                subtitle = "Every message is planned first; auto-review approves the plan and it runs on by itself",
            )
            RadioRow(
                "Goal", selected = state.planState == PlanState.GOAL, onClick = { onPlan(PlanState.GOAL) }, enabled = !locked,
                subtitle = "Your next message is the goal; the chat keeps working turn after turn until it is met",
            )
        }
        if (onEdit != null) CardGroup(null) {
            ListRow("Edit personas…", subtitle = "Or long-press a persona", icon = ComposerIcons.Edit, chevron = true, onClick = { onDismiss(); onEdit(state.personaId) })
        }
    }
}

/** Model picker body (static/js/models/picker.js): search, favourites, recents, every route, refresh. */
@Composable
internal fun ModelSheetContent(state: ComposerState, vm: ComposerViewModel, onDismiss: () -> Unit) {
    var q by rememberSaveable { mutableStateOf("") }
    OutisSheet(
        onDismiss = onDismiss,
        title = "Model",
        icon = ComposerIcons.Model,
        scrollable = false,
        actions = {
            if (state.routesLoading) InlineSpinner()
            OutisIconButton(OutisIcons.Refresh, contentDescription = "Refresh models", onClick = { vm.loadModels(refresh = true) })
            OutisIconButton(OutisIcons.Plus, contentDescription = "Add model endpoints", onClick = {
                onDismiss(); dev.outis.app.feature.shell.FeatureNav.requests.tryEmit("settings" to "models")
            })
        },
    ) {
        SearchField(q, { q = it }, Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), placeholder = "Search models")
        state.routesError?.let {
            Row(Modifier.padding(horizontal = Space.gutter), verticalAlignment = Alignment.CenterVertically) {
                Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall, modifier = Modifier.weight(1f))
                LinkButton("Retry", onClick = { vm.loadModels(false) })
            }
        }
        val needle = q.trim().lowercase()
        val all = state.routes.flatMap { r -> r.models.map { r to it } }.filter { (r, m) -> needle.isEmpty() || m.lowercase().contains(needle) || r.endpointName.lowercase().contains(needle) }
        val favs = all.filter { it.second in state.favorites }
        val recents = state.modelRecents.mapNotNull { m -> all.firstOrNull { it.second == m } }.filter { it.second !in state.favorites }
        val cur = state.model
        LazyColumn(Modifier.heightIn(max = 560.dp)) {
            fun section(title: String, rows: List<Pair<ModelRoute, String>>, keyPrefix: String) {
                if (rows.isEmpty()) return
                item(key = "h-$keyPrefix") { SectionHeader(title, count = rows.size) }
                cardItems(rows, key = { "$keyPrefix-${it.first.endpointId ?: it.first.url}-${it.second}" }) { (r, m) ->
                    val selected = cur != null && cur.model == m && (cur.endpointId == r.endpointId || cur.endpointUrl == r.url)
                    ListRow(
                        m,
                        subtitle = r.endpointName + if (r.offline) " · offline" else "",
                        selected = selected,
                        divider = true,
                        trailing = {
                            OutisIconButton(
                                if (m in state.favorites) ComposerIcons.StarOn else ComposerIcons.Star,
                                contentDescription = if (m in state.favorites) "Unfavourite" else "Favourite",
                                onClick = { vm.toggleFavorite(m) },
                                selected = m in state.favorites,
                                size = 36.dp,
                            )
                        },
                        onClick = { vm.pickModel(r, m); onDismiss() },
                    )
                }
            }
            section("Favourites", favs, "fav")
            section("Recent", recents, "rec")
            state.routes.forEach { r ->
                section(r.endpointName.ifBlank { r.url } + if (r.category.isNotBlank()) " (${r.category})" else "", all.filter { it.first === r }, "r-${r.endpointId ?: r.url}")
            }
            if (all.isEmpty() && !state.routesLoading) item(key = "empty") { Note(if (state.routes.isEmpty()) "No models connected. Use + to add a model endpoint." else "No models match.") }
        }
    }
}

@Composable
internal fun ThinkingSheetContent(state: ComposerState, onPick: (String) -> Unit, onDismiss: () -> Unit) {
    OutisSheet(onDismiss = onDismiss, title = "Thinking", icon = ComposerIcons.Thinking, subtitle = state.model?.model ?: "No model") {
        CardGroup(null) {
            val choices = state.thinkingChoices
            choices.forEachIndexed { i, c ->
                val on = c.value == state.thinking || state.thinking in c.aliases
                ListRow(c.label, subtitle = c.desc.ifBlank { null }, selected = on, trailing = { Picked(on) }, divider = i < choices.lastIndex, onClick = { onPick(c.value); onDismiss() })
            }
        }
        if (!state.thinkingAvailable) Note("This model has no Thinking control.")
    }
}

/** The /attach picker (chat/contextRefs.js `openPicker`): a tab per kind, search, toggle rows; Web page takes a URL. */
@Composable
fun AttachPickerSheet(state: ComposerState, vm: ComposerViewModel) {
    val p = state.picker ?: return
    OutisSheet(onDismiss = vm::closePicker, title = "Attach to message", icon = ComposerIcons.Attach, scrollable = false,
        subtitle = "${state.refs.size + state.pins.size} of ${ChipStrip.MAX_REFS} attached",
        actions = { LinkButton("Done", onClick = vm::closePicker) }) {
        PillRow {
            listOf("note" to "Wiki", "todo" to "Tasks", "doc" to "Documents", "chat" to "Chats", "memory" to "Memories", "file" to "Files", "url" to "Web page").forEach { (k, l) ->
                Pill(l, selected = p.kind == k, onClick = { vm.pickerKind(k) })
            }
        }
        if (p.kind == "url") {
            OutisTextField(p.query, vm::pickerQuery, Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), placeholder = "https://…")
            p.note?.let { Note(it) }
            Row(Modifier.padding(horizontal = Space.gutter)) { PrimaryButton("Add page", onClick = { vm.addUrl(p.query) }, small = true) }
        } else {
            SearchField(p.query, vm::pickerQuery, Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), placeholder = "Search…")
            p.note?.let { Note(it) }
            LazyColumn(Modifier.heightIn(max = 440.dp)) {
                when {
                    p.loading && p.items.isEmpty() -> item { Note("Searching…") }
                    p.items.isEmpty() -> item { Note("Nothing found") }
                }
                cardItems(p.items, key = { it.ref.kind + ":" + it.ref.id }) { it ->
                    val picked = state.refs.any { r -> r.same(it.ref) } || state.pins.any { r -> r.same(it.ref) }
                    ListRow(it.ref.label, subtitle = it.help, selected = picked, trailing = { Picked(picked) }, divider = true, onClick = { vm.togglePicked(it.ref) })
                }
            }
        }
    }
}

/** Chat Overrides (preset, inject, group). Inject edits the server's custom preset; Group opens the native group setup (feature/chat/GroupChat.kt). */
@Composable
fun OverridesSheet(state: ComposerState, vm: ComposerViewModel, onPersona: () -> Unit, onOpenWeb: () -> Unit, onDismiss: () -> Unit, onEditPersonas: (() -> Unit)? = null) {
    var enabled by remember { mutableStateOf(state.inject.first) }
    var pre by rememberSaveable { mutableStateOf(state.inject.second) }
    var suf by rememberSaveable { mutableStateOf(state.inject.third) }
    OutisSheet(onDismiss = onDismiss, title = "Chat Overrides", icon = ComposerIcons.Sliders) {
        CardGroup("Preset") {
            ListRow("Persona", subtitle = state.persona?.name ?: "Default", icon = ComposerIcons.Persona, chevron = true, divider = onEditPersonas != null, onClick = { onDismiss(); onPersona() })
            if (onEditPersonas != null) ListRow("Edit personas…", icon = ComposerIcons.Edit, chevron = true, onClick = { onDismiss(); onEditPersonas() })
        }
        CardGroup("Inject", footer = "Saved on the server for your account (admins only). A chip above the box shows while it is on.") {
            SwitchRow("Inject text around every message", checked = enabled, onCheckedChange = { enabled = it }, divider = true)
            Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                OutisTextField(pre, { pre = it }, label = "Before", singleLine = false)
                OutisTextField(suf, { suf = it }, label = "After", singleLine = false)
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
                    PrimaryButton("Save", onClick = { vm.saveInject(enabled, pre, suf); onDismiss() }, small = true)
                }
            }
        }
        CardGroup("Group") {
            ListRow("Group chat", subtitle = "Several models answer in turn", icon = ComposerIcons.Group, chevron = true, onClick = { onDismiss(); dev.outis.app.feature.chat.GroupSetupRequests.open() })
        }
    }
}

/**
 * Workspace (static/js/workspace/index.js): type a path or browse the server's folders (`/api/workspace/browse`),
 * vetted by the server before it is saved; Clear goes back to the server default.
 */
@Composable
fun WorkspaceSheet(current: String, vm: ComposerViewModel, onDismiss: () -> Unit) {
    var text by rememberSaveable { mutableStateOf(current) }
    var listing by remember { mutableStateOf<FolderListing?>(null) }
    var browseError by remember { mutableStateOf<String?>(null) }
    var loading by remember { mutableStateOf(false) }
    var saving by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    fun browse(path: String?) {
        loading = true
        scope.launch {
            vm.browseWorkspace(path).onSuccess { listing = it; text = it.path; browseError = null }.onFailure { browseError = it.userText("Could not open folder") }
            loading = false
        }
    }
    OutisSheet(onDismiss = onDismiss, title = "Workspace", icon = ComposerIcons.Folder, subtitle = current.ifBlank { "Not set: the server's default" }) {
        Column(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            OutisTextField(text, { text = it }, placeholder = "/path/to/folder", supportingText = "The folder the agent works in. The server checks it before it is saved.")
            Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                PrimaryButton("Use", loading = saving, small = true, enabled = text.isNotBlank() && listing?.selectable != false, onClick = {
                    saving = true
                    vm.setWorkspace(text) { ok -> saving = false; if (ok) onDismiss() }
                })
                GhostButton("Browse", small = true, loading = loading, onClick = { browse(text.ifBlank { null }) })
                if (current.isNotBlank()) GhostButton("Clear", small = true, onClick = { vm.clearWorkspace(); onDismiss() })
            }
        }
        browseError?.let { Note(it) }
        listing?.let { l ->
            CardGroup(l.path) {
                l.parent?.let { p -> ListRow("..", icon = ComposerIcons.Up, divider = l.dirs.isNotEmpty(), onClick = { browse(p) }) }
                l.dirs.forEachIndexed { i, (name, path) ->
                    ListRow(name, icon = ComposerIcons.Folder, chevron = true, divider = i < l.dirs.lastIndex, onClick = { browse(path) })
                }
                if (l.dirs.isEmpty() && l.parent == null) ListRow("No subfolders", enabled = false)
            }
            if (l.truncated) Note("Too many folders to list. Type or paste a path above to jump in.")
            if (!l.selectable) Note("This folder cannot be used as a workspace.")
        }
    }
}

/**
 * Recent messages (the web's Arrow-Up recall, chat/composerArrowUpRecall.js: this chat's own messages, newest first),
 * then the last ones sent from this phone in other chats. Tap puts one back into the box.
 */
@Composable
internal fun RecentSheet(items: List<String>, onPick: (String) -> Unit, onDismiss: () -> Unit, inChat: List<String> = emptyList()) {
    OutisSheet(onDismiss = onDismiss, title = "Recent messages", icon = ComposerIcons.History) {
        val others = items.filterNot { it in inChat }.take(20)
        if (inChat.isEmpty() && others.isEmpty()) Note("No recent messages")
        if (inChat.isNotEmpty()) CardGroup("In this chat", count = inChat.size) {
            inChat.take(30).forEachIndexed { i, m -> ListRow(m, divider = i < minOf(inChat.size, 30) - 1, subtitleLines = 2, onClick = { onPick(m) }) }
        }
        if (others.isNotEmpty()) CardGroup(if (inChat.isNotEmpty()) "Other chats" else null) {
            others.forEachIndexed { i, m -> ListRow(m, divider = i < others.lastIndex, subtitleLines = 2, onClick = { onPick(m) }) }
        }
    }
}

/** The `/t` template picker (static/js/vault/promptTemplates.js `openTemplatePicker`). */
@Composable
internal fun TemplateSheet(t: TemplatePicker, onPick: (PromptTemplate) -> Unit, onDismiss: () -> Unit) {
    var q by rememberSaveable { mutableStateOf("") }
    OutisSheet(onDismiss = onDismiss, title = "Prompt templates", icon = ComposerIcons.Edit) {
        SearchField(q, { q = it }, Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), placeholder = "Filter…")
        when {
            t.loading -> Note("Loading…")
            t.error != null -> Note(t.error)
            t.items.isEmpty() -> Note("No templates yet. Add pages to ${t.folder}/ (type: prompt) or use \"Save as template\" on a message you sent.")
            else -> {
                Note("Tap one to put the filled text in the message box; nothing is sent.")
                val needle = q.trim().lowercase()
                val shown = t.items.filter { needle.isEmpty() || it.title.lowercase().contains(needle) || it.description.lowercase().contains(needle) }
                if (shown.isEmpty()) Note("Nothing matches")
                else CardGroup(null) {
                    shown.forEachIndexed { i, x ->
                        val sub = listOfNotNull(
                            x.description.ifBlank { null },
                            x.args.takeIf { it.isNotEmpty() }?.joinToString(", ", "(", ")"),
                            "written by the agent".takeIf { x.byAgent },
                        ).joinToString(" ")
                        ListRow(x.title, subtitle = sub.ifBlank { null }, divider = i < shown.lastIndex, onClick = { onPick(x) })
                    }
                }
            }
        }
    }
}

/** Every chip of the strip (the "+N" pill): tap = details, × = remove. */
@Composable
internal fun AllChipsSheet(chips: List<Chip>, onTap: (Chip) -> Unit, onRemove: (Chip) -> Unit, onDismiss: () -> Unit) {
    OutisSheet(onDismiss = onDismiss, title = "Attached", icon = ComposerIcons.Attach) {
        if (chips.isEmpty()) Note("Nothing attached")
        else CardGroup(null) {
            chips.forEachIndexed { i, c ->
                ListRow(
                    c.label,
                    subtitle = c.kindLabel + " · " + c.kind.send,
                    icon = chipIcon(c),
                    divider = i < chips.lastIndex,
                    trailing = { OutisIconButton(OutisIcons.Cross, contentDescription = "Remove ${c.label}", onClick = { onRemove(c) }, size = 36.dp) },
                    onClick = { onTap(c) },
                )
            }
        }
    }
}

/** Tap on a chip: what it does on send, plus pin / unpin, crop (images) and remove. */
@Composable
fun ChipInfoDialog(
    chip: Chip,
    canPin: Boolean,
    onPin: () -> Unit,
    onUnpinKeep: () -> Unit,
    onRemove: () -> Unit,
    onDismiss: () -> Unit,
    onCrop: (() -> Unit)? = null,
) {
    OutisDialog(
        onDismiss = onDismiss,
        title = chip.kindLabel,
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                Text(chip.label, style = MaterialTheme.typography.bodyLarge)
                Text("On send: " + chip.kind.send + if (chip.muted) " (switched off)" else "", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                chip.error?.let { Text("Upload failed: $it", color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
            }
        },
        confirmButton = {
            Row {
                if (onCrop != null) LinkButton("Crop / rotate", onClick = { onDismiss(); onCrop() })
                if ((chip.kind == ChipKind.REF || chip.kind == ChipKind.URL) && canPin) LinkButton("Pin to chat", onClick = { onPin(); onDismiss() })
                if (chip.kind == ChipKind.PIN) LinkButton("Next message only", onClick = { onUnpinKeep(); onDismiss() })
                val removeLabel = when {
                    chip.kind == ChipKind.PIN -> "Unpin"
                    chip.progress != null -> "Cancel upload"
                    chip.kind == ChipKind.TOOL || chip.kind == ChipKind.OVERRIDES -> "Turn off"
                    else -> "Remove"
                }
                LinkButton(removeLabel, danger = true, onClick = { onRemove(); onDismiss() })
            }
        },
        dismissButton = { LinkButton("Close", onClick = onDismiss) },
    )
}

@Composable
fun QueueEditDialog(item: SteerItem, onDismiss: () -> Unit, onSave: (String) -> Unit) {
    var text by rememberSaveable { mutableStateOf(item.text) }
    OutisDialog(
        onDismiss = onDismiss,
        title = "Queued message",
        text = { OutisTextField(text, { text = it }, Modifier.heightIn(min = 80.dp), singleLine = false) },
        confirmButton = { LinkButton("Save", enabled = text.isNotBlank(), onClick = { onSave(text) }) },
        dismissButton = { LinkButton("Cancel", onClick = onDismiss) },
    )
}
