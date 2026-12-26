package dev.outis.app.feature.skills

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import dev.outis.app.core.network.SessionSummary
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillVariant
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SearchField
import dev.outis.app.core.ui.muted
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull

/** "From this chat" (skills/editor.js:974-998): pick the chat (the phone has no "current chat" here), then a draft from it. */
@Composable
internal fun FromChatSheet(model: SkillsModel, onDismiss: () -> Unit, onDraft: (JsonObject) -> Unit) {
    val scope = rememberCoroutineScope()
    var chats by remember { mutableStateOf<List<SessionSummary>?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var q by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(Unit) {
        try { chats = model.api.outis.sessions() } catch (e: Exception) { error = e.userText() }
    }
    OutisSheet(onDismiss = onDismiss, title = "Draft from a chat", closeButton = true) {
        Text("Draft a skill from a chat (you review it before saving).", style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(horizontal = Space.gutter))
        SearchField(q, { q = it }, Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm), placeholder = "Search chats")
        val list = chats
        when {
            error != null && list == null -> ErrorState(error!!, onRetry = null)
            list == null -> LoadingState()
            else -> {
                val shown = list.filter { q.isBlank() || (it.name ?: "").contains(q.trim(), ignoreCase = true) }.take(40)
                if (shown.isEmpty()) EmptyState("No chats match.")
                shown.forEachIndexed { i, c ->
                    ListRow(c.name?.ifBlank { null } ?: "Untitled chat", subtitle = if (busy == c.id) "drafting from this chat…" else null,
                        divider = i < shown.lastIndex, enabled = busy == null, onClick = {
                            busy = c.id
                            scope.launch {
                                try {
                                    val skill = model.api.fromChat(c.id)
                                    if (skill == null) model.toast("No draft came back") else onDraft(skill)
                                } catch (e: Exception) { model.toast(e.userText()) }
                                busy = null
                            }
                        })
                }
            }
        }
    }
}

/** Assist "+ Reference" (skills/editor.js:1108-1140): up to 3 skills or tools to compare with. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun AssistReferences(model: SkillsModel, own: String?, refs: List<Pair<String, String>>, onChange: (List<Pair<String, String>>) -> Unit) {
    var picking by remember { mutableStateOf(false) }
    var options by remember { mutableStateOf<Pair<List<String>, List<String>>?>(null) }
    FlowRow(Modifier.padding(horizontal = Space.gutter, vertical = Space.xs), horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        refs.forEach { r -> Pill("${r.first}: ${r.second}", variant = PillVariant.Input, onRemove = { onChange(refs - r) }) }
        Pill("Compare with a skill or tool…", variant = PillVariant.Add, onClick = {
            if (refs.size >= 3) model.toast("Up to 3 references") else picking = true
        })
    }
    if (picking) {
        LaunchedEffect(Unit) { if (options == null) options = attempt { model.api.references() }.getOrDefault(emptyList<String>() to emptyList()) }
        var q by remember { mutableStateOf("") }
        OutisSheet(onDismiss = { picking = false }, title = "Compare with a skill or tool…", closeButton = true) {
            SearchField(q, { q = it }, Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.sm), placeholder = "Search")
            val o = options
            if (o == null) LoadingState()
            else {
                fun pick(kind: String, n: String) {
                    picking = false
                    if (refs.none { it.first == kind && it.second == n }) onChange(refs + (kind to n))
                }
                val skills = o.first.filter { it != own && (q.isBlank() || it.contains(q, true)) }
                val tools = o.second.filter { q.isBlank() || it.contains(q, true) }
                if (skills.isNotEmpty()) CardGroup("Skills", count = skills.size) {
                    skills.take(50).forEachIndexed { i, n -> ListRow(n, divider = i < minOf(skills.size, 50) - 1, onClick = { pick("skill", n) }) }
                }
                if (tools.isNotEmpty()) CardGroup("Tools", count = tools.size) {
                    tools.take(80).forEachIndexed { i, n -> ListRow(n, divider = i < minOf(tools.size, 80) - 1, onClick = { pick("tool", n) }) }
                }
            }
        }
    }
}

/** Fields of the merge panel (skills/editor.js:1028-1031): key, label, list. */
val MERGE_ROWS = listOf(
    Triple("description", "Description", false), Triple("when_to_use", "When to use", false),
    Triple("procedure", "Procedure", true), Triple("pitfalls", "Pitfalls", true),
    Triple("verification", "Verification", true), Triple("tags", "Tags", true),
)

/**
 * "Looks like <skill> — <description>" with Open / Merge… under the form (skills/editor.js:1000-1027), checked a moment
 * after each form edit through `POST /api/skills/similar`.
 */
@Composable
internal fun SimilarBanner(model: SkillsModel, form: Map<String, String>, name: String?, enabled: Boolean, onOpen: (String) -> Unit, onMerge: (String) -> Unit) {
    var top by remember { mutableStateOf<JsonObject?>(null) }
    LaunchedEffect(form, name, enabled) {
        if (!enabled) { top = null; return@LaunchedEffect }
        kotlinx.coroutines.delay(300)
        top = attempt { model.api.similar(formToJson(form), name).firstOrNull() }.getOrNull()
    }
    val t = top ?: return
    val n = (t["name"] as? JsonPrimitive)?.contentOrNull ?: return
    val d = (t["description"] as? JsonPrimitive)?.contentOrNull?.takeIf { it.isNotBlank() }
    Banner("Looks like $n" + (d?.let { " — $it" } ?: ""), modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.xs),
        actionLabel = "Merge…", onAction = { onMerge(n) })
    Row(Modifier.padding(horizontal = Space.gutter)) { GhostButton("Open $n", { onOpen(n) }, small = true) }
}

/** The merge panel: per field keep the target, take this one, or both for lists (skills/editor.js:1040-1100). */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun MergeSheet(model: SkillsModel, target: String, current: String?, draft: JsonObject?, onDismiss: () -> Unit, onMerged: (String) -> Unit) {
    val scope = rememberCoroutineScope()
    var targetFields by remember { mutableStateOf<JsonObject?>(null) }
    var mineFields by remember { mutableStateOf<JsonObject?>(draft) }
    var picks by remember { mutableStateOf(MERGE_ROWS.associate { it.first to "target" }) }
    var busy by remember { mutableStateOf(false) }
    LaunchedEffect(target, current) {
        targetFields = attempt { model.api.lint(model.api.markdown(target).markdown, target).skill }.getOrNull()
        if (current != null) mineFields = attempt { model.api.lint(model.api.markdown(current).markdown, current).skill }.getOrNull()
    }
    val other = current ?: "this draft"
    OutisSheet(onDismiss = onDismiss, title = "Merge into $target", closeButton = true) {
        Text(if (current != null) "\"$current\" is archived afterwards (restorable)." else "This draft is not saved separately.",
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(horizontal = Space.gutter))
        MERGE_ROWS.forEach { (key, label, isList) ->
            fun show(o: JsonObject?): String {
                val v = o?.get(key) ?: return "empty"
                return when (v) {
                    is JsonArray -> v.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }.takeIf { it.isNotEmpty() }?.joinToString("\n") { "• $it" } ?: "empty"
                    is JsonPrimitive -> v.contentOrNull?.ifBlank { null } ?: "empty"
                    else -> v.toString()
                }
            }
            CardGroup(label) {
                Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
                    Text("$target: " + show(targetFields), style = MaterialTheme.typography.bodySmall)
                    Text("$other: " + show(mineFields), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                        Pill("Keep $target", selected = picks[key] == "target", onClick = { picks = picks + (key to "target") })
                        Pill("Take $other", selected = picks[key] == "other", onClick = { picks = picks + (key to "other") })
                        if (isList) Pill("Both (combined)", selected = picks[key] == "both", onClick = { picks = picks + (key to "both") })
                    }
                }
            }
        }
        Row(Modifier.fillMaxWidth().padding(Space.gutter), horizontalArrangement = Arrangement.spacedBy(Space.sm, androidx.compose.ui.Alignment.End)) {
            GhostButton("Cancel", onDismiss)
            PrimaryButton("Merge", {
                busy = true
                scope.launch {
                    try {
                        model.api.merge(target, picks, current, if (current == null) draft else null)
                        model.toast("Merged into $target")
                        model.refresh()
                        onMerged(target)
                    } catch (e: Exception) { model.toast(e.userText()) }
                    busy = false
                }
            }, loading = busy)
        }
    }
}
