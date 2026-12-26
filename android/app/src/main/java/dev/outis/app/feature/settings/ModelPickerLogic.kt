package dev.outis.app.feature.settings

import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull


/** One model of one endpoint; [route] is the `model_settings:<route>` suffix. An empty [model] = the host's Server page. */
data class ModelKey(val endpointId: String, val model: String) {
    val route: String get() = endpointId + SEP + model
    val isServer: Boolean get() = model.isEmpty()

    companion object {
        private const val SEP = "::"

        /** `endpoint::model`; a bare id or `endpoint::` (a host link) has no model. */
        fun parse(route: String?): Pair<String, String?>? {
            val r = route?.trim().orEmpty()
            if (r.isEmpty()) return null
            val i = r.indexOf(SEP)
            return if (i < 0) r to null else r.substring(0, i) to r.substring(i + SEP.length).ifEmpty { null }
        }
    }
}

/** A picker entry: the model row, its endpoint, and the managed host serving it (null = cloud / unmanaged). */
data class PickerModel(
    val key: ModelKey,
    val row: EndpointModel,
    val endpointName: String,
    val local: Boolean,
    val hostId: String?,
    val controlPort: Int,
) {
    val name: String get() = row.alias.ifBlank { row.display }
    val hasServerProfile: Boolean get() = hostId != null && controlPort > 0
}

/** [hostId] set = a managed local host: its Server page comes first. */
data class PickerGroup(
    val endpointId: String, val name: String, val local: Boolean, val models: List<PickerModel>,
    val hostId: String? = null, val controlPort: Int = 0, val ninfer: Boolean = false,
) {
    val serverKey: ModelKey? get() = hostId?.let { ModelKey(endpointId, "") }
    val hasServerProfile: Boolean get() = hostId != null && controlPort > 0
}

/** Host options a model page shows (shared by every model of that host). */
data class HostModelOptions(
    val contextWindow: Int,
    val reasoningLevels: String,
    val preserveThinking: String,
    val strictRoleOrder: Boolean,
    val visionMaxTokens: Int,
    val qwenRouteThinking: String = "auto",
)

object ModelPickerLogic {
    /**
     * Picker groups: enabled endpoints, their shown models ([EndpointModel.on]), local hosts first; [keep] stays
     * listed even when hidden (the page being edited). A managed host is listed with no shown model (its Server page).
     */
    fun groups(endpoints: List<EndpointRow>, models: Map<String, List<EndpointModel>>, hosts: List<HostRow>, keep: ModelKey? = null): List<PickerGroup> {
        val byId = hosts.associateBy { it.id }
        return endpoints.filter { it.enabled }.mapNotNull { e ->
            val host = byId[e.id]
            val local = e.host || host != null
            val port = host?.let(ModelSettingsLogic::controlPort) ?: 0
            val rows = models[e.id].orEmpty().filter { it.on || (keep != null && keep.endpointId == e.id && keep.model == it.id) }
            if (rows.isEmpty() && host == null) return@mapNotNull null
            PickerGroup(e.id, e.name, local, rows.map { PickerModel(ModelKey(e.id, it.id), it, e.name, local, host?.id, port) },
                hostId = host?.id, controlPort = port, ninfer = host?.let(ModelSettingsLogic::isNinfer) ?: false)
        }.sortedBy { if (it.local) 0 else 1 }
    }

    fun find(groups: List<PickerGroup>, key: ModelKey?): PickerModel? =
        key?.let { k -> groups.firstOrNull { it.endpointId == k.endpointId }?.models?.firstOrNull { it.key == k } }

    /** A group's first page: a host's Server page, else its first model. */
    private fun first(g: PickerGroup?): ModelKey? = g?.serverKey ?: g?.models?.firstOrNull()?.key

    /** Settings arg of the Model settings shortcut: the chat's (endpoint, model) page, else Settings > Models (first host's Server page). */
    fun chatRoute(chat: Pair<String, String>?): String =
        chat?.takeIf { it.second.isNotBlank() }?.let { "$MODEL_SETTINGS:" + ModelKey(it.first, it.second).route } ?: MODEL_SETTINGS

    /** The page a route opens: that model, else that endpoint's first page (a host link: its Server page), else the first of all. */
    fun pick(groups: List<PickerGroup>, route: String?): ModelKey? {
        val (ep, model) = ModelKey.parse(route) ?: return first(groups.firstOrNull())
        val g = groups.firstOrNull { it.endpointId == ep }
            ?: groups.firstOrNull { ep.isEmpty() && it.models.any { m -> m.key.model == model } }
        return g?.models?.firstOrNull { it.key.model == model }?.key
            ?: first(g)
            ?: first(groups.firstOrNull())
    }

    /** The host group of a Server page key. */
    fun server(groups: List<PickerGroup>, key: ModelKey?): PickerGroup? =
        key?.takeIf { it.isServer }?.let { k -> groups.firstOrNull { it.endpointId == k.endpointId && it.hostId != null } }

    /** Groups filtered by a search over model id, name and endpoint name. */
    fun filter(groups: List<PickerGroup>, query: String): List<PickerGroup> {
        val q = query.trim()
        if (q.isEmpty()) return groups
        return groups.mapNotNull { g ->
            val hit = g.name.contains(q, true)
            val ms = if (hit) g.models else g.models.filter { it.key.model.contains(q, true) || it.name.contains(q, true) }
            if (ms.isEmpty()) null else g.copy(models = ms)
        }
    }

    /** Labels of the roles this model is configured for, in the server's role order. */
    fun rolesFor(key: ModelKey, roles: Map<String, RoleStep>, labels: Map<String, String>): List<String> =
        roles.filter { (_, s) -> s.endpointId == key.endpointId && s.model == key.model }.keys.map { labels[it] ?: humanise(it) }

    /** Host settings' model list: (key, name) per model the host reports. */
    fun hostModels(host: HostRow): List<Pair<ModelKey, String>> =
        host.models.map { ModelKey(host.id, it.id) to (it.display ?: it.id) }

    fun hostOptions(h: HostRow): HostModelOptions {
        val o = h.options
        fun n(k: String) = (o[k] as? JsonPrimitive)?.contentOrNull?.toDoubleOrNull()?.toInt() ?: 0
        fun t(k: String) = (o[k] as? JsonPrimitive)?.takeIf { it.isString }?.contentOrNull.orEmpty()
        return HostModelOptions(
            contextWindow = n("context_window"),
            reasoningLevels = t("reasoning_levels"),
            preserveThinking = t("preserve_thinking").ifEmpty { "auto" },
            strictRoleOrder = (o["strict_role_order"] as? JsonPrimitive)?.booleanOrNull == true,
            visionMaxTokens = n("vision_max_tokens"),
            qwenRouteThinking = t("qwen_route_thinking").ifEmpty { "auto" },
        )
    }

    fun whereText(m: PickerModel): String = (if (m.local) "Local" else "Cloud") + " · " + m.endpointName

    const val NO_MODELS = "No models shown in the pickers."
    const val NO_MODELS_BODY = "Turn models on under Shown in pickers, or add a host or cloud API in Settings > Hosts."
    const val HOST_OPTIONS_FOOTER = "Shared by every model on this host."
    const val SERVER_ROW = "Context, vision, chat caches, thinking: every model on this host"
    const val SHOWN_LIST_ROW = "Per host or API: which models the pickers offer"
    const val KEEP_THINKING_HELP = "On: earlier turns keep their thinking, the next turn reuses the cache, and the context fills sooner. Off: the template drops earlier thinking, so each new turn reprocesses the previous turn from its first thinking block; this saves context (Auto = On)"
    const val QUICK_TURNS_HELP = "Qwen tool-router models on this host: Auto turns thinking off for quick personal-tool turns (email, notes, tasks)"

    /** A fixed context window set earlier on a host the profile now sets. */
    fun contextWarning(tokens: Int): String =
        "A fixed context window of ${"%,d".format(tokens)} tokens is set for this host; it wins over the server's own report."
    const val NO_ROLES = "No role uses this model."
}
