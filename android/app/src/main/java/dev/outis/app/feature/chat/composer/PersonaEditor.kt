package dev.outis.app.feature.chat.composer

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.runAction
import dev.outis.app.core.network.json
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontFamily
import dev.outis.app.AppContainer
import dev.outis.app.core.network.ApiException
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PillVariant
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.SwitchRow
import dev.outis.app.core.ui.muted
import io.ktor.client.statement.bodyAsText
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.put

/** One persona as the editor sees it (`GET /api/personas` rows: src/agent/personas/registry.py `editable`). */
data class EditablePersona(
    val id: String,
    val name: String,
    val icon: String,
    val description: String,
    val intro: String,
    val instructions: String,
    val avoid: String,
    val tidyLens: String,
    val reviewLens: String,
    val greeting: String,
    val operatingPrompt: String,
    val mode: String,
    val lookout: String,
    val planDefault: Boolean,
    val planLocked: Boolean,
    val categories: List<String>,
    val skills: List<String>,
    val builtin: Boolean,
    val overridden: Boolean,
    val user: Boolean,
    val hidden: Boolean,
    /** Shipped lens updated since a built-in's edit: field -> (merged, shipped). */
    val lensUpdates: Map<String, Pair<String, String>>,
    val workingStyle: String = "",
    val useWhen: String = "",
    val useWhenExamples: List<String> = emptyList(),
    val handBack: String = "",
)

data class PersonaCatalog(
    val personas: List<EditablePersona>,
    val canEdit: Boolean,
    val icons: List<String>,
    val categories: List<Pair<String, String>>,
)

/** The form's values (the `PersonaEditRequest` body, src/chat/routes/presets.py:26-47). */
data class PersonaForm(
    val name: String = "",
    val icon: String = "user",
    val description: String = "",
    val intro: String = "",
    val instructions: String = "",
    val avoid: String = "",
    val tidyLens: String = "",
    val reviewLens: String = "",
    val greeting: String = "",
    val operatingPrompt: String = "inherit",
    val mode: String = "agent",
    val lookout: String = "default",
    val planDefault: Boolean = false,
    val categories: Set<String> = emptySet(),
    val skills: String = "",
    /** Habits added to the prompt without changing who it is (registry `working_style`). */
    val workingStyle: String = "",
    /** When Outis should switch a chat to it; example requests one per line; when it hands back. */
    val useWhen: String = "",
    val useWhenExamples: String = "",
    val handBack: String = "",
) {
    /** agent/personaEditor.js `_payload`. */
    fun body(): JsonObject = buildJsonObject {
        put("name", name.trim()); put("icon", icon); put("description", description.trim()); put("intro", intro.trim())
        put("instructions", instructions); put("avoid", avoid.trim()); put("tidy_lens", tidyLens.trim()); put("review_lens", reviewLens.trim())
        put("greeting", greeting.trim()); put("operating_prompt", operatingPrompt); put("mode", mode); put("lookout", lookout)
        put("plan_default", planDefault)
        put("preferred_categories", JsonArray(categories.map(::JsonPrimitive)))
        put("skills", JsonArray(skills.split(',').map { it.trim() }.filter { it.isNotEmpty() }.distinct().take(6).map(::JsonPrimitive)))
        put("working_style", workingStyle.trim()); put("use_when", useWhen.trim()); put("hand_back", handBack.trim())
        put("use_when_examples", JsonArray(useWhenExamples.lines().map { it.trim() }.filter { it.isNotEmpty() }.map(::JsonPrimitive)))
    }

    companion object {
        fun of(p: EditablePersona?): PersonaForm = if (p == null) PersonaForm() else PersonaForm(
            p.name, p.icon.ifBlank { "user" }, p.description, p.intro, p.instructions, p.avoid, p.tidyLens, p.reviewLens, p.greeting,
            p.operatingPrompt.ifBlank { "inherit" }, if (p.mode == "chat") "chat" else "agent", p.lookout.ifBlank { "default" },
            p.planDefault || p.planLocked, p.categories.toSet(), p.skills.joinToString(", "),
            p.workingStyle, p.useWhen, p.useWhenExamples.joinToString("\n"), p.handBack,
        )
    }
}

/** The persona editor's calls (src/chat/routes/presets.py:93-272; web static/js/agent/personaEditor.js). */
class PersonaEditorApi(private val api: OutisApi) {
    private fun enc(s: String) = java.net.URLEncoder.encode(s, "UTF-8").replace("+", "%20")

    suspend fun load(): PersonaCatalog {
        val o = api.get("/api/personas").json()
        fun strs(e: JsonElement?) = e.arr().mapNotNull { (it as? JsonPrimitive)?.contentOrNull }
        val list = o["personas"].arr().mapNotNull { it.obj() }.mapNotNull { p ->
            val id = p.str("id") ?: return@mapNotNull null
            EditablePersona(
                id, p.str("name") ?: id, p.str("icon") ?: "user", p.str("description").orEmpty(), p.str("intro").orEmpty(),
                p.str("instructions").orEmpty(), p.str("avoid").orEmpty(), p.str("tidy_lens").orEmpty(), p.str("review_lens").orEmpty(),
                p.str("greeting").orEmpty(), p.str("operating_prompt") ?: "inherit", p.str("mode") ?: "agent", p.str("lookout") ?: "default",
                p.bool("plan_default"), p.bool("plan_locked"), strs(p["preferred_categories"]), strs(p["skills"]),
                p.bool("builtin"), p.bool("overridden"), p.bool("user"), p.bool("hidden"),
                p["lens_updates"].obj()?.mapNotNull { (k, v) -> v.obj()?.let { u -> k to (u.str("merged").orEmpty() to u.str("shipped").orEmpty()) } }?.toMap().orEmpty(),
                p.str("working_style").orEmpty(), p.str("use_when").orEmpty(), strs(p["use_when_examples"]), p.str("hand_back").orEmpty(),
            )
        }
        return PersonaCatalog(list, o.bool("can_edit"), strs(o["icons"]).ifEmpty { dev.outis.app.core.network.AppSpecs.current.personaIcons.ifEmpty { listOf("user") } },
            o["categories"].arr().mapNotNull { it.obj() }.mapNotNull { c -> c.str("id")?.let { it to (c.str("label") ?: it) } })
    }

    /** "New from questions": a blank persona to tune (agent/personaEditor.js `_tune(true)`); its id. */
    suspend fun createBlank(): String? = save(null, PersonaForm(name = "New persona"))

    /** `POST /api/personas` (new) or `PUT /api/personas/{id}` → `{persona}`; its id. */
    suspend fun save(id: String?, form: PersonaForm): String? {
        val out = if (id == null) api.postJson("/api/personas", form.body()).json() else api.putJson("/api/personas/${enc(id)}", form.body()).json()
        return out["persona"].obj()?.str("id") ?: id
    }

    suspend fun reset(id: String) { api.postJson("/api/personas/${enc(id)}/reset") }
    /** → whether the persona still exists after the undo. */
    suspend fun undo(id: String): Boolean = api.postJson("/api/personas/${enc(id)}/undo").json()["persona"] is JsonObject
    suspend fun remove(id: String) { api.delete("/api/personas/${enc(id)}") }
    suspend fun restore(id: String) { api.postJson("/api/personas/${enc(id)}/restore") }
    suspend fun historyCount(id: String): Int = api.get("/api/personas/${enc(id)}/history").json()["history"].arr().size

    /** `POST /api/agent/system-prompt/preview {context:"chat", persona}` → lines for the preview (403 = not admin). */
    suspend fun preview(form: PersonaForm): List<String> {
        val o = api.postJson("/api/agent/system-prompt/preview", buildJsonObject { put("context", "chat"); put("persona", form.body()) }).json()
        val parts = o["parts"].arr().mapNotNull { it.obj() }
        val head = buildString {
            append("~${o.str("total_tokens") ?: "?"} tokens in ${parts.size} parts")
            append(if (o.bool("persona_active")) " · persona replaces the identity lines" else " · base identity")
            if (o.str("operating_prompt") == "off") append(" · agent manual off")
            if (o["enabled"] is JsonPrimitive && !o.bool("enabled")) append(" · agent manual is off in Settings")
            o.str("variant")?.let { append(" · $it manual") }
            o.str("variant_note")?.let { append(" ($it)") }
        }
        return listOf(head, "") + parts.map { "${it.str("title").orEmpty()}  ~${(it["tokens"] as? JsonPrimitive)?.intOrNull ?: 0}" } + listOf("") +
            (o.str("assembled")?.ifBlank { null } ?: "(Empty.)").lines()
    }
}

private val MANUAL = listOf("inherit" to "As in Settings (default)", "compact" to "Compact", "off" to "Off")

/** The lookout choices (agent/personaEditor.js `_lookoutOptions`; the server takes default, off or a review every 1 to 5 messages). */
private val LOOKOUT = listOf("default" to "Use the Lookout setting", "off" to "Off for this persona") +
    (1..5).map { it.toString() to if (it == 1) "Every message" else "Every $it messages" }

/**
 * The persona editor (static/js/agent/personaEditor.js, the web's Settings > Personas): pick a persona or New persona; Name,
 * Icon, Description, Intro line, Mode, Tone and instructions, Avoid, Tidy / Review lens (with Merge / Use shipped when a
 * built-in's shipped lens changed), Greeting; Agent behaviour (Lookout, Agent manual, Start with Plan on, Tools it
 * reaches for first, Usual skills); Save, Undo last change, Reset to default, Preview prompt, Hide / Delete, Restore.
 * Editing is admin-only (`can_edit`); anyone can hide or restore a built-in. [startId] null = the first persona, "" = new.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun PersonaEditorSheet(container: AppContainer, startId: String?, onDismiss: () -> Unit, onChanged: () -> Unit = {},
                       onTryIt: ((String) -> Unit)? = null) {
    val api = remember { PersonaEditorApi(container.api) }
    val scope = rememberCoroutineScope()
    var cat by remember { mutableStateOf<PersonaCatalog?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var selected by remember { mutableStateOf(startId?.removePrefix("persona:")) }
    var form by remember { mutableStateOf(PersonaForm()) }
    var status by remember { mutableStateOf<String?>(null) }
    var statusUndo by remember { mutableStateOf<String?>(null) }
    var canUndo by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var preview by remember { mutableStateOf<List<String>?>(null) }
    var confirmDelete by remember { mutableStateOf<EditablePersona?>(null) }
    var reload by remember { mutableIntStateOf(0) }
    var behaviour by remember { mutableStateOf(false) }
    var tuning by remember { mutableStateOf<String?>(null) }
    val hiddenWizards by dev.outis.app.feature.wizards.Wizards.hidden.collectAsState()

    LaunchedEffect(reload) {
        try {
            val c = api.load()
            cat = c
            error = null
            if (selected == null) selected = c.personas.firstOrNull()?.id ?: ""
            if (selected != "" && c.personas.none { it.id == selected }) selected = c.personas.firstOrNull()?.id ?: ""
            form = PersonaForm.of(c.personas.firstOrNull { it.id == selected })
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            error = e.userText("Could not load personas")
        }
    }
    LaunchedEffect(selected, cat) {
        canUndo = false
        val id = selected?.takeIf { it.isNotEmpty() } ?: return@LaunchedEffect
        if (cat?.canEdit == true) canUndo = attempt { api.historyCount(id) > 0 }.getOrDefault(false)
    }
    fun show(id: String) { if (tuning != id) tuning = null; selected = id; form = PersonaForm.of(cat?.personas?.firstOrNull { it.id == id }); status = null; statusUndo = null; preview = null }
    fun act(undoId: String? = null, block: suspend () -> String?) {
        busy = true
        scope.runAction({ status = it }, always = { busy = false }) {
            status = block(); statusUndo = undoId
            onChanged()
        }
    }
    suspend fun refresh(id: String) {
        val c = api.load()
        cat = c
        selected = if (c.personas.any { it.id == id }) id else c.personas.firstOrNull()?.id ?: ""
        form = PersonaForm.of(c.personas.firstOrNull { it.id == selected })
    }

    OutisSheet(onDismiss = onDismiss, title = "Personas", icon = ComposerIcons.Persona, closeButton = true) {
        val c = cat
        when {
            error != null -> Column(Modifier.padding(Space.gutter)) {
                Text(error!!, color = MaterialTheme.colorScheme.error)
                LinkButton("Retry", onClick = { reload++ })
            }
            c == null -> LoadingState()
            else -> {
                val p = c.personas.firstOrNull { it.id == selected }
                val edit = c.canEdit
                PillRow(contentPadding = PaddingValues(horizontal = Space.gutter, vertical = Space.sm)) {
                    c.personas.forEach { x ->
                        val tag = listOfNotNull(if (x.builtin) (if (x.overridden) "edited" else null) else "yours", "hidden".takeIf { x.hidden })
                        Pill(x.name + if (tag.isNotEmpty()) " (${tag.joinToString(", ")})" else "", selected = x.id == selected, onClick = { show(x.id) })
                    }
                    if (edit) Pill("New persona", variant = PillVariant.Add, selected = selected == "", onClick = { show("") })
                    if (edit && "persona" !in hiddenWizards) Pill("New (guided)", variant = PillVariant.Add, onClick = { dev.outis.app.feature.wizards.Wizards.open("persona") })
                    if (edit && p != null) Pill("Tune with questions", variant = PillVariant.Add, selected = tuning == p.id, onClick = { tuning = p.id })
                    if (edit) Pill("New from questions", variant = PillVariant.Add, onClick = {
                        act { val nid = api.createBlank() ?: return@act null; refresh(nid); tuning = nid; "New persona: answer the questions to shape it. Delete removes it again." }
                    })
                }
                tuning?.takeIf { it == selected }?.let { tid ->
                    androidx.compose.runtime.key(tid) {
                        dev.outis.app.core.ui.ItemTalkBox(container.api, "persona", tid, Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm),
                            onChanged = { scope.launch { attempt { refresh(tid) }; onChanged() } }, interview = true,
                            onTryIt = onTryIt?.let { cb -> { cb(tid) } })
                    }
                }
                val flags = listOfNotNull(
                    p?.takeIf { it.builtin }?.let { if (it.overridden) "Built-in, edited" else "Built-in" },
                    "Your persona".takeIf { p?.user == true },
                    "always plans first".takeIf { p?.planLocked == true },
                    "hidden from your picker".takeIf { p?.hidden == true },
                    "only an admin can edit personas".takeIf { !edit },
                )
                if (flags.isNotEmpty()) Text(flags.joinToString(" · "), Modifier.padding(horizontal = Space.gutter, vertical = Space.xs),
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                if (!edit && selected == "") Text("Only an admin can add personas.", Modifier.padding(Space.gutter), color = MaterialTheme.colorScheme.muted)
                Column(Modifier.padding(horizontal = Space.gutter, vertical = Space.sm), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                    OutisTextField(form.name, { form = form.copy(name = it.take(personaCap("name", 60))) }, label = "Name", enabled = edit)
                    Text("Icon", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.muted)
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                        c.icons.forEach { ic -> Pill(ic.replaceFirstChar { it.uppercase() }, icon = dev.outis.app.core.ui.OutisIcons.byName(ic), selected = form.icon == ic, enabled = edit, onClick = { form = form.copy(icon = ic) }) }
                    }
                    OutisTextField(form.description, { form = form.copy(description = it.take(200)) }, label = "Description", supportingText = "Shown in the persona picker.", enabled = edit)
                    OutisTextField(form.intro, { form = form.copy(intro = it.take(personaCap("intro", 500))) }, label = "Intro line", enabled = edit,
                        placeholder = if (p?.id == "generalist") "Empty: the base identity (introduces itself as Outis)" else "e.g. You are Outis, working as the user's gardener.")
                    Text("Mode", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.muted)
                    Row(horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                        Pill("Agent (can use tools)", selected = form.mode == "agent", enabled = edit, onClick = { form = form.copy(mode = "agent") })
                        Pill("Chat (talks only)", selected = form.mode == "chat", enabled = edit, onClick = { form = form.copy(mode = "chat") })
                    }
                    OutisTextField(form.instructions, { form = form.copy(instructions = it.take(personaCap("instructions", 6000))) }, label = "Tone and instructions", singleLine = false, minLines = 4, enabled = edit)
                    LensField("Working style", "Habits it keeps, one per line; added to the prompt without changing who it is",
                        form.workingStyle, edit, p?.lensUpdates?.get("working_style")?.takeIf { edit }, onValue = { form = form.copy(workingStyle = it.take(personaCap("working_style", 1200))) }) { v ->
                        val id = p?.id ?: return@LensField
                        form = form.copy(workingStyle = v)
                        val f = form
                        act { api.save(id, f); refresh(id); "Working style updated from the shipped one. Undo last change brings yours back." }
                    }
                    OutisTextField(form.avoid, { form = form.copy(avoid = it.take(personaCap("avoid", 500))) }, label = "Avoid", supportingText = "Things it should never do or say", singleLine = false, minLines = 2, enabled = edit)
                    LensField("Tidy lens", "How it looks at a Tidy: what it looks for, the changes it may propose, what it never does; empty = not a Tidy perspective",
                        form.tidyLens, edit, p?.lensUpdates?.get("tidy_lens")?.takeIf { edit }, onValue = { form = form.copy(tidyLens = it.take(personaCap("tidy_lens", 600))) }) { v ->
                        val id = p?.id ?: return@LensField
                        form = form.copy(tidyLens = v)
                        val f = form
                        act { api.save(id, f); refresh(id); "Tidy lens updated from the shipped one. Undo last change brings yours back." }
                    }
                    LensField("Review lens", "How it looks at a Lookout system review: what it looks for, what it may propose, what it never does; empty = not a review lens",
                        form.reviewLens, edit, p?.lensUpdates?.get("review_lens")?.takeIf { edit }, onValue = { form = form.copy(reviewLens = it.take(personaCap("review_lens", 600))) }) { v ->
                        val id = p?.id ?: return@LensField
                        form = form.copy(reviewLens = v)
                        val f = form
                        act { api.save(id, f); refresh(id); "Review lens updated from the shipped one. Undo last change brings yours back." }
                    }
                    OutisTextField(form.greeting, { form = form.copy(greeting = it.take(personaCap("greeting", 300))) }, label = "Greeting", supportingText = "How it opens a new chat; optional.", enabled = edit)
                    OutisTextField(form.useWhen, { form = form.copy(useWhen = it.take(personaCap("use_when", 400))) }, label = "Switch to it when", supportingText = "Outis reads this when persona switching is on", singleLine = false, minLines = 2, enabled = edit)
                    OutisTextField(form.useWhenExamples, { form = form.copy(useWhenExamples = it.take(personaCap("use_when_examples", 4) * (personaCap("use_when_example_chars", 120) + 1))) }, label = "Example requests", supportingText = "One per line", singleLine = false, minLines = 2, enabled = edit)
                    OutisTextField(form.handBack, { form = form.copy(handBack = it.take(personaCap("hand_back", 300))) }, label = "Hand back when", enabled = edit)
                }
                SectionHeader("Agent behaviour", action = { LinkButton(if (behaviour) "Hide" else "Show", onClick = { behaviour = !behaviour }) })
                if (behaviour) {
                    Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                        Text("Lookout", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.muted)
                        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                            LOOKOUT.forEach { (v, l) -> Pill(l, selected = form.lookout == v, enabled = edit, onClick = { form = form.copy(lookout = v) }) }
                        }
                        Text("Agent manual: how it works with tools in agent chats", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.muted)
                        Row(horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                            MANUAL.forEach { (v, l) -> Pill(l, selected = form.operatingPrompt == v, enabled = edit, onClick = { form = form.copy(operatingPrompt = v) }) }
                        }
                    }
                    CardGroup(null) {
                        SwitchRow("Start with Plan on", checked = form.planDefault, onCheckedChange = { form = form.copy(planDefault = it) }, enabled = edit && p?.planLocked != true)
                    }
                    Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                        Text("Tools it reaches for first", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.muted)
                        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                            c.categories.forEach { (id, label) ->
                                Pill(label, variant = PillVariant.Toggle, selected = id in form.categories, enabled = edit,
                                    onClick = { form = form.copy(categories = if (id in form.categories) form.categories - id else form.categories + id) })
                            }
                        }
                        OutisTextField(form.skills, { form = form.copy(skills = it.take(500)) }, label = "Usual skills (up to 6)", placeholder = "comma-separated names", enabled = edit)
                    }
                }
                status?.let { msg ->
                    Row(Modifier.padding(horizontal = Space.gutter, vertical = Space.xs)) {
                        Text(msg, style = MaterialTheme.typography.bodySmall, modifier = Modifier.weight(1f))
                        statusUndo?.let { id -> LinkButton("Undo", onClick = { act { api.undo(id); refresh(id); "${form.name.ifBlank { "It" }} is back." } }) }
                    }
                }
                Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(Space.gutter), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    if (edit) PrimaryButton("Save", small = true, loading = busy, enabled = !busy, onClick = {
                        if (form.name.isBlank()) { status = "A persona needs a name."; return@PrimaryButton }
                        val f = form
                        val id = selected?.takeIf { it.isNotEmpty() }
                        act { val nid = api.save(id, f); refresh(nid ?: id ?: ""); "Saved." }
                    })
                    if (edit && p != null && canUndo) GhostButton("Undo last change", small = true, onClick = {
                        act { val still = api.undo(p.id); refresh(if (still) p.id else "generalist"); if (still) "Last change undone." else "Last change undone (that persona was new, so it is gone)." }
                    })
                    if (edit && p != null && p.builtin && p.overridden) GhostButton("Reset to default", small = true, onClick = {
                        act { api.reset(p.id); refresh(p.id); "${p.name} is back to its default. Undo last change brings your edit back." }
                    })
                    if (edit) GhostButton("Preview prompt", small = true, onClick = {
                        val f = form
                        scope.launch {
                            preview = listOf("Loading…")
                            preview = try { api.preview(f) } catch (e: CancellationException) { throw e } catch (e: Exception) {
                                listOf(if ((e as? ApiException)?.status == 403) "Only an admin can preview the full prompt." else "Could not load the preview: ${e.userText()}")
                            }
                        }
                    })
                    if (p != null && p.builtin && p.hidden) GhostButton("Restore", small = true, onClick = { act { api.restore(p.id); refresh(p.id); "${p.name} is back in your picker." } })
                    if (p != null && p.id != "generalist" && !(p.builtin && p.hidden) && (p.builtin || edit)) {
                        DangerButton(if (p.builtin) "Hide" else "Delete", small = true, onClick = {
                            if (p.builtin) act { api.remove(p.id); refresh(p.id); "${p.name} is hidden from your picker. Restore brings it back." }
                            else confirmDelete = p
                        })
                    }
                }
                preview?.let { lines ->
                    OutisCard(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm), title = "Full system prompt", headerAction = { LinkButton("Close", onClick = { preview = null }) }) {
                        SelectionContainer { Text(lines.joinToString("\n"), fontFamily = FontFamily.Monospace, style = MaterialTheme.typography.bodySmall) }
                    }
                }
            }
        }
    }
    confirmDelete?.let { p ->
        OutisDialog(
            onDismiss = { confirmDelete = null },
            title = "Personas",
            text = { Text("Delete the persona \"${p.name}\"? Undo in this editor can bring it back.") },
            confirmButton = {
                LinkButton("Delete", danger = true, onClick = {
                    confirmDelete = null
                    act(undoId = p.id) { api.remove(p.id); refresh("generalist"); "Deleted ${p.name}." }
                })
            },
            dismissButton = { LinkButton("Cancel", onClick = { confirmDelete = null }) },
        )
    }
}

/** A lens box; a built-in whose shipped lens changed since the edit offers Merge / Use shipped (save at once). */
@Composable
private fun LensField(label: String, help: String, value: String, edit: Boolean, update: Pair<String, String>?, onValue: (String) -> Unit, onApply: (String) -> Unit) {
    OutisTextField(value, onValue, label = label, supportingText = help, singleLine = false, minLines = 2, enabled = edit)
    if (update != null) {
        Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            Text("Shipped ${label.lowercase()} updated since your edit — review.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, modifier = Modifier.weight(1f))
            LinkButton("Merge", onClick = { onApply(update.first) })
            LinkButton("Use shipped", onClick = { onApply(update.second) })
        }
    }
}

/** A persona field limit from the app spec (`personas.caps`, src/constants.py PERSONA_*_MAX). */
internal fun personaCap(key: String, fallback: Int): Int = dev.outis.app.core.network.AppSpecs.current.personaCaps[key] ?: fallback
