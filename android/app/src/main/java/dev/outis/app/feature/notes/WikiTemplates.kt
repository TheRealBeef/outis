package dev.outis.app.feature.notes

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import dev.outis.app.core.ui.components.LoadingState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisCard
import dev.outis.app.core.ui.components.OutisDialog
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.muted
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

/**
 * Wiki templates: `Templates/<name>.md` pages (src/vault/structure.py:56-62 starter set; `Templates/Prompts/` holds chat
 * prompt templates and is skipped). A new page from one fills `{{title}}` and `{{date}}` the way the server fills the
 * daily note (src/vault/extras.py:293), keeps its properties except `id`.
 */
object WikiTemplates {
    const val FOLDER = "Templates"

    fun list(items: List<TreeItem>): List<TreeItem> =
        items.filter { it.type == "page" && it.path.startsWith("$FOLDER/") && !it.path.startsWith("$FOLDER/Prompts/") }
            .sortedBy { it.name.lowercase() }

    fun fill(text: String, title: String, date: String): String = text.replace("{{title}}", title).replace("{{date}}", date)

    fun props(frontmatter: JsonObject, title: String, date: String): Map<String, JsonElement> =
        frontmatter.filterKeys { it != "id" }.mapValues { (_, v) ->
            if (v is JsonPrimitive && v.isString) JsonPrimitive(fill(v.content, title, date)) else v
        }
}

/** "From template": pick a `Templates/` page and a title; the page is created in [folder]. */
@Composable
fun TemplatePicker(ui: NotesUi, folder: String, onDismiss: () -> Unit, onCreated: (VaultPage) -> Unit) {
    var templates by remember { mutableStateOf<List<TreeItem>?>(null) }
    var picked by remember { mutableStateOf<TreeItem?>(null) }
    var title by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { templates = attempt { WikiTemplates.list(ui.api.tree().items) }.getOrDefault(emptyList()) }
    OutisDialog(
        onDismiss = onDismiss,
        title = "New page from template",
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(Space.sm)) {
                val t = templates
                when {
                    t == null -> LoadingState()
                    t.isEmpty() -> Text("No templates yet. Pages in Templates/ show here; {{title}} and {{date}} are filled in.",
                        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                    else -> OutisCard(contentPadding = PaddingValues(0.dp)) {
                        t.forEachIndexed { i, it ->
                            ListRow(it.name, icon = NotesIcons.Template, selected = picked == it, divider = i < t.lastIndex, onClick = { picked = it })
                        }
                    }
                }
                if (folder.isNotEmpty()) Text("In $folder", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
                OutisTextField(title, { title = it }, label = "Title", modifier = Modifier.fillMaxWidth())
            }
        },
        confirmButton = {
            PrimaryButton("Create", {
                val tpl = picked ?: return@PrimaryButton
                busy = true
                ui.scope.launch {
                    attempt {
                        val src = ui.api.page(path = tpl.path)
                        val name = title.trim()
                        val date = java.time.LocalDate.now().toString()
                        ui.api.createPageWith(folder, name, WikiTemplates.fill(src.body, name, date), WikiTemplates.props(src.frontmatter, name, date))
                    }.onSuccess(onCreated).onFailure { busy = false; ui.toast("Could not create the page: ${it.userText()}") }
                }
            }, enabled = !busy && picked != null && title.isNotBlank(), loading = busy, small = true)
        },
        dismissButton = { GhostButton("Cancel", onDismiss, small = true) },
    )
}
