package dev.outis.app.feature.notes

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.userText
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import dev.outis.app.core.ui.Dimens
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SegmentedTabs
import dev.outis.app.core.ui.components.TabItem
import dev.outis.app.core.ui.muted
import kotlinx.coroutines.launch
import kotlinx.serialization.Serializable
import kotlinx.serialization.SerialName
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull


@Serializable
data class BulkReport(
    val area: String? = null,
    val op: String? = null,
    val changed: List<JsonElement> = emptyList(),
    val skipped: List<JsonElement> = emptyList(),
    @SerialName("run_id") val runId: String? = null,
    @SerialName("automation_id") val automationId: String? = null,
) {
    val changedText get() = changed.map(::line)
    val skippedText get() = skipped.map(::line)
    private fun line(e: JsonElement) = (e as? JsonPrimitive)?.contentOrNull ?: e.toString()
}

@Serializable
private data class BulkOut(val report: BulkReport = BulkReport(), val text: String = "")

@Serializable
data class BulkUndo(val undone: Int = 0, val conflicts: Int = 0)

@Serializable
private data class BulkUndoOut(val undo: BulkUndo = BulkUndo())

/** The words and argument checks of data/bulkTidy.js (l.52-58, 237, 287-420), testable without UI. */
object BulkLogic {
    val AREA_WORD = mapOf("wiki" to "page", "documents" to "document")
    val OP_DONE = mapOf("bulk_tag" to "Retagged", "bulk_move" to "Moved")

    fun plural(n: Int, w: String) = "$n $w${if (n == 1) "" else "s"}"

    /** data/bulkTidy.js:237 `_tags`: split on spaces / commas, drop `#`. */
    fun tags(s: String): List<String> = s.split(Regex("[\\s,]+")).map { it.trimStart('#').trim() }.filter { it.isNotEmpty() }

    fun doneTitle(r: BulkReport): String {
        val word = AREA_WORD[r.area] ?: "item"
        return if (r.changed.isEmpty()) "Nothing changed" else "${OP_DONE[r.op] ?: "Changed"} ${plural(r.changed.size, word)}"
    }

    /** Wiki pick (data/bulkTidy.js:287): folder, tag, query; at least one. Then the op's own fields. Error text or args. */
    fun wikiArgs(op: String, folder: String, tag: String, query: String, add: String, remove: String, to: String): Any {
        val sel = buildMap<String, JsonElement> {
            if (folder.isNotBlank()) put("folder", JsonPrimitive(folder.trim()))
            if (tag.isNotBlank()) put("tag", JsonPrimitive(tag.trim()))
            if (query.isNotBlank()) put("query", JsonPrimitive(query.trim()))
        }
        if (sel.isEmpty()) return "Pick the pages: a folder, a tag or a search."
        return if (op == "bulk_tag") {
            val a = tags(add); val r = tags(remove)
            if (a.isEmpty() && r.isEmpty()) "Name a tag to add or remove."
            else JsonObject(sel + mapOf("add_tags" to arr(a), "remove_tags" to arr(r)))
        } else {
            val t = to.trim().trim('/')
            if (t.isEmpty()) "Name the folder to move the pages into." else JsonObject(sel + mapOf("to_folder" to JsonPrimitive(t)))
        }
    }

    /** Picked wiki pages (tree Select): their paths, then Tag or Move fields; error text or args. */
    fun pickedWikiArgs(op: String, paths: List<String>, add: String, remove: String, to: String): Any {
        if (paths.isEmpty()) return "Pick pages first."
        return if (op == "bulk_tag") {
            val a = tags(add); val r = tags(remove)
            if (a.isEmpty() && r.isEmpty()) "Name a tag to add or remove."
            else JsonObject(mapOf("paths" to arr(paths), "add_tags" to arr(a), "remove_tags" to arr(r)))
        } else {
            val t = to.trim().trim('/')
            if (t.isEmpty()) "Name the folder to move the pages into." else JsonObject(mapOf("paths" to arr(paths), "to_folder" to JsonPrimitive(t)))
        }
    }

    private fun arr(l: List<String>) = JsonArray(l.map { JsonPrimitive(it) })
}

private suspend fun NotesApi.bulkRun(area: String, op: String, args: JsonObject, dryRun: Boolean): BulkReport {
    val body = JsonObject(args + ("dry_run" to JsonPrimitive(dryRun)))
    val out = http.postJson("/api/bulk-tidy/$area/$op", body).decode(BulkOut.serializer())
    return out.report.copy(area = out.report.area ?: area, op = out.report.op ?: op)
}

private suspend fun NotesApi.bulkUndo(runId: String): BulkUndo =
    http.postJson("/api/bulk-tidy/undo", buildJsonObject { put("run_id", JsonPrimitive(runId)) }).decode(BulkUndoOut.serializer()).undo

private enum class BulkStep { Form, Preview, Done }

/**
 * [folders] / [tags] fill the pickers. [onDone] after a
 * real run and after its Undo (the caller reloads).
 */
@Composable
fun BulkSheet(ui: NotesUi, folders: List<String>, tags: List<String>, initialTag: String = "", initialQuery: String = "", ids: List<String> = emptyList(), onDismiss: () -> Unit, onDone: () -> Unit) {
    val area = "wiki"
    val ops = listOf("bulk_tag" to "Tag", "bulk_move" to "Move")
    var opIndex by remember { mutableStateOf(0) }
    var step by remember { mutableStateOf(BulkStep.Form) }
    var folder by remember { mutableStateOf("") }
    var tag by remember { mutableStateOf(initialTag) }
    var query by remember { mutableStateOf(initialQuery) }
    var add by remember { mutableStateOf("") }
    var remove by remember { mutableStateOf("") }
    var to by remember { mutableStateOf("") }
    var status by remember { mutableStateOf("Preview first: nothing changes until you confirm.") }
    var busy by remember { mutableStateOf(false) }
    var report by remember { mutableStateOf<BulkReport?>(null) }
    var args by remember { mutableStateOf<JsonObject?>(null) }
    var undone by remember { mutableStateOf<BulkUndo?>(null) }
    val op = ops[opIndex].first
    val opLabel = ops[opIndex].second
    val word = BulkLogic.AREA_WORD[area] ?: "item"
    val title = "Bulk edit wiki pages"

    fun preview() {
        val a = if (ids.isNotEmpty()) BulkLogic.pickedWikiArgs(op, ids, add, remove, to)
            else BulkLogic.wikiArgs(op, folder, tag, query, add, remove, to)
        if (a !is JsonObject) { status = a as String; return }
        busy = true; status = "Checking…"
        ui.scope.launch {
            attempt { ui.api.bulkRun(area, op, a, dryRun = true) }
                .onSuccess { report = it; args = a; step = BulkStep.Preview; status = if (it.changed.isEmpty()) "" else "Nothing has changed yet." }
                .onFailure { status = it.userText().ifBlank { "Preview failed" } }
            busy = false
        }
    }
    fun confirm() {
        val a = args ?: return
        busy = true; status = "Working…"
        ui.scope.launch {
            attempt { ui.api.bulkRun(area, op, a, dryRun = false) }
                .onSuccess { report = it; step = BulkStep.Done; status = ""; onDone() }
                .onFailure { status = it.userText() }
            busy = false
        }
    }

    OutisSheet(onDismiss = onDismiss, title = if (step == BulkStep.Done) report?.let { if (undone != null) "Undone: ${BulkLogic.plural(undone!!.undone, word)} put back" else BulkLogic.doneTitle(it) } else title, closeButton = true) {
        Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            when (step) {
                BulkStep.Form -> {
                    Text(if (ids.isNotEmpty()) "${BulkLogic.plural(ids.size, "picked page")}. Every change can be undone."
                        else "Pick pages by folder, tag or search (all that are set must match). Every change can be undone.",
                        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                    SegmentedTabs(ops.map { TabItem(it.second) }, selected = opIndex, onSelect = { opIndex = it })
                    if (ids.isEmpty()) {
                        PickField("Folder", folder, listOf("") + folders, { if (it.isEmpty()) "Any folder" else it }) { folder = it }
                        PickField("Tag", tag, listOf("") + tags, { if (it.isEmpty()) "Any tag" else "#$it" }) { tag = it }
                        OutisTextField(query, { query = it }, label = "Search", placeholder = "Words in the title or text", modifier = Modifier.fillMaxWidth())
                    }
                    if (op == "bulk_tag") {
                        OutisTextField(add, { add = it }, label = "Add tags", placeholder = "e.g. home, todo", modifier = Modifier.fillMaxWidth())
                        OutisTextField(remove, { remove = it }, label = "Remove tags", placeholder = "e.g. draft", modifier = Modifier.fillMaxWidth())
                    } else {
                        OutisTextField(to, { to = it }, label = "Move into", placeholder = "Folder, e.g. Home/Garden",
                            supportingText = "Links to the moved pages are updated.", modifier = Modifier.fillMaxWidth())
                    }
                }
                BulkStep.Preview -> {
                    val r = report!!
                    Text(if (r.changed.isEmpty()) "Nothing would change" else "$opLabel: ${BulkLogic.plural(r.changed.size, word)} would change",
                        style = MaterialTheme.typography.titleSmall)
                    if (r.changed.isEmpty()) Text("No match for that selection.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                }
                BulkStep.Done -> {
                    if (report?.changed.isNullOrEmpty()) Text("Nothing matched; nothing was written.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                    undone?.let { if (it.conflicts > 0) Text("${it.conflicts} changed again since and were left as they are.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted) }
                }
            }
        }
        val r = report
        if (step != BulkStep.Form && r != null && r.changed.isNotEmpty()) {
            CardGroup(title = if (step == BulkStep.Preview) "Would change" else "Changed", count = r.changed.size) {
                val shown = r.changedText.take(50)
                shown.forEachIndexed { i, t -> ListRow(t, divider = i < shown.lastIndex || r.changed.size > 50) }
                if (r.changed.size > 50) ListRow("… and ${r.changed.size - 50} more")
            }
        }
        if (step != BulkStep.Form && r != null && r.skipped.isNotEmpty()) {
            Text("Skipped ${r.skipped.size}: ${r.skippedText.take(5).joinToString("; ")}", style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.xs))
        }
        Row(Modifier.fillMaxWidth().padding(Space.gutter), horizontalArrangement = Arrangement.spacedBy(Space.sm, Alignment.End), verticalAlignment = Alignment.CenterVertically) {
            if (status.isNotEmpty()) Text(status, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, modifier = Modifier.weight(1f))
            when (step) {
                BulkStep.Form -> {
                    GhostButton("Cancel", onDismiss)
                    PrimaryButton("Preview", { preview() }, enabled = !busy, loading = busy)
                }
                BulkStep.Preview -> {
                    GhostButton("Back", { step = BulkStep.Form; status = "Preview first: nothing changes until you confirm." })
                    PrimaryButton(when (op) { "bulk_tag" -> "Retag"; "bulk_move" -> "Move"; else -> "Confirm" }, { confirm() },
                        enabled = !busy && report?.changed?.isNotEmpty() == true, loading = busy)
                }
                BulkStep.Done -> {
                    if (r?.automationId != null) GhostButton("Open in Automations", { onDismiss(); ui.ctx.openFeature("automations", null) })
                    val runId = r?.runId
                    if (runId != null && undone == null) GhostButton("Undo", {
                        busy = true; status = "Undoing…"
                        ui.scope.launch {
                            attempt { ui.api.bulkUndo(runId) }.onSuccess { undone = it; status = ""; onDone() }.onFailure { status = it.userText().ifBlank { "Undo failed" } }
                            busy = false
                        }
                    }, icon = NotesIcons.Undo, enabled = !busy)
                }
            }
        }
    }
}

/** A read-only field with a pick menu (the web's `<select>`). */
@Composable
fun PickField(label: String, value: String, options: List<String>, text: (String) -> String, onPick: (String) -> Unit) {
    var open by remember { mutableStateOf(false) }
    Box(Modifier.fillMaxWidth()) {
        OutisTextField(text(value), {}, label = label, readOnly = true, modifier = Modifier.fillMaxWidth(),
            trailing = { OutisIconButton(OutisIcons.ChevronDown, "Pick ${label.lowercase()}", onClick = { open = true }, size = Dimens.controlSmall) })
        DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            options.forEach { o -> DropdownMenuItem(text = { Text(text(o)) }, onClick = { onPick(o); open = false }) }
        }
    }
}

/** The wiki tree's Select bar: All (the shown rows), "N selected", Tag / Move…, Cancel. */
@Composable
fun WikiSelectBar(count: Int, all: Boolean, onAll: () -> Unit, onBulk: () -> Unit, onCancel: () -> Unit, onTrash: (() -> Unit)? = null) {
    Row(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.xs), verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
        dev.outis.app.core.ui.components.Pill("All", selected = all, variant = dev.outis.app.core.ui.components.PillVariant.Toggle, onClick = onAll)
        Text("$count selected", Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
        GhostButton("Tag / Move…", onBulk, enabled = count > 0, small = true)
        if (onTrash != null) OutisIconButton(NotesIcons.Trash, "Move to Trash", onClick = onTrash, enabled = count > 0, size = Dimens.controlSmall)
        GhostButton("Cancel", onCancel, small = true)
    }
}

/** A selection checkbox for a tree row (the row's tap toggles it). */
@Composable
fun PickBox(checked: Boolean) {
    val c = MaterialTheme.colorScheme
    androidx.compose.material3.Checkbox(checked = checked, onCheckedChange = null,
        colors = androidx.compose.material3.CheckboxDefaults.colors(checkedColor = c.primary, uncheckedColor = c.outline, checkmarkColor = c.surfaceVariant))
}
