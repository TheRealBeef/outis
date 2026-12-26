package dev.outis.app.feature.entities

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.LoadingState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.CardHeader
import androidx.compose.ui.unit.dp
import androidx.compose.foundation.layout.PaddingValues
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.memory.OutsideContentLine
import dev.outis.app.feature.research.ActionSheet
import dev.outis.app.feature.research.ChoicePicker
import dev.outis.app.feature.shell.FeatureContext

/** The selected entity: contact card (tap to dial / mail), facts, relations, links; Edit opens a form. */
@Composable
internal fun EntityDetailPane(
    vm: EntitiesViewModel,
    ctx: FeatureContext,
    state: EntitiesState,
    snack: SnackbarHostState?,
    onBack: () -> Unit,
    onMerge: (Entity) -> Unit,
    onExportVcard: (Entity) -> Unit,
    onMap: ((Entity) -> Unit)? = null,
) {
    val e = state.detail
    var menu by remember { mutableStateOf(false) }
    var edit by remember { mutableStateOf(false) }
    var relate by remember { mutableStateOf(false) }
    dev.outis.app.core.platform.events.OnLive("entities", keys = { listOf(state.selectedId) }, busy = { edit || relate }) { vm.loadDetail() }
    Scaffold(
        topBar = {
            OutisTopBar(e?.name ?: "Entity", onBack = onBack) {
                if (e != null) {
                    OutisIconButton(EntityIcons.Edit, contentDescription = "Edit", onClick = { edit = true })
                    OutisIconButton(EntityIcons.More, contentDescription = "More actions", onClick = { menu = true })
                }
            }
        },
        snackbarHost = { if (snack != null) OutisSnackbarHost(snack) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        Column(Modifier.fillMaxSize().padding(pad)) {
            when {
                e == null && state.detailError != null -> ErrorState(state.detailError, { vm.loadDetail() })
                e == null -> LoadingState()
                else -> EntityBody(
                    e = e,
                    vm = vm,
                    ctx = ctx,
                    untrusted = state.trust.isUntrusted(EntitiesViewModel.STORE, e.id),
                    onAddRelation = { relate = true },
                    history = state.history,
                )
            }
        }
    }
    if (e != null && menu) {
        ActionSheet(
            title = e.name,
            actions = entityActions(e, vm, ctx, onMerge = { onMerge(e) }, onExportVcard = { onExportVcard(e) }, onMap = onMap?.let { m -> { m(e) } }).filterNot { it.label == "Open" },
            onDismiss = { menu = false },
        )
    }
    if (e != null && edit) EntityEditSheet(e, onDismiss = { edit = false }, onSave = { after -> edit = false; vm.save(e, after) })
    if (e != null && relate) {
        val types = vm.state.collectAsState().value.relationTypes
        var type by remember { mutableStateOf(types.firstOrNull() ?: "related_to") }
        var since by remember { mutableStateOf("") }
        var until by remember { mutableStateOf("") }
        EntityPickerSheet(
            vm,
            title = "Add a relation",
            exclude = setOf(e.id),
            onDismiss = { relate = false },
            extra = {
                ChoicePicker("Relation", types.map { it to relationLabel(it) }, type, { type = it }, Modifier.fillMaxWidth())
                RelationDateFields(since, until, { since = it }, { until = it })
            },
            onPick = { other ->
                relate = false
                vm.relate(e, other, type, since.takeIf { EntityHistory.validDate(it) }.orEmpty(), until.takeIf { EntityHistory.validDate(it) }.orEmpty())
            },
        )
    }
}

@Composable
private fun EntityBody(e: Entity, vm: EntitiesViewModel, ctx: FeatureContext, untrusted: Boolean, onAddRelation: () -> Unit,
                       history: List<EntityHistoryEvent>? = null) {
    val context = LocalContext.current
    val uri = androidx.compose.ui.platform.LocalUriHandler.current
    var newFact by rememberSaveable(e.id) { mutableStateOf("") }
    var editingFact by rememberSaveable(e.id) { mutableStateOf<Int?>(null) }
    var editFactText by rememberSaveable(e.id) { mutableStateOf("") }
    val prov = e.provenance
    var ask by remember(e.id) { mutableStateOf<SourceAsk?>(null) }
    var datesFor by remember(e.id) { mutableStateOf<EntityRelation?>(null) }
    val onAsk: (SourceAsk) -> Unit = { ask = it }
    val onConfirm: (String, String?) -> Unit = { k, v -> vm.confirm(e, k, v) }
    val onReject: (String, String?) -> Unit = { k, v -> vm.reject(e, k, v) }
    fun fieldSource(key: String, multi: Boolean, v: String) = if (multi) prov.value(key, v) else prov.field(key)
    fun askField(label: String, key: String, multi: Boolean, v: String): () -> Unit = {
        fieldSource(key, multi, v)?.let { ask = SourceAsk(label, it, EntityHistory.fieldKey(key), v.takeIf { multi }) }
    }
    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(vertical = Space.sm),
        verticalArrangement = Arrangement.spacedBy(Space.sm),
    ) {
        val gutter = Modifier.padding(horizontal = Space.gutter)
        if (e.isArchived) Banner("Archived: the assistant no longer uses it.", gutter, tone = BannerTone.Warn, actionLabel = "Restore", onAction = { vm.restore(e) })
        if (untrusted) OutsideContentLine(onReview = { ctx.openFeature("trust", "${EntitiesViewModel.STORE}:${e.id}") }, onMarkTrusted = { vm.markTrusted(e) }, gutter)
        e.mergeSuggestions.forEach { m ->
            MergeSuggestionRow(m, e.id, gutter, onMerge = { vm.mergePair(m, e.id) }, onNotSame = { vm.notSame(m) })
        }

        val src = entitySourceLabel(e.origin)
        val hasBody = src.isNotEmpty() || e.summary.isNotBlank() || e.aliases.isNotEmpty() || e.contextWords.isNotEmpty() || e.notes.isNotBlank() ||
            EntityKind.fields(e.kind).any { e.values(it).isNotEmpty() } || prov.field("name") != null || prov.field("kind") != null
        if (!hasBody) OutisCard(gutter, contentPadding = PaddingValues(0.dp)) { CardHeader(EntityKind.one(e.kind), icon = kindIcon(e.kind)) }
        else OutisCard(gutter, title = EntityKind.one(e.kind), icon = kindIcon(e.kind)) {
            if (src.isNotEmpty()) Text(src, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.muted)
            if (prov.field("name") != null) ProvField("Name", "name", listOf(e.name), false, ", ", prov, onAsk, onConfirm, onReject)
            if (prov.field("kind") != null) ProvField("Kind", "kind", listOf(EntityKind.one(e.kind)), false, ", ", prov, onAsk, onConfirm, onReject)
            if (e.summary.isNotBlank()) {
                Spacer(Modifier.height(Space.xs))
                val p = prov.field("summary")
                if (p == null) Text(e.summary, style = MaterialTheme.typography.bodyMedium)
                else SourcedValue(e.summary, p, askField("Summary", "summary", false, e.summary),
                    { onConfirm(EntityHistory.fieldKey("summary"), null) }, { onReject(EntityHistory.fieldKey("summary"), null) })
            }
            EntityKind.fields(e.kind).forEach { f ->
                val vals = e.values(f)
                when (f.type) {
                    "email", "phone", "url" -> vals.forEach { v ->
                        val icon = when (f.type) { "email" -> EntityIcons.Mail; "phone" -> EntityIcons.Phone; else -> OutisIcons.ExternalLink }
                        val p = fieldSource(f.key, f.multi, v)
                        val vk = v.takeIf { f.multi }
                        ContactRow(icon, v, p, askField(f.label, f.key, f.multi, v),
                            { onConfirm(EntityHistory.fieldKey(f.key), vk) }, { onReject(EntityHistory.fieldKey(f.key), vk) }) {
                            when (f.type) {
                                "email" -> ContactIntents.launch(context, ContactIntents.email(v))
                                "phone" -> ContactIntents.launch(context, ContactIntents.dial(v))
                                else -> attempt { uri.openUri(webUrl(v)) }
                            }
                        }
                    }
                    else -> if (vals.isNotEmpty()) ProvField(f.label, f.key, vals, f.multi, if (f.multi) "\n" else ", ", prov, onAsk, onConfirm, onReject)
                }
            }
            if (e.aliases.isNotEmpty()) ProvField("Also known as", "aliases", e.aliases, true, ", ", prov, onAsk, onConfirm, onReject)
            if (e.contextWords.isNotEmpty()) ProvField("Context words", "context_words", e.contextWords, true, ", ", prov, onAsk, onConfirm, onReject)
            if (e.notes.isNotBlank()) Field("Notes", e.notes)
        }

        dev.outis.app.core.ui.ItemTalkBox(ctx.container.api, "entity", e.id, gutter, onChanged = { vm.loadDetail() })

        CardGroup("Facts", count = e.facts.size.takeIf { it > 0 }) {
            val facts = e.facts
            if (facts.isEmpty()) Hint("No facts yet.")
            facts.forEachIndexed { i, f ->
                if (editingFact == i) {
                    Row(Modifier.padding(Space.md), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                        OutisTextField(editFactText, { editFactText = it }, Modifier.weight(1f), placeholder = "Fact")
                        GhostButton("Save", enabled = editFactText.isNotBlank() && editFactText.trim() != f.text, small = true,
                            onClick = { vm.editFact(e, i, f, editFactText); editingFact = null })
                        GhostButton("Cancel", small = true, onClick = { editingFact = null })
                    }
                } else ListRow(
                    title = f.text,
                    subtitle = listOfNotNull(factSourceLabel(f.source), f.asOf?.let { "as of $it" }).joinToString(" · ").ifBlank { null },
                    divider = true,
                    trailing = {
                        Row {
                            OutisIconButton(OutisIcons.Edit, contentDescription = "Edit fact", onClick = { editFactText = f.text; editingFact = i })
                            OutisIconButton(OutisIcons.Cross, contentDescription = "Remove fact", onClick = { vm.removeFact(e, i, f) })
                        }
                    },
                )
            }
            Row(Modifier.padding(Space.md), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                OutisTextField(newFact, { newFact = it }, Modifier.weight(1f), placeholder = "Add a fact")
                GhostButton("Add", enabled = newFact.isNotBlank(), small = true, onClick = { vm.addFact(e, newFact); newFact = "" })
            }
        }

        if (!e.isArchived) EntityMetersCard(ctx.container.api, e.id)

        CardGroup("Relations", count = e.relations.size.takeIf { it > 0 }, action = {
            GhostButton("Add a relation", onClick = onAddRelation, small = true)
        }) {
            if (e.relations.isEmpty()) Hint("No relations yet.")
            e.relations.forEachIndexed { i, r ->
                val p = prov.relation(r.id)
                val unconfirmed = p != null && !p.confirmed
                ListRow(
                    title = EntityHistory.relationLine(r),
                    modifier = if (r.current) Modifier else Modifier.alpha(ENDED_ALPHA),
                    subtitle = listOfNotNull(r.note.ifBlank { null }, "(unconfirmed)".takeIf { unconfirmed }).joinToString(" · ").ifBlank { null },
                    icon = kindIcon(r.otherKind.orEmpty()),
                    divider = i < e.relations.lastIndex && !unconfirmed,
                    trailing = {
                        SourceChip(p) { p?.let { ask = SourceAsk(EntityHistory.relationLine(r), it, EntityHistory.relationKey(r.id)) } }
                        OutisIconButton(OutisIcons.CalendarRange, contentDescription = "Set dates", onClick = { datesFor = r })
                        OutisIconButton(OutisIcons.Cross, contentDescription = "Remove relation", onClick = { vm.unrelate(r) })
                    },
                    onClick = { vm.select(r.otherId) },
                )
                if (unconfirmed) Row(Modifier.padding(horizontal = Space.md)) {
                    UnconfirmedActions({ onConfirm(EntityHistory.relationKey(r.id), null) }, { onReject(EntityHistory.relationKey(r.id), null) })
                }
            }
        }

        SharedDetailsCard(e.shared) { vm.select(it) }

        CardGroup("Linked items", count = e.links.size.takeIf { it > 0 }) {
            if (e.links.isEmpty()) Hint("Not linked to anything yet. Link it from a task or wiki page.")
            e.links.forEachIndexed { i, l ->
                val open = linkOpener(l, ctx)
                ListRow(
                    title = l.title.ifBlank { l.targetId },
                    subtitle = l.typeLabel,
                    divider = i < e.links.lastIndex,
                    chevron = open != null,
                    trailing = { OutisIconButton(OutisIcons.Cross, contentDescription = "Remove link", onClick = { vm.unlink(l) }) },
                    onClick = open,
                )
            }
        }

        dev.outis.app.feature.timeline.TimelineCard(ctx, "entity", e.id)
        HistoryCard(history, ctx) { vm.select(it) }
        Spacer(Modifier.height(Space.lg))
    }
    ask?.let { a ->
        SourceSheet(a, ctx, onConfirm = { onConfirm(a.key, a.value) }, onReject = { onReject(a.key, a.value) }, onDismiss = { ask = null })
    }
    datesFor?.let { r -> RelationDatesDialog(r, onDismiss = { datesFor = null }, onSave = { s, u -> vm.setRelationDates(r, s, u) }) }
}

private const val ENDED_ALPHA = 0.6f

/** A field: as before when it has no source; else one line per value with its chip. */
@Composable
private fun ProvField(
    label: String, key: String, vals: List<String>, multi: Boolean, joiner: String, prov: EntityProvenanceMap,
    onAsk: (SourceAsk) -> Unit, onConfirm: (String, String?) -> Unit, onReject: (String, String?) -> Unit,
) {
    val sourced = if (multi) prov.hasValues(key) else prov.field(key) != null
    if (!sourced) { Field(label, vals.joinToString(joiner)); return }
    val fk = EntityHistory.fieldKey(key)
    Column(Modifier.padding(top = Space.sm), verticalArrangement = Arrangement.spacedBy(Space.xxs)) {
        Text(label, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.muted)
        (if (multi) vals else listOf(vals.joinToString(joiner))).forEach { v ->
            val p = if (multi) prov.value(key, v) else prov.field(key)
            val vk = v.takeIf { multi }
            SourcedValue(v, p, { p?.let { onAsk(SourceAsk(label, it, fk, vk)) } }, { onConfirm(fk, vk) }, { onReject(fk, vk) })
        }
    }
}

/** A stored website without a scheme opens as https. */
internal fun webUrl(u: String): String = if (Regex("^[a-zA-Z][a-zA-Z0-9+.-]*:").containsMatchIn(u)) u else "https://$u"

/** Where an app link opens natively (web OPENABLE_LINKS, entities/index.js:53). */
private fun linkOpener(l: EntityLink, ctx: FeatureContext): (() -> Unit)? = when (l.targetType) {
    "chat" -> { { ctx.openChat(l.targetId) } }
    "task" -> { { ctx.openFeature("tasks", l.targetId) } }
    "note" -> { { ctx.openFeature("notes", l.targetId) } }
    "document" -> { { ctx.openFeature("library", l.targetId) } }
    "memory" -> { { ctx.openFeature("memory", l.targetId) } }
    "project" -> { { ctx.openFeature("projects", "${l.targetId}/overview") } }
    else -> null
}

/** Fact source chip text (entities/index.js FACT_SOURCE_LABELS, 385-392); "user" shows nothing. */
fun factSourceLabel(source: String?): String? {
    val s = source.orEmpty().trim()
    if (s.isEmpty() || s == "user") return null
    val head = s.substringBefore(':')
    return when (head) {
        "agent", "extracted" -> "assistant"
        "contacts" -> "contacts"
        "import" -> "import"
        "system" -> "system"
        "memory" -> "memory"
        else -> head
    }
}

@Composable
private fun ContactRow(
    icon: ImageVector, text: String, p: EntitySource? = null, onSource: () -> Unit = {},
    onConfirm: () -> Unit = {}, onReject: () -> Unit = {}, onClick: () -> Unit,
) {
    val unconfirmed = p != null && !p.confirmed
    ListRow(title = text, icon = icon, onClick = onClick, modifier = Modifier.padding(top = Space.xs),
        subtitle = "(unconfirmed)".takeIf { unconfirmed },
        trailing = if (p != null) ({ SourceChip(p, onSource) }) else null)
    if (unconfirmed) UnconfirmedActions(onConfirm, onReject)
}

@Composable
private fun Field(label: String, value: String) {
    Column(Modifier.padding(top = Space.sm)) {
        Text(label, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.muted)
        Text(value, style = MaterialTheme.typography.bodyMedium)
    }
}

@Composable
private fun Hint(text: String) {
    Text(text, Modifier.padding(Space.md), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
}

/** Edit form: the web detail fields; per-kind fields from [EntityKind.fields]. List fields are one per line. */
@Composable
private fun EntityEditSheet(e: Entity, onDismiss: () -> Unit, onSave: (Entity) -> Unit) {
    var name by rememberSaveable { mutableStateOf(e.name) }
    var kind by rememberSaveable { mutableStateOf(e.kind) }
    var aliases by rememberSaveable { mutableStateOf(e.aliases.joinToString("\n")) }
    var summary by rememberSaveable { mutableStateOf(e.summary) }
    var context by rememberSaveable { mutableStateOf(e.contextWords.joinToString("\n")) }
    var notes by rememberSaveable { mutableStateOf(e.notes) }
    val allFields = remember { (EntityKind.entries + EntityKind.LEGACY).flatMap { it.fields }.distinctBy { it.key } }
    val texts = remember { androidx.compose.runtime.mutableStateMapOf<String, String>().apply {
        allFields.forEach { f -> put(f.key, e.values(f).joinToString("\n")) }
    } }
    OutisSheet(
        onDismiss = onDismiss,
        title = "Edit",
        actions = {
            PrimaryButton("Save", enabled = name.isNotBlank(), small = true, onClick = {
                var out = e.copy(name = name.trim(), kind = kind, aliases = linesToList(aliases), summary = summary.trim(),
                    contextWords = linesToList(context), notes = notes.trim())
                EntityKind.fields(kind).forEach { f ->
                    val t = texts[f.key].orEmpty()
                    out = when (f.key) {
                        "emails" -> out.copy(emails = linesToList(t))
                        "phones" -> out.copy(phones = linesToList(t))
                        "title" -> out.copy(title = t.trim())
                        "org" -> out.copy(org = t.trim())
                        "address" -> out.copy(address = t.trim())
                        "birthday" -> out.copy(birthday = t.trim())
                        else -> out.copy(fields = withField(out.fields, f, t))
                    }
                }
                onSave(out)
            })
        },
    ) {
        Column(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm), verticalArrangement = Arrangement.spacedBy(Space.md)) {
            Input("Name", name) { name = it }
            ChoicePicker("Kind", EntityKind.choices(e.kind).map { it.id to it.one }, kind, { kind = it })
            Input("Also known as (one per line)", aliases, multi = true) { aliases = it }
            Input("Summary", summary, multi = true, hint = "Who or what this is, in a sentence") { summary = it }
            Input("Context words (one per line)", context, multi = true, hint = "Words that tell this one apart, e.g. car, garage") { context = it }
            EntityKind.fields(kind).forEach { f ->
                val label = f.label + when {
                    f.multi -> " (one per line)"
                    f.type == "date" -> " (YYYY-MM-DD)"
                    else -> ""
                }
                Input(label, texts[f.key].orEmpty(), multi = f.multi) { texts[f.key] = it }
            }
            Input("Notes", notes, multi = true) { notes = it }
        }
    }
}

@Composable
private fun Input(label: String, value: String, multi: Boolean = false, hint: String? = null, onChange: (String) -> Unit) {
    OutisTextField(
        value = value,
        onValueChange = onChange,
        modifier = Modifier.fillMaxWidth(),
        label = label,
        placeholder = hint,
        singleLine = !multi,
        minLines = if (multi) 2 else 1,
    )
}
