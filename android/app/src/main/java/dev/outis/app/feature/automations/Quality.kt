package dev.outis.app.feature.automations

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.SwitchRow
import dev.outis.app.core.ui.muted
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive


/** One output check row; [n] typed number, [headings] chips. */
data class OutputCheck(val type: String, val n: String = "", val headings: List<String> = emptyList(), val newHeading: String = "")

data class QualityForm(
    val selfCheck: Boolean = false,
    val checks: List<OutputCheck> = emptyList(),
    val noRepeats: Boolean = false,
    val reportedCount: Int = 0,
)

object QualityLogic {
    /** The server's fixed list (AUTOMATION_OUTPUT_CHECK_TYPES): type, label, param ("n", "headings" or ""). */
    val TYPES = listOf(
        Triple("not_empty", "Not empty", ""),
        Triple("max_words", "At most N words", "n"),
        Triple("max_chars", "At most N characters", "n"),
        Triple("min_items", "At least N list items", "n"),
        Triple("has_links", "At least N links", "n"),
        Triple("valid_json", "Valid JSON", ""),
        Triple("headings", "Has these section headings", "headings"),
    )
    const val MAX_CHECKS = 8

    fun param(type: String): String = TYPES.firstOrNull { it.first == type }?.third.orEmpty()

    fun from(src: JsonObject?): QualityForm = QualityForm(
        selfCheck = src.jb("self_check"),
        checks = src.jos("output_checks").mapNotNull { c ->
            val type = c.js("type") ?: return@mapNotNull null
            OutputCheck(type, c.ji("n")?.toString().orEmpty(), c.jstrs("headings"))
        },
        noRepeats = src.jb("no_repeats"),
        reportedCount = src.ji("reported_count") ?: 0,
    )

    /** A fresh row of [type] (has_links starts at 1). */
    fun row(type: String): OutputCheck = OutputCheck(type, if (type == "has_links") "1" else "")

    /** `self_check`, `output_checks`, `no_repeats`; throws [FormError] on a missing number or heading. */
    fun payload(f: QualityForm): Map<String, JsonElement> {
        val checks = f.checks.map { c ->
            when (param(c.type)) {
                "n" -> {
                    val n = c.n.trim().toIntOrNull()
                    if (n == null || n < 1) throw FormError("An output check needs a whole number of 1 or more.", "output_checks")
                    JsonObject(mapOf("type" to JsonPrimitive(c.type), "n" to JsonPrimitive(n)))
                }
                "headings" -> {
                    if (c.headings.isEmpty()) throw FormError("Add at least one heading to the headings check.", "output_checks")
                    JsonObject(mapOf("type" to JsonPrimitive(c.type), "headings" to JsonArray(c.headings.map(::JsonPrimitive))))
                }
                else -> JsonObject(mapOf("type" to JsonPrimitive(c.type)))
            }
        }
        return mapOf("self_check" to JsonPrimitive(f.selfCheck), "output_checks" to JsonArray(checks),
            "no_repeats" to JsonPrimitive(f.noRepeats))
    }

    /** One stored check in words (same wording as the server). */
    fun describe(c: JsonObject): String {
        val n = c.ji("n") ?: 0
        return when (c.js("type")) {
            "not_empty" -> "not empty"
            "max_words" -> "at most $n words"
            "max_chars" -> "at most $n characters"
            "min_items" -> "at least $n list items"
            "has_links" -> "at least $n link${if (n == 1) "" else "s"}"
            "valid_json" -> "valid JSON"
            "headings" -> "headings " + c.jstrs("headings").joinToString(", ")
            else -> c.js("type").orEmpty()
        }
    }

    /** Detail rows (label, value) of a stored automation. */
    fun rows(a: Automation): List<Pair<String, String>> = buildList {
        if (a.selfCheck) add("Answer check" to "Checked against the prompt before it is sent; a miss gets one revision")
        if (a.outputChecks.isNotEmpty()) add("Output checks" to a.outputChecks.joinToString("; ") { describe(it) })
        if (a.noRepeats) add("No repeats" to "${a.reportedCount} reported items remembered")
    }
}

/** Answer check, output checks and no repeats in the form (model automations). */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun QualityFields(s: FormState, update: ((FormState) -> FormState) -> Unit) {
    val q = s.quality
    fun set(block: (QualityForm) -> QualityForm) = update { it.copy(quality = block(it.quality)) }
    fun setRow(i: Int, block: (OutputCheck) -> OutputCheck) = set { f -> f.copy(checks = f.checks.mapIndexed { j, c -> if (j == i) block(c) else c }) }
    OutisCard(contentPadding = PaddingValues(0.dp)) {
        SwitchRow("Check the answer before it is sent", q.selfCheck, { v -> set { it.copy(selfCheck = v) } },
            subtitle = "The utility model compares each answer with the prompt; a clear miss gets one revision turn. One more model call per run.")
    }
    Text("Output checks", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.muted)
    q.checks.forEachIndexed { i, c ->
        OutisCard {
            ChoiceField("Check", QualityLogic.TYPES.map { it.first to it.second }, c.type, { v -> setRow(i) { QualityLogic.row(v) } }, Modifier.fillMaxWidth())
            when (QualityLogic.param(c.type)) {
                "n" -> OutisTextField(c.n, { v -> setRow(i) { it.copy(n = v.filter(Char::isDigit).take(6)) } }, Modifier.fillMaxWidth(),
                    label = "N", keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number))
                "headings" -> {
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                        c.headings.forEach { h -> Pill(h, onRemove = { setRow(i) { it.copy(headings = it.headings - h) } }) }
                    }
                    OutisTextField(c.newHeading, { v -> setRow(i) { it.copy(newHeading = v.take(80)) } }, Modifier.fillMaxWidth(), label = "Add a heading")
                    GhostButton("Add heading", onClick = {
                        setRow(i) { r ->
                            val t = r.newHeading.split(Regex("\\s+")).filter { it.isNotEmpty() }.joinToString(" ")
                            if (t.isEmpty() || r.headings.any { it.equals(t, ignoreCase = true) }) r.copy(newHeading = "")
                            else r.copy(headings = r.headings + t, newHeading = "")
                        }
                    })
                }
            }
            GhostButton("Remove check", onClick = { set { f -> f.copy(checks = f.checks.filterIndexed { j, _ -> j != i }) } })
        }
    }
    if (q.checks.size < QualityLogic.MAX_CHECKS) {
        GhostButton("Add a check", onClick = { set { it.copy(checks = it.checks + QualityLogic.row("not_empty")) } })
    }
    Text("Checked without a model on what the run sends. A failed check gets the revision turn when the answer check is on; otherwise the result is not sent, the run ends partial and counts toward failure alerts.",
        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
    OutisCard(contentPadding = PaddingValues(0.dp)) {
        SwitchRow("No repeats", q.noRepeats, { v -> set { it.copy(noRepeats = v) } },
            subtitle = "Remembers the items each run reported (email, link, task) and tells the next run to report only new or changed ones." +
                if (q.reportedCount > 0) " ${q.reportedCount} remembered; forget them on the automation's page." else "")
    }
}
