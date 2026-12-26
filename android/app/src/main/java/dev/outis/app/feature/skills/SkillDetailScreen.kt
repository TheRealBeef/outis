package dev.outis.app.feature.skills

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.EditDrafts
import dev.outis.app.core.network.userText
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import dev.outis.app.core.ui.ActionSheet
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.codeBg
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.CollapsibleSectionHeader
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SegmentedTabs
import dev.outis.app.core.ui.components.TabItem
import dev.outis.app.core.ui.components.UnderlineTabs
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.success
import dev.outis.app.core.ui.warn
import dev.outis.app.feature.memory.HintText
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

private enum class DetailTab(val label: String) {
    EDIT("Edit"), CHECKS("Checks"), PREVIEW("Preview"), INJECTED("In chat"), ASSIST("Assist"), HISTORY("History")
}

private enum class EditMode { FORM, MARKDOWN }

/**
 * One skill: the web skill editor (static/js/skills/editor.js:200-330) as a phone screen. Edit is
 * Form | Markdown, round-tripped through `POST /api/skills/lint` so the two can't drift
 * (skills/editor.js:580-605); side tabs Checks / Preview / Injected (with Try a query) / Assist /
 * History. Lint runs a moment after each edit. [key] = [NEW_SKILL_KEY] is the New skill editor
 * (blank template; Save creates a draft, skills/editor.js:820-826).
 */
@Composable
internal fun SkillDetailScreen(model: SkillsModel, key: String, onBack: (() -> Unit)?, onGone: () -> Unit, onCreated: (String) -> Unit = {}, draft: SkillDraft? = null, onDraftDone: () -> Unit = {}) {
    val api = model.api
    val scope = rememberCoroutineScope()
    val isNew = key == NEW_SKILL_KEY
    val skill = if (isNew) null else model.find(key)
    val builtin = skill?.isBuiltin == true
    val readOnly = builtin || skill?.isBinned == true
    val lintName = if (builtin || isNew) null else key

    var loading by remember(key) { mutableStateOf(!isNew) }
    var loadError by remember(key) { mutableStateOf<String?>(null) }
    var text by remember(key) { mutableStateOf("") }
    var form by remember(key) { mutableStateOf(if (isNew) BLANK_SKILL_FORM else formFromJson(null)) }
    var mode by rememberSaveable(key) { mutableStateOf(EditMode.FORM) }
    var dirty by remember(key) { mutableStateOf(false) }
    var lint by remember(key) { mutableStateOf<LintBundle?>(null) }
    var lintError by remember(key) { mutableStateOf<String?>(null) }
    var saving by remember(key) { mutableStateOf(false) }
    var converting by remember(key) { mutableStateOf(false) }
    var tab by rememberSaveable(key) { mutableStateOf(DetailTab.EDIT) }
    var proposal by remember(key) { mutableStateOf<AssistProposal?>(null) }
    var assistedSinceSave by remember(key) { mutableStateOf(false) }
    val turns = remember(key) { mutableStateListOf<AssistTurn>() }
    var menu by remember { mutableStateOf(false) }
    var testing by remember { mutableStateOf(false) }
    var confirmDelete by remember { mutableStateOf(false) }
    val draftKey = "skill:" + (draft?.let { "card:${it.hashCode()}" } ?: key)
    var restored by remember(key) { mutableStateOf(false) }
    var loadedText by remember(key) { mutableStateOf(draft?.markdown ?: "") }
    fun restoreKept() {
        (EditDrafts.restore<Any>(draftKey, loadedText) as? EditDrafts.Restore.Kept)?.let { r ->
            val e = r.edited as? SkillEdit ?: return
            mode = e.mode; text = e.text; form = e.form; dirty = true; restored = true
        }
    }
    var reload by remember(key) { mutableStateOf(0) }
    var refs by remember(key) { mutableStateOf<List<Pair<String, String>>>(emptyList()) }
    var fromChat by remember { mutableStateOf(false) }
    var mergeInto by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(key, reload) {
        if (draft != null) {
            text = draft.markdown; mode = EditMode.MARKDOWN; dirty = true; loading = false; loadError = null
            restoreKept()
            return@LaunchedEffect
        }
        if (isNew) { restoreKept(); return@LaunchedEffect }
        loading = true
        try {
            val md = api.markdown(key).markdown
            text = md
            val b = attempt { api.lint(md, lintName) }.getOrNull()
            if (b != null) { lint = b; form = formFromJson(b.skill) }
            dirty = false
            loadError = null
            loadedText = md
            restoreKept()
        } catch (e: Exception) {
            loadError = e.userText()
        } finally {
            loading = false
        }
    }
    LaunchedEffect(key, text, form, mode, loading) {
        if (loading || loadError != null || converting) return@LaunchedEffect
        delay(600)
        try {
            lint = if (mode == EditMode.MARKDOWN) api.lint(text, lintName) else api.lintFields(formToJson(form), lintName)
            lintError = null
        } catch (e: Exception) {
            lintError = e.userText()
        }
    }

    /** The draft as the server reads it: `{markdown}` or `{skill}`, plus `name` for a stored skill. */
    fun draftBody(): JsonObject = JsonObject(buildMap {
        if (mode == EditMode.MARKDOWN) put("markdown", JsonPrimitive(text)) else put("skill", formToJson(form))
        if (lintName != null) put("name", JsonPrimitive(lintName))
    })

    suspend fun toMarkdown(): String = if (mode == EditMode.MARKDOWN) text else api.lintFields(formToJson(form), lintName).markdown

    fun switchMode(to: EditMode) {
        if (to == mode || converting) return
        converting = true
        scope.launch {
            try {
                if (to == EditMode.MARKDOWN) text = api.lintFields(formToJson(form), lintName).markdown
                else api.lint(text, lintName).skill?.let { form = formFromJson(it) }
                mode = to
            } catch (e: Exception) {
                model.snackbar.showSnackbar(e.userText())
            } finally {
                converting = false
            }
        }
    }

    fun save() {
        if (saving) return
        scope.launch {
            saving = true
            try {
                if (draft != null) {
                    val name = api.saveSkillDraft(draft, toMarkdown())
                    dirty = false
                    EditDrafts.clear(draftKey)
                    model.refresh()
                    model.snackbar.showSnackbar("Skill saved from the card")
                    onDraftDone()
                    if (name != null && name != key) onCreated(name) else reload++
                } else if (isNew) {
                    val fields = if (mode == EditMode.FORM) formToJson(form) else (api.lint(text, null).skill ?: formToJson(form))
                    val res = api.create(fields)
                    val name = res.skill?.name
                    dirty = false
                    EditDrafts.clear(draftKey)
                    model.refresh()
                    model.snackbar.showSnackbar(if (res.deduped) "A near-identical skill exists: $name" else "Skill saved as a draft")
                    if (name != null) onCreated(name)
                } else {
                    val res = api.save(key, toMarkdown(), viaAssist = assistedSinceSave)
                    dirty = false
                    EditDrafts.clear(draftKey)
                    assistedSinceSave = false
                    model.snackbar.showSnackbar(
                        if (res.ignored.isNotEmpty()) "Saved (${res.ignored.joinToString(", ")} unchanged: set by publish / audit)"
                        else "Skill saved",
                    )
                    model.refresh()
                    reload++
                }
            } catch (e: Exception) {
                model.snackbar.showSnackbar(e.userText())
                tab = DetailTab.CHECKS
            } finally {
                saving = false
            }
        }
    }

    val leave: () -> Unit = {
        if (dirty && !readOnly) EditDrafts.put<Any>(draftKey, loadedText, SkillEdit(mode, text, form)) else EditDrafts.clear(draftKey)
        onBack?.invoke()
    }
    BackHandler(enabled = dirty && onBack != null) { leave() }

    Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
        OutisTopBar(if (isNew) "New skill" else key, onBack = onBack?.let { { leave() } }, accentTitle = isNew) {
            if (!readOnly) {
                OutisIconButton(SkillsIcons.Save, contentDescription = "Save", onClick = { save() },
                    enabled = (dirty || isNew) && !saving && lint?.errors != true)
            }
            if (skill != null && !builtin) {
                OutisIconButton(SkillsIcons.Kebab, contentDescription = "More actions", onClick = { menu = true })
            }
        }
        if (skill != null || dirty) {
            Column(Modifier.padding(horizontal = Space.gutter, vertical = Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                if (skill != null) SkillChips(skill)
                if (restored && dirty) LinkButton("Unsaved changes from last time are back. Discard them", danger = true, onClick = {
                    EditDrafts.clear(draftKey); restored = false; dirty = false; reload++
                })
                if (dirty) {
                    Text(
                        if (lint?.errors == true) "Unsaved. Fix the errors in Checks first." else "Unsaved changes",
                        style = OutisText.meta,
                        color = if (lint?.errors == true) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.muted,
                    )
                }
            }
        }
        val errCount = lint?.findings?.count { it.severity == "error" } ?: 0
        val allCount = lint?.findings?.size ?: 0
        val tabs = DetailTab.entries.filter { !(isNew && it == DetailTab.HISTORY) }
        UnderlineTabs(
            items = tabs.map { t -> TabItem(t.label, count = if (t == DetailTab.CHECKS && allCount > 0) allCount else null) },
            selected = tabs.indexOf(tab).coerceAtLeast(0),
            onSelect = { tab = tabs[it] },
            scrollable = true,
        )
        if (errCount > 0 && tab != DetailTab.CHECKS) {
            Text("$errCount error${if (errCount == 1) "" else "s"} in Checks", Modifier.padding(horizontal = Space.gutter, vertical = Space.xxs),
                style = OutisText.meta, color = MaterialTheme.colorScheme.error)
        }
        when {
            loading -> LoadingState()
            loadError != null -> ErrorState(loadError!!, onRetry = { reload++ })
            else -> Column(Modifier.weight(1f).fillMaxWidth()) {
                when (tab) {
                    DetailTab.EDIT -> {
                        if (isNew) Row(Modifier.padding(horizontal = Space.gutter, vertical = Space.xs)) {
                            GhostButton("From this chat", { fromChat = true }, small = true)
                        }
                        SimilarBanner(model, form, if (isNew) null else key, enabled = mode == EditMode.FORM && !readOnly && !loading,
                            onOpen = { n -> if (dirty) model.toast("Save your changes first") else onCreated(n) },
                            onMerge = { n -> if (!isNew && dirty) model.toast("Save your changes first, then merge") else mergeInto = n })
                        if (!isNew && !readOnly && !dirty && draft == null) dev.outis.app.core.ui.ItemTalkBox(api.outis, "skill", key,
                            Modifier.padding(horizontal = Space.gutter, vertical = Space.xs), onChanged = { reload++ })
                        EditPane(
                        mode = mode,
                        converting = converting,
                        readOnly = readOnly,
                        isNew = isNew,
                        text = text,
                        form = form,
                        onMode = ::switchMode,
                        onText = { text = it; dirty = true },
                        onField = { k, v -> form = form + (k to v); dirty = true },
                    )
                    }
                    DetailTab.CHECKS -> ChecksPane(lint, lintError)
                    DetailTab.PREVIEW -> TextPane("The skill page as the agent reads it (manage_skills view).", lint?.markdown, lintError)
                    DetailTab.INJECTED -> InjectedPane(lint, lintError, onTry = { q -> api.tryQuery(draftBody(), q) })
                    DetailTab.ASSIST -> AssistPane(
                        references = { if (!readOnly) AssistReferences(model, if (isNew) null else key, refs) { refs = it } },
                        readOnly = readOnly,
                        proposal = proposal,
                        turns = turns,
                        onAsk = { instruction, done ->
                            scope.launch {
                                try {
                                    if (mode == EditMode.FORM) {
                                        text = api.lintFields(formToJson(form), lintName).markdown
                                        mode = EditMode.MARKDOWN
                                    }
                                    val base = text
                                    val r = api.assist(base, instruction, turns.toList(), lintName, refs)
                                    proposal = AssistProposal.from(base, r)
                                    turns += AssistTurn(instruction, r.note)
                                    done(true)
                                } catch (e: Exception) {
                                    turns += AssistTurn(instruction, e.userText(), error = true)
                                    done(false)
                                }
                                while (turns.size > 6) turns.removeAt(0)
                            }
                        },
                        onAccept = { id ->
                            proposal?.let { p ->
                                val step = p.accept(id, text)
                                proposal = step.proposal
                                if (step.text != text) { text = step.text; assistedSinceSave = true; dirty = true }
                            }
                        },
                        onReject = { id -> proposal = proposal?.reject(id) },
                        onAcceptAll = {
                            proposal?.let { p ->
                                val step = p.acceptAll(text)
                                proposal = step.proposal
                                if (step.text != text) { text = step.text; assistedSinceSave = true; dirty = true }
                            }
                        },
                        onRejectAll = { proposal = proposal?.rejectAll() },
                    )
                    DetailTab.HISTORY -> HistoryPane(
                        model = model,
                        key = key,
                        builtin = builtin,
                        dirty = dirty,
                        onRestored = { reload++; model.refresh() },
                    )
                }
            }
        }
    }
    if (menu && skill != null) {
        ActionSheet(
            skill.key,
            skillActions(model, skill, onOpen = null, onTest = { testing = true }, onDeleteForever = { confirmDelete = true }, afterTrash = onGone) +
                listOfNotNull(if (!skill.isBinned) dev.outis.app.core.ui.SheetAction("Archive") {
                    if (dirty) model.toast("Save or discard your changes first") else model.archive(skill)
                } else null),
            onDismiss = { menu = false },
        )
    }
    if (fromChat) FromChatSheet(model, onDismiss = { fromChat = false }) { skill ->
        fromChat = false
        form = formFromJson(JsonObject(mapOf("category" to JsonPrimitive("general")) + skill))
        mode = EditMode.FORM
        dirty = true
        model.toast("Draft ready: review it, then Save")
    }
    mergeInto?.let { target ->
        MergeSheet(model, target, current = if (isNew) null else key, draft = if (isNew) formToJson(form) else null,
            onDismiss = { mergeInto = null }) { t -> mergeInto = null; dirty = false; onCreated(t) }
    }
    if (testing && skill != null) SkillTestSheet(model, skill, onDismiss = { testing = false }, onEdit = { testing = false; tab = DetailTab.EDIT })
    if (confirmDelete && skill != null) DeleteForeverDialog(skill, onDismiss = { confirmDelete = false }) {
        confirmDelete = false; model.deleteForever(skill, onGone)
    }
}

/** Form | Markdown (skills/editor.js:224-275). An existing skill keeps its name. */
@Composable
private fun EditPane(
    mode: EditMode,
    converting: Boolean,
    readOnly: Boolean,
    isNew: Boolean,
    text: String,
    form: Map<String, String>,
    onMode: (EditMode) -> Unit,
    onText: (String) -> Unit,
    onField: (String, String) -> Unit,
) {
    var advanced by rememberSaveable { mutableStateOf(false) }
    Column(Modifier.fillMaxSize()) {
        SegmentedTabs(
            items = listOf(TabItem("Form"), TabItem("Markdown")),
            selected = mode.ordinal,
            onSelect = { onMode(EditMode.entries[it]) },
            modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.sm),
        )
        if (readOnly) HintText("Built-in and archived skills are read-only.")
        if (converting) LoadingState()
        else if (mode == EditMode.MARKDOWN) {
            OutisTextField(
                value = text,
                onValueChange = onText,
                readOnly = readOnly,
                singleLine = false,
                label = "Skill page",
                modifier = Modifier.fillMaxSize().padding(horizontal = Space.gutter).padding(bottom = Space.md),
                textStyle = MaterialTheme.typography.bodySmall.copy(fontFamily = FontFamily.Monospace),
            )
        } else {
            LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xxl)) {
                item {
                    OutisCard(Modifier.padding(horizontal = Space.gutter)) {
                        Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                            SKILL_FORM_FIELDS.forEach { (k, label, multi) ->
                                OutisTextField(
                                    value = form[k].orEmpty(),
                                    onValueChange = { onField(k, it) },
                                    label = label,
                                    readOnly = readOnly || (k == "name" && !isNew),
                                    supportingText = if (k == "name" && !isNew) "An existing skill keeps its name." else null,
                                    placeholder = if (k == "when_to_use") "What the user asks, or the situation that calls for this skill" else null,
                                    singleLine = !multi,
                                    minLines = if (multi) (if (k == "procedure") 5 else 2) else 1,
                                    modifier = Modifier.fillMaxWidth(),
                                )
                            }
                        }
                    }
                }
                item { CollapsibleSectionHeader("Advanced", expanded = advanced, onToggle = { advanced = !advanced }) }
                if (advanced) item {
                    OutisCard(Modifier.padding(horizontal = Space.gutter)) {
                        Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                            SKILL_ADVANCED_FIELDS.forEach { (k, label, multi) ->
                                OutisTextField(
                                    value = form[k].orEmpty(),
                                    onValueChange = { onField(k, it) },
                                    label = label,
                                    readOnly = readOnly,
                                    singleLine = !multi,
                                    minLines = if (multi) 3 else 1,
                                    modifier = Modifier.fillMaxWidth(),
                                )
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun Pre(text: String) {
    SelectionContainer {
        Text(
            text,
            Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs)
                .background(MaterialTheme.colorScheme.codeBg, OutisShapes.control).padding(Space.md),
            style = MaterialTheme.typography.bodySmall.copy(fontFamily = FontFamily.Monospace),
        )
    }
}

@Composable
private fun ChecksPane(lint: LintBundle?, error: String?) {
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())) {
        if (error != null) ErrorState(error, null)
        if (lint == null) { if (error == null) LoadingState(); return@Column }
        if (lint.indexLine.isNotBlank()) HintText("Model sees: ${lint.indexLine}")
        if (lint.findings.isEmpty()) {
            EmptyState("No problems found.")
            return@Column
        }
        CardGroup(title = "Checks", count = lint.findings.size) {
            lint.findings.forEachIndexed { i, f ->
                val tone = when (f.severity) {
                    "error" -> BadgeTone.Error
                    "warning", "warn" -> BadgeTone.Warn
                    else -> BadgeTone.Neutral
                }
                ListRow(
                    title = f.message,
                    subtitle = f.field.takeIf { it.isNotBlank() },
                    leading = { Badge(f.severity, tone = tone) },
                    subtitleLines = 1,
                    divider = i < lint.findings.lastIndex,
                )
            }
        }
    }
}

@Composable
private fun TextPane(hint: String, text: String?, error: String?) {
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())) {
        if (error != null) ErrorState(error, null)
        HintText(hint)
        if (text == null) { if (error == null) LoadingState() } else Pre(text)
    }
}

/** In chat view (how-to line, activated block) plus "Try a query" (skills/editor.js:318-326, 935-965). */
@Composable
private fun InjectedPane(lint: LintBundle?, error: String?, onTry: suspend (String) -> TryResult) {
    val scope = rememberCoroutineScope()
    var query by rememberSaveable { mutableStateOf("") }
    var result by remember { mutableStateOf<List<String>?>(null) }
    var trying by remember { mutableStateOf(false) }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())) {
        if (error != null) ErrorState(error, null)
        if (lint == null) { if (error == null) LoadingState() } else {
            HintText("Its line in the skills index:")
            Pre(lint.indexLine)
            HintText("Its how-to line when the request matches its When to use (the body loads only when the agent opens it):")
            Pre(lint.injected)
            HintText("The block a chat gets when the client activates the skill:")
            Pre(lint.activated)
        }
        CardGroup(title = "Try a query") {
            Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                OutisTextField(query, { if (it.length <= 4000) query = it }, placeholder = "A message a user might send", modifier = Modifier.fillMaxWidth())
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
                    GhostButton("Try", {
                        trying = true
                        result = listOf("Checking…")
                        scope.launch {
                            result = try { tryVerdict(onTry(query.trim())) } catch (e: Exception) { listOf(e.userText()) }
                            trying = false
                        }
                    }, icon = SkillsIcons.Play, enabled = query.isNotBlank() && !trying)
                }
                result?.forEachIndexed { i, line ->
                    Text(line, style = if (i == 0) MaterialTheme.typography.bodyMedium else MaterialTheme.typography.bodySmall,
                        color = if (i == 0) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.muted)
                }
            }
        }
        Spacer(Modifier.height(Space.xxl))
    }
}

@Composable
private fun AssistPane(
    references: @Composable () -> Unit = {},
    readOnly: Boolean,
    proposal: AssistProposal?,
    turns: List<AssistTurn>,
    onAsk: (String, (Boolean) -> Unit) -> Unit,
    onAccept: (Int) -> Unit,
    onReject: (Int) -> Unit,
    onAcceptAll: () -> Unit,
    onRejectAll: () -> Unit,
) {
    var instruction by rememberSaveable { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xxl)) {
        item {
            HintText("Say what to change. The model proposes edits to the Markdown; accept or reject each one. Save keeps accepted edits.")
        }
        if (readOnly) {
            item { HintText("Built-in skills are read-only.") }
            return@LazyColumn
        }
        item { references() }
        items(turns) { t ->
            Column(Modifier.padding(horizontal = Space.gutter, vertical = Space.xs)) {
                Text(t.instruction, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.SemiBold)
                if (t.note.isNotBlank()) {
                    Text(t.note, style = MaterialTheme.typography.bodySmall,
                        color = if (t.error) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.muted)
                }
            }
        }
        item {
            Column(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                OutisTextField(
                    value = instruction,
                    onValueChange = { if (it.length <= 2000) instruction = it },
                    modifier = Modifier.fillMaxWidth(),
                    placeholder = "Tighten this, add a pitfall",
                    singleLine = false,
                    maxLines = 4,
                )
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
                    PrimaryButton("Ask", {
                        busy = true
                        onAsk(instruction.trim()) { ok -> busy = false; if (ok) instruction = "" }
                    }, enabled = !busy && instruction.isNotBlank(), loading = busy)
                }
            }
        }
        if (busy) item { HintText("Asking the model…") }
        val p = proposal
        if (p != null && !busy) {
            if (p.hunks.isEmpty()) {
                item { HintText("No changes proposed.") }
            } else {
                item {
                    Row(Modifier.fillMaxWidth().padding(horizontal = Space.gutter), verticalAlignment = Alignment.CenterVertically) {
                        val over = p.bodyChars != null && p.budget != null && p.bodyChars > p.budget
                        if (p.bodyChars != null && p.budget != null) {
                            Text(
                                "Body ${p.bodyChars} / ${p.budget} characters after all changes",
                                Modifier.weight(1f), style = MaterialTheme.typography.bodySmall,
                                color = if (over) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.muted,
                            )
                        } else {
                            Spacer(Modifier.weight(1f))
                        }
                        if (p.openCount > 0) {
                            GhostButton("Reject all", onRejectAll, small = true)
                            Spacer(Modifier.padding(Space.xxs))
                            GhostButton("Accept all", onAcceptAll, small = true)
                        }
                    }
                }
                items(p.hunks, key = { it.id }) { h -> HunkCard(h, p.state(h.id), onAccept, onReject) }
            }
        }
    }
}

@Composable
private fun HunkCard(h: AssistHunk, state: HunkState, onAccept: (Int) -> Unit, onReject: (Int) -> Unit) {
    OutisCard(Modifier.padding(horizontal = Space.gutter, vertical = Space.xs)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(hunkLabel(h), Modifier.weight(1f), style = MaterialTheme.typography.labelMedium)
            when (state) {
                HunkState.OPEN -> {
                    GhostButton("Reject", { onReject(h.id) }, small = true)
                    Spacer(Modifier.padding(Space.xxs))
                    PrimaryButton("Accept", { onAccept(h.id) }, small = true)
                }
                HunkState.ACCEPTED -> Badge("accepted", tone = BadgeTone.Success)
                HunkState.REJECTED -> Badge("rejected", tone = BadgeTone.Neutral)
                HunkState.STALE -> Badge("text changed: ask again", tone = BadgeTone.Error)
            }
        }
        DiffLines(h.old.map { "-" to it } + h.new.map { "+" to it }, dim = state != HunkState.OPEN)
    }
}

@Composable
private fun DiffLines(rows: List<Pair<String, String>>, dim: Boolean = false) {
    Column(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(top = Space.xs)) {
        rows.forEach { (t, s) ->
            val c = when (t) {
                "-" -> MaterialTheme.colorScheme.error
                "+" -> MaterialTheme.colorScheme.success
                "~" -> MaterialTheme.colorScheme.muted
                else -> MaterialTheme.colorScheme.onSurface
            }
            Text(
                "$t $s",
                style = MaterialTheme.typography.bodySmall.copy(fontFamily = FontFamily.Monospace),
                color = if (dim) c.copy(alpha = 0.5f) else c,
                softWrap = false,
            )
        }
    }
}

/** History tab (web skills/editor.js:1334-1417): versions newest first, diff current -> version, Restore with Undo. */
@Composable
private fun HistoryPane(model: SkillsModel, key: String, builtin: Boolean, dirty: Boolean, onRestored: () -> Unit) {
    val api = model.api
    val scope = rememberCoroutineScope()
    var history by remember(key) { mutableStateOf<SkillHistory?>(null) }
    var error by remember(key) { mutableStateOf<String?>(null) }
    var reload by remember(key) { mutableStateOf(0) }
    var open by remember(key) { mutableStateOf<Int?>(null) }
    var detail by remember(key) { mutableStateOf<SkillVersionDetail?>(null) }
    var detailError by remember(key) { mutableStateOf<String?>(null) }

    if (builtin) { HintText("Built-in skills have no history."); return }
    LaunchedEffect(key, reload) {
        try { history = api.history(key); error = null } catch (e: Exception) { error = e.userText() }
    }
    LaunchedEffect(open) {
        val v = open ?: return@LaunchedEffect
        detail = null
        detailError = null
        try { detail = api.version(key, v) } catch (e: Exception) { detailError = e.userText() }
    }

    fun restore(v: Int, undo: Boolean) {
        scope.launch {
            try {
                val res = api.restore(key, v, if (undo) null else history?.ckey)
                onRestored()
                reload++
                open = null
                val note = if (res.fromOutside) " (from outside)" else ""
                val undoV = res.undoV
                if (!undo && undoV != null) {
                    val r = model.snackbar.showSnackbar("Version restored$note", actionLabel = "Undo", duration = SnackbarDuration.Long)
                    if (r == SnackbarResult.ActionPerformed) restore(undoV, undo = true)
                } else {
                    model.snackbar.showSnackbar((if (undo) "Restore undone" else "Version restored") + note)
                }
            } catch (e: Exception) {
                model.snackbar.showSnackbar(e.userText())
            }
        }
    }

    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = Space.xxl)) {
        item {
            HintText("Every change to this skill, newest first. Pick a version to see what Restore would change. A restored text from outside stays from outside unless you had marked exactly that text trusted.")
        }
        if (dirty) item { HintText("You have unsaved changes; Restore replaces them.", color = MaterialTheme.colorScheme.warn) }
        if (error != null) item { ErrorState(error!!, onRetry = { reload++ }) }
        val h = history
        if (h == null && error == null) item { LoadingState() }
        if (h != null && h.versions.isEmpty()) item { EmptyState("No earlier versions yet.") }
        if (h != null && h.versions.isNotEmpty()) {
            item {
                CardGroup(title = "Versions", count = h.versions.size) {
                    h.versions.forEachIndexed { i, v ->
                        val chips = buildList {
                            if (v.current) add("current")
                            if (v.userTrusted) add("trusted by you") else if (v.outside) add("from outside")
                            if (v.op == "approve" && !v.reason.isNullOrBlank()) add(v.reason)
                        }
                        ListRow(
                            title = historyWhen(v.ts) + " · " + historyLine(v),
                            subtitle = chips.joinToString(" · ").ifBlank { null },
                            selected = open == v.v,
                            divider = i < h.versions.lastIndex || open == v.v,
                            onClick = { open = if (open == v.v) null else v.v },
                        )
                        if (open == v.v) {
                            Column(Modifier.fillMaxWidth().padding(Space.md)) {
                                val d = detail
                                when {
                                    detailError != null -> ErrorState(detailError!!, onRetry = { val o = open; open = null; open = o })
                                    d == null -> LoadingState()
                                    else -> {
                                        Row(verticalAlignment = Alignment.CenterVertically) {
                                            Text(
                                                if (d.current) "This is the current text." else "Restore changes the current text like this:",
                                                Modifier.weight(1f), style = MaterialTheme.typography.labelMedium,
                                            )
                                            if (!d.current) GhostButton("Restore", { restore(d.v, undo = false) }, small = true)
                                        }
                                        if (d.diff.isEmpty()) Text("(no text changes)", style = OutisText.meta, color = MaterialTheme.colorScheme.muted)
                                        else DiffLines(d.diff.map { (if (it.t == "~") "~" else it.t) to (if (it.t == "~") "…" else it.s) })
                                    }
                                }
                            }
                            if (i < h.versions.lastIndex) dev.outis.app.core.ui.components.OutisDivider()
                        }
                    }
                }
            }
        }
    }
}

private fun historyWhen(ts: String): String = dev.outis.app.core.ui.DateText.isoDateTime(ts)

/** Editor state kept by [EditDrafts] when leaving with unsaved edits. */
private data class SkillEdit(val mode: EditMode, val text: String, val form: Map<String, String>)
