package dev.outis.app.feature.settings

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshots.SnapshotStateMap
import androidx.compose.ui.Modifier
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.jsonElement
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.cardItems
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull

/**
 * Keys whose choices come from what is set up (accounts, integrations, hosts), as the web's selects
 * (settings/notificationsPage.js `_fillEmailAccounts` / `_fillWebhooks`, cardDefs.js `_providerSelect`).
 */
object DynamicChoices {
    const val EMAIL_ACCOUNT = "notify_email_account_id"
    const val WEBHOOK = "notify_webhook_integration_id"
    const val TTS = "tts_provider"
    const val STT = "stt_provider"
    val KEYS = setOf(EMAIL_ACCOUNT, WEBHOOK, TTS, STT)

    private val TTS_BUILTINS = listOf("none" to "None: devices speak with their own voices", "local" to "Kokoro-82M on this server")
    private val STT_BUILTINS = listOf("none" to "None: devices transcribe on their own", "local" to "faster-whisper on this server")
    private val TTS_MODEL = Regex("tts|audio|speech|kokoro", RegexOption.IGNORE_CASE)
    private val STT_MODEL = Regex("whisper|stt|transcri|parakeet|asr|audio|speech", RegexOption.IGNORE_CASE)
    private const val TTS_DEFAULT_MODEL = "tts-1"

    /**
     * What a text to speech provider pick saves (cardDefs.js `_tts`): the provider's own default voice and,
     * for a host ([hostModels] = its models), a speech model it lists (the current one if listed), else tts-1.
     */
    fun ttsPatch(provider: String, hostModels: List<String>?, currentModel: String): Map<String, JsonElement> {
        val out = linkedMapOf<String, JsonElement>(TTS to JsonPrimitive(provider), "tts_voice" to JsonPrimitive(""))
        if (provider.startsWith("endpoint:")) {
            val own = hostModels.orEmpty().filter(TTS_MODEL::containsMatchIn)
            out["tts_model"] = JsonPrimitive(if (currentModel in own) currentModel else own.firstOrNull() ?: TTS_DEFAULT_MODEL)
        }
        return out
    }

    /** [spec] as a choice row over [options] (value, label); a saved value missing from them stays listed. */
    fun apply(spec: SettingSpec, options: List<Pair<String, String>>?, saved: JsonElement?): SettingSpec {
        if (options == null) return spec
        val cur = (saved as? JsonPrimitive)?.contentOrNull.orEmpty()
        val all = if (cur.isNotEmpty() && options.none { it.first == cur }) options + (cur to "$cur (not available now)") else options
        return spec.copy(kind = FieldKind.CHOICE, rawKind = "choice", switch = null, choices = all.map { Choice(JsonPrimitive(it.first), it.second) })
    }

    private fun JsonObject.t(k: String) = (this[k] as? JsonPrimitive)?.contentOrNull?.takeIf { it.isNotEmpty() }
    private fun JsonObject.b(k: String) = (this[k] as? JsonPrimitive)?.booleanOrNull

    /** `GET /api/email/accounts`: accounts that can send (SMTP set up), "" = the default account. */
    fun emailAccounts(root: JsonElement): List<Pair<String, String>> {
        val list = ((root as? JsonObject)?.get("accounts") as? JsonArray).orEmpty().mapNotNull { it as? JsonObject }
            .filter { a -> a.t("smtp_host") != null && a.t("smtp_user") != null && (a.b("has_smtp_password") == true || a.t("oauth_provider") == "google") }
        val rows = list.mapNotNull { a ->
            val id = a.t("id") ?: return@mapNotNull null
            id to ((a.t("name") ?: a.t("from_address") ?: a.t("imap_user") ?: "Unnamed") + if (a.b("is_default") == true) " (default)" else "")
        }
        return listOf("" to if (rows.isEmpty()) "No account with SMTP" else "Default account") + rows
    }

    /** `GET /api/auth/integrations`: enabled integrations with a base URL, "" = none picked. */
    fun webhooks(root: JsonElement): List<Pair<String, String>> {
        val rows = ((root as? JsonObject)?.get("integrations") as? JsonArray).orEmpty().mapNotNull { it as? JsonObject }
            .filter { it.t("base_url") != null && it.b("enabled") != false }
            .mapNotNull { i -> i.t("id")?.let { id -> id to (i.t("name") ?: id) } }
        return listOf("" to if (rows.isEmpty()) "No integrations configured" else "Pick an integration") + rows
    }

    /**
     * Speech engines: the built-ins, then enabled hosts. Text to speech: hosts with a speech model only.
     * Speech to text (cardDefs.js `_stt`): hosts with a transcription model first, the rest marked last.
     */
    fun speech(key: String, endpoints: List<EndpointRow>): List<Pair<String, String>> {
        val enabled = endpoints.filter { it.enabled }
        fun row(e: EndpointRow, note: String) = "endpoint:${e.id}" to "${e.name} ($note)"
        if (key == TTS) return TTS_BUILTINS + enabled.filter { it.models.any(TTS_MODEL::containsMatchIn) }.map { row(it, "a host you added") }
        val (hears, rest) = enabled.partition { it.models.any(STT_MODEL::containsMatchIn) }
        return STT_BUILTINS + hears.map { row(it, "a host you added") } + rest.map { row(it, "no transcription model listed") }
    }
}

/** Loads the [DynamicChoices] lists for those of [keys] that need one; empty until loaded or when none apply. */
@Composable
fun rememberDynamicChoices(api: OutisApi, keys: Collection<String>): Map<String, List<Pair<String, String>>> {
    val wanted = remember(keys) { keys.filter { it in DynamicChoices.KEYS }.toSet() }
    var out by remember { mutableStateOf<Map<String, List<Pair<String, String>>>>(emptyMap()) }
    LaunchedEffect(wanted) {
        if (wanted.isEmpty()) return@LaunchedEffect
        val m = mutableMapOf<String, List<Pair<String, String>>>()
        if (DynamicChoices.EMAIL_ACCOUNT in wanted) attempt { DynamicChoices.emailAccounts(api.get("/api/email/accounts").jsonElement()) }.getOrNull()?.let { m[DynamicChoices.EMAIL_ACCOUNT] = it }
        if (DynamicChoices.WEBHOOK in wanted) attempt { DynamicChoices.webhooks(api.get("/api/auth/integrations").jsonElement()) }.getOrNull()?.let { m[DynamicChoices.WEBHOOK] = it }
        if (DynamicChoices.TTS in wanted || DynamicChoices.STT in wanted) {
            attempt { AdminApi(api).endpoints() }.getOrNull()?.let { eps ->
                for (k in listOf(DynamicChoices.TTS, DynamicChoices.STT)) if (k in wanted) m[k] = DynamicChoices.speech(k, eps)
            }
        }
        out = m
    }
    return out
}

/** One generic row bound to [vm]; [onNative] opens the page that edits a web-only / read-only key. */
@Composable
fun VmSettingRow(vm: SettingsViewModel, sp: SettingSpec, onNative: (SettingSpec) -> Unit, context: String? = null) {
    SettingRow(
        spec = sp,
        value = vm.values[sp.key],
        editable = vm.editable(sp.key),
        saving = vm.saving[sp.key] == true,
        isAdmin = vm.isAdmin,
        onSave = { v -> vm.save(sp.key, v) },
        onOpenWeb = { onNative(sp) },
        context = context,
        nativePage = SettingsNav.nativePage(sp)?.takeIf { vm.isAdmin }?.second,
    )
}

/**
 * Generic rows of [keys] grouped by card (headings = card titles, cardless keys under [fallbackTitle]),
 * each card's advanced rows in one closed "Advanced" group. Internal keys are skipped.
 */
fun LazyListScope.settingBlocks(
    vm: SettingsViewModel,
    keys: List<String>,
    open: SnapshotStateMap<String, Boolean>,
    prefix: String,
    onNative: (SettingSpec) -> Unit,
    fallbackTitle: String? = null,
    titles: Boolean = true,
    choices: Map<String, List<Pair<String, String>>> = emptyMap(),
    extraRows: Map<String, @Composable () -> Unit> = emptyMap(),
) {
    val specs = keys.mapNotNull { vm.specs[it] }.filterNot { it.internal }
        .map { DynamicChoices.apply(it, choices[it.key], vm.values[it.key]) }
    SettingsCards.blocks(specs, fallbackTitle).forEachIndexed { gi, block ->
        val id = "$prefix$gi"
        item(key = "h:$id") {
            if (titles && block.title != null) SectionHeader(block.title) else Spacer(Modifier.height(Space.md))
        }
        val extra = block.card?.let(extraRows::get)
        val rows: List<SettingSpec?> = if (extra != null) block.everyday + null else block.everyday
        cardItems(rows, key = { "$prefix:" + (it?.key ?: "extra") }) { sp -> if (sp != null) VmSettingRow(vm, sp, onNative) else extra?.invoke() }
        if (block.advanced.isNotEmpty()) {
            val isOpen = open[id] == true
            item(key = "a:$id") {
                Box(Modifier.padding(horizontal = Space.gutter, vertical = Space.xs)) {
                    ListRow(
                        "Advanced",
                        subtitle = "${block.advanced.size} more",
                        icon = if (isOpen) OutisIcons.ChevronDown else OutisIcons.ChevronRight,
                        onClick = { open[id] = !isOpen },
                    )
                }
            }
            if (isOpen) cardItems(block.advanced, key = { "adv:$prefix:" + it.key }) { VmSettingRow(vm, it, onNative) }
        }
    }
}

/** The generic rows a native admin screen draws for its web tab ([SettingsTabs.NATIVE]). */
class TabRows(val vm: SettingsViewModel, val keys: List<String>, val onNative: (SettingSpec) -> Unit)

/** [rows] minus [skip] (keys the screen edits itself), as cards with their Advanced groups. */
fun LazyListScope.nativeTabRows(rows: TabRows?, open: SnapshotStateMap<String, Boolean>, skip: Set<String> = emptySet()) {
    if (rows == null) return
    val keys = rows.keys.filter { it !in skip }
    if (keys.isNotEmpty()) settingBlocks(rows.vm, keys, open, "tab.", rows.onNative)
}
