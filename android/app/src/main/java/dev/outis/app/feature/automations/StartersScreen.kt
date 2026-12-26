package dev.outis.app.feature.automations

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.components.rememberLoad
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import dev.outis.app.AppContainer
import dev.outis.app.core.platform.ComposerPrefill
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Badge
import dev.outis.app.core.ui.components.BadgeTone
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillVariant
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.core.ui.muted
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull

/** Where the gallery stands (web starterGallery.js showCategories / showStarters / showDetails / showDescribe). */
private sealed interface GalleryStep {
    data object Categories : GalleryStep
    data class Starters(val cat: StarterCategory) : GalleryStep
    data class Details(val cat: StarterCategory, val starter: Starter) : GalleryStep
    data object Describe : GalleryStep
}

/**
 * The starter gallery ("From a template" / "With the assistant", web automations/index.js:653-656 `_startNew`,
 * settings/wizards/starterGallery.js `mountStarterGallery`, wizardRunner.js:416-436): pick a category, a starter,
 * answer its questions, then "Continue with assistant" (the automation wizard chat) or "Open in the
 * form". "Describe it yourself" goes straight to the wizard chat.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun StartersScreen(api: AutomationsApi, container: AppContainer, describe: Boolean, nav: AutoNav) {
    val scope = rememberCoroutineScope()
    val snackbar = remember { SnackbarHostState() }
    var families by remember { mutableStateOf<List<ToolFamily>>(emptyList()) }
    var step by remember { mutableStateOf<GalleryStep>(if (describe) GalleryStep.Describe else GalleryStep.Categories) }
    var busy by remember { mutableStateOf(false) }

    val load = rememberLoad(errorText = { "The starters could not be loaded. " + it.userText() }) {
        api.starters().also { families = attempt { api.families() }.getOrDefault(emptyList()) }
    }
    val catalogue = load.data
    val error = load.error?.takeIf { !load.loading }

    /** The automation wizard in a new chat, as the web's startChatWizard (chatWizard.js:120-145). */
    fun handOff(text: String, starter: Starter?, answers: Map<String, JsonElement>?) {
        if (busy) return
        busy = true
        scope.launch {
            try {
                val def = container.api.defaultChat()
                val created = container.api.createSession("New automation", def)
                api.startWizard(created.id, starter?.id, answers?.let { JsonObject(it) })
                dev.outis.app.feature.wizards.ChatKickoff.post(created.id, text.ifBlank { WIZARD_KICKOFF })
                nav.pop()
                nav.openChat(created.id)
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                snackbar.showSnackbar("Could not start the wizard. " + e.userText())
            } finally {
                busy = false
            }
        }
    }

    fun back() {
        when (val s = step) {
            is GalleryStep.Details -> step = GalleryStep.Starters(s.cat)
            is GalleryStep.Starters -> step = GalleryStep.Categories
            GalleryStep.Describe -> if (describe) nav.pop() else step = GalleryStep.Categories
            GalleryStep.Categories -> nav.pop()
        }
    }
    BackHandler { back() }

    val title = when (val s = step) {
        GalleryStep.Categories -> "New automation"
        is GalleryStep.Starters -> s.cat.title
        is GalleryStep.Details -> s.starter.title
        GalleryStep.Describe -> "Describe it yourself"
    }
    Scaffold(
        topBar = { OutisTopBar(title, onBack = { back() }) },
        snackbarHost = { OutisSnackbarHost(snackbar) },
    ) { pad ->
        val cat = catalogue
        when {
            step == GalleryStep.Describe -> DescribeForm(Modifier.padding(pad), busy, onTemplates = { step = GalleryStep.Categories }) { text -> handOff(text, null, null) }
            error != null -> ErrorState(error, onRetry = { load.reload() }, modifier = Modifier.padding(pad))
            cat == null -> LoadingState(Modifier.padding(pad))
            else -> when (val s = step) {
                GalleryStep.Categories -> androidx.compose.foundation.lazy.LazyColumn(Modifier.fillMaxSize().padding(pad)) {
                    item { SectionHeader("What should it help with?") }
                    cardItems(cat.categories, key = { it.id }) { c ->
                        val list = cat.starters.filter { it.category == c.id }
                        val blocked = list.count { StarterLogic.needs(it, families).isNotEmpty() }
                        val count = if (blocked > 0) "${list.size}, ${if (blocked == list.size) "all" else blocked.toString()} need setup" else "${list.size}"
                        ListRow(c.title, subtitle = "${c.description} ($count)", chevron = true, divider = true, onClick = { step = GalleryStep.Starters(c) })
                    }
                    item { SectionHeader("Or") }
                    cardItems(listOf(Unit), key = { "describe" }) {
                        ListRow("Describe it yourself", subtitle = "Say what it should do; the assistant asks the rest.", chevron = true, onClick = { step = GalleryStep.Describe })
                    }
                }
                is GalleryStep.Starters -> androidx.compose.foundation.lazy.LazyColumn(Modifier.fillMaxSize().padding(pad)) {
                    val list = cat.starters.filter { it.category == s.cat.id }
                    item { SectionHeader(s.cat.title, count = list.size) }
                    cardItems(list, key = { it.id }) { st ->
                        val needs = StarterLogic.needs(st, families)
                        ListRow(
                            st.title,
                            subtitle = st.description,
                            subtitleLines = 3,
                            chevron = true,
                            divider = true,
                            trailing = if (needs.isEmpty()) null else ({ Badge("Needs " + needs.joinToString(", ") { it.label }, tone = BadgeTone.Warn) }),
                            onClick = { step = GalleryStep.Details(s.cat, st) },
                        )
                    }
                }
                is GalleryStep.Details -> StarterDetails(
                    s.starter, StarterLogic.needs(s.starter, families), busy, Modifier.padding(pad),
                    onAssistant = { answers -> handOff(StarterLogic.kickoff(s.starter, answers), s.starter, answers) },
                    onForm = { answers ->
                        nav.replace(AutoScreen.Form(null, StarterLogic.draft(StarterLogic.resolve(s.starter, answers), s.starter.title)))
                    },
                    onSetup = { nav.openFeature("settings", it) },
                )
                GalleryStep.Describe -> Unit
            }
        }
    }
}

/** The chat kickoff with no text (static/js/settings/wizards/chatWizard.js:17). */
internal const val WIZARD_KICKOFF = "I want to set up a new automation. Walk me through it."

@Composable
private fun DescribeForm(modifier: Modifier, busy: Boolean, onTemplates: () -> Unit, onSend: (String) -> Unit) {
    var text by remember { mutableStateOf("") }
    Column(modifier.fillMaxSize().imePadding().verticalScroll(rememberScrollState()).padding(Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.md)) {
        OutisTextField(
            text, { text = it }, Modifier.fillMaxWidth(),
            label = "What should the automation do?",
            placeholder = "e.g. every morning tell me the weather and my first meeting",
            singleLine = false, minLines = 3,
        )
        Text(
            "The assistant asks the rest in a new chat and saves it; its card has Open, Edit and Undo.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.muted,
        )
        PrimaryButton("Continue with assistant", onClick = { onSend(text.trim()) }, enabled = !busy, loading = busy)
        GhostButton("Templates", onClick = onTemplates)
    }
}

private fun answerText(v: JsonElement?): String = when (v) {
    null, JsonNull -> ""
    is JsonPrimitive -> v.contentOrNull.orEmpty()
    else -> v.toString()
}

private fun answerList(v: JsonElement?): List<String> = (v as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull } ?: emptyList()

/** A starter's questions (the web's ask form, static/js/agent/askUserForm.js) and the two finish buttons. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun StarterDetails(
    starter: Starter,
    needs: List<ToolFamily>,
    busy: Boolean,
    modifier: Modifier,
    onAssistant: (Map<String, JsonElement>) -> Unit,
    onForm: (Map<String, JsonElement>) -> Unit,
    onSetup: (String) -> Unit,
) {
    val answers = remember(starter.id) {
        mutableStateMapOf<String, JsonElement>().apply { starter.questions.forEach { q -> put(q.id, StarterLogic.defaultAnswer(q)) } }
    }
    Column(
        modifier.fillMaxSize().imePadding().verticalScroll(rememberScrollState()).padding(Space.gutter),
        verticalArrangement = Arrangement.spacedBy(Space.md),
    ) {
        Text(starter.description, style = MaterialTheme.typography.bodyMedium)
        if (needs.isNotEmpty()) {
            val reason = (needs.first().reason?.takeIf { it.isNotBlank() } ?: "not connected").trimEnd('.')
            val f = needs.first()
            val tab = if (f.id.startsWith("email")) "email" else if (f.group == "builtin") "agent" else "integrations"
            Banner(
                "Needs ${needs.joinToString(", ") { it.label }}: $reason. Its runs fail until that is set up.",
                tone = BannerTone.Warn,
                actionLabel = "Set it up",
                onAction = { onSetup(tab) },
            )
        }
        if (starter.questions.isEmpty()) {
            Text("Nothing else to ask: everything has a sensible default.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        }
        starter.questions.forEach { q ->
            Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                when (q.kind) {
                    "single" -> {
                        Text(q.question, style = MaterialTheme.typography.labelLarge)
                        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                            q.options.forEach { o ->
                                Pill(o.label, selected = answerText(answers[q.id]) == o.label, onClick = { answers[q.id] = JsonPrimitive(o.label) })
                            }
                        }
                    }
                    "multi" -> {
                        Text(q.question, style = MaterialTheme.typography.labelLarge)
                        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                            val picked = answerList(answers[q.id])
                            q.options.forEach { o ->
                                val on = o.label in picked
                                Pill(o.label, selected = on, variant = PillVariant.Toggle, onClick = {
                                    val next = if (on) picked - o.label else q.options.map { it.label }.filter { it in picked || it == o.label }
                                    answers[q.id] = JsonArray(next.map(::JsonPrimitive))
                                })
                            }
                        }
                    }
                    "number" -> OutisTextField(
                        answerText(answers[q.id]),
                        { t -> answers[q.id] = t.trim().toLongOrNull()?.let(::JsonPrimitive) ?: JsonPrimitive(t) },
                        Modifier.fillMaxWidth(),
                        label = q.question,
                        supportingText = listOfNotNull(
                            q.unit,
                            if (q.min != null && q.max != null) "${q.min.toLong()}-${q.max.toLong()}" else null,
                        ).joinToString(", ").ifEmpty { null },
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                    )
                    else -> OutisTextField(
                        answerText(answers[q.id]),
                        { answers[q.id] = JsonPrimitive(it) },
                        Modifier.fillMaxWidth(),
                        label = q.question + if (!q.required) " (optional)" else "",
                        placeholder = q.placeholder ?: when (q.kind) {
                            "schedule" -> "daily 07:30, every mon 09:00"
                            "datetime" -> "YYYY-MM-DD HH:MM"
                            else -> null
                        },
                    )
                }
            }
        }
        PrimaryButton("Continue with assistant", onClick = { onAssistant(answers.toMap()) }, enabled = !busy, loading = busy, modifier = Modifier.fillMaxWidth())
        GhostButton("Open in the form", onClick = { onForm(answers.toMap()) }, enabled = !busy, modifier = Modifier.fillMaxWidth())
    }
}
