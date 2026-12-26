package dev.outis.app.feature.settings

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull
import java.util.Locale
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt
import kotlin.math.sqrt


/** A profile: contract key -> number, bool or word (src/models/hosts.py `clean_profile`). */
typealias Profile = Map<String, JsonPrimitive>

/** `limits[key]` of the GET answer (`model_hosts._limits`: the host's `checks`; max_context's max is the model's
 * native context). [zero] = 0 also allowed below [min]; [values] = an enum's choices (spec, cache_mode, ...). */
data class FieldLimit(val min: Int, val max: Int, val step: Int, val zero: Boolean = false, val values: List<String> = emptyList())

/** A start's or a test fit's VRAM plan (`model_hosts._clean_memory`), also a history row and a fit answer. */
data class ProfileMemory(
    /** true / false = memory verdict; null = the start failed for another reason ([failure] options | startup, [error]). */
    val fits: Boolean?,
    val source: String? = null,
    val at: String? = null,
    val profile: Profile = emptyMap(),
    val numbers: Map<String, Int> = emptyMap(),
    val error: String? = null,
    val failure: String? = null,
    /** NInfer-all router: the model the record belongs to. */
    val model: String? = null,
) {
    fun n(key: String): Int? = numbers[key]
}

/** Room estimate `host_ram` (src/models/profile_estimate.py `host_ram`): pinned host RAM of the profile; [warn] past half the GPU machine's RAM. */
data class HostRam(val pinnedMib: Int, val totalMib: Int?, val warn: Boolean, val text: String)

/** The room estimate's answer for the form: [room] null with [error] = the estimate failed (verdict unknown). */
data class RoomAnswer(val room: RoomEstimate?, val error: String? = null)

/** View `startup`: which model a start loads; [setting] = "last_used" or a pinned catalogue key. */
data class StartupInfo(
    val setting: String? = null,
    val lastUsed: String? = null,
    val lastUsedAt: String? = null,
    val lastUsedVia: String? = null,
    val next: String? = null,
    val nextRule: String? = null,
    val current: String? = null,
    val currentRule: String? = null,
)

/** A built-in preset of one model (src/models/presets.py `builtin_rows`): long | vision | max, values editable. */
data class BuiltinPreset(
    val id: String,
    val name: String,
    val label: String,
    val summary: String,
    val profile: Profile,
    val defaultProfile: Profile = emptyMap(),
    val edited: Boolean = false,
)

/** A catalogue model of the view (`models[]`, src/models/hosts.py `_clean_model`); [state] null = server not running. */
data class CatalogueModel(
    val key: String,
    val alias: String? = null,
    val present: Boolean? = null,
    val servable: Boolean? = null,
    val problem: String? = null,
    val nativeContext: Int? = null,
    val kvDtypes: List<String> = emptyList(),
    val spec: List<String> = emptyList(),
    val cacheModes: List<String> = emptyList(),
    val suspend: Boolean = false,
    val settings: Profile = emptyMap(),
    val runningSettings: Profile? = null,
    val state: String? = null,
    val failed: Boolean = false,
    val error: String? = null,
    val memory: ProfileMemory? = null,
    val presets: List<BuiltinPreset> = emptyList(),
    /** Per-model engine switches its family takes (`options`); null = not sent. */
    val options: List<String>? = null,
    /** Profile keys its family never uses (`hidden_keys`): the form hides them. */
    val hiddenKeys: List<String> = emptyList(),
    /** Engine family (`family`): Inkling 2 gives each request its own window, Qwen a shared pool. */
    val family: String? = null,
    /** Ranges its family narrows beyond the host's checks (`limits`, Inkling prefill chunk 512..4096). */
    val limits: Map<String, FieldLimit> = emptyMap(),
    /** Why it won't load with its settings (engine numbers or the estimate); null = none. */
    val loadWarning: String? = null,
)

/** The view's `router` block: which models the running server has loaded, asleep, loading ... */
data class RouterInfo(
    val running: Boolean = false,
    val modelsMax: Int? = null,
    val loaded: List<String> = emptyList(),
    val loading: List<String> = emptyList(),
    val sleeping: List<String> = emptyList(),
    val unloading: List<String> = emptyList(),
    val failed: List<String> = emptyList(),
)

/** A model's one-word state (keys of `usage.model_states`) plus its extra line (error, problem, hint). */
data class ModelStateLine(val state: String, val word: String, val detail: String? = null, val bad: Boolean = false)

/** What a model row offers now. */
enum class ModelAction(val label: String) {
    LOAD("Load"), WAKE("Wake"), SLEEP("Sleep"), UNLOAD("Unload"),
    PIN("Always start with this"), UNPIN("Start with last used"),
}

/** A load / wake / sleep / unload the user started: shown at once, ended by the server's state, a failure or the wait. */
data class PendingLoad(
    val model: String,
    val action: ModelAction,
    val startedMs: Long,
    val text: String,
    val failedBefore: Boolean = false,
    val seenBusy: Boolean = false,
)

/** How a [PendingLoad] stands after a read. */
sealed interface PendingOutcome {
    data object Busy : PendingOutcome
    data object Done : PendingOutcome
    data class Failed(val text: String) : PendingOutcome
}

/** `phase` of the GET answer (src/models/hosts.py `_phase`): stopped | starting | restoring | ready | stopping | failed | unknown. */
data class RuntimePhase(
    val phase: String,
    val restored: Int? = null,
    val restoreTotal: Int? = null,
    val restartPending: Boolean = false,
    val startLimit: Boolean = false,
    val reason: String? = null,
)

/** `host_memory` of the GET answer: the GPU machine's RAM (pinned = host caches locked now). */
data class HostMemory(val totalMib: Int?, val availableMib: Int?, val pinnedMib: Int?,
                      /** `pinned_all.warning`: every servable model's pinned RAM at once does not fit. */
                      val pinnedAllWarning: String? = null)

/** A profile POST's answer: restarting now, or kept for one restart after the start in progress. */
data class ProfileSaved(val restarting: Boolean, val restartPending: Boolean)

/** The GET answer (`model_hosts._profile_view` + `_with_estimate`). */
data class ProfileView(
    val profile: Profile,
    val runningProfile: Profile?,
    val pending: Boolean,
    val running: Boolean,
    val restarting: Boolean,
    val runtime: String,
    val modelId: String,
    val nativeContext: Int?,
    val kvDtypes: List<String>,
    val memory: ProfileMemory?,
    val history: List<ProfileMemory>,
    val problems: List<String>,
    val limits: Map<String, FieldLimit>,
    val presets: List<BuiltinPreset>,
    val phase: RuntimePhase? = null,
    val hostMemory: HostMemory? = null,
    val autofit: AutoFit? = null,
    /** NInfer-all router: models loaded / asleep now (view `router`). */
    val loaded: List<String> = emptyList(),
    val sleeping: List<String> = emptyList(),
    /** Keys the profile's model and cache mode ignore (shown dimmed). */
    val inactiveKeys: List<String> = emptyList(),
    /** Catalogue: one row per model of the host; empty on a single-model server. */
    val models: List<CatalogueModel> = emptyList(),
    val router: RouterInfo? = null,
    /** Keys of the startup model's `checks` (engine switches it takes). */
    val checks: Set<String> = emptySet(),
    val startup: StartupInfo? = null,
)

/** Auto-fit state (src/models/autofit.py `public`): retrying / reduced / gave_up, its line and what it tried. */
data class AutoFit(val state: String, val text: String, val tried: List<String>)

/** A saved preset (src/models/presets.py `_public`): [scope] model (of [model]) | server | all. */
data class SavedPreset(val id: String, val name: String, val summary: String, val profile: Profile, val scope: String = "all", val model: String = "")

/** What `GET .../profile` answered. */
sealed interface ProfileState {
    /** No control port / no control endpoint (200 `{ok:false, supported:false, error}`). */
    data class Unsupported(val message: String) : ProfileState
    /** The host is down / waking behind a wake proxy: not asked (`{asleep:true}`); reading wakes it. */
    data object Asleep : ProfileState
    data class Ready(val view: ProfileView) : ProfileState
}

/** One form field (models/settings.js FIELDS / ADV_FIELDS): key, label, kind, help; [advanced] = in the closed Advanced group;
 * [more] = the longer text behind More. EMBEDDING = the "Embedding table" choice over embedding_q4 + embedding_residency. */
data class ProfileField(
    val key: String, val label: String, val kind: Kind, val help: String, val advanced: Boolean = false, val more: String = "",
) {
    enum class Kind { CONTEXT, INT, KV, ENUM, BOOL, EMBEDDING }
}

/** The status line's state and text. */
data class ProfileStatus(val state: String, val text: String)

/** Which actions the buttons allow (models/settings.js `_renderApply`). */
data class ApplyGate(val apply: Boolean, val showAnyway: Boolean, val anyway: Boolean, val fit: Boolean, val applyHint: String)

object ModelSettingsLogic {
    /** src/constants.py VISION_TOKEN_PATCH_PX: one vision token per 32x32 px. */
    const val PATCH_PX = 32
    /** models/settings.js ESTIMATE_DEBOUNCE_MS / RECHECK_MS / RECHECK_MAX. */
    const val ESTIMATE_DEBOUNCE_MS = 150L
    /** History rows shown (models/settings.js `_historyHtml`). */
    const val HISTORY_SHOWN = 12
    /** Client timeouts: a fit may take MODEL_HOST_PROFILE_FIT_TIMEOUT_SECONDS (330 s) plus a wake; apply / wake-read wait for a wake proxy (MODEL_HOST_CONTROL_WAKE_SECONDS 300). */
    const val FIT_TIMEOUT_MS = 660_000L
    const val WAKE_TIMEOUT_MS = 330_000L

    /** One model's settings (every profile key but the router's), on that model's page. */
    val FIELDS = listOf(
        ProfileField("vision_max_tokens", "Largest image (tokens)", ProfileField.Kind.INT, ""),
        ProfileField("max_context", "Context window (tokens)", ProfileField.Kind.CONTEXT, "per request, and the cache pool all chats share"),
        ProfileField("concurrency", "Concurrent requests", ProfileField.Kind.INT, "requests served at once; Outis sends this many at once too"),
        ProfileField("kv_dtype", "KV cache mode", ProfileField.Kind.KV, "smaller modes hold more context", advanced = true),
        ProfileField("prefill_chunk", "Prefill chunk", ProfileField.Kind.INT, "tokens per prefill step", advanced = true),
        ProfileField("draft_tokens", "Draft tokens", ProfileField.Kind.INT, "speculative tokens per step", advanced = true),
        ProfileField("device_state_slots", "GPU state copies", ProfileField.Kind.INT, "0 = one per request lane", advanced = true),
        ProfileField("max_private_continuations", "Kept chat cache slots", ProfileField.Kind.INT,
            "chats whose cache the server keeps between replies; raise it so more chats keep their cache when several run. " +
                "At least Concurrent requests; each kept chat also uses RAM state copies and host KV memory", advanced = true),
        ProfileField("max_shared_prefixes", "Shared prompt caches", ProfileField.Kind.INT,
            "common prompt starts (system prompt and tools) reused across chats; raise it when many different agents run. Costs almost nothing", advanced = true),
        ProfileField("host_kv_mib", "Host KV memory (MiB)", ProfileField.Kind.INT,
            "pinned RAM on the GPU machine where a parked chat's cache waits instead of being dropped; raise it so more chats keep " +
                "their cache when several run. Locks that much RAM while the server runs", advanced = true),
        ProfileField("host_state_slots", "RAM state copies", ProfileField.Kind.INT,
            "about 147 MiB each, pinned; a kept chat needs 2 to 4. Raise it with Kept chat cache slots", advanced = true),
        ProfileField("kv_capacity", "KV pool (tokens)", ProfileField.Kind.INT,
            "0 = auto: the GPU memory left after the weights, less the headroom, becomes the pool", advanced = true),
        ProfileField("kv_headroom_mib", "KV headroom (MiB)", ProfileField.Kind.INT,
            "GPU memory an auto pool leaves free; raise it when the desktop uses the GPU", advanced = true),
        ProfileField("spec", "Speculative decoding", ProfileField.Kind.ENUM, "auto = the engine decides; a draft mode needs its part in the model file", advanced = true),
        ProfileField("adaptive_mtp", "Adaptive draft width", ProfileField.Kind.BOOL, "each round picks its width from the measured acceptance", advanced = true),
        ProfileField("prefill_cublas", "Fast prefill (cuBLAS)", ProfileField.Kind.BOOL,
            "faster prompt reading for a small quality cost; pair with a larger chunk", advanced = true),
        ProfileField("vision_residency", "Vision tower", ProfileField.Kind.ENUM, "auto = the engine picks (on demand beside experts in host RAM or on disk, else resident); overlay = in pinned RAM with GPU memory borrowed per image; resident = always on the GPU", advanced = true),
        ProfileField("rope_yarn", "Past the native window (YaRN)", ProfileField.Kind.BOOL, "context up to 4 x the native window", advanced = true),
        ProfileField("gdn_state_fp16", "Half-size state copies", ProfileField.Kind.BOOL, "halves each state copy for a small quality cost", advanced = true),
        ProfileField(EMBEDDING_TABLE, "Embedding table", ProfileField.Kind.EMBEDDING,
            "Host RAM frees the whole table from the GPU with output unchanged; Q4 frees about half", advanced = true,
            more = "GPU (Q4): about 640 MiB less VRAM, a tiny quality change. GPU (full): the table as stored. Host RAM: the whole " +
                "table (about 1.3 GiB on Qwen, 470 MiB on Inkling) moves to pinned RAM on the GPU machine and is read over PCIe; " +
                "output stays bit-identical and speed should not change. Q4 and Host RAM cannot be combined."),
        ProfileField("lm_head_q6", "Smaller output head (Q6)", ProfileField.Kind.BOOL,
            "frees about 340 MiB of weights for a tiny quality cost; DFlash2 ignores it", advanced = true),
        ProfileField("lm_head_draft", "Draft head", ProfileField.Kind.BOOL,
            "drafts through the file's small proposal head (faster drafts, about 340 MiB); off = the full head", advanced = true),
        ProfileField("fast_prefill_kernel", "Fast prompt attention", ProfileField.Kind.BOOL, "reads prompts faster for a small quality cost", advanced = true),
        ProfileField("cuda_graph_allowance_mib", "CUDA graph room (MiB)", ProfileField.Kind.INT,
            "0 = auto: what the last start of these settings measured, plus a little; else the engine's own figure", advanced = true),
        ProfileField("kv_lease_growth", "Grow KV per reply", ProfileField.Kind.BOOL,
            "a reply leases KV as it grows instead of reserving its whole length up front; the prompt cache keeps more", advanced = true,
            more = "KV is leased for the prompt plus a 4096-token output window and grown each round. Parallel long turns keep more " +
                "cached prompts. A long reply that cannot grow evicts older cached prompts. No VRAM or quality change."),
        ProfileField("sampled_mtp_drafts", "Sampled MTP drafts", ProfileField.Kind.BOOL,
            "only with Speculative decoding mtp: drafts follow the request's sampling, so more are kept at temperature above 0",
            advanced = true,
            more = "At temperature above 0 each MTP draft is sampled from the drafter's top 16 candidates and verified by exact " +
                "rejection, so output keeps the model's own distribution. Greedy requests are unchanged. About 80 KiB more buffers."),
        ProfileField("dflash2_drafter_q4", "DFlash2 drafter Q4", ProfileField.Kind.BOOL,
            "only with Speculative decoding dflash2: the drafter loads at Q4, about 0.9 GiB less weights; output unchanged",
            advanced = true,
            more = "Lossless: the model verifies every draft, so output keeps its own distribution; only how many drafts are " +
                "kept can move. Frees about 0.9 GiB of weights for more context (perhaps two lanes with DFlash2). Speed and " +
                "acceptance are unmeasured: compare speed before keeping it."),
        ProfileField("expert_cache_mib", "Experts in host RAM: GPU cache (MiB)", ProfileField.Kind.INT,
            "0 = all experts on the GPU; else they live in pinned host RAM and this much of the most used stays on the GPU",
            advanced = true,
            more = "Frees most of the weights for context: on Inkling 2 an 8192 MiB cache measured about 490k tokens at " +
                "0.9x decode, 4096 MiB about 700k at 0.65x (the GPU's own context: about 280k). Pins about 15 GiB of " +
                "host RAM while the model is loaded. Output is unchanged."),
        ProfileField("prefill_split_workspace_mib", "Prefill split workspace (MiB)", ProfileField.Kind.INT,
            "0 = engine default (64); more speeds up short final prefill chunks at the cost of KV", advanced = true,
            more = "Budget for splitting prompt attention across idle GPU cores. Each extra 64 MiB costs about 3.5k tokens of " +
                "context. Gains show mostly with a larger prefill chunk; output is unchanged apart from summation order."),
        ProfileField("gdn_value_tile", "GDN prefill tile", ProfileField.Kind.ENUM,
            "auto = the engine's choice; occupancy or 16 may read prompts faster, output unchanged", advanced = true,
            more = "Width of the recurrent-layer prefill tile. occupancy picks the tile that fills the most GPU cores. The setting " +
                "is server-wide: when served models ask for different tiles, the engine default is used. Compare with a bench first."),
        ProfileField("cache_mode", "Prompt cache", ProfileField.Kind.ENUM, "hybrid: shared prompt blocks, kept across restarts; catalog: one slot per chat", advanced = true),
        ProfileField("host_cache_mib", "Host cache (MiB)", ProfileField.Kind.INT, "pinned RAM on the GPU machine for cached prompts", advanced = true),
        ProfileField("prefix_cache_persist", "Keep the cache across restarts", ProfileField.Kind.BOOL, "written at a clean stop, read back at the next start", advanced = true),
        ProfileField("device_snapshot_slots", "GPU state snapshots", ProfileField.Kind.INT, "0 = engine default (one per request lane + 2)", advanced = true),
        ProfileField("structured_output", "Structured output", ProfileField.Kind.BOOL,
            "a request that asks for a JSON schema gets one; others run as before", advanced = true),
        ProfileField("thinking_budget", "Default thinking budget (tokens)", ProfileField.Kind.INT, "0 = none; Outis sends its own budget per request", advanced = true),
        ProfileField("default_max_tokens", "Default reply length (tokens)", ProfileField.Kind.INT, "0 = the engine's own; Outis sends its own max tokens", advanced = true),
    )

    /** One value for the whole server (src/constants.py MODEL_HOST_ROUTER_KEYS), on the Server page. */
    val ROUTER_FIELDS = listOf(
        ProfileField("sleep_idle_seconds", "Sleep after idle (s)", ProfileField.Kind.INT,
            "0 = never; a sleeping model gives its GPU memory back and wakes for the next request in about 2 s"),
        ProfileField("unload_idle_seconds", "Unload after idle (s)", ProfileField.Kind.INT,
            "0 = never; unloads a loaded or sleeping model: the next request loads it again"),
        ProfileField("idle_stop_minutes", "Stop after idle (min)", ProfileField.Kind.INT,
            "stops the whole server (pinned RAM too); the next request starts it again, which takes minutes"),
        ProfileField("models_max", "Models loaded at once", ProfileField.Kind.INT, "a request for another model swaps the least recently used one out"),
        ProfileField("cuda_sync", "CUDA wait mode", ProfileField.Kind.ENUM,
            "default = CUDA decides; blocking frees about one CPU core with decode speed unchanged",
            more = "How the engine waits for the GPU (NINFER_CUDA_SYNC). spin answers fastest but keeps a CPU core busy; blocking " +
                "sleeps until the GPU is done; yield is in between. Compare with a bench before keeping one."),
        ProfileField("engine_arch", "Engine build", ProfileField.Kind.ENUM,
            "build = the image's own (sm_89); another needs it built into the image",
            more = "Which compiled engine runs: build (the default), 86 or 89. A second build needs EXTRA_ARCHS on the GPU machine " +
                "and a rebuild; the start fails without it."),
    )
    val ROUTER_KEYS: List<String> = ROUTER_FIELDS.map { it.key }
    /** A model's own keys a preset may set (the form's fields and Vision). */
    val MODEL_KEYS: List<String> = FIELDS.map { it.key }.filter { it != EMBEDDING_TABLE } +
        listOf("vision", "embedding_q4", "embedding_residency")

    private val LABELS: Map<String, String> = (FIELDS + ROUTER_FIELDS).associate { it.key to it.label } + ("vision" to "Vision") +
        ("embedding_q4" to "Embedding table Q4") + ("embedding_residency" to "Embedding table place")

    // ── parsing ─────────────────────────────────────────────────────

    private fun JsonElement?.obj(): JsonObject? = this as? JsonObject
    private fun JsonElement?.arr(): List<JsonElement> = (this as? JsonArray).orEmpty()
    private fun JsonObject.bool(k: String): Boolean = (this[k] as? JsonPrimitive)?.booleanOrNull ?: false
    private fun JsonObject.int(k: String): Int? = (this[k] as? JsonPrimitive)?.takeIf { !it.isString && it !is JsonNull }?.intOrNull
    private fun JsonObject.text(k: String): String? = (this[k] as? JsonPrimitive)?.takeIf { it !is JsonNull }?.contentOrNull

    fun profile(e: JsonElement?): Profile =
        e.obj()?.entries?.mapNotNull { (k, v) -> (v as? JsonPrimitive)?.takeIf { it !is JsonNull }?.let { k to it } }?.toMap().orEmpty()

    fun memory(e: JsonElement?): ProfileMemory? {
        val o = e.obj() ?: return null
        val raw = o["fits"] ?: return null
        val fits = (raw as? JsonPrimitive)?.booleanOrNull
        if (fits == null && raw !is JsonNull) return null
        val nums = o.entries.mapNotNull { (k, v) ->
            if (k == "fits") null else (v as? JsonPrimitive)?.takeIf { !it.isString && it !is JsonNull && it.booleanOrNull == null }?.intOrNull?.let { k to it }
        }.toMap()
        return ProfileMemory(fits, o.text("source"), o.text("at"), profile(o["profile"]), nums, o.text("error"),
            o.text("failure"), o.text("model"))
    }

    /** Room estimate `host_ram`; null without its pinned figure. */
    fun hostRam(e: JsonElement?): HostRam? = e.obj()?.let { r ->
        r.int("pinned_mib")?.let { HostRam(it, r.int("total_mib"), r.bool("warn"), r.text("text").orEmpty()) }
    }

    fun startup(e: JsonElement?): StartupInfo? {
        val o = e.obj()?.takeIf { it.isNotEmpty() } ?: return null
        val last = o["last_used"].obj()
        return StartupInfo(o.text("setting"), last?.text("model"), last?.text("at"), last?.text("via"), o.text("next"),
            o.text("next_rule"), o.text("current"), o.text("current_rule"))
    }

    private fun words(e: JsonElement?): List<String> = e.arr().mapNotNull { (it as? JsonPrimitive)?.takeIf { p -> p !is JsonNull }?.contentOrNull }

    /** Built-in preset rows (`presets` / `models[].presets`). */
    fun builtinPresets(e: JsonElement?): List<BuiltinPreset> = e.arr().mapNotNull { p ->
        val o = p.obj() ?: return@mapNotNull null
        val id = o.text("id") ?: return@mapNotNull null
        BuiltinPreset(id, o.text("name") ?: o.text("label") ?: id, o.text("label").orEmpty(), o.text("summary").orEmpty(),
            profile(o["profile"]), profile(o["default_profile"]), o.bool("edited"))
    }

    fun catalogueModel(e: JsonElement?): CatalogueModel? {
        val o = e.obj() ?: return null
        val key = (o.text("key") ?: o.text("id"))?.takeIf { it.isNotEmpty() } ?: return null
        return CatalogueModel(
            key = key, alias = o.text("alias"),
            present = (o["present"] as? JsonPrimitive)?.booleanOrNull, servable = (o["servable"] as? JsonPrimitive)?.booleanOrNull,
            problem = o.text("problem"), nativeContext = o.int("native_context"),
            kvDtypes = words(o["kv_dtypes"]), spec = words(o["spec"]), cacheModes = words(o["cache_modes"]),
            suspend = o.bool("suspend"), settings = profile(o["settings"]), runningSettings = o["running_settings"].obj()?.let(::profile),
            state = o.text("state"), failed = o.bool("failed"), error = o.text("error"),
            memory = memory(o["memory"]), presets = builtinPresets(o["presets"]),
            options = (o["options"] as? JsonArray)?.let(::words), hiddenKeys = words(o["hidden_keys"]), family = o.text("family"), loadWarning = o.text("load_warning")?.takeIf { it.isNotEmpty() },
            limits = limits(o["limits"]),
        )
    }

    /** `limits` of the view or a catalogue row: key -> range / choices. */
    fun limits(e: JsonElement?): Map<String, FieldLimit> = e.obj()?.entries?.mapNotNull { (k, v) ->
        val l = v.obj() ?: return@mapNotNull null
        k to FieldLimit(l.int("min") ?: 0, l.int("max") ?: 0, l.int("step")?.takeIf { it > 0 } ?: 1,
            l.bool("zero"), l["values"].arr().mapNotNull { (it as? JsonPrimitive)?.contentOrNull })
    }?.toMap().orEmpty()

    fun router(e: JsonElement?): RouterInfo? {
        val o = e.obj()?.takeIf { it.isNotEmpty() } ?: return null
        return RouterInfo(o.bool("running"), o.int("models_max"), words(o["loaded"]), words(o["loading"]), words(o["sleeping"]),
            words(o["unloading"]), words(o["failed"]))
    }

    /** `GET /api/model-hosts/{id}/profile` (src/models/routes/hosts.py `get_profile`). */
    fun state(root: JsonElement): ProfileState {
        val o = root.obj() ?: return ProfileState.Unsupported("The server sent no settings.")
        if ((o["ok"] as? JsonPrimitive)?.booleanOrNull == false) return ProfileState.Unsupported(o.text("error") ?: "Not supported on this host.")
        if (o.bool("asleep")) return ProfileState.Asleep
        val model = o["model"].obj()
        return ProfileState.Ready(
            ProfileView(
                profile = profile(o["profile"]),
                runningProfile = o["running_profile"].obj()?.let(::profile),
                pending = o.bool("pending"),
                running = o.bool("running"),
                restarting = o.bool("restarting"),
                runtime = o.text("runtime").orEmpty(),
                modelId = model?.text("id").orEmpty(),
                nativeContext = model?.int("native_context"),
                kvDtypes = o["kv_dtypes"].arr().mapNotNull { (it as? JsonPrimitive)?.contentOrNull },
                memory = memory(o["memory"]),
                history = o["history"].arr().mapNotNull(::memory),
                problems = o["profile_problems"].arr().mapNotNull { (it as? JsonPrimitive)?.contentOrNull },
                limits = limits(o["limits"]),
                presets = builtinPresets(o["presets"]),
                phase = phase(o["phase"]),
                autofit = autofit(o["autofit"]),
                loaded = o["router"].obj()?.get("loaded").arr().mapNotNull { (it as? JsonPrimitive)?.contentOrNull },
                sleeping = o["router"].obj()?.get("sleeping").arr().mapNotNull { (it as? JsonPrimitive)?.contentOrNull },
                inactiveKeys = o["inactive_keys"].arr().mapNotNull { (it as? JsonPrimitive)?.contentOrNull },
                models = o["models"].arr().mapNotNull(::catalogueModel),
                router = router(o["router"]),
                checks = o["checks"].obj()?.keys.orEmpty(),
                startup = startup(o["startup"]),
                hostMemory = o["host_memory"].obj()?.let { m ->
                    HostMemory(m.int("total_mib"), m.int("available_mib"), m.int("pinned_mib"),
                        m["pinned_all"].obj()?.text("warning")?.takeIf { it.isNotBlank() })
                        .takeIf { it.totalMib != null || it.availableMib != null || it.pinnedMib != null || it.pinnedAllWarning != null }
                },
            ),
        )
    }

    fun autofit(e: JsonElement?): AutoFit? {
        val o = e.obj() ?: return null
        val state = o.text("state") ?: return null
        val tried = o["tried"].arr().mapNotNull { t ->
            val to = t.obj() ?: return@mapNotNull null
            val result = to.text("result").orEmpty()
            to.text("detail")?.let { if (result.isEmpty()) it else "$it: $result" }
        }
        return AutoFit(state, o.text("text").orEmpty(), tried)
    }

    /** Banner line of an auto-fit state (models/settings.js `autofitHtml`). */
    fun autofitText(a: AutoFit): String = when (a.state) {
        "reduced" -> a.text.replaceFirstChar { it.uppercase() } + ". The configured size did not fit, so it was lowered for this start; the configured values stay as set."
        "gave_up" -> a.text + ". Change the settings below, or free GPU memory and start it again."
        else -> a.text
    } + if (a.tried.isEmpty()) "" else "\n" + a.tried.joinToString("\n") { "· $it" }

    /** `GET /api/model-hosts/{id}/presets` rows. */
    fun savedPresets(root: JsonElement?): List<SavedPreset> = root.obj()?.get("presets").arr().mapNotNull { p ->
        val o = p.obj() ?: return@mapNotNull null
        SavedPreset(o.text("id") ?: return@mapNotNull null, o.text("name").orEmpty(), o.text("summary").orEmpty(), profile(o["profile"]),
            o.text("scope") ?: "all", o.text("model").orEmpty())
    }

    fun phase(e: JsonElement?): RuntimePhase? {
        val o = e.obj() ?: return null
        val name = o.text("phase") ?: return null
        return RuntimePhase(name, o.int("restored"), o.int("restore_total"), o.bool("restart_pending"), o.bool("start_limit"), o.text("reason"))
    }

    fun saved(o: JsonObject?): ProfileSaved = ProfileSaved(o?.bool("restarting") == true, o?.bool("restart_pending") == true)

    /** Start again shows after a start the start limit refused. */
    fun canStartAgain(v: ProfileView): Boolean = v.phase?.phase == "failed" && v.phase.startLimit

    /** Something on the server moves: a start, a restart, a model loading or unloading, an auto-fit retry. */
    fun serverBusy(v: ProfileView): Boolean {
        val p = v.phase
        val r = v.router
        return (p != null && (p.phase == "starting" || p.phase == "restoring" || p.phase == "stopping" || p.restartPending)) ||
            v.autofit?.state == "retrying" || (v.running && v.pending) ||
            (r != null && (r.loading.isNotEmpty() || r.unloading.isNotEmpty())) ||
            v.models.any { it.state == "loading" || it.state == "unloading" }
    }

    /** Next re-read: `usage.state_poll_ms.busy` while anything moves (or this screen waits on it), else `.idle`. */
    fun pollMs(v: ProfileView, u: HostUsage, waiting: Boolean): Long = if (waiting || serverBusy(v)) u.pollBusyMs else u.pollIdleMs

    const val RESTART_PENDING_TEXT = "Change waits until the restart finishes; then one restart applies the latest settings."

    // ── how Outis uses a host (models/settings.js `_useOutputHtml` / `_useCacheHtml`; saved at once) ───

    /** 16384 -> "16k"; else the number. */
    fun tok(n: Int): String = if (n > 0 && n % 1024 == 0) "${n / 1024}k" else num(n)

    /** "Auto: Agent rounds 16k · Tool review 4k · …, fitted to the window." from the server's table. */
    fun autoCapText(rows: List<OutputCapAuto>): String =
        if (rows.isEmpty()) "" else "Auto: " + rows.joinToString(" · ") { "${it.label} ${tok(it.tokens)}" } + ", fitted to the window."

    fun outputCapHelp(u: HostUsage): String = autoCapText(u.outputCapAuto) + " Empty = Auto; a number caps every request (${tok(u.outputCapMin)}+). " +
        "On a local host the server keeps prompt + this much room for each request, so a smaller cap leaves more for other chats' caches; " +
        "a reply that hits it continues next step. " + NO_CAP_HELP

    const val NO_CAP_HELP = "No cap: a reply may fill the whole context; on a local host it reserves the whole window, " +
        "so other work on that host waits (best for single-agent use). Agent rounds only; side jobs keep Auto."

    /** Supporting line of the No cap switch. */
    fun noCapHelp(on: Boolean, local: Boolean): String = when {
        !on -> "off: Auto or the number above"
        local -> "on: agent rounds may fill the whole window; side jobs keep Auto"
        else -> "on: agent rounds send no limit; side jobs keep Auto"
    }

    /** `PATCH /api/model-endpoints/{id}/models` body for one model's No cap switch (off = back to Auto). */
    fun noCapBody(model: String, on: Boolean): JsonObject =
        JsonObject(mapOf("output_caps" to JsonObject(mapOf(model to JsonPrimitive(if (on) "none" else "auto")))))

    fun samplingNumber(v: Double): String = if (v == Math.rint(v)) v.toLong().toString() else v.toString()

    /** `PATCH /api/model-endpoints/{id}/models` body for one generation setting (null = the server's own). */
    fun samplingBody(model: String, s: SamplingField, value: Double?): JsonObject {
        val v = when {
            value == null -> JsonNull
            s.whole -> JsonPrimitive(value.toInt())
            else -> JsonPrimitive(value)
        }
        return JsonObject(mapOf("sampling" to JsonObject(mapOf(model to JsonObject(mapOf(s.field to v))))))
    }

    /** Typed value in range; null = not valid (an empty field is handled before). */
    fun samplingValue(text: String, s: SamplingField): Double? =
        text.trim().replace(',', '.').toDoubleOrNull()?.takeIf { it in s.min..s.max && (!s.whole || it == Math.rint(it)) }

    fun samplingRange(s: SamplingField, max: Double? = null): String = "${samplingNumber(s.min)} to ${samplingNumber(max ?: s.max)}"

    fun samplingHelp(m: EndpointModel, s: SamplingField): String {
        m.samplingUnused[s.field]?.let { return it }
        val max = m.samplingMax[s.field]
        return "${s.help} (${samplingRange(s, max)}${if (max == null) "" else " here"})"
    }

    /** "temperature 0.7, top k 40"; null when all are the server's own. */
    fun samplingText(m: EndpointModel): String? =
        m.sampling.entries.joinToString(", ") { (k, v) -> "${k.replace('_', ' ')} ${samplingNumber(v)}" }.ifBlank { null }

    fun cacheWait(h: HostRow): Boolean = (h.options["cache_wait"] as? JsonPrimitive)?.booleanOrNull != false

    fun cacheWaitSeconds(h: HostRow, u: HostUsage): Int =
        (h.options["cache_wait_max_seconds"] as? JsonPrimitive)?.contentOrNull?.toDoubleOrNull()?.toInt() ?: u.waitDefault

    fun kvPool(h: HostRow): Int = (h.options["kv_pool_tokens"] as? JsonPrimitive)?.contentOrNull?.toDoubleOrNull()?.toInt() ?: 0

    /** Typed longest wait clamped to the server's limits; blank / not a number = null (keep). */
    fun waitValue(text: String, u: HostUsage): Int? = text.trim().toIntOrNull()?.coerceIn(u.waitMin, u.waitMax)

    fun cacheHelp(on: Boolean): String =
        if (on) "on: a request that won't fit next to a busy chat's cache waits (the chat line says so, with Run anyway)"
        else "off: requests go at once and the server may push another chat's cache out"

    /** `PATCH /api/model-endpoints/{id}/models` body for one model's cap (0 = Auto); local and cloud endpoints. */
    fun capBody(model: String, cap: Int): JsonObject =
        JsonObject(mapOf("output_caps" to JsonObject(mapOf(model to JsonPrimitive(if (cap <= 0) "auto" else cap.toString())))))

    /** `PATCH /api/model-endpoints/{id}/models` body for one model's parallel slots (0 = Auto, what the host reports). */
    fun slotsBody(model: String, slots: Int): JsonObject =
        JsonObject(mapOf("model_slots" to JsonObject(mapOf(model to JsonPrimitive(if (slots <= 0) "auto" else slots.toString())))))

    /** Typed Parallel slots: 0 = Auto (empty), 1..[HostUsage.modelSlotsMax], null = not valid. */
    fun slotsValue(text: String, u: HostUsage): Int? {
        val t = text.trim()
        if (t.isEmpty()) return 0
        return t.toIntOrNull()?.takeIf { it in 1..u.modelSlotsMax }
    }

    /** models/settings.js `slotsHelp`: inherits the server's concurrent requests unless this model overrides it. */
    fun slotsHelp(slots: Int, hostReported: Int?): String {
        val told = hostReported?.takeIf { it > 0 }
        return when {
            slots > 0 -> "override: Outis assumes $slots at once while this model runs (server: ${told ?: "?"})"
            told != null -> "inherits from server: $told concurrent request" + if (told == 1) "" else "s"
            else -> "inherits from server: its own report (1 when it cannot tell)"
        }
    }

    const val KV_POOL_HELP = "0 = the model's context window, times its slots on llama.cpp"
    const val NO_CONTROL_PORT = "No control port, so no server profile here (Settings > Hosts, the host's settings, Advanced: Control port, 1238 on an NInfer machine)."

    /** NInfer host: its cache pool is the profile's context window (src/models/kv_admission.py `pool_tokens`). */
    fun isNinfer(h: HostRow): Boolean = controlPort(h) > 0 || h.runtime == "ninfer" ||
        (h.options["runtime"] as? JsonPrimitive)?.contentOrNull == "ninfer"

    fun controlPort(h: HostRow): Int = (h.options["control_port"] as? JsonPrimitive)?.contentOrNull?.toDoubleOrNull()?.toInt() ?: 0

    // ── form ────────────────────────────────────────────────────────

    fun int(p: Profile, key: String): Int? = p[key]?.takeIf { !it.isString }?.contentOrNull?.toDoubleOrNull()?.toInt()
    fun bool(p: Profile, key: String): Boolean = p[key]?.booleanOrNull == true
    fun word(p: Profile, key: String): String? = p[key]?.contentOrNull

    /** The keys of the form that differ from the next-start profile (models/settings.js `changedKeys`). */
    fun changedKeys(draft: Profile, profile: Profile): List<String> = draft.keys.filter { profile[it] != draft[it] }

    /** The partial profile to POST: only the changed keys. */
    fun changes(draft: Profile, profile: Profile): JsonObject = JsonObject(changedKeys(draft, profile).associateWith { draft.getValue(it) })

    /**
     * A typed value snapped to the field's range and step (models/settings.js `_snap`): blank or not a number keeps
     * the next-start value (else the minimum).
     */
    fun snap(raw: String, lim: FieldLimit?, current: Int?): Int {
        val lo = lim?.min ?: 0
        val step = lim?.step?.takeIf { it > 0 } ?: 1
        var n = raw.trim().toLongOrNull()?.coerceIn(Int.MIN_VALUE.toLong(), Int.MAX_VALUE.toLong())?.toInt() ?: current ?: lo
        if (lim?.zero == true && n <= 0) return 0
        n = lo + ((n - lo).toDouble() / step).roundToInt() * step
        val hi = lim?.max ?: 0
        if (hi > 0) n = min(n, hi - ((hi - lo) % step))
        return max(lo, n)
    }

    /** "≈ 2560×2560 px" for a per-image token budget (models/settings.js `imagePixels`). */
    fun imagePixels(tokens: Int?): String {
        val side = (sqrt(max(0, tokens ?: 0).toDouble()) * PATCH_PX).roundToInt()
        return "≈ ${side}×${side} px"
    }

    fun visionTokensHelp(draft: Profile): String = imagePixels(int(draft, "vision_max_tokens")) + " per image" + if (bool(draft, "vision")) "" else " (vision off)"

    fun visionHelp(on: Boolean): String = if (on) "on: chats can send photos" else "off: more VRAM for context"

    /** A field's help line; max context adds the model's max. */
    /** Families whose requests each hold their own context window (no shared pool; models/settings.js NO_POOL_FAMILIES). */
    val PER_LANE_FAMILIES = setOf("inkling2")

    fun help(f: ProfileField, draft: Profile, lim: FieldLimit?, perLane: Boolean = false): String = when {
        f.key == "vision_max_tokens" -> visionTokensHelp(draft)
        f.kind == ProfileField.Kind.CONTEXT && perLane -> {
            val n = int(draft, "concurrency") ?: 1
            "per request; each of the $n concurrent request${if (n == 1) "" else "s"} holds its own window" +
                (if (n > 1) " (${num((int(draft, f.key) ?: 0) * n)} in all)" else "") + "; model max ${num(lim?.max ?: 0)}"
        }
        f.kind == ProfileField.Kind.CONTEXT -> "${f.help}; model max ${num(lim?.max ?: 0)}"
        lim != null && f.kind == ProfileField.Kind.INT -> "${f.help}${if (f.help.isEmpty()) "" else "; "}${if (lim.zero) "0 or " else ""}${lim.min}–${lim.max}"
        else -> f.help
    }

    // ── text ────────────────────────────────────────────────────────

    fun num(n: Int): String = String.format(Locale.US, "%,d", n)
    private fun k(n: Int?): String = if (n == null) "?" else "${(n / 1000.0).roundToInt()}k"
    private fun mib(n: Int?): String = if (n == null) "?" else "${num(n)} MiB"

    /** The status line (models/settings.js `_statusText`); [restartSent] = this screen restarted it ("Restarting…"). */
    fun status(v: ProfileView, hostName: String, restartSent: Boolean = false): ProfileStatus {
        val run = v.runningProfile ?: v.profile
        val what = "${k(int(run, "max_context"))} × ${int(run, "concurrency") ?: "?"} · vision ${if (bool(run, "vision")) "on" else "off"}"
        val model = if (v.modelId.isNotEmpty()) "${v.modelId} · " else ""
        val ph = v.phase
        val verb = if (restartSent || v.pending) "Restarting" else "Starting"
        return when {
            ph?.phase == "failed" -> ProfileStatus("failed", "$hostName: " +
                (if (ph.startLimit) "stopped: started too often" else "last start failed") +
                (ph.reason?.let { " ($it)" } ?: "") + " · settings apply on next start")
            ph?.phase == "restoring" -> ProfileStatus("restarting",
                "$hostName: $verb… restoring ${ph.restored ?: "?"} of ${ph.restoreTotal ?: "?"} chats ($model$what)")
            ph?.phase == "starting" -> ProfileStatus("restarting", "$hostName: $verb… loading the model ($model$what)")
            v.running && v.pending -> ProfileStatus("restarting", "$hostName: restarting with new settings… ($model$what)")
            v.running && (v.loaded.isNotEmpty() || v.sleeping.isNotEmpty()) -> ProfileStatus("running", "$hostName: running · " +
                listOfNotNull(v.loaded.takeIf { it.isNotEmpty() }?.let { "${it.joinToString(", ")} loaded" },
                    v.sleeping.takeIf { it.isNotEmpty() }?.let { "${it.joinToString(", ")} asleep" }).joinToString(" · "))
            v.running -> ProfileStatus("running", "$hostName: running · $model$what")
            v.runtime == "failed" -> ProfileStatus("failed", "$hostName: last start failed · settings apply on next start")
            else -> ProfileStatus("idle", "$hostName: not running · settings apply on next start")
        }
    }

    /** "fits, 760 MiB spare" / "did not fit, 84 MiB short" / "did not start". */
    fun resultText(m: ProfileMemory): String = when {
        m.fits == true -> "fits" + (m.n("kv_tokens")?.let { ", KV pool ${k(it)} tokens" } ?: "") + (m.n("slack_mib")?.let { ", $it MiB spare" } ?: "")
        m.fits == false && m.n("short_mib") != null -> "did not fit, ${m.n("short_mib")} MiB short"
        m.fits == false -> "did not fit (out of memory)"
        else -> "did not start" + (m.error?.let { ": $it" } ?: "")
    }

    /** A history row's profile in short (models/settings.js `_profileText`). */
    fun profileText(p: Profile): String {
        if (p.isEmpty()) return ""
        val parts = mutableListOf("${k(int(p, "max_context"))} × ${int(p, "concurrency") ?: "?"}")
        parts += if (bool(p, "vision")) "vision ${int(p, "vision_max_tokens") ?: "?"}" else "no vision"
        int(p, "device_state_slots")?.takeIf { it > 0 }?.let { parts += "$it slot${if (it == 1) "" else "s"}" }
        word(p, "kv_dtype")?.takeIf { it.isNotEmpty() }?.let { parts += it }
        return parts.joinToString(" · ")
    }

    private fun at(s: String?, from: Int, to: Int): String = s.orEmpty().replace('T', ' ').let { it.substring(min(from, it.length), min(to, it.length)) }

    /** The last start line (models/settings.js `_lastHtml`). */
    fun lastLine(m: ProfileMemory?): String {
        if (m == null) return "No start measured yet. Test fit measures one."
        val bits = listOf("weights" to "weights_mib", "KV" to "text_kv_mib", "KV headroom" to "kv_headroom_mib",
            "workspace" to "workspace_mib", "graphs" to "cuda_graph_mib", "free after start" to "free_after_start_mib")
            .mapNotNull { (l, key) -> m.n(key)?.let { "$l $it" } }.joinToString(" · ")
        return buildString {
            append("Last ").append(when (m.source) { "fit" -> "test fit"; "load" -> "load"; else -> "start" })
            m.model?.let { append(" of ").append(it) }
            if (!m.at.isNullOrEmpty()) append(' ').append(at(m.at, 0, 16))
            append(": ").append(resultText(m))
            if (bits.isNotEmpty()) append(" · ").append(bits).append(" MiB")
        }
    }

    /** One history row: (time, "start · 180k × 3 · no vision · rk4v4-e8", result). */
    fun historyLine(h: ProfileMemory): Triple<String, String, String> =
        Triple(at(h.at, 5, 16), "${when (h.source) { "fit" -> "fit"; "load" -> "load"; else -> "start" }}${h.model?.let { " $it" } ?: ""} · ${profileText(h.profile)}", resultText(h))

    /**
     * Apply follows the room estimate (models/settings.js `_renderApply`): no answer yet, or one older than an edit,
     * holds Apply; won't fit holds it too and offers Apply anyway; unknown (or a failed estimate) allows it.
     */
    fun gate(a: RoomAnswer?, stale: Boolean, changed: Boolean, busy: Boolean): ApplyGate {
        val verdict = a?.let { RoomEstimateLogic.verdict(it.room) }
        val waiting = verdict == null || (stale && changed)
        val wont = verdict == "wont_fit"
        return ApplyGate(
            apply = !busy && changed && !wont && !waiting,
            showAnyway = wont && changed,
            anyway = !busy,
            fit = !busy,
            applyHint = when {
                wont -> "The estimate says these settings won't fit; Test fit measures it, Apply anyway overrides."
                !changed -> "Nothing changed."
                waiting -> "Estimating…"
                else -> ""
            },
        )
    }

    /** How far over: the engine's own refusal numbers when the records have them, else the estimate. */
    fun overMib(r: RoomEstimate?): Int? {
        r?.engineCheck?.shortMib?.takeIf { it != 0 }?.let { return it }
        return r?.freeMib?.takeIf { it < 0 }?.let { -it }
    }

    /** The won't-fit line under the bar (models/settings.js `overText`). */
    fun overText(r: RoomEstimate?): String {
        if (r == null) return "Won't fit on the GPU."
        val over = overMib(r)?.let { " by about ${mib(it)}" }.orEmpty()
        val ctx = r.maxContext
        if (ctx == 0) return "Won't fit on the GPU$over: no context fits with these settings. Change speculative decoding, " +
            "concurrent requests or the KV cache mode. Test fit measures it; Apply anyway overrides."
        return "Won't fit on the GPU$over. Lower the context window or concurrent requests" +
            (ctx?.let { " (most context that fits: ${k(it)})" }.orEmpty()) +
            ", or turn vision off. Test fit measures it; Apply anyway overrides."
    }

    private fun fmt(key: String, v: JsonPrimitive?): String = when {
        v == null -> "?"
        v.booleanOrNull != null && !v.isString -> if (v.booleanOrNull == true) "on" else "off"
        key == "max_context" -> v.contentOrNull?.toIntOrNull()?.let(::num) ?: v.content
        else -> v.content
    }

    /** "Max context: 180,032 → 131,072" lines (models/settings.js `_describe`). */
    fun describe(changes: JsonObject, profile: Profile): String =
        changes.entries.joinToString("\n") { (k, v) -> "${LABELS[k] ?: k}: ${fmt(k, profile[k])} → ${fmt(k, v as? JsonPrimitive)}" }

    /** The Apply confirm's text (models/settings.js `_apply`); [name] shows a model key. */
    fun applyMessage(changes: JsonObject, profile: Profile, room: RoomEstimate?, running: Boolean, anyway: Boolean, seconds: Int,
                     name: (String) -> String = { it }): String = buildString {
        val diff = describe(JsonObject(changes.filterKeys { it != "model" }), profile)
        if (diff.isNotEmpty()) append(diff).append("\n\n")
        if (anyway) {
            append("The estimate says this is too big").append(overMib(room)?.let { " by about ${mib(it)}" }.orEmpty())
            append(". NInfer refuses to start when it does not fit; the server then stays down until the settings change.\n\n")
        }
        append(restartText(running, seconds))
    }

    /** The restart warning of every apply that restarts; [seconds] = last measured restart, else `usage.restart_hint_seconds`. */
    fun restartText(running: Boolean, seconds: Int): String =
        if (running) "Applying restarts the server (about $seconds s). Replies in progress on every model stop; new requests wait until it is back."
        else "The server is not running: these apply on its next start."

    /** Progress while the server restarts. */
    fun restartingText(elapsedS: Long): String = "Restarting… $elapsedS s"

    fun forgetTitle(key: String, name: String = key): String =
        if (key.isEmpty()) "Forget all fit history?" else "Forget the fit history of $name?"

    fun forgetText(key: String, name: String = key): String =
        (if (key.isEmpty()) "Every model's" else "$name's") + " measured starts, loads and test fits are moved aside on the server. " +
            "The estimator relearns from the next starts; until then the memory estimate shows parts as estimated or not yet measured. " +
            "Undo restores them."

    fun forgottenText(n: Int, key: String, name: String = key): String = when {
        n == 0 && key.isEmpty() -> "No fit history to forget"
        n == 0 -> "No fit history of $name to forget"
        else -> "Forgot $n fit record${if (n == 1) "" else "s"}" + if (key.isEmpty()) "" else " of $name"
    }

    const val FIT_CONFIRM = "This stops the model server for about 30 s (sessions are saved), test-starts these settings in a throwaway " +
        "server, then starts the real one again. A reply in progress is cut off."
    const val FIT_RUNNING = "Test fit running: the server is stopped meanwhile (about 15-60 s)…"

    /** The Test fit line (models/settings.js `_renderFit`); [same] = the form still holds the fitted profile. */
    fun fitText(result: ProfileMemory, same: Boolean): String = buildString {
        append("Test fit").append(if (same) "" else " (other settings)").append(": ").append(resultText(result))
        result.n("needs_mib")?.let { append(" · needs ").append(mib(it)).append(" of ").append(mib(result.n("available_mib"))) }
        result.error?.let { append(" · ").append(it) }
    }

    fun savedMessage(restarting: Boolean): String = if (restarting) "Settings saved; the server is restarting" else "Settings saved; they apply on next start"

    fun savedMessage(saved: ProfileSaved): String =
        if (saved.restartPending) "Settings saved; the change waits until the restart finishes" else savedMessage(saved.restarting)

    // ── models of a router host (Server page list, a model's page) ───

    /** English fallbacks of `usage.model_states` (src/constants.py MODEL_HOST_STATE_LABELS). */
    val STATE_WORDS = mapOf(
        "loaded" to "Loaded", "sleeping" to "Asleep", "loading" to "Loading…", "unloading" to "Unloading…", "unloaded" to "Not loaded",
        "missing" to "File missing", "failed" to "Failed", "unservable" to "Cannot be served", "stopped" to "Not loaded",
        "starting" to "Starting…", "sleeping_now" to "Going to sleep…",
    )

    fun stateWord(state: String, u: HostUsage): String = u.modelStates[state] ?: STATE_WORDS[state] ?: state

    /** The startup model: the flat profile's `model`, else the view's model id. */
    fun startupModel(v: ProfileView): String = word(v.profile, "model")?.takeIf { it.isNotEmpty() } ?: v.modelId

    /** Every model of the host: the catalogue, or the one model of a single-model server. */
    fun catalogueKeys(v: ProfileView): List<String> =
        if (v.models.isNotEmpty()) v.models.map { it.key } else listOfNotNull(v.modelId.takeIf { it.isNotEmpty() })

    fun row(v: ProfileView, key: String): CatalogueModel? = v.models.firstOrNull { it.key == key }

    /** A model page shows the server settings of [key] when the host serves it from its catalogue. */
    fun isCatalogue(v: ProfileView, key: String?): Boolean = !key.isNullOrEmpty() && key in catalogueKeys(v)

    /** The form's base for [key]: that model's own settings (the flat profile for the startup model), router keys and `model` left out. */
    fun formBase(v: ProfileView, key: String): Profile {
        val own = if (key == startupModel(v)) v.profile else row(v, key)?.settings ?: v.profile
        return own.filterKeys { it !in ROUTER_KEYS && it != "model" && it != STARTUP_KEY }
    }

    /** The Server page's base: the router keys of the flat profile. */
    fun routerBase(v: ProfileView): Profile = v.profile.filterKeys { it in ROUTER_KEYS }

    /** Form rules for [key]: the view's limits; another model's KV / spec / cache choices and native window from its row. */
    fun formLimits(v: ProfileView, key: String): Map<String, FieldLimit> {
        if (key == startupModel(v)) return v.limits + row(v, key)?.limits.orEmpty()
        val r = row(v, key) ?: return v.limits
        val out = v.limits.toMutableMap()
        out.putAll(r.limits)
        if (r.kvDtypes.isNotEmpty()) out["kv_dtype"] = FieldLimit(0, 0, 1, values = r.kvDtypes)
        if (r.spec.isNotEmpty()) out["spec"] = FieldLimit(0, 0, 1, values = r.spec)
        if (r.cacheModes.isNotEmpty()) out["cache_mode"] = FieldLimit(0, 0, 1, values = r.cacheModes)
        val ctx = out["max_context"]
        if (r.nativeContext != null && ctx != null) out["max_context"] = ctx.copy(max = r.nativeContext * if (bool(r.settings, "rope_yarn")) 4 else 1)
        return out
    }

    /** KV choices of [key]'s family (the form's KV tabs). */
    fun kvDtypes(v: ProfileView, key: String): List<String> =
        formLimits(v, key)["kv_dtype"]?.values?.takeIf { it.isNotEmpty() } ?: v.kvDtypes

    /** The POST body of a model's apply: the changed keys, plus `model` when [key] is not the startup model. */
    fun applyBody(v: ProfileView, key: String, draft: Profile, base: Profile): JsonObject {
        val c = changes(draft, base)
        return if (c.isEmpty() || key == startupModel(v)) c else JsonObject(c + ("model" to JsonPrimitive(key)))
    }

    /** One clear state per model. */
    fun modelState(v: ProfileView, key: String): String {
        val r = row(v, key)
        if (r == null) return when {
            !v.running -> if (v.phase?.phase == "starting") "starting" else "stopped"
            key in v.sleeping -> "sleeping"
            else -> "loaded"
        }
        return when {
            r.present == false -> "missing"
            r.servable == false -> "unservable"
            r.state == "loading" || r.state == "unloading" -> r.state
            r.state == "loaded" || r.state == "sleeping" -> r.state
            r.failed -> "failed"
            r.state == null && key == startupModel(v) && (v.phase?.phase == "starting" || v.phase?.phase == "restoring") -> "starting"
            r.state == null -> "stopped"
            else -> "unloaded"
        }
    }

    /**
     * State word plus its line: the file hint, the load error, why it cannot be served; a model that is not loaded
     * shows its `load_warning` (it won't load with its settings), marked bad (models/settings.js `modelState`).
     */
    fun stateLine(v: ProfileView, key: String, u: HostUsage): ModelStateLine {
        val st = modelState(v, key)
        val r = row(v, key)
        val warn = r?.loadWarning?.takeIf { st in setOf("failed", "stopped", "unloaded") }
        val detail = when (st) {
            "missing" -> u.fileMissingHint.ifEmpty { "Model file missing on the GPU machine: download {key} there" }.replace("{key}", key)
            "failed" -> warn ?: ((r?.error?.let { "$it. " } ?: "") + "Change its settings, then Load again.")
            "unservable" -> r?.problem
            else -> warn
        }
        return ModelStateLine(st, stateWord(st, u), detail, bad = st in setOf("missing", "failed", "unservable") || warn != null)
    }

    /** Actions valid now; none while one of this model's actions runs. */
    fun actions(v: ProfileView, key: String, pending: Boolean = false): List<ModelAction> {
        if (pending) return emptyList()
        val st = modelState(v, key)
        val r = row(v, key)
        val servable = r?.present != false && r?.servable != false
        val routed = v.models.isNotEmpty()
        return buildList {
            if (routed && servable && st in setOf("unloaded", "failed", "stopped")) add(ModelAction.LOAD)
            if (routed && st == "sleeping") add(ModelAction.WAKE)
            if (routed && st == "loaded" && r?.suspend == true) add(ModelAction.SLEEP)
            if (routed && st in setOf("loaded", "sleeping")) add(ModelAction.UNLOAD)
            if (routed && servable) add(if (startPin(v) == key) ModelAction.UNPIN else ModelAction.PIN)
        }
    }

    // ── which model a start loads (view `startup`, profile `startup_model`; changed at once, no restart) ───

    const val STARTUP_KEY = "startup_model"
    const val LAST_USED = "last_used"

    /** The startup setting: a pinned catalogue key, or "last_used". */
    fun startPin(v: ProfileView): String =
        v.startup?.setting?.takeIf { it.isNotEmpty() } ?: word(v.profile, STARTUP_KEY)?.takeIf { it.isNotEmpty() } ?: LAST_USED

    private fun lastUsed(v: ProfileView): String? = v.startup?.lastUsed ?: v.startup?.next

    /** "Starts with: last used (Inkling 2 Mini)" / "Starts with: Qwen 3.8 (always)". */
    fun startupText(v: ProfileView): String {
        val pin = startPin(v)
        if (pin != LAST_USED) return "Starts with: ${name(v, pin)} (always)"
        return "Starts with: last used" + (lastUsed(v)?.let { " (${name(v, it)})" }.orEmpty())
    }

    /** The Starts with picker shows on a host with two or more models that knows the setting. */
    fun showStartup(v: ProfileView): Boolean =
        catalogueKeys(v).size >= 2 && (v.startup != null || STARTUP_KEY in v.profile)

    /** Starts with choices: value to label, Last used first. */
    fun startupOptions(v: ProfileView): List<Pair<String, String>> =
        listOf(LAST_USED to "Last used" + (lastUsed(v)?.let { " (${name(v, it)})" }.orEmpty())) +
            catalogueKeys(v).map { it to name(v, it) }

    /** `POST .../profile` body of a Starts with change. */
    fun startupBody(value: String): JsonObject = JsonObject(mapOf(STARTUP_KEY to JsonPrimitive(value)))

    fun startupSaved(v: ProfileView, value: String): String =
        if (value == LAST_USED) "The server starts with the model that served last" else "The server always starts with ${name(v, value)}"

    /** The badge on the model the next start loads: "always at start" (pinned) / "loads at start"; null on the others. */
    fun startBadge(v: ProfileView, key: String): String? {
        val pin = startPin(v)
        val atStart = if (pin != LAST_USED) pin else v.startup?.next ?: startupModel(v)
        return when {
            key != atStart -> null
            pin == key -> "always at start"
            else -> "loads at start"
        }
    }

    /** Choice -> label. */
    const val EMBEDDING_TABLE = "embedding_table"
    val EMBED_CHOICES = listOf("gpu_q4" to "GPU (Q4)", "gpu_full" to "GPU (full)", "host" to "Host RAM")

    fun embeddingChoice(p: Profile): String = when {
        word(p, "embedding_residency") == "host" -> "host"
        bool(p, "embedding_q4") -> "gpu_q4"
        else -> "gpu_full"
    }

    /** Choices a model offers; [has] = the model takes that key. */
    fun embeddingChoices(has: (String) -> Boolean): List<Pair<String, String>> =
        EMBED_CHOICES.filter { (c, _) -> c == "gpu_full" || has(if (c == "gpu_q4") "embedding_q4" else "embedding_residency") }

    fun embeddingKeys(choice: String, has: (String) -> Boolean): Profile = buildMap {
        if (has("embedding_residency")) put("embedding_residency", JsonPrimitive(if (choice == "host") "host" else "device"))
        if (has("embedding_q4")) put("embedding_q4", JsonPrimitive(choice == "gpu_q4"))
    }

    /** Family switches (models/settings.js `_offered`): shown only when the model's family takes them. */
    val FAMILY_OPTION_KEYS = setOf("prefill_cublas", "gdn_state_fp16", "adaptive_mtp", "embedding_q4", "lm_head_q6",
        "lm_head_draft", "fast_prefill_kernel", "cuda_graph_allowance_mib", "embedding_residency", "kv_lease_growth",
        "prefill_split_workspace_mib", "gdn_value_tile", "sampled_mtp_drafts", "dflash2_drafter_q4",
        "expert_cache_mib")

    /** A switch [draft]'s spec makes pointless (shown dimmed, kept; models/settings.js `_gated`). */
    fun gated(draft: Profile, key: String): Boolean = when (key) {
        "sampled_mtp_drafts" -> word(draft, "spec") != "mtp"
        "dflash2_drafter_q4" -> word(draft, "spec") != "dflash2"
        else -> false
    }

    /** Is [field] offered on [key]'s form: its row's `options`; without them, the startup model's `checks`; else yes. */
    fun offered(v: ProfileView, key: String, field: String): Boolean {
        if (field == EMBEDDING_TABLE) return offered(v, key, "embedding_q4") || offered(v, key, "embedding_residency")
        if (row(v, key)?.hiddenKeys?.contains(field) == true) return false  // never used by its family
        if (field !in FAMILY_OPTION_KEYS) return true
        row(v, key)?.options?.let { return field in it }
        if (key == startupModel(v) && v.checks.isNotEmpty()) return field in v.checks
        return true
    }

    fun name(v: ProfileView, key: String): String = row(v, key)?.alias?.takeIf { it.isNotEmpty() } ?: key

    /** Loading [key] when the loaded models fill `models_max`: who makes room ("A goes to sleep first" / "A unloads first"). */
    fun swapText(v: ProfileView, key: String): String? {
        val loaded = v.models.filter { it.state == "loaded" }.map { it.key }.ifEmpty { v.loaded }.filter { it != key }
        val max = v.router?.modelsMax ?: int(v.profile, "models_max") ?: 1
        if (loaded.isEmpty() || loaded.size < max) return null
        val a = loaded.first()
        val how = if (row(v, a)?.suspend == true) "goes to sleep first" else "unloads first"
        return "Loading ${name(v, key)} — ${name(v, a)} $how"
    }

    /** The optimistic line of a just-clicked action. */
    fun pendingText(v: ProfileView, key: String, action: ModelAction, u: HostUsage): String = when (action) {
        ModelAction.LOAD, ModelAction.WAKE -> swapText(v, key) ?: stateWord("loading", u)
        ModelAction.UNLOAD -> stateWord("unloading", u)
        ModelAction.SLEEP -> stateWord("sleeping_now", u)
        ModelAction.PIN, ModelAction.UNPIN -> ""
    }

    fun pending(v: ProfileView, key: String, action: ModelAction, u: HostUsage, nowMs: Long): PendingLoad =
        PendingLoad(key, action, nowMs, pendingText(v, key, action, u), failedBefore = row(v, key)?.failed == true)

    /** "Loading… 12 s". */
    fun pendingLine(p: PendingLoad, nowMs: Long): String = "${p.text} ${((nowMs - p.startedMs) / 1000).coerceAtLeast(0)} s"

    /** After a read: done when the state matches, failed when a (new) failure shows, or when `load_wait_seconds` passed. */
    fun outcome(p: PendingLoad, v: ProfileView, nowMs: Long, u: HostUsage): Pair<PendingOutcome, PendingLoad> {
        val st = modelState(v, p.model)
        val r = row(v, p.model)
        val seen = p.seenBusy || st == "loading" || st == "unloading" || st == "starting"
        val next = p.copy(seenBusy = seen)
        val out = when {
            p.action in setOf(ModelAction.LOAD, ModelAction.WAKE) && st == "loaded" -> PendingOutcome.Done
            p.action == ModelAction.UNLOAD && (st == "unloaded" || st == "stopped") -> PendingOutcome.Done
            p.action == ModelAction.SLEEP && st == "sleeping" -> PendingOutcome.Done
            st == "failed" && (seen || !p.failedBefore) ->
                PendingOutcome.Failed((r?.error?.let { "$it. " } ?: "${stateWord("failed", u)}. ") + "Change its settings, then try again.")
            st == "missing" || st == "unservable" -> PendingOutcome.Failed(stateLine(v, p.model, u).let { listOfNotNull(it.word, it.detail).joinToString(": ") })
            nowMs - p.startedMs > u.loadWaitSeconds * 1000L ->
                PendingOutcome.Failed("No answer after ${u.loadWaitSeconds} s. Check the GPU machine, then try again.")
            else -> PendingOutcome.Busy
        }
        return out to next
    }

    /** Screen opened with no model: the host's loaded model, else an asleep one (route `endpoint::model`), else null. */
    fun defaultRoute(hosts: List<HostRow>): String? {
        for (want in listOf("loaded", "sleeping")) {
            for (h in hosts) {
                val key = h.modelStates.entries.firstOrNull { it.value == want }?.key
                    ?: (if (want == "loaded") h.models.firstOrNull { it.loaded }?.id ?: h.loaded.firstOrNull() else null)
                if (key != null) return ModelKey(h.id, key).route
            }
        }
        return null
    }

    // ── presets ─────────────────────────────────────────────────────

    /** Keys of [preset] that differ from [base] (router keys and `model` left out on a model page). */
    fun presetChanges(preset: Profile, base: Profile, keys: Collection<String>? = null): JsonObject =
        JsonObject(preset.filter { (k, v) -> k != "model" && (keys == null || k in keys) && base[k] != v })

    /** A model page's saved presets: those of [key]. */
    fun modelPresets(rows: List<SavedPreset>, key: String): List<SavedPreset> = rows.filter { it.scope == "model" && it.model == key }

    fun serverPresets(rows: List<SavedPreset>): List<SavedPreset> = rows.filter { it.scope == "server" }

    /** What Save preset keeps while editing one: the preset's keys plus every key changed in the form. */
    fun presetValues(preset: Profile, draft: Profile, base: Profile, router: Boolean = false): JsonObject {
        val keys = (preset.keys + changedKeys(draft, base)).filter { it != "model" && (it in ROUTER_KEYS) == router }.distinct()
        return JsonObject(keys.mapNotNull { k -> draft[k]?.let { k to it } }.toMap())
    }

    fun presetApplyText(diff: JsonObject, base: Profile, running: Boolean, seconds: Int, options: Boolean = false): String = buildString {
        val lines = describe(diff, base)
        append(lines.ifEmpty { "Same values as now." })
        if (options) append("\nThis server's host options too.")
        if (diff.isNotEmpty()) append("\n\n").append(restartText(running, seconds))
    }

    // ── Host settings: the machine ──────────────────────────────────

    /** "RAM 23,000 MiB free of 61,645 MiB · 16,384 MiB pinned" (`host_memory`); null when the machine sent none. */
    fun ramText(m: HostMemory?): String? {
        if (m == null) return null
        val parts = buildList {
            when {
                m.availableMib != null && m.totalMib != null -> add("RAM ${mib(m.availableMib)} free of ${mib(m.totalMib)}")
                m.totalMib != null -> add("RAM ${mib(m.totalMib)}")
                m.availableMib != null -> add("RAM ${mib(m.availableMib)} free")
            }
            m.pinnedMib?.let { add("${mib(it)} pinned") }
            m.pinnedAllWarning?.let { add(it) }
        }
        return parts.joinToString(" · ").ifEmpty { null }
    }

    const val ASLEEP_TEXT = "Machine asleep. Reading its settings wakes it."
    const val ASLEEP_MACHINE_TEXT = "Machine asleep. Reading its memory wakes it."
}
