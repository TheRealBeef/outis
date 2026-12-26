package dev.outis.app.feature.settings

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.rememberLoad
import dev.outis.app.core.network.jsonElement
import dev.outis.app.core.network.userText
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHostState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import dev.outis.app.AppContainer
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SegmentedTabs
import dev.outis.app.core.ui.components.TabItem
import io.ktor.client.statement.bodyAsText
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** `GET /api/setup/status` (src/settings/routes/setup.py:145-162). */
data class SetupStatus(
    val hosts: List<Triple<String, Boolean, String>>,
    val roles: List<Triple<String, Boolean, String>>,
    val emailCount: Int,
    val ticktick: Boolean,
    val mcpCount: Int,
    val step: String,
    val skipped: List<String>,
    val done: Boolean,
)

object SetupParse {
    val STEPS = listOf("host" to "Host", "roles" to "Roles", "integrations" to "Integrations", "done" to "Done")
    /** setupChain.js SHOWN_ROLES. */
    val SHOWN_ROLES = listOf("main", "utility", "lookout", "task", "vision", "image", "research", "embeddings")

    private fun JsonElement?.o() = this as? JsonObject
    private fun JsonElement?.a() = (this as? JsonArray).orEmpty()
    private fun JsonObject.t(k: String) = (this[k] as? JsonPrimitive)?.content
    private fun JsonObject.b(k: String) = (this[k] as? JsonPrimitive)?.booleanOrNull ?: false

    fun status(root: JsonElement): SetupStatus {
        val o = root.o() ?: JsonObject(emptyMap())
        val p = o["progress"].o()
        return SetupStatus(
            hosts = o["hosts"].a().mapNotNull { h -> h.o()?.let { Triple(it.t("name").orEmpty(), it.b("enabled"), it.t("kind").orEmpty()) } },
            roles = o["roles"].a().mapNotNull { r ->
                r.o()?.takeIf { it.t("role") in SHOWN_ROLES }?.let {
                    val detail = if (it.b("set")) "${it.t("model")} on ${it.t("host")}" else it.t("effective")?.takeIf(String::isNotBlank)?.let { e -> "Automatic ($e)" } ?: "Not set"
                    Triple(it.t("label").orEmpty(), it.b("set"), detail)
                }
            },
            emailCount = o["email"].o()?.t("count")?.toIntOrNull() ?: 0,
            ticktick = o["ticktick"].o()?.b("connected") ?: false,
            mcpCount = o["mcp"].o()?.t("count")?.toIntOrNull() ?: 0,
            step = p?.t("step") ?: "host",
            skipped = p?.get("skipped").a().mapNotNull { (it as? JsonPrimitive)?.content },
            done = p?.b("done") ?: false,
        )
    }
}

/**
 * Settings > Set up (static/js/settings/setupChain.js): Host > Roles > Integrations > Done, each step a
 * summary with a link to its page; Back / Skip / Next save where the admin is (`POST /api/setup/progress`).
 */
@Composable
fun SetupScreen(container: AppContainer, open: (String) -> Unit, onBack: () -> Unit) {
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    val st = rememberLoad(errorText = ::adminErrorText) { SetupParse.status(container.api.get("/api/setup/status").jsonElement()) }
    var step by remember { mutableStateOf<String?>(null) }
    fun save(next: String, skippedAdd: String? = null, done: Boolean = false) {
        val s = st.data ?: return
        step = next
        scope.launch {
            attempt {
                container.api.postJson("/api/setup/progress", buildJsonObject {
                    put("step", next)
                    put("skipped", JsonArray((s.skipped + listOfNotNull(skippedAdd)).distinct().map { JsonPrimitive(it) }))
                    put("done", done)
                })
            }.onFailure { snack.showSnackbar(it.userText()) }
            if (done) { snack.showSnackbar("Set up done"); st.reload() }
        }
    }
    Scaffold(
        topBar = { OutisTopBar("Set up", onBack = onBack) },
        snackbarHost = { OutisSnackbarHost(snack) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        LazyColumn(Modifier.fillMaxSize().padding(pad), contentPadding = PaddingValues(bottom = Space.xl)) {
            val s = st.data
            when {
                s == null && st.error != null -> item { ErrorState(st.error!!, st::reload) }
                s == null -> item { LoadingState() }
                else -> {
                    val cur = step ?: s.step
                    val idx = SetupParse.STEPS.indexOfFirst { it.first == cur }.coerceAtLeast(0)
                    item {
                        SegmentedTabs(SetupParse.STEPS.map { TabItem(it.second) }, idx, { save(SetupParse.STEPS[it].first) }, modifier = Modifier.padding(Space.gutter), fill = false)
                    }
                    item {
                        when (cur) {
                            "host" -> CardGroup("Model hosts", footer = "A host is a model server on your network, or a cloud API.") {
                                if (s.hosts.isEmpty()) ListRow("No host yet", subtitle = "Add one to start chatting")
                                s.hosts.forEach { (n, on, kind) -> ListRow(n, subtitle = (if (kind == "server") "Server" else "Cloud API") + if (!on) " · disabled" else "", divider = true) }
                                ButtonRow { PrimaryButton("Open Hosts", small = true, onClick = { open("hosts") }) }
                            }
                            "roles" -> CardGroup("Roles", footer = "Which model does what. Main is the one chats use.") {
                                s.roles.forEach { (l, set, d) -> ListRow(l, subtitle = d, meta = if (set) "set" else null, divider = true) }
                                ButtonRow { PrimaryButton("Open Roles", small = true, onClick = { open("roles") }) }
                            }
                            "integrations" -> CardGroup("Integrations", footer = "All optional.") {
                                ListRow("Mail accounts", meta = s.emailCount.toString(), divider = true)
                                ListRow("TickTick", meta = if (s.ticktick) "connected" else "not connected", divider = true)
                                ListRow("MCP servers", meta = s.mcpCount.toString(), divider = true)
                                ButtonRow { PrimaryButton("Open Integrations", small = true, onClick = { open("integrations") }) }
                            }
                            else -> CardGroup("Done") {
                                ListRow(if (s.done) "Set up is finished." else "That's all.", subtitle = "Everything here can be changed later under Settings.")
                                ButtonRow {
                                    if (!s.done) PrimaryButton("Finish", small = true, onClick = { save("done", done = true) })
                                    else GhostButton("Start over", small = true, onClick = { save("host") })
                                }
                            }
                        }
                    }
                    item {
                        ButtonRow(gutter = true) {
                            if (idx > 0) GhostButton("Back", small = true, onClick = { save(SetupParse.STEPS[idx - 1].first) })
                            if (idx < SetupParse.STEPS.size - 1) {
                                GhostButton("Skip", small = true, onClick = { save(SetupParse.STEPS[idx + 1].first, skippedAdd = cur) })
                                PrimaryButton("Next", small = true, onClick = { save(SetupParse.STEPS[idx + 1].first) })
                            }
                        }
                    }
                }
            }
        }
    }
}
