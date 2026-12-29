package dev.outis.app.feature.chat.cards

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.automations.AutomationLogic

/** A tool call that waits for a yes, in plain rows (web ui/widgets/callFields.js `messageCall`, callBody.js). */
object HeldCalls {
    private val MESSAGE_TOOL = Regex("(^|_)(send|reply|email|message)(_|$)")
    private val MESSAGE_KEYS = mapOf("to" to "To", "cc" to "Cc", "bcc" to "Bcc", "subject" to "Subject", "body" to "Text", "text" to "Text",
        "message" to "Text", "content" to "Text")

    /** [lines] = To / Subject / Text of a message; [rest] = every other field; [raw] = a call that is not plain fields. */
    data class Shown(val lines: List<Pair<String, String>>, val rest: List<Pair<String, String>>, val raw: String)

    fun shown(tool: String, content: String): Shown {
        val fields = AutomationLogic.heldCallFields(content)?.filter { it.second.isNotEmpty() } ?: return Shown(emptyList(), emptyList(), content)
        val (lines, rest) = fields.partition { MESSAGE_TOOL.containsMatchIn(tool) && it.first.lowercase() in MESSAGE_KEYS }
        return Shown(lines.map { (k, v) -> MESSAGE_KEYS.getValue(k.lowercase()) to v }, rest, "")
    }

    fun isMessage(tool: String, content: String): Boolean = shown(tool, content).lines.isNotEmpty()
}

@Composable
fun HeldCallBody(tool: String, content: String, id: String, modifier: Modifier = Modifier) {
    if (content.isEmpty()) return
    val c = remember(tool, content) { HeldCalls.shown(tool, content) }
    var details by rememberSaveable(id) { mutableStateOf(false) }
    Column(modifier, verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        c.lines.forEach { CallField(it) }
        if (c.rest.isNotEmpty() || c.raw.isNotBlank()) {
            val names = if (c.lines.isEmpty()) "" else ": " + c.rest.joinToString(", ") { it.first }
            LinkButton(if (details) "Hide details" else "Details$names", onClick = { details = !details })
        }
        if (details) {
            c.rest.forEach { CallField(it) }
            if (c.raw.isNotBlank()) Text(c.raw, scrolls(), style = MaterialTheme.typography.bodySmall, fontFamily = FontFamily.Monospace)
        }
    }
}

@Composable
private fun CallField(f: Pair<String, String>) {
    Text(f.first, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.muted)
    Text(f.second, scrolls(), style = MaterialTheme.typography.bodySmall)
}

@Composable
private fun scrolls() = Modifier.heightIn(max = 200.dp).verticalScroll(rememberScrollState())
