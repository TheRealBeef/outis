package dev.outis.app.feature.notes

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.LoadingState
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.PaddingValues
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.card
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.components.scrollEdgeFade
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisDivider
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.OutisSwitch
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PillVariant
import dev.outis.app.core.ui.components.PrimaryButton
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextField
import androidx.compose.material3.TextFieldDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.TextRange
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.TextFieldValue
import dev.outis.app.core.ui.FiraCode
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.codeBg
import dev.outis.app.core.ui.OutisIcons
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject

private fun TextFieldValue.md() = MdText(text, minOf(selection.start, selection.end), maxOf(selection.start, selection.end))
private fun MdText.tfv() = TextFieldValue(text, TextRange(start, end))

/** The editor's text change rule: Enter in a list continues it, Enter on an empty item ends it. */
object EnterRule {
    fun apply(old: MdText, new: MdText): MdText {
        if (new.text.length != old.text.length + 1 || new.start != new.end || new.start == 0) return new
        if (new.text[new.start - 1] != '\n' || new.text.removeRange(new.start - 1, new.start) != old.text) return new
        val lineEnd = new.start - 1
        val lineStart = new.text.lastIndexOf('\n', lineEnd - 1) + 1
        val prev = new.text.substring(lineStart, lineEnd)
        val cont = MdEdits.continueList(prev) ?: return new
        if (prev.trim() == cont.trim()) {
            val t = new.text.substring(0, lineStart) + new.text.substring(new.start)
            return MdText(t, lineStart)
        }
        val t = new.text.substring(0, new.start) + cont + new.text.substring(new.start)
        return MdText(t, new.start + cont.length)
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun PageEditor(ui: NotesUi, path: String, propsOpenAtStart: Boolean) {
    var page by remember(path) { mutableStateOf<VaultPage?>(null) }
    var loadError by remember(path) { mutableStateOf<String?>(null) }
    var reload by remember { mutableStateOf(0) }
    var tfv by remember { mutableStateOf(TextFieldValue("")) }
    val history = remember { EditHistory(MdText("", 0)) }
    var historyTick by remember { mutableStateOf(0) }
    var baseHash by remember { mutableStateOf("") }
    var savedBody by remember { mutableStateOf("") }
    var fmOrig by remember { mutableStateOf(JsonObject(emptyMap())) }
    val rows = remember { mutableStateListOf<Frontmatter.Row>() }
    var propsOpen by remember { mutableStateOf(propsOpenAtStart) }
    var preview by remember { mutableStateOf(false) }
    var status by remember { mutableStateOf("") }
    var saving by remember { mutableStateOf(false) }
    var conflict by remember { mutableStateOf<PageConflict?>(null) }
    var names by remember { mutableStateOf<List<NameEntry>>(emptyList()) }
    var tags by remember { mutableStateOf<List<String>>(emptyList()) }
    var edits by remember { mutableStateOf(0) }
    var missing by remember { mutableStateOf<String?>(null) }
    val draft = remember(path) { RewriteDrafts.take(path) }
    var holdDraft by remember(path) { mutableStateOf(draft != null) }
    val previewScroll = rememberScrollState()
    val fieldFocus = remember { androidx.compose.ui.focus.FocusRequester() }
    var wasPreview by remember { mutableStateOf(false) }
    LaunchedEffect(preview) {
        if (preview) { wasPreview = true; return@LaunchedEffect }
        if (!wasPreview) return@LaunchedEffect
        delay(60)
        attempt { fieldFocus.requestFocus() }
    }
    val previewOpener = remember(path) { LinkOpener(ui, { page }, { missing = it }) }

    fun loadInto(p: VaultPage) {
        page = p
        baseHash = p.hash
        savedBody = p.body
        fmOrig = p.frontmatter
        rows.clear(); rows.addAll(Frontmatter.rows(p.frontmatter, p.path))
        tfv = TextFieldValue(p.body, TextRange(0))
        history.reset(MdText(p.body, 0))
        historyTick++
    }

    LaunchedEffect(path, reload) {
        PageSaves.await(path)
        attempt { ui.api.page(path = path) }.onSuccess {
            loadInto(it); loadError = null
            if (draft != null && holdDraft) {
                tfv = TextFieldValue(draft, TextRange(0)); history.record(MdText(draft, 0)); historyTick++
                status = "Draft: not saved"
            }
        }.onFailure { loadError = it.userText() }
    }
    var extraNames by remember { mutableStateOf(NamesFull()) }
    var gallery by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) {
        val full = attempt { ui.api.namesFull() }.getOrNull()
        if (full != null) extraNames = full
        names = full?.pages?.map { NameEntry(it.title.ifBlank { WikiResolver.stem(it.path) }, it.path, it.aliases) }
            ?: attempt { ui.api.names().map { NameEntry(it.title.ifBlank { WikiResolver.stem(it.path) }, it.path, it.aliases) } }.getOrDefault(emptyList())
        tags = attempt { ui.api.tags().map { it.tag } }.getOrDefault(emptyList())
    }

    fun diff() = Frontmatter.diff(fmOrig, rows, page?.path ?: path)
    fun dirty() = page != null && ConflictLogic.isDirty(savedBody, tfv.text, !diff().isEmpty)

    suspend fun save(forceOver: String? = null): Boolean {
        val p = page ?: return true
        if (p.readOnly) return true
        if (!dirty() && forceOver == null) return true
        if (saving) return false
        saving = true
        status = "Saving…"
        val body = tfv.text
        val d = diff()
        val ok = attempt { ui.api.savePage(p.path, body, baseHash, d.set, d.remove, forceOver) }
            .onSuccess { r ->
                page = r.copy(relink = null)
                baseHash = r.hash
                savedBody = body
                fmOrig = Frontmatter.apply(fmOrig, d)
                status = "Saved"
            }
            .onFailure { e ->
                if (ConflictLogic.isConflict(e)) {
                    val disk = attempt { ui.api.page(path = p.path) }.getOrNull()
                    if (disk != null && !ConflictLogic.needsChoice(body, disk.body) && d.isEmpty) {
                        baseHash = disk.hash; savedBody = body; status = "Saved"
                    } else if (disk != null) {
                        conflict = PageConflict(body, disk); status = "Not saved"
                    } else { status = "Not saved"; ui.toast(e.userText()) }
                } else { status = "Not saved"; ui.toast("Not saved: ${e.userText()}") }
            }.isSuccess
        saving = false
        return ok && conflict == null
    }

    LaunchedEffect(edits) {
        if (edits == 0) return@LaunchedEffect
        status = "Editing…"
        delay(1500)
        if (conflict == null && !holdDraft) save()
    }

    DisposableEffect(path) {
        onDispose {
            val p = page ?: return@onDispose
            if (p.readOnly || conflict != null || holdDraft || !dirty()) return@onDispose
            val body = tfv.text
            val d = diff()
            val hash = baseHash
            val job = ui.ctx.container.appScope.launch {
                attempt { ui.api.savePage(p.path, body, hash, d.set, d.remove, null) }
            }
            PageSaves.track(p.path, job)
        }
    }

    fun change(next: TextFieldValue) {
        val old = tfv.md()
        val ruled = EnterRule.apply(old, next.md())
        val v = if (ruled != next.md()) ruled.tfv() else next
        val textChanged = v.text != tfv.text
        tfv = v
        if (textChanged) { history.record(v.md()); historyTick++; edits++ }
    }

    fun toolbar(f: (MdText) -> MdText) {
        val r = f(tfv.md())
        tfv = r.tfv()
        history.record(r, discrete = true); historyTick++; edits++
    }

    fun leave() {
        if (holdDraft) { ui.toast("Draft dropped"); ui.back(); return }
        ui.scope.launch { if (save()) ui.back() }
    }
    BackHandler(enabled = conflict == null) { leave() }

    val p = page
    Scaffold(
        snackbarHost = { dev.outis.app.core.ui.components.OutisSnackbarHost(ui.snackbar) },
        topBar = {
            OutisTopBar(
                title = p?.title ?: WikiResolver.stem(path),
                subtitle = status.ifEmpty { null },
                onBack = { leave() },
                accentTitle = false,
            ) {
                val planChat = (p?.plan?.get("chat") as? kotlinx.serialization.json.JsonPrimitive)?.content?.takeIf { it.isNotBlank() && it != "null" }
                if (planChat != null) OutisIconButton(OutisIcons.Chat, "Open chat", onClick = { ui.scope.launch { if (save()) ui.ctx.openChat(planChat) } })
                OutisIconButton(NotesIcons.Tag, if (propsOpen) "Hide properties" else "Properties", onClick = { propsOpen = !propsOpen }, selected = propsOpen)
                OutisIconButton(if (preview) NotesIcons.Edit else NotesIcons.Eye, if (preview) "Edit text" else "Live preview", onClick = { preview = !preview }, selected = preview)
                OutisIconButton(OutisIcons.Check, "Save", onClick = { holdDraft = false; ui.scope.launch { save() } })
            }
        },
        bottomBar = {
            if (p != null && !preview && !p.readOnly) {
                Column(Modifier.imePadding().navigationBarsPadding()) {
                    Suggestions(ui, p.path, tfv.md(), names, extraNames, tags) { r -> tfv = r.tfv(); history.record(r, discrete = true); historyTick++; edits++ }
                    MdToolbar(historyTick, history,
                        onEdit = { toolbar(it) },
                        onImage = { gallery = true },
                        onUndo = { history.undo()?.let { tfv = it.tfv(); historyTick++; edits++ } },
                        onRedo = { history.redo()?.let { tfv = it.tfv(); historyTick++; edits++ } })
                }
            }
        },
    ) { pad ->
        when {
            p == null && loadError != null -> Box(Modifier.padding(pad)) { ErrorState("Couldn't open the page. $loadError", onRetry = { reload++ }) }
            p == null -> Box(Modifier.padding(pad)) { LoadingState() }
            else -> Column(Modifier.fillMaxSize().padding(pad).let { if (preview) it.imePadding() else it }) {
                if (holdDraft) Banner("The agent's rewrite, not saved yet. Change what you want, then Save; Back drops it.",
                    Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), actionLabel = "Save",
                    onAction = { holdDraft = false; ui.scope.launch { save() } })
                if (p.isPlan) Banner("Chat plan: tick, add, remove or reorder the steps here; the plan follows. Added items change in the plan view.",
                    Modifier.padding(horizontal = Space.gutter, vertical = Space.sm))
                if (p.builtinSkill) Banner("Built-in skills are read-only (refreshed on upgrade).", Modifier.padding(horizontal = Space.gutter, vertical = Space.sm))
                else if (p.readOnly) Banner("Manual pages are read-only. Use \"Make a personal copy\" on the page.", Modifier.padding(horizontal = Space.gutter, vertical = Space.sm))
                if (propsOpen) PropertiesForm(rows, onChange = { edits++ })
                if (preview) {
                    Column(Modifier.fillMaxSize().verticalScroll(previewScroll).padding(Space.gutter)) {
                        PageBlock.split(tfv.text).forEach { b ->
                            PageBlockView(ui, b, p.path, previewOpener,
                                resolved = { l -> names.any { it.title.equals(l.target, true) || it.aliases.any { a -> a.equals(l.target, true) } } || '/' in l.target || l.target.isEmpty() },
                                onWikiLink = { t, _ ->
                                    val hit = WikiResolver(names.map { WikiResolver.Page(it.path, it.path, it.aliases) }).resolve(t, p.path)
                                    ui.scope.launch { if (save()) { if (hit != null) ui.openPage(hit.path) else missing = t } }
                                },
                                onTickMark = if (p.readOnly) null else ({ at -> val next = Tasks.toggle(tfv.text, at); if (next != tfv.text) change(tfv.copy(text = next)) }))
                        }
                    }
                } else {
                    TextField(
                        value = tfv, onValueChange = { change(it) },
                        readOnly = p.readOnly,
                        textStyle = MaterialTheme.typography.bodyLarge.copy(fontFamily = FiraCode),
                        placeholder = { Text("Write in Markdown. [[ links a page, # adds a tag.") },
                        keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Sentences),
                        visualTransformation = if (tfv.text.length > 40_000) androidx.compose.ui.text.input.VisualTransformation.None
                            else MdHighlight(tfv.selection.end, MaterialTheme.colorScheme.accent, MaterialTheme.colorScheme.muted, MaterialTheme.colorScheme.codeBg),
                        colors = TextFieldDefaults.colors(
                            focusedContainerColor = Color.Transparent, unfocusedContainerColor = Color.Transparent,
                            focusedIndicatorColor = Color.Transparent, unfocusedIndicatorColor = Color.Transparent,
                        ),
                        modifier = Modifier.fillMaxSize().padding(horizontal = Space.xs).focusRequester(fieldFocus),
                    )
                }
            }
        }
    }

    conflict?.let { c ->
        PageConflictDialog(
            c,
            onKeepMine = { conflict = null; ui.scope.launch { save(forceOver = c.disk.hash) } },
            onTakeDisk = { conflict = null; loadInto(c.disk); status = "Loaded from disk" },
            onBoth = {
                conflict = null
                ui.scope.launch {
                    attempt { ui.api.saveCopy(c.disk.path, c.mine, diff().set) }
                        .onSuccess { copy -> loadInto(c.disk); ui.toast("Your version is saved as \"${copy.title}\"; this page shows the disk version.") }
                        .onFailure { ui.toast("Could not save a copy: ${it.userText()}"); conflict = c }
                }
            },
        )
    }
    if (gallery) {
        GalleryPickerSheet(ui.api, onDismiss = { gallery = false }) { g ->
            gallery = false
            ui.scope.launch {
                attempt { ui.api.galleryInsert(g.id) }.onSuccess { out ->
                    val ins = MdEdits.insertLine(tfv.md(), "![[${out.embed}]]")
                    tfv = ins.tfv(); history.record(ins, discrete = true); historyTick++; edits++
                }.onFailure { ui.toast(it.userText().ifBlank { "Could not insert the file" }) }
            }
        }
    }
    missing?.let { t ->
        NewPageDialog(p?.folder.orEmpty(), initial = t, onDismiss = { missing = null }) { title ->
            missing = null
            ui.scope.launch {
                attempt { ui.api.createPage(p?.folder.orEmpty(), title) }.onSuccess { ui.push(NotesScreen.PageEdit(it.path)) }.onFailure { ui.toast(it.userText()) }
            }
        }
    }
}

/**
 * `[[` completion (vault/editor.js completion): pages and their aliases, entities, `doc:` documents, and `[[Page#` the
 * page's headings (GET /api/vault/headings); `#` tags. Chips above the toolbar.
 */
@Composable
private fun Suggestions(ui: NotesUi, source: String, t: MdText, names: List<NameEntry>, extra: NamesFull, tags: List<String>, onPick: (MdText) -> Unit) {
    val lq = MdEdits.linkQuery(t)
    val tq = if (lq == null) MdEdits.tagQuery(t) else null
    val headingTarget = lq?.second?.takeIf { '#' in it }?.substringBefore('#')
    var headings by remember { mutableStateOf<Pair<String, List<String>>?>(null) }
    LaunchedEffect(headingTarget) {
        if (headingTarget == null || headings?.first == headingTarget) return@LaunchedEffect
        headings = headingTarget to attempt { ui.api.headings(headingTarget, source) }.getOrDefault(emptyList())
    }
    val chips: List<Pair<String, () -> MdText>> = when {
        lq != null && headingTarget != null -> {
            val hq = lq.second.substringAfter('#').lowercase()
            headings?.takeIf { it.first == headingTarget }?.second.orEmpty().filter { it.lowercase().contains(hq) }.take(8).map { h ->
                "#$h" to { MdEdits.completeLink(t, lq.first, "$headingTarget#$h") }
            }
        }
        lq != null -> MdEdits.linkOptions(names, extra.entities.map { NameEntry(it.name, "", it.aliases) }, extra.docs.map { it.title }, lq.second)
            .map { o -> o.label to { MdEdits.completeLink(t, lq.first, o.insert) } }
        tq != null -> tags.filter { it.lowercase().startsWith(tq.second.lowercase()) && it != tq.second }.take(8).map { tag ->
            "#$tag" to { MdEdits.completeTag(t, tq.first, tag) }
        }
        else -> emptyList()
    }
    if (chips.isEmpty()) return
    Column(Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.card)) {
        OutisDivider()
        PillRow(contentPadding = PaddingValues(horizontal = Space.sm, vertical = Space.xs)) {
            chips.forEach { (label, make) -> Pill(label, variant = PillVariant.Input, onClick = { onPick(make()) }) }
        }
    }
}

/** The toolbar above the keyboard. */
@Composable
private fun MdToolbar(tick: Int, history: EditHistory, onEdit: ((MdText) -> MdText) -> Unit, onImage: () -> Unit, onUndo: () -> Unit, onRedo: () -> Unit) {
    @Suppress("UNUSED_EXPRESSION") tick
    Column(Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.card)) {
        OutisDivider()
        val toolScroll = rememberScrollState()
        Row(Modifier.fillMaxWidth().scrollEdgeFade(toolScroll).horizontalScroll(toolScroll).padding(horizontal = Space.xs, vertical = Space.xs),
            verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
            ToolButton(NotesIcons.Bold, "Bold") { onEdit(MdEdits::bold) }
            ToolButton(NotesIcons.Italic, "Italic") { onEdit(MdEdits::italic) }
            ToolButton(NotesIcons.Heading, "Heading") { onEdit(MdEdits::heading) }
            ToolButton(NotesIcons.Bullet, "List") { onEdit(MdEdits::bullet) }
            ToolButton(NotesIcons.Checklist, "Checkbox") { onEdit(MdEdits::checkbox) }
            ToolButton(NotesIcons.Link, "Link") { onEdit { MdEdits.link(it) } }
            ToolButton(NotesIcons.WikiLink, "Wiki link") { onEdit(MdEdits::wikilink) }
            ToolButton(NotesIcons.Hash, "Tag") { onEdit(MdEdits::tag) }
            ToolButton(NotesIcons.Image, "Insert image or video from the Gallery", onClick = onImage)
            ToolButton(NotesIcons.Undo, "Undo", enabled = history.canUndo, onClick = onUndo)
            ToolButton(NotesIcons.Redo, "Redo", enabled = history.canRedo, onClick = onRedo)
        }
    }
}

@Composable
private fun ToolButton(icon: ImageVector, label: String, enabled: Boolean = true, onClick: () -> Unit) {
    OutisIconButton(icon, label, onClick = onClick, enabled = enabled, bordered = true, size = Dimens.control)
}

/** Frontmatter as a properties form (key / value rows); saved as `set` / `remove` with the body. Typed rows
 * (vault/editor.js _propInput): date picker, checkbox switch, URL / number keyboards. */
@Composable
private fun PropertiesForm(rows: MutableList<Frontmatter.Row>, onChange: () -> Unit) {
    var addMenu by remember { mutableStateOf(false) }
    var pickFor by remember { mutableStateOf<Int?>(null) }
    OutisCard(
        Modifier.padding(horizontal = Space.gutter, vertical = Space.sm).heightIn(max = Dimens.row * 7),
        title = "Properties", icon = NotesIcons.Tag,
    ) {
        Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
            rows.forEachIndexed { i, r ->
                Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
                    OutisTextField(r.key, { k -> rows[i] = r.copy(key = k); onChange() }, enabled = r.editable,
                        errorText = if (r.key.isNotBlank() && !Frontmatter.isValidKey(r.key.trim())) "Not a valid name" else null,
                        textStyle = MaterialTheme.typography.bodySmall, modifier = Modifier.width(Dimens.row * 2 + Space.xl))
                    Spacer(Modifier.width(Space.sm))
                    val type = r.type ?: Frontmatter.PropType.TEXT
                    if (type == Frontmatter.PropType.CHECKBOX) {
                        Box(Modifier.weight(1f)) {
                            OutisSwitch(r.text.trim() == "true", { on -> rows[i] = r.copy(text = on.toString()); onChange() }, enabled = r.editable)
                        }
                    } else {
                        OutisTextField(r.text, { v -> rows[i] = r.copy(text = v); onChange() }, enabled = r.editable,
                            placeholder = when (type) {
                                Frontmatter.PropType.LIST, Frontmatter.PropType.TAGS -> "a, b"
                                Frontmatter.PropType.DATE -> "2026-11-27"
                                Frontmatter.PropType.DATETIME -> "2026-11-27T09:00"
                                Frontmatter.PropType.URL -> "https://"
                                else -> null
                            },
                            keyboardOptions = KeyboardOptions(keyboardType = when (type) {
                                Frontmatter.PropType.NUMBER -> androidx.compose.ui.text.input.KeyboardType.Number
                                Frontmatter.PropType.URL -> androidx.compose.ui.text.input.KeyboardType.Uri
                                else -> androidx.compose.ui.text.input.KeyboardType.Text
                            }),
                            trailing = if (type == Frontmatter.PropType.DATE && r.editable) {
                                { OutisIconButton(NotesIcons.Calendar, "Pick a date", onClick = { pickFor = i }, size = Dimens.controlSmall) }
                            } else null,
                            textStyle = MaterialTheme.typography.bodySmall, modifier = Modifier.weight(1f))
                    }
                    OutisIconButton(OutisIcons.Cross, "Remove ${r.key}", onClick = { rows.removeAt(i); onChange() }, enabled = r.editable, size = Dimens.controlSmall)
                }
            }
            Box {
                GhostButton("Add property", { addMenu = true }, icon = OutisIcons.Plus, small = true)
                androidx.compose.material3.DropdownMenu(expanded = addMenu, onDismissRequest = { addMenu = false }) {
                    Frontmatter.PropType.ADDABLE.forEach { t ->
                        androidx.compose.material3.DropdownMenuItem(text = { Text(t.label) }, onClick = {
                            addMenu = false
                            rows.add(Frontmatter.Row(if (t == Frontmatter.PropType.TAGS) "tags" else "", Frontmatter.blankText(t), type = t))
                        })
                    }
                }
            }
            Text("Lists (tags, aliases) are comma-separated.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        }
    }
    pickFor?.let { i -> rows.getOrNull(i)?.let { r -> PropDatePicker(r.text, { day -> rows[i] = r.copy(text = day); onChange() }, { pickFor = null }) } }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun PropDatePicker(text: String, onPick: (String) -> Unit, onDismiss: () -> Unit) {
    val initial = remember(text) { attempt { java.time.LocalDate.parse(text.trim()) }.getOrNull() ?: java.time.LocalDate.now() }
    val st = dev.outis.app.core.ui.rememberEuDatePickerState(initial)
    androidx.compose.material3.DatePickerDialog(
        onDismissRequest = onDismiss,
        confirmButton = {
            dev.outis.app.core.ui.components.LinkButton("Set", onClick = {
                st.selectedDateMillis?.let { onPick(dev.outis.app.core.ui.DateText.pickerDay(it).toString()) }
                onDismiss()
            })
        },
        dismissButton = { dev.outis.app.core.ui.components.LinkButton("Cancel", onClick = onDismiss) },
    ) { dev.outis.app.core.ui.EuDatePicker(st) }
}

/** Both versions after a 409 (vault/editor.js showConflict l.1476): Keep mine / Take disk / Open both. */
@Composable
private fun PageConflictDialog(c: PageConflict, onKeepMine: () -> Unit, onTakeDisk: () -> Unit, onBoth: () -> Unit) {
    OutisDialog(
        onDismiss = {},
        title = "This page changed on disk",
        text = {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                Text("It changed (another device or app) since you opened it. Nothing was overwritten. Pick the version to keep.",
                    style = MaterialTheme.typography.bodyMedium)
                Spacer(Modifier.height(Space.md))
                DiffView(c.diff)
            }
        },
        confirmButton = {
            Column(horizontalAlignment = Alignment.End, verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                PrimaryButton("Keep mine", onKeepMine, small = true)
                GhostButton("Take disk", onTakeDisk, small = true)
                GhostButton("Open both", onBoth, small = true)
            }
        },
    )
}
