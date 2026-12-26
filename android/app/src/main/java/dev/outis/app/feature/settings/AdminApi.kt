package dev.outis.app.feature.settings

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.jsonElement
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import io.ktor.client.statement.HttpResponse
import io.ktor.client.statement.bodyAsText
import io.ktor.http.HttpMethod
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put


// ── Hosts (src/models/routes/hosts.py) ──────────────────────────

/** A model of a host's status (src/models/hosts.py:569-573). */
data class HostModel(val id: String, val loaded: Boolean, val contextLength: Int?, val display: String?)

/** One host card (src/models/routes/hosts.py:93-107 `_view`; status src/models/hosts.py:1038-1046). */
data class HostRow(
    val id: String,
    val name: String,
    val baseUrl: String,
    val enabled: Boolean,
    val state: String,
    val latencyMs: Int?,
    val runtime: String,
    val loading: Boolean,
    val models: List<HostModel>,
    val loaded: List<String>,
    val canLoad: Boolean,
    val canUnload: Boolean,
    val canSwitch: Boolean,
    val error: String?,
    val problem: String?,
    val slotsBusy: Int?,
    val slotsTotal: Int?,
    val roles: List<String>,
    val tokenSource: String,
    val options: JsonObject,
    /** NInfer router model key -> state (status `model_states`, else `models[].state`). */
    val modelStates: Map<String, String> = emptyMap(),
) {
    /** models/hosts.js:68-74 state labels. */
    val stateLabel: String
        get() = when (state) {
            "up" -> "Up" + (latencyMs?.let { " · $it ms" } ?: "") + if (loading) " · loading" else ""
            "waking" -> "Waking"
            "down" -> "Down"
            "error" -> "Error"
            else -> "Not checked"
        }
    val contextWindow: Int get() = (options["context_window"] as? JsonPrimitive)?.content?.toDoubleOrNull()?.toInt() ?: 0
}

data class HostsView(
    val hosts: List<HostRow>,
    val runtimes: List<Pair<String, String>>,
    val roleLabels: Map<String, String>,
    val usage: HostUsage = HostUsage(),
    /** Role -> its configured model (`roles[role].configured`), set roles only. */
    val roleSteps: Map<String, RoleStep> = emptyMap(),
)

/** One row of the output cap Auto table (src/models/output_cap.py `auto_table`). */
data class OutputCapAuto(val label: String, val tokens: Int)

/** One generation setting (src/constants.py MODEL_SAMPLING_RANGES): its field, text and range. */
data class SamplingField(val field: String, val label: String, val help: String, val min: Double, val max: Double, val whole: Boolean)

/** How Outis may use a host (Model settings): Auto caps and limits served by the app; defaults until it answers. */
data class HostUsage(
    val outputCapAuto: List<OutputCapAuto> = emptyList(),
    val outputCapMin: Int = 1024,
    val outputCapMax: Int = 1_000_000,
    val waitMin: Int = 10,
    val waitMax: Int = 3600,
    val waitDefault: Int = 300,
    val kvPoolMax: Int = 10_000_000,
    /** Highest per-model Parallel slots (src/constants.py MODEL_SLOTS_MAX). */
    val modelSlotsMax: Int = 64,
    val sampling: List<SamplingField> = emptyList(),
    val modelStates: Map<String, String> = emptyMap(),
    val fileMissingHint: String = "",
    val pollBusyMs: Long = 2000,
    val pollIdleMs: Long = 15000,
    val restartHintSeconds: Int = 60,
    val loadWaitSeconds: Int = 900,
)

/** `GET /api/discover` items (src/models/discovery.py:198-205). */
data class DiscoveredHost(val baseUrl: String, val provider: String, val models: List<String>)

// ── Endpoints / Cloud APIs / Models (src/models/routes/models.py) ───

/** A `GET /api/model-endpoints` row (src/models/routes/models.py:2070-2128). */
data class EndpointRow(
    val id: String,
    val name: String,
    val baseUrl: String,
    val enabled: Boolean,
    val host: Boolean,
    val status: String,
    val modelCount: Int,
    val enabledCount: Int,
    val fingerprint: String?,
    val pingError: String?,
    val models: List<String>,
) {
    /** settings/admin.js:925-930. */
    val statusLabel: String
        get() = when {
            status == "empty" -> "no models"
            status == "online" -> "$enabledCount/$modelCount models enabled"
            else -> "offline"
        }
    val offline: Boolean get() = status != "online" && status != "empty"
    /** settings/admin.js:579 `isFeatherlessEndpoint`: the catalog is searched, not listed. */
    val featherless: Boolean get() = baseUrl.contains("featherless.ai", ignoreCase = true)
}

/** One `GET /api/model-endpoints/{id}/catalog-search` item (src/models/routes/models.py:2633). */
data class CatalogModel(val id: String, val name: String, val contextLength: Long?, val gated: Boolean, val onPlan: Boolean)

data class CatalogPage(val items: List<CatalogModel>, val page: Int, val hasMore: Boolean)

/** A `GET /api/model-endpoints/{id}/models` row (src/models/routes/models.py:~2521-2531). */
data class EndpointModel(
    val id: String,
    val display: String,
    val alias: String,
    val hidden: Boolean,
    val pinned: Boolean,
    val requiresPinning: Boolean,
    val toolMode: String,
    val reasoningSupported: Boolean,
    val thinkingToggle: Boolean,
    val canTurnOff: Boolean,
    val reasoningDefault: String,
    /** Fixed Max output tokens; 0 = Auto (src/models/output_cap.py). */
    val outputCap: Int = 0,
    /** No cap (stored "none"): agent rounds may fill the whole window. */
    val outputCapNone: Boolean = false,
    /** Fixed parallel slots; 0 = what the host reports (src/models/hosts.py `model_slots`). */
    val parallelSlots: Int = 0,
    /** Generation settings that are set; a missing field is the server's own. */
    val sampling: Map<String, Double> = emptyMap(),
    /** Fields this provider or model does not get, with why. */
    val samplingUnused: Map<String, String> = emptyMap(),
    /** Highest value the provider takes, where it is below the field's own. */
    val samplingMax: Map<String, Double> = emptyMap(),
) {
    /** Whether the model shows in the pickers: pinned when the endpoint lists only pinned ones, else not hidden. */
    val on: Boolean get() = if (requiresPinning) pinned else !hidden
}

// ── Roles (src/models/routes/hosts.py:157-295, src/models/hosts.py:1561-1563) ───

data class RoleStep(
    val endpointId: String, val endpointName: String, val model: String, val state: String, val usable: Boolean, val source: String,
    /** source "loaded": loaded | sleeping | loading | startup (src/models/role_resolve.py); why it was skipped in [note]. */
    val loadedState: String = "", val note: String = "",
)

data class RoleChain(
    val role: String,
    val label: String,
    val help: String,
    val configured: RoleStep?,
    val effective: RoleStep?,
    val fallbacks: List<Pair<String, String>>,
    val hasFallbacks: Boolean,
    /** Unset = the primary host's loaded model (`follows_loaded`); [loaded] = that entry, maybe unusable. */
    val followsLoaded: Boolean = false,
    val loaded: RoleStep? = null,
)

/** `GET /api/model-hosts/roles` `primary`: the host whose loaded model unset roles use (src/models/role_resolve.py). */
data class PrimaryHost(
    val id: String, val name: String, val picked: Boolean,
    val loadedModel: String?, val loadedState: String?,
    val choices: List<Pair<String, String>>,
    val automatic: String?,
)

/** `GET /api/reindex` (src/models/routes/reindex.py:19-40). */
data class ReindexStatus(val running: Boolean, val state: String?, val steps: List<Triple<String, String, String>>)

// ── Users (src/app/routes/auth.py:607-983, core/auth.py:24) ─────

data class UserRow(val username: String, val isAdmin: Boolean, val privileges: JsonObject)

// ── Tokens / webhooks ───────────────────────────────────────────

/** `GET /api/tokens` row (src/app/routes/api_tokens.py:77). */
data class TokenRow(val id: String, val name: String, val owner: String, val prefix: String, val scopes: List<String>, val active: Boolean, val lastUsed: String?)

/** `GET /api/webhooks` row (src/automations/routes/webhooks.py:71). */
data class WebhookRow(
    val id: String,
    val name: String,
    val url: String,
    val hasSecret: Boolean,
    val events: List<String>,
    val active: Boolean,
    val lastTriggered: String?,
    val lastStatus: Int?,
    val lastError: String?,
)

/** `GET /api/version` (app.py:1158). */
data class ServerVersion(val name: String, val version: String, val build: String, val commit: String, val sourceUrl: String, val apiLevel: Int?)

object AdminParse {
    private fun JsonElement?.obj(): JsonObject? = this as? JsonObject
    private fun JsonElement?.arr(): List<JsonElement> = (this as? JsonArray).orEmpty()
    private fun JsonObject.bool(k: String, d: Boolean = false): Boolean = (this[k] as? JsonPrimitive)?.booleanOrNull ?: d
    private fun JsonObject.int(k: String): Int? = (this[k] as? JsonPrimitive)?.takeIf { !it.isString }?.content?.toDoubleOrNull()?.toInt()
    private fun JsonObject.text(k: String): String? = (this[k] as? JsonPrimitive)?.takeIf { it !is JsonNull }?.content
    private fun strings(e: JsonElement?): List<String> = e.arr().mapNotNull { (it as? JsonPrimitive)?.content }

    fun host(o: JsonObject): HostRow {
        val st = o["status"].obj()
        val caps = st?.get("capabilities").obj()
        val slots = st?.get("slots").obj()
        return HostRow(
            id = o.text("id").orEmpty(),
            name = o.text("name") ?: o.text("base_url").orEmpty(),
            baseUrl = o.text("base_url").orEmpty(),
            enabled = o.bool("enabled", true),
            state = st?.text("state") ?: "unknown",
            latencyMs = st?.int("latency_ms"),
            runtime = st?.text("runtime") ?: o["options"].obj()?.text("runtime").orEmpty(),
            loading = st?.bool("loading") ?: false,
            models = st?.get("models").arr().mapNotNull { m ->
                val mo = m.obj() ?: return@mapNotNull null
                HostModel(mo.text("id") ?: return@mapNotNull null, mo.bool("loaded"), mo.int("context_length"), mo.text("display"))
            },
            loaded = strings(st?.get("loaded")),
            canLoad = caps?.bool("load") ?: false,
            canUnload = caps?.bool("unload") ?: false,
            canSwitch = caps?.bool("switch") ?: false,
            error = st?.text("error")?.takeIf { it.isNotBlank() },
            problem = st?.get("problem").obj()?.text("text"),
            slotsBusy = slots?.int("busy"),
            slotsTotal = slots?.int("total"),
            roles = strings(o["roles"]),
            tokenSource = o["token"].obj()?.text("source") ?: "none",
            options = o["options"].obj() ?: JsonObject(emptyMap()),
            modelStates = st?.get("models").arr().mapNotNull { m ->
                m.obj()?.let { mo -> mo.text("id")?.let { id -> mo.text("state")?.let { id to it } } }
            }.toMap() + st?.get("model_states").obj().orEmpty().mapNotNull { (k, v) -> (v as? JsonPrimitive)?.takeIf { it !is JsonNull }?.content?.let { k to it } },
        )
    }

    /** `GET /api/model-hosts` (src/models/routes/hosts.py:118-133). */
    fun hosts(root: JsonElement): HostsView {
        val o = root.obj() ?: return HostsView(emptyList(), emptyList(), emptyMap())
        return HostsView(
            hosts = o["hosts"].arr().mapNotNull { it.obj()?.let(::host) },
            runtimes = o["runtimes"].obj().orEmpty().map { (k, v) -> k to ((v as? JsonPrimitive)?.content ?: k) },
            roleLabels = o["role_labels"].obj().orEmpty().mapValues { (k, v) -> (v as? JsonPrimitive)?.content ?: k },
            usage = usage(o["usage"]),
            roleSteps = o["roles"].obj().orEmpty().mapNotNull { (role, c) ->
                step(c.obj()?.get("configured"))?.takeIf { it.endpointId.isNotEmpty() && it.model.isNotEmpty() }?.let { role to it }
            }.toMap(),
        )
    }

    /** `GET /api/discover` (src/models/routes/models.py:2062): `url` ends in /chat/completions; the base is the rest (models/hosts.js:331). */
    fun discovered(root: JsonElement): List<DiscoveredHost> = root.obj()?.get("items").arr().mapNotNull { e ->
        val o = e.obj() ?: return@mapNotNull null
        val url = o.text("url") ?: return@mapNotNull null
        DiscoveredHost(url.removeSuffix("/").removeSuffix("/chat/completions"), o.text("provider").orEmpty(), strings(o["models"]))
    }

    fun endpoint(o: JsonObject): EndpointRow {
        val models = strings(o["models"])
        val count = o.int("model_count") ?: models.size
        val hidden = o.int("hidden_count") ?: 0
        val pinned = strings(o["pinned_models"])
        val enabledCount = if (o.bool("picker_requires_pinning")) pinned.size else (count - hidden).coerceAtLeast(0)
        return EndpointRow(
            id = o.text("id").orEmpty(),
            name = o.text("name") ?: o.text("base_url").orEmpty(),
            baseUrl = o.text("base_url").orEmpty(),
            enabled = o.bool("is_enabled", true),
            host = o.bool("host"),
            status = o.text("status") ?: if (o.bool("online")) "online" else "offline",
            modelCount = count,
            enabledCount = enabledCount,
            fingerprint = o.text("api_key_fingerprint")?.takeIf { it.isNotBlank() },
            pingError = o.text("ping_error")?.takeIf { it.isNotBlank() },
            models = models,
        )
    }

    fun endpoints(root: JsonElement): List<EndpointRow> = root.arr().mapNotNull { it.obj()?.let(::endpoint) }

    fun models(root: JsonElement): List<EndpointModel> = root.arr().mapNotNull { e ->
        val o = e.obj() ?: return@mapNotNull null
        val id = o.text("id") ?: return@mapNotNull null
        EndpointModel(
            id = id,
            display = o.text("display") ?: id,
            alias = o.text("alias").orEmpty(),
            hidden = o.bool("is_hidden"),
            pinned = o.bool("is_pinned"),
            requiresPinning = o.bool("picker_requires_pinning"),
            toolMode = o.text("tool_mode").orEmpty(),
            reasoningSupported = o.bool("reasoning_supported"),
            thinkingToggle = o.bool("thinking_toggle"),
            canTurnOff = o.bool("can_turn_off"),
            reasoningDefault = o.text("reasoning_default").orEmpty(),
            outputCap = o.int("output_cap")?.coerceAtLeast(0) ?: 0,
            outputCapNone = o.bool("output_cap_none"),
            parallelSlots = o.int("parallel_slots")?.coerceAtLeast(0) ?: 0,
        ).withSampling(o)
    }

    private fun numbers(e: JsonElement?): Map<String, Double> = e.obj().orEmpty().mapNotNull { (k, v) ->
        (v as? JsonPrimitive)?.takeIf { it !is JsonNull }?.content?.toDoubleOrNull()?.let { k to it }
    }.toMap()

    private fun EndpointModel.withSampling(o: JsonObject): EndpointModel = copy(
        sampling = numbers(o["sampling"]), samplingMax = numbers(o["sampling_max"]),
        samplingUnused = o["sampling_unused"].obj().orEmpty().mapNotNull { (k, v) -> (v as? JsonPrimitive)?.content?.let { k to it } }.toMap(),
    )

    /** [m] with the generation settings a PATCH answered for it; unchanged when it answered none. */
    fun savedSampling(m: EndpointModel, reply: JsonElement?): EndpointModel =
        reply.obj()?.get("sampling").obj()?.get(m.id).obj()?.let { m.withSampling(it) } ?: m

    fun catalog(root: JsonElement): CatalogPage {
        val o = root.obj() ?: return CatalogPage(emptyList(), 1, false)
        val items = o["items"].arr().mapNotNull { e ->
            val m = e.obj() ?: return@mapNotNull null
            val id = m.text("id") ?: return@mapNotNull null
            CatalogModel(id, m.text("name") ?: id, (m["context_length"] as? JsonPrimitive)?.content?.toDoubleOrNull()?.toLong(),
                m.bool("is_gated"), m.bool("available_on_current_plan", true))
        }
        return CatalogPage(items, o.int("page") ?: 1, o.bool("has_more"))
    }

    /** settings/admin.js:660-664 `formatTokens`: 32768 -> "32k", 1000000 -> "1M". */
    fun tokenCount(n: Long?): String = when {
        n == null || n <= 0 -> ""
        n >= 1_000_000 -> if (n % 1_000_000 == 0L) "${n / 1_000_000}M" else String.format(java.util.Locale.US, "%.1fM", n / 1_000_000.0)
        n >= 1000 -> "${Math.round(n / 1024.0)}k"
        else -> n.toString()
    }

    /** The pinned list after switching [id] on or off (Featherless: the enabled models are the pinned ones). */
    fun pinnedBody(pinned: Set<String>): JsonObject =
        JsonObject(mapOf("pinned_models" to JsonArray(pinned.sorted().map { JsonPrimitive(it) })))

    /**
     * The `PATCH /api/model-endpoints/{id}/models` body for the on/off set (settings/admin.js:1372-1411):
     * `{pinned_models: on}` when the endpoint lists only pinned models, else `{hidden: off}`.
     */
    fun visibilityBody(models: List<EndpointModel>, on: Set<String>): JsonObject {
        val pinning = models.any { it.requiresPinning }
        return if (pinning) JsonObject(mapOf("pinned_models" to JsonArray(models.filter { it.id in on }.map { JsonPrimitive(it.id) })))
        else JsonObject(mapOf("hidden" to JsonArray(models.filter { it.id !in on }.map { JsonPrimitive(it.id) })))
    }

    /** settings/admin.js:1005-1040: Auto, off (can_turn_off), on (thinking_toggle), then the effort levels. */
    fun thinkingChoices(m: EndpointModel): List<Pair<String, String>> = buildList {
        add("" to "Auto")
        if (m.canTurnOff) add("off" to "Off")
        if (m.thinkingToggle) add("on" to "On")
        if (m.reasoningSupported) listOf("low", "medium", "high", "xhigh", "max", "ultra").forEach { add(it to it) }
    }

    /** settings/admin.js:1297-1302. */
    val TOOL_MODES = listOf("" to "Auto", "full" to "Regular tools", "compact" to "Outis compact", "none" to "Tools off")

    /** Typed Max output tokens (Model settings): 0 = Auto (empty), the number within the server's limits, null = not valid. */
    fun maxOutputValue(text: String, usage: HostUsage = HostUsage()): Int? {
        val t = text.trim()
        if (t.isEmpty()) return 0
        val n = t.toIntOrNull() ?: return null
        return n.takeIf { it in usage.outputCapMin..usage.outputCapMax }
    }

    /** `usage` of `GET /api/model-hosts` (src/models/routes/hosts.py `_usage_spec`): Auto caps and limits. */
    fun usage(e: JsonElement?): HostUsage {
        val o = e.obj() ?: return HostUsage()
        val d = HostUsage()
        val wait = o["cache_wait_max_seconds"].obj()
        return HostUsage(
            outputCapAuto = o["output_cap_auto"].arr().mapNotNull { r ->
                val ro = r.obj() ?: return@mapNotNull null
                OutputCapAuto(ro.text("label") ?: return@mapNotNull null, ro.int("tokens") ?: return@mapNotNull null)
            },
            outputCapMin = o.int("output_cap_min") ?: d.outputCapMin,
            outputCapMax = o.int("output_cap_max") ?: d.outputCapMax,
            waitMin = wait?.int("min") ?: d.waitMin,
            waitMax = wait?.int("max") ?: d.waitMax,
            waitDefault = wait?.int("default") ?: d.waitDefault,
            kvPoolMax = o.int("kv_pool_max") ?: d.kvPoolMax,
            modelSlotsMax = o.int("model_slots_max") ?: d.modelSlotsMax,
            sampling = o["sampling"].arr().mapNotNull { r ->
                val s = r.obj() ?: return@mapNotNull null
                val range = numbers(s)
                SamplingField(s.text("field") ?: return@mapNotNull null, s.text("label").orEmpty(), s.text("help").orEmpty(),
                    range["min"] ?: return@mapNotNull null, range["max"] ?: return@mapNotNull null, s.bool("whole"))
            },
            modelStates = o["model_states"].obj().orEmpty().mapNotNull { (k, v) -> (v as? JsonPrimitive)?.takeIf { it !is JsonNull }?.content?.let { k to it } }.toMap(),
            fileMissingHint = o.text("file_missing_hint").orEmpty(),
            pollBusyMs = o["state_poll_ms"].obj()?.int("busy")?.toLong() ?: d.pollBusyMs,
            pollIdleMs = o["state_poll_ms"].obj()?.int("idle")?.toLong() ?: d.pollIdleMs,
            restartHintSeconds = o.int("restart_hint_seconds") ?: d.restartHintSeconds,
            loadWaitSeconds = o.int("load_wait_seconds") ?: d.loadWaitSeconds,
        )
    }

    private fun step(e: JsonElement?): RoleStep? {
        val o = e.obj() ?: return null
        return RoleStep(o.text("endpoint_id").orEmpty(), o.text("endpoint_name").orEmpty(), o.text("model").orEmpty(), o.text("state").orEmpty(), o.bool("usable"), o.text("source").orEmpty(),
            o.text("loaded_state").orEmpty(), o.text("note").orEmpty())
    }

    /** `primary` of `GET /api/model-hosts/roles`; null when there is no local host. */
    fun primary(root: JsonElement): PrimaryHost? {
        val p = root.obj()?.get("primary").obj() ?: return null
        val rows = p["choices"].arr().mapNotNull { it.obj() }
        if (rows.isEmpty()) return null
        val choices = rows.mapNotNull { c -> (c.text("id") ?: return@mapNotNull null) to c.text("name").orEmpty() }
        val auto = rows.firstOrNull { it.bool("auto") }?.text("name")
        val loaded = p["loaded"].obj()
        return PrimaryHost(p.text("id").orEmpty(), p.text("name").orEmpty(), p.bool("picked"),
            loaded?.text("model"), loaded?.text("state"), choices, auto)
    }

    /** `GET /api/model-hosts/roles` -> roles in `order` (src/models/routes/hosts.py:157-165). */
    fun roles(root: JsonElement): List<RoleChain> {
        val o = root.obj() ?: return emptyList()
        val roles = o["roles"].obj().orEmpty()
        val order = strings(o["order"]).ifEmpty { roles.keys.toList() }
        return order.mapNotNull { r ->
            val c = roles[r].obj() ?: return@mapNotNull null
            RoleChain(
                role = c.text("role") ?: r,
                label = c.text("label") ?: humanise(r),
                help = c.text("help").orEmpty(),
                configured = step(c["configured"])?.takeIf { it.endpointId.isNotEmpty() },
                effective = step(c["effective"]),
                fallbacks = c["fallbacks"].arr().mapNotNull { f -> f.obj()?.let { (it.text("endpoint_id") ?: return@mapNotNull null) to it.text("model").orEmpty() } },
                hasFallbacks = c.bool("has_fallbacks"),
                followsLoaded = c.bool("follows_loaded"),
                loaded = step(c["loaded"]),
            )
        }
    }

    /** The `POST /api/model-hosts/roles` body (src/models/routes/hosts.py:258-295); fallbacks only when the role has them. */
    fun roleBody(role: RoleChain, endpointId: String, model: String, fallbacks: List<Pair<String, String>>?): JsonObject = buildJsonObject {
        put("role", role.role)
        put("endpoint_id", endpointId)
        put("model", model)
        if (role.hasFallbacks && fallbacks != null) {
            put("fallbacks", JsonArray(fallbacks.distinct().take(10).map { (e, m) -> buildJsonObject { put("endpoint_id", e); put("model", m) } }))
        }
    }

    fun reindex(root: JsonElement): ReindexStatus {
        val o = root.obj() ?: return ReindexStatus(false, null, emptyList())
        val job = o["job"].obj()
        val steps = (job?.get("steps") ?: o["steps"]).arr().mapNotNull { s ->
            val so = s.obj() ?: return@mapNotNull null
            Triple(so.text("id").orEmpty(), so.text("label") ?: so.text("id").orEmpty(), so.text("state").orEmpty())
        }
        return ReindexStatus(o.bool("running"), job?.text("state"), steps)
    }

    fun users(root: JsonElement): List<UserRow> = root.obj()?.get("users").arr().mapNotNull { e ->
        val o = e.obj() ?: return@mapNotNull null
        UserRow(o.text("username") ?: return@mapNotNull null, o.bool("is_admin"), o["privileges"].obj() ?: JsonObject(emptyMap()))
    }

    /**
     * The allowed-models save (settings/admin.js:333-359): all ticked = no restriction; none = blocked;
     * some = restricted to those.
     */
    fun allowedModelsBody(picked: Set<String>, all: Set<String>): JsonObject = when {
        picked.isEmpty() -> buildJsonObject { put("allowed_models", JsonArray(emptyList())); put("allowed_models_restricted", true); put("block_all_models", true) }
        picked.containsAll(all) -> buildJsonObject { put("allowed_models", JsonArray(emptyList())); put("allowed_models_restricted", false); put("block_all_models", false) }
        else -> buildJsonObject { put("allowed_models", JsonArray(picked.sorted().map { JsonPrimitive(it) })); put("allowed_models_restricted", true); put("block_all_models", false) }
    }

    /** The picked set for a user's privileges, given every model id. */
    fun allowedModels(priv: JsonObject, all: Set<String>): Set<String> = when {
        priv.bool("block_all_models") -> emptySet()
        !priv.bool("allowed_models_restricted") && strings(priv["allowed_models"]).isEmpty() -> all
        else -> strings(priv["allowed_models"]).toSet()
    }

    /** settings/admin.js hint for the allowed-models list. */
    fun allowedHint(picked: Set<String>, all: Set<String>): String = when {
        picked.isEmpty() -> "No models allowed"
        picked.containsAll(all) -> "All models allowed (no restrictions)"
        else -> "${picked.size} model${if (picked.size == 1) "" else "s"} allowed"
    }

    fun tokens(root: JsonElement): List<TokenRow> = root.arr().mapNotNull { e ->
        val o = e.obj() ?: return@mapNotNull null
        TokenRow(
            o.text("id") ?: return@mapNotNull null, o.text("name").orEmpty(), o.text("owner").orEmpty(),
            o.text("token_prefix").orEmpty(), strings(o["scopes"]), o.bool("is_active", true), o.text("last_used_at"),
        )
    }

    fun webhooks(root: JsonElement): List<WebhookRow> = root.arr().mapNotNull { e ->
        val o = e.obj() ?: return@mapNotNull null
        WebhookRow(
            o.text("id") ?: return@mapNotNull null, o.text("name").orEmpty(), o.text("url").orEmpty(), o.bool("has_secret"),
            strings(o["events"]), o.bool("is_active", true), o.text("last_triggered_at"), o.int("last_status_code"),
            o.text("last_error")?.takeIf { it.isNotBlank() },
        )
    }

    fun version(root: JsonElement): ServerVersion {
        val o = root.obj() ?: JsonObject(emptyMap())
        return ServerVersion(o.text("name") ?: "Outis", o.text("version").orEmpty(), o.text("build").orEmpty(), o.text("source_commit").orEmpty(), o.text("source_url").orEmpty(), o.int("api_level"))
    }

    /** Log levels of the web's filter (settings/admin.js:2231-2244): a line matches " - LEVEL - "; ERROR also takes CRITICAL. */
    fun filterLogs(lines: List<String>, level: String?, query: String): List<String> = lines.filter { l ->
        val lv = level == null || l.contains(" - $level - ") || (level == "ERROR" && l.contains(" - CRITICAL - "))
        lv && (query.isBlank() || l.contains(query, ignoreCase = true))
    }

    /** The web's token scope choices on create (index.html `#adm-tokenScopes`). */
    val TOKEN_PROFILES = listOf(
        "chat" to "Chat (default)",
        "agent:run" to "Agent run (/api/v1/run only)",
        "log:write" to "Session log (/api/v1/log only)",
    )

    /** src/app/routes/api_tokens.py `ALLOWED_SCOPES`. */
    val TOKEN_SCOPES = listOf("chat", "contacts:read", "agent:run", "log:write")

    /** src/automations/webhooks.py:22 `ALLOWED_EVENTS`, in the web's order. */
    val WEBHOOK_EVENTS = listOf("chat.completed", "chat.message", "session.created")

    /** core/auth.py:24 privilege switches with the web's labels (settings/admin.js:44-51). */
    val PRIVILEGES = listOf(
        Triple("can_use_agent", "Agent mode", true),
        Triple("can_use_bash", "Shell / Python / Files", false),
        Triple("can_use_documents", "Document editor", true),
        Triple("can_use_research", "Research", true),
        Triple("can_generate_images", "Image generation", true),
        Triple("can_manage_memory", "Memory & skills", true),
    )

    fun privilegeOn(priv: JsonObject, key: String, default: Boolean): Boolean = priv.bool(key, default)
}

class AdminApi(private val api: OutisApi) {
    private suspend fun json(path: String, params: Map<String, Any?> = emptyMap()): JsonElement = api.get(path, params).jsonElement()


    /** `GET /api/model-hosts[?refresh=1]` (src/models/routes/hosts.py:118-133); refresh = Check now. */
    suspend fun hosts(refresh: Boolean = false): HostsView = AdminParse.hosts(json("/api/model-hosts", if (refresh) mapOf("refresh" to 1) else emptyMap()))

    /** `GET /api/model-hosts/{id}?refresh=1` (src/models/routes/hosts.py:192-197): Check one host. */
    suspend fun checkHost(id: String): HostRow = AdminParse.host(json("/api/model-hosts/$id", mapOf("refresh" to 1)) as JsonObject)

    /**
     * `POST /api/model-hosts/{id}/load|unload|switch {model}` (src/models/routes/hosts.py:231-256). An action the
     * runtime cannot do answers 200 `{ok:false, error}`; that error is thrown.
     */
    suspend fun hostAction(id: String, action: String, model: String) {
        val o = api.postJson("/api/model-hosts/$id/$action", buildJsonObject { put("model", model) }).jsonElement() as? JsonObject
        if (o != null && (o["ok"] as? JsonPrimitive)?.booleanOrNull == false) {
            error((o["error"] as? JsonPrimitive)?.content ?: "Not supported here")
        }
    }

    /** `PATCH /api/model-hosts/{id}/options {key: value}` (src/models/routes/hosts.py:199-229) -> the host. */
    suspend fun hostOption(id: String, key: String, value: JsonElement): HostRow =
        AdminParse.host(api.patchJson("/api/model-hosts/$id/options", JsonObject(mapOf(key to value))).jsonElement() as JsonObject)


    /** `GET /api/model-hosts/{id}/profile[?wake=true]`: an asleep host answers [ProfileState.Asleep] unless [wake]. */
    suspend fun profile(id: String, wake: Boolean = false): ProfileState = ModelSettingsLogic.state(
        api.send(HttpMethod.Get, "/api/model-hosts/$id/profile", params = if (wake) mapOf("wake" to "true") else emptyMap(),
            timeoutMs = if (wake) ModelSettingsLogic.WAKE_TIMEOUT_MS else null).jsonElement(),
    )

    /** `POST .../profile` (only the changed keys) -> restarting; `{ok:false}` (no control) is thrown. */
    suspend fun setProfile(id: String, changes: JsonObject): Boolean = saveProfile(id, changes).restarting

    /** `POST .../profile` -> restarting now, or waiting for the start in progress (one restart after it). */
    suspend fun saveProfile(id: String, changes: JsonObject): ProfileSaved {
        val o = api.send(HttpMethod.Post, "/api/model-hosts/$id/profile", changes, timeoutMs = ModelSettingsLogic.WAKE_TIMEOUT_MS).jsonElement() as? JsonObject
        if (o != null && (o["ok"] as? JsonPrimitive)?.booleanOrNull == false) error((o["error"] as? JsonPrimitive)?.content ?: "Not supported")
        return ModelSettingsLogic.saved(o)
    }


    /** `GET .../presets`: this host's saved presets. */
    suspend fun savedPresets(id: String): List<SavedPreset> = ModelSettingsLogic.savedPresets(api.get("/api/model-hosts/$id/presets").jsonElement())

    /** `POST .../presets {name, model?, profile?}`: [model] = that model's preset (else the server's router keys + host options). */
    suspend fun savePreset(id: String, name: String, profile: JsonObject?, model: String? = null) {
        api.postJson("/api/model-hosts/$id/presets", JsonObject(buildMap {
            put("name", JsonPrimitive(name)); model?.let { put("model", JsonPrimitive(it)) }; profile?.let { put("profile", it) }
        }))
    }


    /** `PATCH .../presets/{p} {profile}`: new values, kept to the preset's scope. */
    suspend fun presetValues(id: String, preset: String, profile: JsonObject) {
        api.patchJson("/api/model-hosts/$id/presets/$preset", JsonObject(mapOf("profile" to profile)))
    }

    /** `PUT .../presets/builtin/{p} {model, profile}`: a built-in preset's values for that model. */
    suspend fun saveBuiltinPreset(id: String, preset: String, model: String, profile: JsonObject) {
        api.send(HttpMethod.Put, "/api/model-hosts/$id/presets/builtin/$preset",
            JsonObject(mapOf("model" to JsonPrimitive(model), "profile" to profile)))
    }

    /** `DELETE .../presets/builtin/{p}?model=`: Reset to default. */
    suspend fun resetBuiltinPreset(id: String, preset: String, model: String) {
        api.send(HttpMethod.Delete, "/api/model-hosts/$id/presets/builtin/$preset", params = mapOf("model" to model))
    }

    /** `POST .../profile/model {model, action: load|unload}` -> the router's state word (queued in the background). */
    suspend fun modelAction(id: String, model: String, action: String): String {
        val o = api.send(HttpMethod.Post, "/api/model-hosts/$id/profile/model",
            JsonObject(mapOf("model" to JsonPrimitive(model), "action" to JsonPrimitive(action))),
            timeoutMs = ModelSettingsLogic.WAKE_TIMEOUT_MS).jsonElement() as? JsonObject
        if (o != null && (o["ok"] as? JsonPrimitive)?.booleanOrNull == false) error((o["error"] as? JsonPrimitive)?.content ?: "Not supported")
        return (o?.get("state") as? JsonPrimitive)?.takeIf { it !is JsonNull }?.content.orEmpty()
    }

    /** `POST .../profile/sleep {model}`: suspends a loaded model now. */
    suspend fun sleepModel(id: String, model: String) {
        val o = api.send(HttpMethod.Post, "/api/model-hosts/$id/profile/sleep", JsonObject(mapOf("model" to JsonPrimitive(model))),
            timeoutMs = ModelSettingsLogic.WAKE_TIMEOUT_MS).jsonElement() as? JsonObject
        if (o != null && (o["ok"] as? JsonPrimitive)?.booleanOrNull == false) error((o["error"] as? JsonPrimitive)?.content ?: "Not supported")
    }

    /** `POST .../history/forget {model?}` (none: every model): the room estimator relearns; [Forgotten.batch] undoes it. */
    suspend fun forgetHistory(id: String, model: String): Forgotten {
        val body = if (model.isEmpty()) JsonObject(emptyMap()) else JsonObject(mapOf("model" to JsonPrimitive(model)))
        val o = api.send(HttpMethod.Post, "/api/model-hosts/$id/history/forget", body,
            timeoutMs = ModelSettingsLogic.WAKE_TIMEOUT_MS).jsonElement() as? JsonObject
        if (o != null && (o["ok"] as? JsonPrimitive)?.booleanOrNull == false) error((o["error"] as? JsonPrimitive)?.content ?: "Not supported")
        val batch = (o?.get("batch") as? JsonPrimitive)?.takeIf { it !is JsonNull }?.content
        return Forgotten((o?.get("forgotten") as? JsonPrimitive)?.intOrNull ?: 0, batch)
    }

    /** `POST .../history/restore {batch}`: Undo of [forgetHistory]; answers how many records came back. */
    suspend fun restoreHistory(id: String, batch: String): Int {
        val o = api.send(HttpMethod.Post, "/api/model-hosts/$id/history/restore", JsonObject(mapOf("batch" to JsonPrimitive(batch))),
            timeoutMs = ModelSettingsLogic.WAKE_TIMEOUT_MS).jsonElement() as? JsonObject
        if (o != null && (o["ok"] as? JsonPrimitive)?.booleanOrNull == false) error((o["error"] as? JsonPrimitive)?.content ?: "Not supported")
        return (o?.get("restored") as? JsonPrimitive)?.intOrNull ?: 0
    }

    suspend fun renamePreset(id: String, preset: String, name: String) {
        api.patchJson("/api/model-hosts/$id/presets/$preset", JsonObject(mapOf("name" to JsonPrimitive(name))))
    }

    suspend fun deletePreset(id: String, preset: String) { api.delete("/api/model-hosts/$id/presets/$preset") }

    /** `POST .../presets/{p}/apply`: writes it through the normal paths; a profile change restarts the server. */
    suspend fun applyPreset(id: String, preset: String) {
        val o = api.send(HttpMethod.Post, "/api/model-hosts/$id/presets/$preset/apply", JsonObject(emptyMap()), timeoutMs = ModelSettingsLogic.WAKE_TIMEOUT_MS).jsonElement() as? JsonObject
        if (o != null && (o["ok"] as? JsonPrimitive)?.booleanOrNull == false) error((o["error"] as? JsonPrimitive)?.content ?: "Not supported")
    }

    /** `POST .../autofit/restore`: Try full size again (configured values back, started when stopped). */
    suspend fun restoreFullSize(id: String) {
        val o = api.send(HttpMethod.Post, "/api/model-hosts/$id/autofit/restore", JsonObject(emptyMap()), timeoutMs = ModelSettingsLogic.WAKE_TIMEOUT_MS).jsonElement() as? JsonObject
        if (o != null && (o["ok"] as? JsonPrimitive)?.booleanOrNull == false) error((o["error"] as? JsonPrimitive)?.content ?: "Not supported")
    }

    suspend fun dismissAutofit(id: String) { api.delete("/api/model-hosts/$id/autofit") }

    /** `POST .../profile/start`: Start again after a failed start (control endpoint: reset-failed + start). */
    suspend fun startAgain(id: String) {
        val o = api.send(HttpMethod.Post, "/api/model-hosts/$id/profile/start", JsonObject(emptyMap()), timeoutMs = ModelSettingsLogic.WAKE_TIMEOUT_MS).jsonElement() as? JsonObject
        if (o != null && (o["ok"] as? JsonPrimitive)?.booleanOrNull == false) error((o["error"] as? JsonPrimitive)?.content ?: "Not supported")
    }

    /** `POST .../profile/fit`: a real test start (server 330 s limit, plus a wake) -> the measurement. */
    suspend fun fitProfile(id: String, profile: JsonObject): ProfileMemory {
        val o = api.send(HttpMethod.Post, "/api/model-hosts/$id/profile/fit", profile, timeoutMs = ModelSettingsLogic.FIT_TIMEOUT_MS).jsonElement() as? JsonObject
        if (o != null && (o["ok"] as? JsonPrimitive)?.booleanOrNull == false) error((o["error"] as? JsonPrimitive)?.content ?: "Not supported")
        return ModelSettingsLogic.memory(o?.get("fit")) ?: error("The fit answer had no result.")
    }

    /** `POST /api/model-hosts/{id}/estimate {model, profile}`: the room estimate of [model] with [profile] over its settings (never wakes the host). */
    suspend fun roomEstimate(id: String, model: String, profile: JsonObject): RoomEstimate? =
        RoomEstimateLogic.parse(api.postJson("/api/model-hosts/$id/estimate",
            JsonObject(mapOf("model" to JsonPrimitive(model), "profile" to profile))).jsonElement())

    /** `PATCH /api/model-endpoints/{id} {is_enabled}` (src/models/routes/models.py:2838) for a host; no body toggles (Cloud APIs). */
    suspend fun setEndpointEnabled(id: String, enabled: Boolean?) {
        api.patchJson("/api/model-endpoints/$id", enabled?.let { buildJsonObject { put("is_enabled", it) } })
    }

    /** `GET /api/model-endpoints/{id}/dependents` (src/models/routes/models.py:2931): what a delete unsets. */
    suspend fun dependents(id: String): List<String> =
        ((json("/api/model-endpoints/$id/dependents") as? JsonObject)?.get("dependents") as? JsonArray).orEmpty().mapNotNull { (it as? JsonPrimitive)?.content }

    /** `DELETE /api/model-endpoints/{id}` (src/models/routes/models.py:1495). */
    suspend fun deleteEndpoint(id: String) {
        api.delete("/api/model-endpoints/$id")
    }

    /** `GET /api/discover` (src/models/routes/models.py:2062): Scan network. */
    suspend fun discover(): List<DiscoveredHost> = AdminParse.discovered(api.send(HttpMethod.Get, "/api/discover", timeoutMs = 60_000).jsonElement())

    /** `POST /api/model-hosts/test` (src/models/routes/hosts.py:167-190) -> the status line. */
    suspend fun testHost(baseUrl: String, apiKey: String, runtime: String, name: String): String {
        val o = api.send(
            HttpMethod.Post, "/api/model-hosts/test",
            buildJsonObject { put("base_url", baseUrl); put("api_key", apiKey); put("api_key_env", ""); put("runtime", runtime); put("wake_proxy", false); put("name", name) },
            timeoutMs = 60_000,
        ).jsonElement() as? JsonObject
        val st = o?.get("status") as? JsonObject
        val state = (st?.get("state") as? JsonPrimitive)?.content ?: "unknown"
        val err = (st?.get("error") as? JsonPrimitive)?.content?.takeIf { it.isNotBlank() && it != "null" }
        val n = (st?.get("models") as? JsonArray)?.size ?: 0
        return if (state == "up") "Up · $n model${if (n == 1) "" else "s"}" else "Not reachable" + (err?.let { ": $it" } ?: "")
    }

    /**
     * `POST /api/model-endpoints` (multipart; src/models/routes/models.py:2131-2150), as the wizard finishers do
     * (static/js/settings/wizards/finishers.js:559-618): a host is `endpoint_kind=local`, a cloud API `endpoint_kind=api`.
     */
    suspend fun createEndpoint(fields: Map<String, String>): String {
        val o = api.postMultipart("/api/model-endpoints", fields).jsonElement() as? JsonObject
        return (o?.get("id") as? JsonPrimitive)?.content.orEmpty()
    }

    /** `POST /api/model-endpoints/test` form (finishers.js:593-618) -> `{online, models, ping_error}` as a line and ok. */
    suspend fun testCloud(baseUrl: String, apiKey: String): Pair<String, Boolean> {
        val o = api.postMultipart(
            "/api/model-endpoints/test",
            mapOf("base_url" to baseUrl, "api_key" to apiKey, "endpoint_kind" to "api", "model_refresh_timeout" to "30"),
        ).jsonElement() as? JsonObject
        val online = (o?.get("online") as? JsonPrimitive)?.booleanOrNull ?: false
        val n = (o?.get("models") as? JsonArray)?.size ?: 0
        val err = (o?.get("ping_error") as? JsonPrimitive)?.content?.takeIf { it.isNotBlank() && it != "null" }
        return (if (online) "Online · $n model${if (n == 1) "" else "s"}" else "Not reachable" + (err?.let { ": $it" } ?: "")) to online
    }

    suspend fun endpoints(): List<EndpointRow> = AdminParse.endpoints(json("/api/model-endpoints"))

    /** `GET /api/model-endpoints/{id}/models[?refresh=true&refresh_timeout=n]` (src/models/routes/models.py:2471). */
    suspend fun models(id: String, refresh: Boolean = false): Pair<List<EndpointModel>, String?> {
        val r = if (refresh) api.send(HttpMethod.Get, "/api/model-endpoints/$id/models", params = mapOf("refresh" to "true", "refresh_timeout" to 60), timeoutMs = 90_000)
        else api.get("/api/model-endpoints/$id/models")
        val warn = r.headers["X-Model-Refresh-Warning"]?.takeIf { it.isNotBlank() }
        val failed = r.headers["X-Model-Refresh-Status"] == "failed"
        return AdminParse.models(r.jsonElement()) to (warn ?: if (failed) "Refresh failed" else null)
    }

    /** `PATCH /api/model-endpoints/{id}/models` (src/models/routes/models.py:2537): hidden / pinned_models / aliases / model_tool_modes / reasoning_defaults / output_caps / model_slots / sampling. */
    suspend fun patchModels(id: String, body: JsonObject): JsonElement =
        api.patchJson("/api/model-endpoints/$id/models", body).jsonElement()

    /** `GET /api/model-endpoints/{id}/catalog-search?q=&page=&per_page=50` (src/models/routes/models.py:2633; admin only, Featherless). */
    suspend fun catalogSearch(id: String, q: String, page: Int): CatalogPage =
        AdminParse.catalog(json("/api/model-endpoints/$id/catalog-search", mapOf("q" to q, "page" to page, "per_page" to 50)))

    /** `GET /api/model-endpoints/probe-local` (src/models/routes/models.py:1861) -> id to alive. */
    suspend fun probeLocal(): Map<String, Boolean> = (json("/api/model-endpoints/probe-local") as? JsonObject).orEmpty()
        .mapValues { (_, v) -> ((v as? JsonObject)?.get("alive") as? JsonPrimitive)?.booleanOrNull ?: false }

    /** One endpoint's model refresh, as the web's Probe (settings/admin.js:1500-1560); false when it failed. */
    suspend fun probe(id: String): Boolean = attempt {
        val r = api.send(HttpMethod.Get, "/api/model-endpoints/$id/models", params = mapOf("refresh" to "true", "refresh_timeout" to 20), timeoutMs = 40_000)
        r.headers["X-Model-Refresh-Status"] != "failed"
    }.getOrDefault(false)

    suspend fun roles(): List<RoleChain> = AdminParse.roles(json("/api/model-hosts/roles"))

    suspend fun primaryHost(): PrimaryHost? = AdminParse.primary(json("/api/model-hosts/roles"))

    suspend fun saveRole(body: JsonObject): List<RoleChain> = AdminParse.roles(api.postJson("/api/model-hosts/roles", body).jsonElement())

    suspend fun reindexStatus(): ReindexStatus = AdminParse.reindex(json("/api/reindex"))

    /** `POST /api/reindex {reason}` (src/models/routes/reindex.py:19-40). */
    suspend fun reindex(reason: String) {
        api.postJson("/api/reindex", buildJsonObject { put("reason", reason) })
    }

    suspend fun users(): List<UserRow> = AdminParse.users(json("/api/auth/users"))

    /** `GET /api/auth/status` -> `signup_enabled` (src/app/routes/auth.py:490). */
    suspend fun signupEnabled(): Boolean = ((json("/api/auth/status") as? JsonObject)?.get("signup_enabled") as? JsonPrimitive)?.booleanOrNull ?: false

    /** `PUT /api/auth/open-signup {enabled}` (src/app/routes/auth.py:974). */
    suspend fun setSignup(on: Boolean) {
        api.putJson("/api/auth/open-signup", buildJsonObject { put("enabled", on) })
    }

    suspend fun addUser(name: String, password: String, admin: Boolean) {
        api.postJson("/api/auth/users", buildJsonObject { put("username", name.trim()); put("password", password); put("is_admin", admin) })
    }

    /** `PUT /api/auth/users/{u}/rename` -> `renamed_self` (src/app/routes/auth.py:653). */
    suspend fun renameUser(old: String, new: String): Boolean {
        val o = api.putJson("/api/auth/users/$old/rename", buildJsonObject { put("username", new.trim()) }).jsonElement() as? JsonObject
        return (o?.get("renamed_self") as? JsonPrimitive)?.booleanOrNull ?: false
    }

    suspend fun setUserPassword(user: String, password: String) {
        api.putJson("/api/auth/users/$user/password", buildJsonObject { put("new_password", password) })
    }

    suspend fun setUserAdmin(user: String, admin: Boolean) {
        api.putJson("/api/auth/users/$user/admin", buildJsonObject { put("is_admin", admin) })
    }

    /** `DELETE /api/auth/users {username}` -> to the Trash (src/app/routes/auth.py:983). */
    suspend fun removeUser(user: String) {
        api.delete("/api/auth/users", buildJsonObject { put("username", user) })
    }

    /** Trash restore of a removed user, the web's Undo (`POST /api/trash/users/{u}/restore`, src/data/routes/trash.py:66). */
    suspend fun restoreUser(user: String) {
        api.postJson("/api/trash/users/$user/restore")
    }

    /** `PUT /api/auth/users/{u}/privileges` partial dict (src/app/routes/auth.py:642) -> the privileges. */
    suspend fun setPrivileges(user: String, body: JsonObject): JsonObject =
        ((api.putJson("/api/auth/users/$user/privileges", body).jsonElement() as? JsonObject)?.get("privileges") as? JsonObject) ?: body

    suspend fun tokens(): List<TokenRow> = AdminParse.tokens(json("/api/tokens"))

    /** `POST /api/tokens` form `name`, `scopes` (src/app/routes/api_tokens.py:113) -> the token, shown once. */
    suspend fun createToken(name: String, scopes: String): String {
        val o = api.postMultipart("/api/tokens", mapOf("name" to name.trim(), "scopes" to scopes)).jsonElement() as? JsonObject
        return (o?.get("token") as? JsonPrimitive)?.content.orEmpty()
    }

    /** The same `POST /api/tokens` (src/app/routes/api_tokens.py:144-150): (id, token); the token is shown once. */
    suspend fun createTokenWithId(name: String, scopes: String): Pair<String, String> {
        val o = api.postMultipart("/api/tokens", mapOf("name" to name.trim(), "scopes" to scopes)).jsonElement() as? JsonObject
        return (o?.get("id") as? JsonPrimitive)?.content.orEmpty() to (o?.get("token") as? JsonPrimitive)?.content.orEmpty()
    }

    suspend fun patchToken(id: String, body: JsonObject) {
        api.patchJson("/api/tokens/$id", body)
    }

    suspend fun revokeToken(id: String) {
        api.delete("/api/tokens/$id")
    }

    suspend fun webhooks(): List<WebhookRow> = AdminParse.webhooks(json("/api/webhooks"))

    suspend fun addWebhook(name: String, url: String, secret: String, events: List<String>) {
        api.postMultipart("/api/webhooks", mapOf("name" to name.trim(), "url" to url.trim(), "secret" to secret, "events" to events.joinToString(",")))
    }

    suspend fun testWebhook(id: String) {
        api.postJson("/api/webhooks/$id/test")
    }

    /** `PATCH /api/webhooks/{id}` toggles active (src/automations/routes/webhooks.py:156). */
    suspend fun toggleWebhook(id: String) {
        api.patchJson("/api/webhooks/$id")
    }

    suspend fun deleteWebhook(id: String) {
        api.delete("/api/webhooks/$id")
    }

    /** `GET /api/diagnostics/logs?limit=n` (src/app/routes/diagnostics.py:50). */
    suspend fun logs(limit: Int): List<String> =
        ((json("/api/diagnostics/logs", mapOf("limit" to limit)) as? JsonObject)?.get("logs") as? JsonArray).orEmpty().mapNotNull { (it as? JsonPrimitive)?.content }

    suspend fun version(): ServerVersion = AdminParse.version(json("/api/version"))
}

/** Answer of [AdminApi.forgetHistory]: records moved aside and the batch that restores them (null: none). */
data class Forgotten(val forgotten: Int, val batch: String?)
