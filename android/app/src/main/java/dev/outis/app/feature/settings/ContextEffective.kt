package dev.outis.app.feature.settings

import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.jsonElement
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.rememberLoad
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.doubleOrNull
import java.text.NumberFormat
import java.util.Locale

/** What the Context settings come to for the default model (cardDefs.js `_contextLines`; GET /api/auth/settings/context-effective). */
object ContextEffective {
    private fun JsonObject.n(k: String): Long = (this[k] as? JsonPrimitive)?.doubleOrNull?.toLong() ?: 0L
    private fun JsonObject.s(k: String): String = (this[k] as? JsonPrimitive)?.contentOrNull.orEmpty()
    private fun num(n: Long): String = NumberFormat.getIntegerInstance(Locale.US).format(n)

    fun lines(root: JsonElement): List<String> {
        val d = root as? JsonObject ?: return emptyList()
        val inp = d["input"] as? JsonObject ?: JsonObject(emptyMap())
        val who = d.s("model").ifEmpty { "your default model" }
        var budget = when (inp.s("mode")) {
            "off" -> "Input budget: off (only the window limits a step)."
            "set" -> "Input budget: ${num(inp.n("budget"))} tokens (set by you)."
            "auto" -> "Input budget: ${num(inp.n("budget"))} tokens (auto: ${d.n("headroom_percent")}% of the window)."
            else -> "Input budget: ${num(inp.n("budget"))} tokens until the model's window is known."
        }
        if ((inp["small"] as? JsonPrimitive)?.booleanOrNull == true) budget += " Small-window limit applies."
        val out = mutableListOf<String>()
        val window = d.n("window")
        if (window > 0) {
            out += "With $who (${num(window)}-token window):"
            out += budget
            out += if ((d["auto_compact"] as? JsonPrimitive)?.booleanOrNull == true) {
                "Compaction starts at ${num(d.n("compact_at_tokens"))} tokens (${d.n("compact_at_percent")}%); a summary takes at most ${num(d.n("summary_max_tokens"))}; about ${num(d.n("keep_recent_tokens"))} recent tokens stay word for word."
            } else {
                "Automatic summaries are off: past ${num(d.n("compact_at_tokens"))} tokens (${d.n("compact_at_percent")}%) old turns are only folded or dropped."
            }
        } else {
            out += "No context window is known for $who yet."
            out += budget
        }
        (d["tools"] as? JsonObject)?.let { t ->
            out += "Tool results: up to ${num(t.n("result_chars"))} characters each (MCP ${num(t.n("mcp_chars"))}), ${num(t.n("step_chars"))} per step; reads page ${num(t.n("read_chars"))} at a time. Bigger output is saved to a file the agent reads in parts."
        }
        out += outputLine(d.n("local_max_tokens"))
        return out
    }

    private val INPUTS = listOf("context_", "agent_input_token", "auto_compact", "compaction_")

    /** The settings the figures follow (the Context section): a change re-reads them, as the web's onValues. */
    fun inputs(values: Map<String, JsonElement>): Map<String, JsonElement> =
        values.filterKeys { k -> INPUTS.any(k::startsWith) }

    /** The output-cap line: the Auto cap of agent steps on local hosts; set per model on Settings > Models. */
    fun outputLine(localMax: Long): String =
        "Output caps: local hosts let agent steps reply up to ${num(localMax)} tokens, side jobs less (Settings > Models, a model's Max output tokens: Auto, a number or No cap)."
}

/** Context page: the figures for the default model, and a link to the per-model output caps. */
@Composable
fun ContextEffectiveCard(api: OutisApi, values: Map<String, JsonElement>, onModels: (() -> Unit)?) {
    val figures = rememberLoad(ContextEffective.inputs(values)) { ContextEffective.lines(api.get("/api/auth/settings/context-effective").jsonElement()) }
    CardGroup("What this comes to") {
        val lines = figures.data
        when {
            lines == null && figures.error != null -> Text(
                figures.error!!, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error,
                modifier = Modifier.padding(Space.md),
            )
            lines == null -> LoadingState(label = "Working out the figures for your model")
            else -> lines.forEachIndexed { i, t ->
                Text(
                    t,
                    style = if (i == 0) MaterialTheme.typography.bodyMedium else MaterialTheme.typography.bodySmall,
                    color = if (i == 0) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(horizontal = Space.md, vertical = Space.xs),
                )
            }
        }
        if (onModels != null) ListRow("Max output tokens per model", subtitle = "Settings > Models, a model's page", chevron = true, onClick = onModels)
    }
}
