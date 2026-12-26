package dev.outis.app.feature.projects

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontStyle
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.muted
import kotlinx.serialization.Serializable


/** One message: `by` worker | lead; `wait` = the worker paused for the reply. */
@Serializable
data class TalkItem(val by: String = "worker", val text: String = "", val at: String? = null, val wait: Boolean = false)

/** Pure rules (JVM-tested). */
object LeadTalkText {
    const val WAITING = "Waiting for the lead"

    fun label(i: TalkItem): String = when {
        i.by == "lead" -> "From the lead:"
        i.wait -> "To the lead (waiting):"
        else -> "To the lead:"
    }

    fun head(waiting: Boolean): String = if (waiting) "Messages with the lead · $WAITING" else "Messages with the lead"

    /** The latest exchange: the newest worker message and the lead's replies after it (no worker message: the
     *  newest one). */
    fun latest(items: List<TalkItem>): List<TalkItem> {
        val shown = items.filter { it.text.isNotBlank() }
        if (shown.isEmpty()) return shown
        val i = shown.indexOfLast { it.by != "lead" }
        return if (i < 0) shown.takeLast(1) else shown.drop(i)
    }

    /** Folded when there is more than the latest exchange and the fold is closed. */
    fun folded(items: List<TalkItem>, open: Boolean): Boolean = !open && latest(items).size < items.count { it.text.isNotBlank() }

    fun shown(items: List<TalkItem>, open: Boolean): List<TalkItem> =
        if (folded(items, open)) latest(items) else items.filter { it.text.isNotBlank() }

    fun foldLine(items: List<TalkItem>, open: Boolean): String? {
        val all = items.count { it.text.isNotBlank() }
        if (all <= latest(items).size) return null
        return if (open) "Show the latest only" else "Show all $all messages"
    }
}

/** Head, the exchange (folded to the latest when there are several, tap to expand), each line labelled. */
@Composable
fun LeadTalkBody(items: List<TalkItem>, waiting: Boolean, modifier: Modifier = Modifier) {
    if (items.none { it.text.isNotBlank() }) return
    val c = MaterialTheme.colorScheme
    var open by rememberSaveable { mutableStateOf(false) }
    Column(modifier, verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        Text(LeadTalkText.head(waiting), style = MaterialTheme.typography.labelMedium, color = c.muted)
        LeadTalkText.shown(items, open).forEach { i ->
            Column {
                Text(LeadTalkText.label(i), style = MaterialTheme.typography.bodySmall, fontStyle = FontStyle.Italic, color = c.muted)
                Text(i.text, style = MaterialTheme.typography.bodyMedium)
            }
        }
        LeadTalkText.foldLine(items, open)?.let { line ->
            Text(line, Modifier.fillMaxWidth().clickable { open = !open }.padding(vertical = Space.xs),
                style = MaterialTheme.typography.bodySmall, color = c.primary)
        }
    }
}
