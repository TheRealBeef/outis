package dev.outis.app.feature.research

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.components.OutisTopBar
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.RadioRow
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SegmentedTabs
import dev.outis.app.core.ui.components.TabItem
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.shell.FeatureContext
import kotlinx.coroutines.launch
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/**
 * "New (guided)": the research_project wizard (resources/wizards/defs/research_project.json) as three steps,
 * Question / Report / Review, answered without the model. Finishes like the web's finisher
 * (static/js/settings/wizards/finishers.js:324-339): `POST /api/research/projects {question, title?, spec:{format, depth, sources}}`.
 * Output and depth default to Settings > Research & Web (`default_setting`).
 */
@Composable
internal fun ResearchWizard(ctx: FeatureContext, rapi: ResearchApi, onBack: () -> Unit, onStarted: (String) -> Unit) {
    val tapi = remember { TopicApi(ctx.container.api) }
    val scope = rememberCoroutineScope()
    val snackbar = remember { SnackbarHostState() }
    var step by rememberSaveable { mutableIntStateOf(0) }
    var question by rememberSaveable { mutableStateOf("") }
    var title by rememberSaveable { mutableStateOf("") }
    var format by rememberSaveable { mutableStateOf("") }
    var depth by rememberSaveable { mutableStateOf("") }
    var style by rememberSaveable { mutableStateOf("") }
    var length by rememberSaveable { mutableStateOf("") }
    var styles by remember { mutableStateOf<List<Choice>>(emptyList()) }
    var sources by rememberSaveable { mutableStateOf("Web") }
    var formats by remember { mutableStateOf<List<Choice>>(emptyList()) }
    var depths by remember { mutableStateOf<List<Choice>>(emptyList()) }
    var starting by remember { mutableStateOf(false) }

    LaunchedEffect(Unit) {
        val keys = listOf("research_default_format", "research_default_depth", "research_default_style")
        val specs = attempt { tapi.settingChoices(keys) }.getOrDefault(emptyMap())
        val values = attempt { rapi.settingValues(keys) }.getOrDefault(emptyMap())
        formats = specs["research_default_format"]?.first.orEmpty()
        depths = specs["research_default_depth"]?.first.orEmpty()
        styles = specs["research_default_style"]?.first.orEmpty()
        if (style.isBlank()) style = values["research_default_style"] ?: specs["research_default_style"]?.second.orEmpty()
        if (format.isBlank()) format = values["research_default_format"] ?: specs["research_default_format"]?.second.orEmpty()
        if (depth.isBlank()) depth = values["research_default_depth"] ?: specs["research_default_depth"]?.second.orEmpty()
    }
    val depthHints = mapOf("quick" to "A few sources, minutes.", "outline" to "Covers the main points.", "full" to "Thorough; takes longest.")
    val sourceHints = mapOf("Library" to "Your documents only.")

    Scaffold(
        topBar = { OutisTopBar("New research", onBack = onBack) },
        snackbarHost = { OutisSnackbarHost(snackbar) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        Column(Modifier.fillMaxSize().padding(pad).verticalScroll(rememberScrollState()).padding(vertical = Space.md), verticalArrangement = Arrangement.spacedBy(Space.md)) {
            Text("A research run: your question, what should come out and how deep it goes. It starts as soon as you finish.",
                Modifier.padding(horizontal = Space.gutter), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            SegmentedTabs(listOf(TabItem("Question"), TabItem("Report"), TabItem("Review")), step, { if (it < step || question.isNotBlank()) step = it },
                Modifier.padding(horizontal = Space.gutter))
            when (step) {
                0 -> Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.md)) {
                    OutisTextField(question, { question = it }, Modifier.fillMaxWidth(), label = "What do you want to find out?", singleLine = false, minLines = 3)
                    OutisTextField(title, { title = it }, Modifier.fillMaxWidth(), label = "Short title", supportingText = "Optional")
                }
                1 -> {
                    Column(Modifier.padding(horizontal = Space.gutter)) {
                        ChoicePicker("What should come out?", formats.map { it.value to it.label }.ifEmpty { listOf("" to "Default") }, format, { format = it })
                    }
                    Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.md)) {
                        ChoicePicker("How should it be written?", styles.map { it.value to it.label }.ifEmpty { listOf("" to "Default") }, style, { style = it },
                            enabled = format.isBlank() || format in SpecForm.STYLE_FORMATS)
                        ChoicePicker("How long?", WIZARD_LENGTHS, length, { length = it })
                    }
                    CardGroup("How deep?") {
                        depths.forEachIndexed { i, c ->
                            RadioRow(c.label, depth == c.value, { depth = c.value }, subtitle = depthHints[c.value], divider = i < depths.lastIndex)
                        }
                    }
                    CardGroup("Sources") {
                        listOf("Web", "Library", "Both").forEachIndexed { i, s ->
                            RadioRow(s, sources == s, { sources = s }, subtitle = sourceHints[s], divider = i < 2)
                        }
                    }
                }
                else -> CardGroup("Research") {
                    val rows = listOf(
                        "Question" to question, "Title" to title,
                        "Output" to (formats.firstOrNull { it.value == format }?.label ?: format),
                        "Style" to (styles.firstOrNull { it.value == style }?.label ?: style),
                        "Length" to (WIZARD_LENGTHS.firstOrNull { it.first == length }?.second ?: length),
                        "Depth" to (depths.firstOrNull { it.value == depth }?.label ?: depth), "Sources" to sources,
                    )
                    rows.forEachIndexed { i, (k, v) -> ListRow(k, subtitle = v.ifBlank { "—" }, subtitleLines = 6, divider = i < rows.lastIndex) }
                }
            }
            Row(Modifier.padding(horizontal = Space.gutter), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                if (step > 0) GhostButton("Back", onClick = { step-- })
                if (step < 2) PrimaryButton("Next", enabled = question.isNotBlank(), onClick = { step++ })
                else PrimaryButton("Start research", loading = starting, enabled = !starting && question.isNotBlank(), onClick = {
                    starting = true
                    scope.launch {
                        try {
                            val spec = buildJsonObject {
                                if (format.isNotBlank()) put("format", format)
                                if (depth.isNotBlank()) put("depth", depth)
                                if (style.isNotBlank()) put("style", style)
                                if (length.isNotBlank()) put("length", length)
                                put("sources", sources.lowercase())
                            }
                            val id = rapi.createProject(NewResearch(question, spec = spec), title = title.trim().ifBlank { null })
                            if (id != null) onStarted(id)
                        } catch (e: Exception) { snackbar.showSnackbar("Research did not start: ${e.userText()}") }
                        starting = false
                    }
                })
            }
        }
    }
}

/** research_project.json "length" options ("" = the Settings default). */
internal val WIZARD_LENGTHS = listOf("" to "Default", "short" to "Short", "medium" to "Medium", "long" to "Long", "auto" to "Let the agent decide")
