package dev.outis.app.feature.research

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.CheckRow
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisDivider
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.SwitchRow
import dev.outis.app.core.ui.muted
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonArray
import kotlinx.serialization.json.putJsonObject

/** The Output spec block of the New form (static/js/research/projectForm.js `mountSpecForm` / `readSpec` /
 * `applySpec`). Blank Settings-backed fields are not sent, so the server's Settings defaults apply. */
data class SpecForm(
    val preset: String = "",
    val format: String = "",
    /** "" (Settings default), a style or "auto". */
    val style: String = "",
    /** auto (table + chart when figures compare) | off. */
    val charts: String = "auto",
    /** "" (for the format), short, medium, long, auto or "words". */
    val length: String = "",
    val words: String = "1500",
    val citationStyle: String = "",
    val depth: String = "",
    val audience: String = "",
    val tone: String = "",
    val language: String = "",
    /** web | library | both (projectForm.js SOURCE_MODES). */
    val sources: String = "web",
    val questions: String = "",
    val followupQuestions: String = "",
    val sections: String = "",
    val personalEnabled: Boolean = true,
    val personalTouched: Boolean = false,
    val personalParts: Set<String> = PERSONAL_PARTS.map { it.first }.toSet(),
    val excluded: Set<String> = setOf("ai_slop"),
    val weights: Map<String, Int> = emptyMap(),
    val minScore: String = "30",
) {
    companion object {
        /** Floor of a "words:<n>" length; no maximum (server RESEARCH_LENGTH_WORDS_MIN). */
        const val WORDS_MIN = 150
        val LENGTHS = listOf("short" to "Short", "medium" to "Medium", "long" to "Long", "auto" to "Let the agent decide", "words" to "Words…")
        val CHARTS = listOf("auto" to "When figures compare", "off" to "Off")
        /** Formats a style shapes (RESEARCH_STYLE_FORMATS; auto may pick one). */
        val STYLE_FORMATS = setOf("full_report", "brief", "auto")
        val SOURCE_MODES = listOf("web" to "Web", "library" to "My library", "both" to "Web + library")
        val PERSONAL_PARTS = listOf("memory" to "Memories", "entities" to "People & things", "preferences" to "Preferences")
        /** spec field -> settings key (specDefaults.js SPEC_SETTING_KEYS). */
        val SETTING_KEYS = linkedMapOf(
            "format" to "research_default_format", "style" to "research_default_style", "length" to "research_default_length",
            "depth" to "research_default_depth", "citation_style" to "research_citation_style",
            "questions" to "research_questions", "followup_questions" to "research_followup_questions",
        )

        /** projectForm.js `applySpec`: a stored spec (preset, project) into the form; missing fields back to defaults. */
        fun from(spec: JsonObject?, presetName: String = ""): SpecForm {
            fun s(k: String) = (spec?.get(k) as? JsonPrimitive)?.contentOrNull.orEmpty()
            val len = s("length")
            val pc = spec?.get("personal_context")
            val pcObj = pc as? JsonObject
            val sp = spec?.get("source_policy") as? JsonObject
            val parts = (pcObj?.get("parts") as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }?.toSet()
            return SpecForm(
                preset = presetName.ifBlank { s("preset") },
                format = s("format"),
                style = s("style"),
                charts = if (s("charts") == "off") "off" else "auto",
                length = if (len.startsWith("words:")) "words" else len,
                words = if (len.startsWith("words:")) len.removePrefix("words:") else "1500",
                citationStyle = s("citation_style"), depth = s("depth"),
                audience = s("audience"), tone = s("tone"), language = s("language").takeIf { it != "auto" }.orEmpty(),
                sources = s("sources").ifBlank { "web" },
                questions = s("questions"), followupQuestions = s("followup_questions"),
                sections = (spec?.get("sections") as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }?.joinToString("\n").orEmpty(),
                personalTouched = pc != null && pc !is kotlinx.serialization.json.JsonNull,
                personalEnabled = when (pc) { is JsonPrimitive -> pc.booleanOrNull != false; is JsonObject -> (pcObj?.get("enabled") as? JsonPrimitive)?.booleanOrNull != false; else -> true },
                personalParts = parts ?: PERSONAL_PARTS.map { it.first }.toSet(),
                excluded = (sp?.get("exclude") as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }?.toSet() ?: setOf("ai_slop"),
                weights = (sp?.get("weights") as? JsonObject)?.mapNotNull { (k, v) -> (v as? JsonPrimitive)?.contentOrNull?.toDoubleOrNull()?.toInt()?.let { k to it } }?.toMap().orEmpty(),
                minScore = (sp?.get("min_score") as? JsonPrimitive)?.contentOrNull ?: "30",
            )
        }
    }

    /** projectForm.js `readSpec`: the spec as a ResearchSpec.from_args input. */
    fun toJson(includePreset: Boolean = true): JsonObject = buildJsonObject {
        put("audience", audience.trim())
        put("tone", tone.trim())
        put("language", language.trim().ifBlank { "auto" })
        putJsonArray("sections") { sections.split('\n').map { it.trim() }.filter { it.isNotEmpty() }.forEach { add(JsonPrimitive(it)) } }
        putJsonObject("source_policy") {
            putJsonArray("exclude") { SOURCE_CLASS_LABELS.keys.filter { it in excluded }.forEach { add(JsonPrimitive(it)) } }
            put("min_score", (minScore.trim().toIntOrNull() ?: 0).coerceIn(0, 100))
            putJsonObject("weights") {
                weights.forEach { (k, v) -> if (SOURCE_CLASS_WEIGHTS[k] != v) put(k, v.coerceIn(0, 100)) }
            }
        }
        put("sources", sources)
        if (charts == "off") put("charts", "off")
        mapOf("format" to format, "style" to style, "citation_style" to citationStyle, "depth" to depth, "questions" to questions, "followup_questions" to followupQuestions)
            .forEach { (k, v) -> if (v.isNotBlank()) put(k, v) }
        lengthValue()?.let { put("length", it) }
        if (personalTouched || personalParts.size != PERSONAL_PARTS.size) {
            putJsonObject("personal_context") {
                put("enabled", personalEnabled)
                putJsonArray("parts") { PERSONAL_PARTS.map { it.first }.filter { it in personalParts }.forEach { add(JsonPrimitive(it)) } }
            }
        }
        if (includePreset && preset.isNotBlank()) put("preset", preset)
    }

    fun lengthValue(): String? = when {
        length == "words" -> "words:" + (words.trim().toIntOrNull() ?: 1500).coerceAtLeast(WORDS_MIN)
        length.isNotBlank() -> length
        else -> null
    }

    /** The collapsed summary line (projectForm.js `_syncSummary`): format · length · citations. */
    fun summary(defaults: Map<String, String?>, labels: Map<String, List<Choice>>): String {
        val fmt = format.ifBlank { defaults["format"].orEmpty() }
        val len = lengthValue() ?: defaults["length"]?.takeIf { it.isNotBlank() } ?: FORMAT_DEFAULT_LENGTH[fmt].orEmpty()
        val lenText = when { len == "auto" -> "agent picks length"; len.startsWith("words:") -> len.removePrefix("words:") + " words"; else -> len }
        val st = if (fmt in STYLE_FORMATS) style.ifBlank { defaults["style"].orEmpty() } else ""
        val cite = citationStyle.ifBlank { defaults["citation_style"].orEmpty() }
        val citeLabel = labels["citation_style"]?.firstOrNull { it.value == cite }?.label ?: cite
        return listOf(FORMAT_LABELS[fmt] ?: fmt, STYLE_LABELS[st] ?: st, lenText, citeLabel).filter { it.isNotBlank() }.joinToString(" · ")
    }
}

/** FORMAT_DEFAULT_LENGTH (src/research/spec.py; projectForm.js). */
val FORMAT_DEFAULT_LENGTH = mapOf(
    "full_report" to "long", "classic" to "long", "literature_review" to "long", "brief" to "short", "decision_memo" to "short", "comparison_table" to "medium",
    "checklist" to "medium", "faq" to "medium", "digest" to "short", "slide_outline" to "medium", "auto" to "auto",
)

/** Settings-backed choice lists and their values (specDefaults.js `researchDefaults`). */
data class SpecDefaults(val choices: Map<String, List<Choice>> = emptyMap(), val values: Map<String, String?> = emptyMap()) {
    /** specDefaults.js `defaultLabel`: "Default (Full report)". */
    fun label(field: String): String {
        val v = values[field] ?: return "Default"
        return "Default (" + (choices[field]?.firstOrNull { it.value == v }?.label ?: v) + ")"
    }
}

/** The Output fields (projectForm.js `mountSpecForm`), expanded inside the New tab's Output card. */
@Composable
internal fun SpecFields(form: SpecForm, defaults: SpecDefaults, onChange: (SpecForm) -> Unit) {
    fun opts(field: String) = listOf("" to defaults.label(field)) + defaults.choices[field].orEmpty().map { it.value to it.label }
    Column(verticalArrangement = Arrangement.spacedBy(Space.md)) {
        Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            ChoicePicker("Format", opts("format"), form.format, { onChange(form.copy(format = it, preset = "")) }, Modifier.weight(1f))
            ChoicePicker("Length", listOf("" to if (defaults.values["length"].isNullOrBlank()) "Default (for the format)" else defaults.label("length")) + SpecForm.LENGTHS, form.length, { onChange(form.copy(length = it, preset = "")) }, Modifier.weight(1f))
        }
        Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            val fmt = form.format.ifBlank { defaults.values["format"].orEmpty() }
            ChoicePicker("Style", opts("style"), form.style, { onChange(form.copy(style = it, preset = "")) }, Modifier.weight(1f), enabled = fmt in SpecForm.STYLE_FORMATS)
            ChoicePicker("Charts", SpecForm.CHARTS, form.charts, { onChange(form.copy(charts = it)) }, Modifier.weight(1f))
        }
        if (form.length == "words") {
            OutisTextField(form.words, { onChange(form.copy(words = it.filter(Char::isDigit).take(7))) }, Modifier.fillMaxWidth(), label = "Target words",
                supportingText = "At least ${SpecForm.WORDS_MIN}, no maximum", keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number))
        }
        Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            ChoicePicker("Citations", opts("citation_style"), form.citationStyle, { onChange(form.copy(citationStyle = it)) }, Modifier.weight(1f))
            ChoicePicker("Synthesis", opts("depth"), form.depth, { onChange(form.copy(depth = it)) }, Modifier.weight(1f))
        }
        OutisTextField(form.audience, { onChange(form.copy(audience = it.take(200))) }, Modifier.fillMaxWidth(), label = "Audience", placeholder = "e.g. me, a beginner")
        OutisTextField(form.tone, { onChange(form.copy(tone = it.take(200))) }, Modifier.fillMaxWidth(), label = "Tone", placeholder = "e.g. plain, technical")
        OutisTextField(form.language, { onChange(form.copy(language = it.take(40))) }, Modifier.fillMaxWidth(), label = "Language", placeholder = "auto")
        ChoicePicker("Sources", SpecForm.SOURCE_MODES, form.sources, { onChange(form.copy(sources = it)) })
        Row(horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
            ChoicePicker("Questions", opts("questions"), form.questions, { onChange(form.copy(questions = it)) }, Modifier.weight(1f))
            ChoicePicker("Round 2", opts("followup_questions"), form.followupQuestions, { onChange(form.copy(followupQuestions = it)) }, Modifier.weight(1f))
        }
        OutisTextField(form.sections, { onChange(form.copy(sections = it)) }, Modifier.fillMaxWidth(), label = "Sections (one per line, optional)",
            singleLine = false, minLines = 3, placeholder = "Summary\nOptions\nRecommendation")
        OutisDivider()
        Text("Personal context", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.muted)
        SwitchRow("Use what Outis knows about me", form.personalEnabled, { onChange(form.copy(personalEnabled = it, personalTouched = true)) })
        SpecForm.PERSONAL_PARTS.forEach { (k, l) ->
            CheckRow(l, k in form.personalParts, { on -> onChange(form.copy(personalParts = if (on) form.personalParts + k else form.personalParts - k, personalTouched = true)) }, enabled = form.personalEnabled)
        }
        OutisDivider()
        Text("Source classes: uncheck to exclude; weight 0–100", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.muted)
        SOURCE_CLASS_LABELS.forEach { (k, l) ->
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                CheckRow(l, k !in form.excluded, { on -> onChange(form.copy(excluded = if (on) form.excluded - k else form.excluded + k)) }, Modifier.weight(1f))
                OutisTextField((form.weights[k] ?: SOURCE_CLASS_WEIGHTS[k] ?: 0).toString(), { t ->
                    val n = t.filter(Char::isDigit).take(3).toIntOrNull()
                    onChange(form.copy(weights = if (n == null) form.weights - k else form.weights + (k to n.coerceIn(0, 100))))
                }, Modifier.weight(0.5f), keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number))
            }
        }
        OutisTextField(form.minScore, { onChange(form.copy(minScore = it.filter(Char::isDigit).take(3))) }, Modifier.fillMaxWidth(), label = "Minimum score",
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number))
    }
}

/** "Save as preset" name prompt (projectForm.js `_savePresetFlow`). */
@Composable
internal fun PresetNameDialog(builtin: Set<String>, onDismiss: () -> Unit, onSave: (String) -> Unit) {
    var name by remember { mutableStateOf("") }
    var err by remember { mutableStateOf<String?>(null) }
    dev.outis.app.core.ui.components.OutisDialog(
        onDismiss = onDismiss,
        title = "Save preset",
        text = { OutisTextField(name, { name = it.take(60); err = null }, Modifier.fillMaxWidth(), label = "Preset name", errorText = err) },
        confirmButton = { dev.outis.app.core.ui.components.PrimaryButton("Save", small = true, onClick = {
            val n = name.trim()
            when {
                n.isEmpty() -> err = "Enter a name."
                n in builtin -> err = "Pick a name that isn't a built-in preset."
                else -> onSave(n)
            }
        }) },
        dismissButton = { GhostButton("Cancel", onClick = onDismiss, small = true) },
    )
}
