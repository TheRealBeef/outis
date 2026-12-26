package dev.outis.app.core.ui.components

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.withStyle
import dev.outis.app.core.network.SeenApi
import dev.outis.app.core.network.SeenDiff
import dev.outis.app.core.network.SeenMark
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.DateText
import dev.outis.app.core.ui.OutisShapes
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.codeBg
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.success
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId

/** Words of the seen ("New") service and Decide later (web ui/widgets/newSince.js, notify/decisionRow.js). */
object SeenText {
    /** "14:05", or "Thu 20 Nov, 14:05" when not [today]. */
    fun clock(epoch: Double, today: LocalDate = LocalDate.now(), zone: ZoneId = ZoneId.systemDefault()): String {
        val t = Instant.ofEpochMilli((epoch * 1000).toLong()).atZone(zone)
        return if (t.toLocalDate() == today) DateText.time(t) else DateText.weekdayMonthDay(t) + ", " + DateText.time(t)
    }

    /** "3 new" / "nothing new". */
    fun count(n: Int): String = if (n > 0) "$n new" else "nothing new"

    /** "Since 14:05 · 3 new"; no cutoff yet: "3 new". */
    fun since(since: Double?, n: Int, today: LocalDate = LocalDate.now(), zone: ZoneId = ZoneId.systemDefault()): String =
        if (since == null || since <= 0) count(n).replaceFirstChar { it.uppercase() } else "Since ${clock(since, today, zone)} · ${count(n)}"

    /** "Back Thu 20 Nov, 14:05" (a put-off decision's wake time; always with the date). */
    fun back(until: Double, zone: ZoneId = ZoneId.systemDefault()): String {
        val t = Instant.ofEpochMilli((until * 1000).toLong()).atZone(zone)
        return "Back " + DateText.weekdayMonthDay(t) + ", " + DateText.time(t)
    }
}

/** "Since 14:05 · 3 new" with Mark all as read (shown while [count] > 0). */
@Composable
fun NewSinceBar(since: Double?, count: Int, onMarkAll: () -> Unit, modifier: Modifier = Modifier, busy: Boolean = false) {
    Row(modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs), verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
        Text(SeenText.since(since, count), Modifier.weight(1f), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
        if (count > 0) LinkButton("Mark all as read", onClick = onMarkAll, enabled = !busy)
    }
}

/** The New / Changed badge of a row; nothing when seen. */
@Composable
fun SeenBadge(mark: SeenMark?) {
    when {
        mark == null -> Unit
        mark.isNew -> Badge("New", tone = BadgeTone.Accent)
        mark.isChanged -> Badge("Changed", tone = BadgeTone.Warn)
    }
}

/** "What changed" fold: each field before -> after, long text as + / - lines. Nothing when [diff] is empty. */
@Composable
fun SeenDiffBlock(diff: List<SeenDiff>, modifier: Modifier = Modifier) {
    if (diff.isEmpty()) return
    var open by rememberSaveable(diff) { mutableStateOf(false) }
    Column(modifier.fillMaxWidth()) {
        FoldLine("What changed", open, { open = !open })
        if (!open) return@Column
        val add = MaterialTheme.colorScheme.success
        val del = MaterialTheme.colorScheme.error
        val muted = MaterialTheme.colorScheme.muted
        diff.forEach { d ->
            Text(d.label, style = MaterialTheme.typography.labelSmall, color = muted, modifier = Modifier.padding(top = Space.xs))
            val text = remember(d, add, del, muted) {
                buildAnnotatedString {
                    if (d.lines.isNotEmpty()) {
                        d.lines.forEachIndexed { i, line ->
                            if (i > 0) append("\n")
                            val c = when {
                                line.startsWith("@@") || line.startsWith("…") -> muted
                                line.startsWith("+") -> add
                                line.startsWith("-") -> del
                                else -> null
                            }
                            if (c != null) withStyle(SpanStyle(color = c)) { append(line) } else append(line)
                        }
                    } else {
                        if (d.before.isNotEmpty()) withStyle(SpanStyle(color = del, textDecoration = TextDecoration.LineThrough)) { append(d.before) }
                        if (d.before.isNotEmpty() && d.after.isNotEmpty()) append(" → ")
                        if (d.after.isNotEmpty()) withStyle(SpanStyle(color = add)) { append(d.after) }
                    }
                }
            }
            SelectionContainer {
                Text(text, Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.codeBg, OutisShapes.control).padding(Space.sm),
                    style = MaterialTheme.typography.bodySmall, fontFamily = if (d.lines.isNotEmpty()) FontFamily.Monospace else null)
            }
        }
    }
}

/**
 * Mark all as read on [key], or only [ids], with an Undo snackbar (the user's own action); [after] reloads the list both times.
 * Errors show as a snackbar.
 */
suspend fun markAllSeen(seen: SeenApi, key: String, snackbar: SnackbarHostState, text: String = "Marked all as read", ids: List<String>? = null, after: () -> Unit) {
    val res = try { if (ids == null) seen.markAll(key) else seen.markRead(key, ids) } catch (e: Exception) {
        if (e is kotlinx.coroutines.CancellationException) throw e
        snackbar.showSnackbar(e.userText("Not marked as read")); return
    }
    after()
    val token = res.undo ?: return
    val r = snackbar.showSnackbar(text, actionLabel = "Undo", duration = SnackbarDuration.Long)
    if (r != SnackbarResult.ActionPerformed) return
    try { seen.undo(key, token) } catch (e: Exception) {
        if (e is kotlinx.coroutines.CancellationException) throw e
        snackbar.showSnackbar(e.userText("Nothing to undo")); return
    }
    after()
}
