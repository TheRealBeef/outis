package dev.outis.app.feature.settings

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.rememberLoad
import dev.outis.app.core.network.jsonElement
import dev.outis.app.core.network.userText
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import dev.outis.app.AppContainer
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.ui.ActionSheet
import dev.outis.app.core.ui.SheetAction
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.WebStopgapScreen
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.CheckRow
import dev.outis.app.core.ui.components.ConfirmDialog
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisSnackbarHost
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.components.Pill
import dev.outis.app.core.ui.components.PillRow
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.RadioRow
import io.ktor.client.statement.bodyAsText
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** One row of the Integrations list (settings/index.js `renderList`): where it lives decides how it is removed. */
data class IntegrationRow(val kind: String, val id: String, val name: String, val detail: String, val on: Boolean?)

/** `GET /api/mcp/servers` row (src/mcp_host/routes.py:204). */
data class McpServer(
    val id: String, val name: String, val transport: String, val target: String, val enabled: Boolean, val status: String,
    val error: String?, val toolCount: Int, val enabledToolCount: Int, val needsOauth: Boolean,
    val headerNames: List<String> = emptyList(),
    /** How chats connect it: "needed" | "always" | "user". */
    val chatUse: String = "needed",
) {
    /** settings/index.js status text. */
    val statusText: String
        get() = when {
            status == "needs_auth" || needsOauth && status != "connected" -> "Needs authorization"
            status == "connected" -> "Connected ($enabledToolCount/$toolCount tools)"
            status == "error" -> "Error: " + (error ?: "")
            else -> "Disconnected"
        }
}


object IntegrationsParse {
    private fun JsonElement?.o() = this as? JsonObject
    private fun JsonElement?.a() = (this as? JsonArray).orEmpty()
    private fun JsonObject.t(k: String) = (this[k] as? JsonPrimitive)?.takeIf { it !is JsonNull }?.content
    private fun JsonObject.b(k: String, d: Boolean = false) = (this[k] as? JsonPrimitive)?.booleanOrNull ?: d
    private fun JsonObject.i(k: String) = (this[k] as? JsonPrimitive)?.content?.toDoubleOrNull()?.toInt() ?: 0

    fun mcp(o: JsonObject) = McpServer(
        o.t("id").orEmpty(), o.t("name").orEmpty(), o.t("transport").orEmpty(), o.t("url") ?: o.t("command").orEmpty(),
        o.b("is_enabled", true), o.t("status").orEmpty(), o.t("error")?.takeIf(String::isNotBlank), o.i("tool_count"),
        o.i("enabled_tool_count"), o.b("needs_oauth"),
        o["request_header_names"].a().mapNotNull { (it as? JsonPrimitive)?.content }, o.t("chat_use") ?: "needed",
    )

    /**
     * The `PUT /api/mcp/servers/{id}/headers` body from "Name: value" lines (src/mcp_host/routes.py:457): a name
     * without a value keeps its stored value (`keep`), as the web does for values it never saw.
     */
    fun headersBody(lines: String, token: String = ""): JsonObject {
        val h = LinkedHashMap<String, JsonElement>()
        val keep = mutableListOf<JsonElement>()
        lines.lines().map(String::trim).filter(String::isNotEmpty).forEach { l ->
            val i = l.indexOf(':')
            val name = (if (i < 0) l else l.substring(0, i)).trim()
            val value = if (i < 0) "" else l.substring(i + 1).trim()
            if (name.isEmpty()) return@forEach
            if (value.isEmpty()) keep += JsonPrimitive(name) else h[name] = JsonPrimitive(value)
        }
        return JsonObject(mapOf("headers" to JsonObject(h), "keep" to JsonArray(keep), "token" to JsonPrimitive(token.trim())))
    }

    /** Body of the API-service Enabled toggle. */
    fun enabledBody(on: Boolean): JsonObject = buildJsonObject { put("enabled", on) }

    fun mcps(root: JsonElement): List<McpServer> = root.a().mapNotNull { it.o()?.let(::mcp) }

    /** MCP tool rows with the trust rule (`trust_policy` {policy, default, override}) when trusted. */
    fun mcpTools(root: JsonElement): List<McpToolRow> = root.a().mapNotNull { e ->
        val o = e.o() ?: return@mapNotNull null
        val p = o["trust_policy"].o()
        McpToolRow(o.t("name") ?: return@mapNotNull null, o.t("description").orEmpty(), o.b("is_disabled"),
            p?.t("policy"), p?.t("default"), p?.t("override"))
    }

    fun apis(root: JsonElement): List<IntegrationRow> = root.o()?.get("integrations").a().mapNotNull { e ->
        val o = e.o() ?: return@mapNotNull null
        IntegrationRow("api", o.t("id") ?: return@mapNotNull null, o.t("name").orEmpty(), o.t("base_url").orEmpty(), o.b("enabled", true))
    }

    fun caldav(root: JsonElement): List<IntegrationRow> = root.o()?.get("accounts").a().mapNotNull { e ->
        val o = e.o() ?: return@mapNotNull null
        IntegrationRow("caldav", o.t("id") ?: return@mapNotNull null, o.t("label") ?: "CalDAV", o.t("url").orEmpty(), null)
    }

    fun email(root: JsonElement): List<IntegrationRow> = root.o()?.get("accounts").a().mapNotNull { e ->
        val o = e.o() ?: return@mapNotNull null
        val last = o["last_check"].o()
        val detail = listOfNotNull(o.t("from_address") ?: o.t("imap_user"), "default".takeIf { o.b("is_default") }, last?.t("error")?.takeIf { last.b("ok").not() && it.isNotBlank() }).joinToString(" · ")
        IntegrationRow("email", o.t("id") ?: return@mapNotNull null, o.t("name") ?: "Email", detail, o.b("enabled", true))
    }


    /** The remove call per kind (settings/index.js:2264-2370). */
    fun removePath(r: IntegrationRow): String = when (r.kind) {
        "api" -> "/api/auth/integrations/${r.id}"
        "caldav" -> "/api/calendar/config/accounts/${r.id}"
        "email" -> "/api/email/accounts/${r.id}"
        "mcp" -> "/api/mcp/servers/${r.id}"
        else -> "/api/tokens/${r.id}"
    }

}

class IntegrationsApi(private val api: OutisApi) {
    private suspend fun j(path: String): JsonElement = api.get(path).jsonElement()
    private suspend fun io.ktor.client.statement.HttpResponse.j(): JsonElement = jsonElement()

    suspend fun apis() = IntegrationsParse.apis(j("/api/auth/integrations"))
    suspend fun caldav() = attempt { IntegrationsParse.caldav(j("/api/calendar/config/accounts")) }.getOrDefault(emptyList())
    suspend fun email() = attempt { IntegrationsParse.email(j("/api/email/accounts")) }.getOrDefault(emptyList())
    suspend fun mcps() = IntegrationsParse.mcps(j("/api/mcp/servers"))
    suspend fun remove(r: IntegrationRow) { api.delete(IntegrationsParse.removePath(r)) }

    /** `PUT /api/auth/integrations/{id} {enabled}` (src/integrations/store.py `update_integration`). */
    suspend fun setApiEnabled(id: String, on: Boolean) { api.putJson("/api/auth/integrations/$id", IntegrationsParse.enabledBody(on)) }

    /** `POST /api/auth/integrations {name, base_url, auth_type, auth_header, preset, api_key}` (src/app/routes/auth.py:1336). */
    suspend fun addApi(name: String, url: String, authType: String, header: String, key: String, preset: String = "custom") {
        api.postJson("/api/auth/integrations", buildJsonObject {
            put("name", name.trim()); put("base_url", url.trim()); put("auth_type", authType); put("auth_header", header.trim()); put("preset", preset)
            if (key.isNotBlank()) put("api_key", key)
        })
    }

    /** `POST /api/calendar/config/accounts {url, username, password, label}` (src/tasks/routes/calendar.py:771). */
    suspend fun addCaldav(label: String, url: String, user: String, password: String) {
        api.postJson("/api/calendar/config/accounts", buildJsonObject { put("label", label.trim()); put("url", url.trim()); put("username", user.trim()); put("password", password) })
    }

    /** `POST /api/mcp/servers` form (src/mcp_host/routes.py:244). */
    suspend fun addMcp(name: String, transport: String, target: String, args: List<String>) {
        val f = mutableMapOf("name" to name.trim(), "transport" to transport)
        if (transport == "stdio") { f["command"] = target.trim(); f["args"] = JsonArray(args.map { JsonPrimitive(it) }).toString() } else f["url"] = target.trim()
        api.postMultipart("/api/mcp/servers", f)
    }

    /** `POST /api/mcp/servers/{id}/reconnect` (src/mcp_host/routes.py:386) -> the status text. */
    suspend fun reconnect(id: String): String {
        val o = api.postJson("/api/mcp/servers/$id/reconnect").j() as? JsonObject
        val ok = (o?.get("connected") as? JsonPrimitive)?.booleanOrNull == true
        return if (ok) "Connected" else ((o?.get("error") as? JsonPrimitive)?.content?.takeIf { it.isNotBlank() && it != "null" } ?: "Not connected")
    }

    /** `PATCH /api/mcp/servers/{id}` form `is_enabled` (src/mcp_host/routes.py:423). */
    suspend fun setMcpUse(id: String, use: String) { api.patchForm("/api/mcp/servers/$id", mapOf("chat_use" to use)) }
    suspend fun setMcpEnabled(id: String, on: Boolean) { api.patchForm("/api/mcp/servers/$id", mapOf("is_enabled" to on.toString())) }

    suspend fun setMcpHeaders(id: String, lines: String, token: String) { api.putJson("/api/mcp/servers/$id/headers", IntegrationsParse.headersBody(lines, token)) }

    /** `GET /api/mcp/servers/{id}/tools` (src/mcp_host/routes.py list_server_tools) -> name, description, disabled. */
    suspend fun mcpTools(id: String): List<Triple<String, String, Boolean>> = mcpToolRows(id).map { Triple(it.name, it.description, it.off) }

    /** Same rows with the MCP trust rule of a trusted server's tool (`trust_policy`; null = untrusted server). */
    suspend fun mcpToolRows(id: String): List<McpToolRow> = IntegrationsParse.mcpTools(j("/api/mcp/servers/$id/tools"))

    /** `PUT /api/mcp/servers/{id}/tools/{tool}/policy {policy}`: "default" | "run" | "ask" | "off" (src/mcp_host/policy.py). */
    suspend fun setMcpRule(id: String, tool: String, rule: String) {
        api.putJson("/api/mcp/servers/$id/tools/${java.net.URLEncoder.encode(tool, "UTF-8").replace("+", "%20")}/policy",
            JsonObject(mapOf("policy" to JsonPrimitive(rule))))
    }

    /** `PATCH /api/mcp/servers/{id}/tools {disabled}` (src/mcp_host/routes.py:551). */
    suspend fun setMcpDisabled(id: String, disabled: List<String>) {
        api.patchJson("/api/mcp/servers/$id/tools", JsonObject(mapOf("disabled" to JsonArray(disabled.map { JsonPrimitive(it) }))))
    }

}

/**
 * Settings > Integrations (settings/index.js `renderList` / `renderCard`, connectPages.js): API services,
 * CalDAV calendars, mail accounts, MCP servers (status, Reconnect, Enable / Disable, Authorize, per-tool
 * switches), the TickTick card and Open Keys. Add… = the web's menu (settings/index.js `INTG_ADD_ITEMS`):
 * Email account, Discord webhook, Tool server (MCP), TickTick, CalDAV calendar, API service.
 */
@Composable
fun IntegrationsScreen(container: AppContainer, openFeature: (String, String?) -> Unit, onBack: () -> Unit, tabRows: TabRows? = null) {
    val advancedOpen = remember { androidx.compose.runtime.mutableStateMapOf<String, Boolean>() }
    val api = remember { IntegrationsApi(container.api) }
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    val rows = rememberLoad(errorText = ::adminErrorText) { api.apis() + api.caldav() + api.email() }
    val mcps = rememberLoad(errorText = ::adminErrorText) { api.mcps() }
    var addMenu by remember { mutableStateOf(false) }
    var adding by remember { mutableStateOf<String?>(null) }
    var removing by remember { mutableStateOf<IntegrationRow?>(null) }
    var mcpOpen by remember { mutableStateOf<McpServer?>(null) }
    var authorize by remember { mutableStateOf<String?>(null) }

    authorize?.let { id ->
        BackHandler { authorize = null; mcps.reload() }
        WebStopgapScreen(container, "/api/mcp/oauth/authorize/$id", "Authorize") { authorize = null; mcps.reload() }
        return
    }

    Scaffold(
        topBar = { OutisTopBar("Integrations", onBack = onBack) { LinkButton("Add…", onClick = { addMenu = true }) } },
        snackbarHost = { OutisSnackbarHost(snack) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        LazyColumn(Modifier.fillMaxSize().padding(pad), contentPadding = PaddingValues(bottom = Space.xl)) {
            item {
                CardGroup("Connected", count = rows.data?.size) {
                    val list = rows.data
                    when {
                        list == null && rows.error != null -> ErrorState(rows.error!!, rows::reload)
                        list == null -> LoadingState()
                        list.isEmpty() -> EmptyState("Nothing connected yet.", body = "Add… connects an API service, a calendar, a mail account or an MCP server.")
                        else -> list.forEachIndexed { i, r ->
                            ListRow(
                                r.name, subtitle = listOf(when (r.kind) { "api" -> "API service"; "caldav" -> "Calendar (CalDAV)"; "email" -> "Mail account"; else -> r.kind }, r.detail).filter(String::isNotBlank).joinToString(" · "),
                                meta = if (r.kind == "api") null else when (r.on) { true -> "on"; false -> "off"; null -> null },
                                divider = i < list.size - 1,
                                trailing = {
                                    if (r.kind == "api" && r.on != null) dev.outis.app.core.ui.components.OutisSwitch(r.on, { on ->
                                        scope.act(snack, if (on) "Turned on" else "Turned off", rows::reload) { api.setApiEnabled(r.id, on) }
                                    })
                                    if (r.kind == "email") LinkButton("Edit", onClick = { openFeature("email", "accounts/${r.id}") })
                                    LinkButton("Remove", onClick = { removing = r }, danger = true)
                                },
                            )
                        }
                    }
                }
            }
            item {
                CardGroup("MCP servers", count = mcps.data?.size) {
                    val list = mcps.data
                    when {
                        list == null && mcps.error != null -> ErrorState(mcps.error!!, mcps::reload)
                        list == null -> LoadingState()
                        list.isEmpty() -> EmptyState("No MCP servers.")
                        else -> list.forEachIndexed { i, m ->
                            ListRow(m.name, subtitle = m.statusText + if (!m.enabled) " · disabled" else "", meta = m.transport, chevron = true, divider = i < list.size - 1, onClick = { mcpOpen = m })
                        }
                    }
                }
            }
            tabRows?.let { t ->
                val lists = t.keys.filter { it in NativeKeys.TRUSTED_LISTS && t.vm.isAdmin }
                if (lists.isNotEmpty()) item(key = "t:lists") { TrustedListsCard(t.vm, SettingsApi(container.api), lists) }
                nativeTabRows(t, advancedOpen, lists.toSet() + dev.outis.app.feature.machines.MACHINES_KEYS)
                if (t.vm.isAdmin && t.keys.any { it.startsWith("forge_") }) item(key = "x:forge") { ForgeStatusCard(t.vm, ToolsApi(container.api)) }
                if (t.vm.isAdmin && "machines" in t.keys) item(key = "x:machines") { dev.outis.app.feature.machines.MachinesCard(container) }
            }
            item { TickTickCard(container, snack) }
            item {
                CardGroup("Keys") {
                    ListRow("Open Keys", subtitle = "API keys and passwords the agent may use, encrypted", chevron = true, onClick = { openFeature("vault", null) })
                }
            }
        }
    }

    if (addMenu) ActionSheet("Add", listOf(
        SheetAction("Email account") { addMenu = false; openFeature("email", "accounts/new") },
        SheetAction("Discord webhook") { addMenu = false; adding = "discord" },
        SheetAction("Tool server (MCP)") { addMenu = false; adding = "mcp" },
        SheetAction("TickTick") { addMenu = false; scope.launch { snack.showSnackbar("Paste the TickTick token in the TickTick card below.") } },
        SheetAction("CalDAV calendar") { addMenu = false; adding = "caldav" },
        SheetAction("API service") { addMenu = false; adding = "api" },
    ), { addMenu = false })
    adding?.let { k ->
        AddIntegrationSheet(k, api, onDismiss = { adding = null }) {
            adding = null
            rows.reload(); mcps.reload()
            scope.launch { snack.showSnackbar("Added") }
        }
    }
    removing?.let { r ->
        ConfirmDialog("Remove", "Remove \"${r.name}\"?", "Remove", danger = true, onDismiss = { removing = null }) {
            scope.act(snack, "Removed", { rows.reload(); mcps.reload() }) { api.remove(r) }
        }
    }
    mcpOpen?.let { m ->
        McpSheet(m, api, snack, onAuthorize = { mcpOpen = null; authorize = m.id }, onRemove = { mcpOpen = null; removing = IntegrationRow("mcp", m.id, m.name, "", m.enabled) }) {
            mcpOpen = null; mcps.reload()
        }
    }
}

/** One MCP tool; [rule] / [ruleDefault] / [override] only for a trusted server (src/mcp_host/policy.py). */
data class McpToolRow(val name: String, val description: String, val off: Boolean, val rule: String? = null,
                      val ruleDefault: String? = null, val override: String? = null)

/** settings/index.js `MCP_USES`. */
private val MCP_USES = listOf(
    Triple("needed", "When needed", "The agent sees one line about it and connects it when a task needs it"),
    Triple("always", "In every chat", "Its tools are listed from the start"),
    Triple("user", "Only when I connect it", "You connect it in the chat: + > Connections"),
)

/** The MCP trust rule in words (settings/index.js `_MCP_RULE_WORDS`). */
internal fun mcpRuleWords(rule: String?): String = when (rule) {
    "read" -> "runs (read-only)"
    "write" -> "runs unattended (write)"
    "ask" -> "asks you"
    "server_held" -> "runs; the server asks for approval"
    "off" -> "off"
    else -> rule.orEmpty()
}

@Composable
private fun McpSheet(m: McpServer, api: IntegrationsApi, snack: SnackbarHostState, onAuthorize: () -> Unit, onRemove: () -> Unit, onDismiss: () -> Unit) {
    val scope = rememberCoroutineScope()
    val tools = rememberLoad(errorText = ::adminErrorText) { api.mcpTools(m.id) }
    var status by remember { mutableStateOf(m.statusText) }
    var enabled by remember { mutableStateOf(m.enabled) }
    val rules = rememberLoad(errorText = ::adminErrorText) { api.mcpToolRows(m.id) }
    var picking by remember { mutableStateOf<McpToolRow?>(null) }
    picking?.let { row ->
        val choices = listOf("default" to "By annotations: ${mcpRuleWords(row.ruleDefault)}", "run" to "Run", "ask" to "Ask", "off" to "Off")
        ActionSheet(row.name, choices.map { (value, label) ->
            SheetAction(if ((row.override ?: "default") == value) "$label (current)" else label) {
                picking = null
                scope.launch {
                    attempt { api.setMcpRule(m.id, row.name, value) }
                        .onSuccess { rules.reload(); tools.reload() }
                        .onFailure { snack.showSnackbar(it.userText()) }
                }
            }
        }, onDismiss = { picking = null })
    }
    fun saveDisabled(off: List<String>) {
        val before = tools.data
        tools.data = before?.map { (n, d, _) -> Triple(n, d, n in off) }
        scope.launch { attempt { api.setMcpDisabled(m.id, off) }.onFailure { tools.data = before; snack.showSnackbar(it.userText()) } }
    }
    OutisSheet(onDismiss = onDismiss, title = m.name, subtitle = status, closeButton = true) {
        ButtonRow {
            GhostButton("Reconnect", small = true, onClick = { scope.launch { status = attempt { api.reconnect(m.id) }.getOrElse { it.userText() } } })
            GhostButton(if (enabled) "Disable" else "Enable", small = true, onClick = {
                scope.launch { attempt { api.setMcpEnabled(m.id, !enabled) }.onSuccess { enabled = !enabled }.onFailure { snack.showSnackbar(it.userText()) } }
            })
            if (m.needsOauth || status == "Needs authorization") PrimaryButton("Authorize", small = true, onClick = onAuthorize)
            LinkButton("Remove", onClick = onRemove, danger = true)
        }
        var use by remember { mutableStateOf(m.chatUse) }
        CardGroup("In chats") {
            MCP_USES.forEachIndexed { i, (value, label, hint) ->
                RadioRow(label, selected = use == value, subtitle = hint, divider = i < MCP_USES.lastIndex, onClick = {
                    val before = use
                    use = value
                    scope.launch { attempt { api.setMcpUse(m.id, value) }.onFailure { use = before; snack.showSnackbar(it.userText()) } }
                })
            }
        }
        if (m.transport != "stdio") {
            var headers by remember { mutableStateOf(m.headerNames.joinToString("\n")) }
            var token by remember { mutableStateOf("") }
            CardGroup("Token", footer = "Stored encrypted, never shown again. Paste a new one to replace a saved one.") {
                OutisTextField(token, { token = it }, placeholder = "Paste the token", visualTransformation = androidx.compose.ui.text.input.PasswordVisualTransformation(), modifier = Modifier.fillMaxWidth().padding(Space.md))
                ButtonRow {
                    GhostButton("Save token", small = true, onClick = { scope.act(snack, "Token saved") { 
                        api.setMcpHeaders(m.id, headers, token)
                        if (token.isNotBlank() && headers.lines().none { it.substringBefore(':').trim().equals("Authorization", true) })
                            headers = (headers.trimEnd() + "\nAuthorization").trim()
                        token = ""
                    } })
                }
            }
            CardGroup("Headers", footer = "One \"Name: value\" per line. A name alone keeps its saved value; remove a line to drop it.") {
                OutisTextField(headers, { headers = it }, singleLine = false, minLines = 2, modifier = Modifier.fillMaxWidth().padding(Space.md))
                ButtonRow {
                    GhostButton("Save headers", small = true, onClick = { scope.act(snack, "Headers saved") { api.setMcpHeaders(m.id, headers, "") } })
                }
            }
        }
        val list = tools.data
        CardGroup("Tools", count = list?.count { !it.third }, action = {
            if (!list.isNullOrEmpty()) {
                LinkButton("All", onClick = { saveDisabled(emptyList()) })
                LinkButton("None", onClick = { saveDisabled(list.map { it.first }) })
            }
        }) {
            when {
                list == null && tools.error != null -> ErrorState(tools.error!!, tools::reload)
                list == null -> LoadingState()
                list.isEmpty() -> EmptyState("No tools (connect the server first).")
                else -> list.forEachIndexed { i, (name, desc, off) ->
                    val row = rules.data?.firstOrNull { it.name == name }
                    if (row?.rule != null) {
                        ListRow(name, subtitle = desc.take(140).ifBlank { null }, meta = mcpRuleWords(row.rule),
                            chevron = true, divider = i < list.size - 1, onClick = { picking = row })
                    } else {
                        CheckRow(name, !off, { on -> saveDisabled(list.filter { it.third }.map { it.first }.let { if (on) it - name else it + name }) }, subtitle = desc.take(140).ifBlank { null }, divider = i < list.size - 1)
                    }
                }
            }
        }
    }
}

@Composable
private fun AddIntegrationSheet(kind: String, api: IntegrationsApi, onDismiss: () -> Unit, onDone: () -> Unit) {
    val scope = rememberCoroutineScope()
    var name by remember { mutableStateOf("") }
    var url by remember { mutableStateOf("") }
    var user by remember { mutableStateOf("") }
    var secret by remember { mutableStateOf("") }
    var header by remember { mutableStateOf("Authorization") }
    var authType by remember { mutableStateOf("bearer") }
    var transport by remember { mutableStateOf("http") }
    var args by remember { mutableStateOf("") }
    var err by remember { mutableStateOf<String?>(null) }
    var working by remember { mutableStateOf(false) }
    val preset = if (kind == "discord") "discord_webhook" else null
    val apiLike = kind == "api" || preset != null
    androidx.compose.runtime.LaunchedEffect(kind) {
        if (preset != null) { name = "Discord Webhook"; authType = "none" }
    }
    val title = when (kind) { "api" -> "API service"; "mcp" -> "MCP server"; "discord" -> "Discord webhook"; else -> "Calendar (CalDAV)" }
    OutisSheet(onDismiss = onDismiss, title = "Add $title", closeButton = true) {
        Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.md)) {
            err?.let { Banner(it, tone = BannerTone.Error) }
            OutisTextField(name, { name = it }, label = "Name", modifier = Modifier.fillMaxWidth())
            if (kind == "mcp") {
                PillRow(contentPadding = PaddingValues()) {
                    listOf("http" to "HTTP", "sse" to "SSE", "stdio" to "Command (stdio)").forEach { (v, l) -> Pill(l, selected = transport == v, onClick = { transport = v }) }
                }
            }
            OutisTextField(
                url, { url = it }, label = if (kind == "mcp" && transport == "stdio") "Command" else "URL",
                placeholder = when {
                    kind == "mcp" && transport == "stdio" -> "npx"
                    kind == "discord" -> "https://discord.com/api/webhooks/..."
                    else -> "https://"
                }, modifier = Modifier.fillMaxWidth(),
                supportingText = when (kind) {
                    "discord" -> "Paste the full webhook URL (it holds the secret): Server Settings > Integrations > Webhooks > Copy Webhook URL."
                    else -> null
                },
                keyboardOptions = KeyboardOptions(keyboardType = if (kind == "mcp" && transport == "stdio") KeyboardType.Text else KeyboardType.Uri),
            )
            if (kind == "mcp" && transport == "stdio") OutisTextField(args, { args = it }, label = "Arguments (one per line)", singleLine = false, minLines = 2, modifier = Modifier.fillMaxWidth())
            if (kind == "caldav") OutisTextField(user, { user = it }, label = "Username", modifier = Modifier.fillMaxWidth())
            if (apiLike && kind != "discord") {
                Text("Sign in with", style = MaterialTheme.typography.bodyMedium)
                listOf("bearer" to "Bearer token", "header" to "Header", "none" to "None").forEach { (v, l) -> RadioRow(l, authType == v, { authType = v }) }
                if (authType == "header") OutisTextField(header, { header = it }, label = "Header name", modifier = Modifier.fillMaxWidth())
            }
            if (kind != "mcp" && kind != "discord" && !(apiLike && authType == "none")) {
                OutisTextField(secret, { secret = it }, label = if (kind == "caldav") "Password" else "API key", visualTransformation = PasswordVisualTransformation(),
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password), modifier = Modifier.fillMaxWidth())
            }
            if (kind == "mcp") Text("Stdio servers run a program on the server: add only ones you trust.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            ButtonRow {
                PrimaryButton("Add", loading = working, small = true, enabled = !working && name.isNotBlank() && url.isNotBlank() && (kind != "caldav" || secret.isNotBlank()), onClick = {
                    working = true
                    scope.launch {
                        attempt {
                            when (kind) {
                                "api" -> api.addApi(name, url, authType, header, secret)
                                "discord" -> api.addApi(name, url, "none", header, secret, preset!!)
                                "mcp" -> api.addMcp(name, transport, url, args.lines().map(String::trim).filter(String::isNotEmpty))
                                else -> api.addCaldav(name, url, user, secret)
                            }
                        }.onSuccess { onDone() }.onFailure { err = it.userText() }
                        working = false
                    }
                })
            }
        }
    }
}

/**
 * The TickTick card (index.html integrations panel, settings/ticktick.js; per user): the status line
 * here, and the Tasks screen's own TickTick sheet (feature/tasks/TasksScreen.kt `SyncSheet`: token Connect /
 * Replace, Disconnect with Undo, Undo disconnect, Sync every, Sync now, Task reminders) on tap.
 */
@Composable
fun TickTickCard(container: AppContainer, snack: SnackbarHostState) {
    val vm: dev.outis.app.feature.tasks.TasksViewModel = androidx.lifecycle.viewmodel.compose.viewModel(key = "settings:ticktick") {
        dev.outis.app.feature.tasks.TasksViewModel(container)
    }
    var open by remember { mutableStateOf(false) }
    androidx.compose.runtime.LaunchedEffect(vm) {
        vm.notices.collect { n ->
            launch {
                val r = snack.showSnackbar(n.text, actionLabel = n.action, duration = if (n.action != null) androidx.compose.material3.SnackbarDuration.Long else androidx.compose.material3.SnackbarDuration.Short)
                if (r == androidx.compose.material3.SnackbarResult.ActionPerformed) n.onAction?.invoke()
            }
        }
    }
    val s = vm.sync
    CardGroup("TickTick") {
        ListRow(
            if (s?.configured == true) "Connected" else "Not connected",
            subtitle = "Optional two-way task sync: token, sync every, sync now",
            chevron = true,
            onClick = { open = true },
        )
    }
    if (open) dev.outis.app.feature.tasks.SyncSheet(vm) { open = false }
}

/** Settings > TickTick for any account: the same card on its own page. */
@Composable
fun TickTickScreen(container: AppContainer, onBack: () -> Unit) {
    val snack = remember { SnackbarHostState() }
    Scaffold(
        topBar = { OutisTopBar("TickTick", onBack = onBack) },
        snackbarHost = { OutisSnackbarHost(snack) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        LazyColumn(Modifier.fillMaxSize().padding(pad), contentPadding = PaddingValues(bottom = Space.xl)) {
            item { TickTickCard(container, snack) }
            item { Muted("Optional: syncs your Outis tasks and lists with TickTick both ways; tasks work without it. TickTick's apps notify for reminders once connected.") }
        }
    }
}
