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
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.SwitchRow
import dev.outis.app.core.ui.muted
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive


/** Form values of the run mode block; [batchKind] "" = triggers not collected. */
data class RunModeForm(
    val mode: String = "queued",
    val batchKind: String = "",
    val amount: String = "60",
    /** Seconds per [amount] unit: 1 / 60 for debounce, 1 / 60 (minutes / hours) for every. */
    val unit: Int = 1,
    val times: List<String> = emptyList(),
    val newTime: String = "",
)

object RunModeLogic {
    val MODES = listOf(
        "queued" to "Waits and runs next",
        "single" to "Is dropped (logged as \"Already running\")",
        "restart" to "Stops the run and starts again",
    )
    val KINDS = listOf(
        "debounce" to "When no trigger came for",
        "every" to "This long after the first",
        "at" to "At set times",
    )

    /** From the stored automation (`run_mode`, `trigger_batch`). */
    fun from(src: JsonObject?): RunModeForm {
        val b = src.jo("trigger_batch")
        val mode = src.js("run_mode")?.takeIf { m -> MODES.any { it.first == m } } ?: "queued"
        val deb = b.ji("debounce_seconds")
        val every = b.ji("every_minutes")
        val at = b.jstrs("at")
        return when {
            deb != null && deb > 0 -> RunModeForm(mode, "debounce", (if (deb % 60 == 0) deb / 60 else deb).toString(), if (deb % 60 == 0) 60 else 1)
            every != null && every > 0 -> RunModeForm(mode, "every", (if (every % 60 == 0) every / 60 else every).toString(), if (every % 60 == 0) 60 else 1)
            at.isNotEmpty() -> RunModeForm(mode, "at", times = at)
            else -> RunModeForm(mode)
        }
    }

    /** "HH:MM" or null (24 h). */
    fun clock(text: String): String? {
        val m = Regex("""^([01]?\d|2[0-3]):([0-5]\d)$""").find(text.trim()) ?: return null
        return "${m.groupValues[1].padStart(2, '0')}:${m.groupValues[2]}"
    }

    /** `run_mode` (null = default queued) and `trigger_batch` (null clears); throws [FormError]. */
    fun payload(f: RunModeForm): Map<String, JsonElement> {
        val mode: JsonElement = if (f.mode == "queued") JsonNull else JsonPrimitive(f.mode)
        val batch: JsonElement = when (f.batchKind) {
            "debounce", "every" -> {
                val n = f.amount.trim().toIntOrNull()
                if (n == null || n < 1) throw FormError("${if (f.batchKind == "debounce") "Quiet time" else "Collect time"} must be a whole number of 1 or more.", "batch")
                JsonObject(mapOf((if (f.batchKind == "debounce") "debounce_seconds" else "every_minutes") to JsonPrimitive(n * f.unit)))
            }
            "at" -> {
                if (f.times.isEmpty()) throw FormError("Add at least one time to collect until.", "batch")
                JsonObject(mapOf("at" to JsonArray(f.times.sorted().map(::JsonPrimitive))))
            }
            else -> JsonNull
        }
        return mapOf("run_mode" to mode, "trigger_batch" to batch)
    }

    fun modeLabel(mode: String): String = MODES.firstOrNull { it.first == mode }?.second ?: mode
}

/** "A trigger while it runs" and "Collect triggers into one run". */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun RunModeFields(s: FormState, update: ((FormState) -> FormState) -> Unit) {
    val f = s.runMode
    fun set(block: (RunModeForm) -> RunModeForm) = update { it.copy(runMode = block(it.runMode)) }
    ChoiceField("A trigger while it runs", RunModeLogic.MODES, f.mode, { v -> set { it.copy(mode = v) } }, Modifier.fillMaxWidth())
    OutisCard(contentPadding = PaddingValues(0.dp)) {
        SwitchRow("Collect triggers into one run", f.batchKind.isNotEmpty(), { on -> set { it.copy(batchKind = if (on) "debounce" else "", unit = 1, amount = "60") } },
            subtitle = "One run gets every collected trigger; kept over a restart.")
    }
    if (f.batchKind.isEmpty()) return
    ChoiceField("Run", RunModeLogic.KINDS, f.batchKind, { v -> set { it.copy(batchKind = v, unit = 1, amount = if (v == "every") "120" else "60") } }, Modifier.fillMaxWidth())
    when (f.batchKind) {
        "debounce", "every" -> {
            val units = if (f.batchKind == "debounce") listOf(1 to "seconds", 60 to "minutes") else listOf(1 to "minutes", 60 to "hours")
            OutisTextField(f.amount, { v -> set { it.copy(amount = v.filter(Char::isDigit).take(5)) } }, Modifier.fillMaxWidth(),
                label = if (f.batchKind == "debounce") "Quiet for" else "Collect for", keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number))
            FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                units.forEach { (u, l) -> Pill(l, selected = f.unit == u, onClick = { set { it.copy(unit = u) } }) }
            }
        }
        "at" -> {
            FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                f.times.forEach { t -> Pill(t, onRemove = { set { it.copy(times = it.times - t) } }) }
            }
            OutisTextField(f.newTime, { v ->
                val t = RunModeLogic.clock(v)
                set { if (t != null && v.length == 5) it.copy(times = (it.times + t).distinct().sorted(), newTime = "") else it.copy(newTime = v.take(5)) }
            }, Modifier.fillMaxWidth(), label = "Add a time (24h)", placeholder = "HH:MM")
        }
    }
    Text("\"Run after every\" still starts it early once that many arrived (2 or more).",
        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
}
