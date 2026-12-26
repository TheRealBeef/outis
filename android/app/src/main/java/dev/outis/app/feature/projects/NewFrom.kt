package dev.outis.app.feature.projects

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillVariant
import dev.outis.app.core.ui.components.RadioRow
import dev.outis.app.core.ui.components.SwitchRow
import dev.outis.app.core.ui.muted
import kotlinx.coroutines.delay
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put


@Serializable
data class NewFromPick(val id: String = "", val label: String = "", val detail: String = "", val name: String = "",
                       val goals: String = "", val template: String = "", val linked: Boolean = false)

@Serializable
data class NewFromPicks(val kind: String = "", val picks: List<NewFromPick> = emptyList())

/** Pure rules of Start from (JVM-tested). */
object NewFrom {
    val KINDS = listOf("" to "Nothing", "repo" to "Forgejo repo", "folder" to "Workspace folder", "email" to "Email",
        "research" to "Research run")
    val HINTS = mapOf(
        "repo" to "Links the repo and turns the Code section on.",
        "folder" to "The folder moves into the project files.",
        "email" to "The email is named in the project Log.",
        "research" to "The run and its report are linked in the project Log.",
    )

    /** `from` for POST /api/projects; null when nothing is picked. */
    fun value(kind: String, pick: NewFromPick?, issueSync: Boolean): JsonObject? {
        if (kind.isEmpty() || pick == null) return null
        return buildJsonObject {
            put("kind", kind)
            when (kind) {
                "repo" -> { put("repo", pick.id); put("issue_sync", issueSync) }
                "folder" -> put("path", pick.id)
                "email" -> put("message_id", pick.id)
                else -> put("id", pick.id)
            }
        }
    }

    /** A kind is chosen but nothing picked yet: Create waits. */
    fun pending(kind: String, pick: NewFromPick?): Boolean = kind.isNotEmpty() && pick == null

    /** Category menu label: nested ones indented under their parent ("Games › Skyrim"). */
    fun categoryRow(c: SpotCategory): String =
        "\u00a0\u00a0".repeat((c.depth - 1).coerceAtLeast(0)) + ProjectNavLogic.categoryLabel(c.name)
}

class NewFromApi(private val api: OutisApi) {
    suspend fun picks(kind: String, q: String): List<NewFromPick> =
        api.get("/api/projects/new-from/$kind", mapOf("q" to q.trim())).decode(NewFromPicks.serializer()).picks
}

/** Category of the new project's wiki folder; '' = the server default. */
@Composable
internal fun CategoryPicker(cats: SpotCategories?, value: String, onPick: (String) -> Unit) {
    var open by remember { mutableStateOf(false) }
    Text("Category", style = MaterialTheme.typography.labelMedium)
    Box {
        Pill(if (value.isEmpty()) "Default (${cats?.default ?: "Projects"})" else ProjectNavLogic.categoryLabel(value),
            icon = OutisIcons.ChevronDown, variant = PillVariant.Input, onClick = { open = true })
        DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            DropdownMenuItem(text = { Text("Default") }, onClick = { open = false; onPick("") })
            cats?.categories.orEmpty().forEach { c ->
                DropdownMenuItem(text = { Text(NewFrom.categoryRow(c)) }, onClick = { open = false; onPick(c.name) })
            }
        }
    }
    Text("Its wiki folder goes under this area.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
}

/** Start from: kind, filter, picks (a pick fills empty name / goal and the template). */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun NewFromPicker(api: OutisApi, kind: String, pick: NewFromPick?, issueSync: Boolean, onKind: (String) -> Unit,
                           onIssueSync: (Boolean) -> Unit, onPick: (NewFromPick) -> Unit) {
    val from = remember { NewFromApi(api) }
    var q by remember(kind) { mutableStateOf("") }
    var picks by remember(kind) { mutableStateOf<List<NewFromPick>?>(null) }
    var error by remember(kind) { mutableStateOf<String?>(null) }
    LaunchedEffect(kind, q) {
        if (kind.isEmpty()) return@LaunchedEffect
        delay(250)
        try { picks = from.picks(kind, q); error = null } catch (e: Exception) { error = e.userText() }
    }
    Text("Start from (optional)", style = MaterialTheme.typography.labelMedium)
    FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.xs), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        NewFrom.KINDS.forEach { (k, l) -> Pill(l, selected = k == kind, onClick = { if (k != kind) onKind(k) }) }
    }
    if (kind.isEmpty()) return
    Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        OutisTextField(q, { q = it }, Modifier.fillMaxWidth(), placeholder = "Filter", leadingIcon = OutisIcons.Search)
        NewFrom.HINTS[kind]?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted) }
        val list = picks
        when {
            error != null -> Text(error!!, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
            list == null -> Text("Loading…", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            list.isEmpty() -> Text("Nothing found.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
            else -> list.forEach { p ->
                RadioRow(p.label + if (p.linked) " (linked)" else "", selected = pick?.id == p.id, onClick = { onPick(p) },
                    subtitle = p.detail.ifBlank { null })
            }
        }
        if (kind == "repo") SwitchRow("Sync its issues with tasks", issueSync, onIssueSync)
    }
}
