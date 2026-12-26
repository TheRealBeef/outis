package dev.outis.app.feature.notes

import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.Checkbox
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisDivider
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.muted
import kotlinx.coroutines.launch
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put


@Serializable
data class QueryColumn(val key: String = "", val label: String = "")

@Serializable
data class QueryRow(
    val cells: List<JsonElement> = emptyList(),
    val path: String = "",
    val title: String = "",
    val handle: String? = null,
    val line: Int = 0,
)

@Serializable
data class QueryResult(
    val from: String = "pages",
    val view: String = "table",
    val columns: List<QueryColumn> = emptyList(),
    val rows: List<QueryRow> = emptyList(),
    val total: Int = 0,
    val shown: Int = 0,
)

suspend fun NotesApi.vaultQuery(source: String): QueryResult =
    http.postJson("/api/vault/query", buildJsonObject { put("source", source) }).decode(QueryResult.serializer())

/** Pure rules of the table (JVM-tested). */
object QueryBlocks {
    /** One cell as text: lists joined (tags with `#`), booleans yes / no, null empty. */
    fun cellText(v: JsonElement?, key: String): String = when (v) {
        null, JsonNull -> ""
        is JsonArray -> v.joinToString(", ") { e ->
            val t = (e as? JsonPrimitive)?.content ?: e.toString()
            if (key == "tags") "#" + t.removePrefix("#") else t
        }
        is JsonPrimitive -> v.booleanOrNull?.let { if (it) "yes" else "no" } ?: v.content
        else -> v.toString()
    }

    /** "2 pages", "1 task (first 50)". */
    fun countLine(r: QueryResult): String {
        val one = when (r.from) { "pages" -> "page"; "tasks" -> "task"; "questions" -> "question"; else -> "item" }
        return "${r.total} $one${if (r.total == 1) "" else "s"}" + if (r.shown < r.total) " (first ${r.shown})" else ""
    }

    /** Column that opens the row's page: title (pages) / page (items); -1 = the first column. */
    fun linkColumn(r: QueryResult): Int = r.columns.indexOfFirst { it.key == if (r.from == "pages") "title" else "page" }

    /** Task rows get a tick box (not questions). */
    fun ticks(r: QueryResult): Boolean = r.from == "tasks" || r.from == "open-items"

    fun isDone(r: QueryResult, row: QueryRow): Boolean {
        val i = r.columns.indexOfFirst { it.key == "status" }
        val st = if (i >= 0) cellText(row.cells.getOrNull(i), "status") else ""
        return st == "done" || st == "cancelled"
    }
}

/** The live table of a ```query fence; [onOpen] opens a row's page; ticks save unless [readOnly]. */
@Composable
fun QueryBlockView(ui: NotesUi, raw: String, readOnly: Boolean, onOpen: (String) -> Unit) {
    var res by remember(raw) { mutableStateOf<QueryResult?>(null) }
    var error by remember(raw) { mutableStateOf<String?>(null) }
    var run by remember(raw) { mutableIntStateOf(0) }
    LaunchedEffect(raw, run) {
        attempt { ui.api.vaultQuery(raw) }.onSuccess { res = it; error = null }.onFailure { error = it.userText("The query did not run") }
    }
    val cs = MaterialTheme.colorScheme
    OutisCard(Modifier.fillMaxWidth().padding(vertical = Space.xs), contentPadding = androidx.compose.foundation.layout.PaddingValues(Space.sm)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Icon(NotesIcons.Outline)
            Spacer(Modifier.width(Space.xs))
            Text(res?.let { QueryBlocks.countLine(it) } ?: "Query", style = MaterialTheme.typography.labelSmall, color = cs.muted, modifier = Modifier.weight(1f))
            OutisIconButton(OutisIcons.Refresh, "Run the query again", onClick = { run++ }, size = Dimens.controlSmall)
        }
        val r = res
        when {
            error != null -> Text(error!!, style = MaterialTheme.typography.bodySmall, color = cs.error, modifier = Modifier.padding(vertical = Space.xs))
            r == null -> Text("Running the query…", style = MaterialTheme.typography.bodySmall, color = cs.muted)
            r.rows.isEmpty() -> Text("Nothing matches this query.", style = MaterialTheme.typography.bodySmall, color = cs.muted)
            else -> {
                val link = QueryBlocks.linkColumn(r).let { if (it < 0) 0 else it }
                val ticks = QueryBlocks.ticks(r)
                fun tick(row: QueryRow, done: Boolean) {
                    val h = row.handle ?: return
                    if (readOnly) return
                    ui.scope.launch {
                        attempt { ui.api.openItemChange(if (done) "tick" else "untick", h) }
                            .onSuccess { run++ }.onFailure { ui.toast(it.userText("Not changed")) }
                    }
                }
                if (r.view == "list") Column {
                    r.rows.forEach { row ->
                        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth().clickable { onOpen(row.path) }.padding(vertical = Space.xxs)) {
                            if (ticks && row.handle != null) Checkbox(QueryBlocks.isDone(r, row), onCheckedChange = { tick(row, it) }, enabled = !readOnly)
                            Text(r.columns.indices.joinToString(" · ") { QueryBlocks.cellText(row.cells.getOrNull(it), r.columns[it].key) }.trim(' ', '·'),
                                style = MaterialTheme.typography.bodyMedium)
                        }
                    }
                } else Row(Modifier.horizontalScroll(rememberScrollState())) {
                    if (ticks) Column {
                        Text("", style = MaterialTheme.typography.labelMedium, modifier = Modifier.padding(Space.xs))
                        r.rows.forEach { row ->
                            if (row.handle != null) Checkbox(QueryBlocks.isDone(r, row), onCheckedChange = { tick(row, it) }, enabled = !readOnly,
                                modifier = Modifier.size(Dimens.controlSmall))
                            else Spacer(Modifier.size(Dimens.controlSmall))
                        }
                    }
                    r.columns.forEachIndexed { j, c ->
                        Column(Modifier.width(if (j == link) 180.dp else 120.dp)) {
                            Text(c.label, style = MaterialTheme.typography.labelMedium.copy(fontWeight = FontWeight.SemiBold), modifier = Modifier.padding(Space.xs))
                            OutisDivider()
                            r.rows.forEach { row ->
                                val t = QueryBlocks.cellText(row.cells.getOrNull(j), c.key)
                                Text(t, style = MaterialTheme.typography.bodySmall, maxLines = 1, overflow = TextOverflow.Ellipsis,
                                    color = if (j == link) cs.accent else cs.onSurface,
                                    modifier = Modifier.size(width = if (j == link) 180.dp else 120.dp, height = Dimens.controlSmall)
                                        .let { m -> if (j == link) m.clickable { onOpen(row.path) } else m }.padding(horizontal = Space.xs, vertical = Space.xxs))
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun Icon(v: androidx.compose.ui.graphics.vector.ImageVector) =
    androidx.compose.material3.Icon(v, null, tint = MaterialTheme.colorScheme.muted, modifier = Modifier.size(Dimens.iconSmall))
