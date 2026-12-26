package dev.outis.app.feature.settings

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ColorScheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import dev.outis.app.core.ui.Radius
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.divider
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.success
import dev.outis.app.core.ui.warn
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull
import java.util.Locale
import kotlin.math.abs
import kotlin.math.roundToInt

/** The room estimate (`estimate.room`, and `POST /api/model-hosts/{id}/estimate`; src/models/room_estimate.py):
 * what a model's NInfer start takes on the GPU, part by part. Web twin: static/js/models/roomEstimate.js. */
data class RoomPart(val key: String, val label: String, val mib: Int, val source: String, val detail: String,
                    val sourceText: String = source,
                    /** measured | exact | fitted | unmeasured | setting | figure (src/models/room_learn.py). */
                    val basis: String = "",
                    /** ± MiB; null = not known (not yet measured). */
                    val errorMib: Int? = null)

/** A display block (`blocks[]`): model | context | leftover, with its ± bar and the settings that move it.
 * [expertCache]: the leftover is the automatic expert cache (experts in host RAM). */
data class RoomBlock(val key: String, val label: String, val mib: Int, val errorMib: Int, val settings: List<String>,
                     val unmeasured: List<String>, val expertCache: Boolean = false)

/** `engine_check`: the engine's own refusal numbers (src/models/room_refusal.py); they decide the verdict when present. */
data class EngineCheck(
    val fits: Boolean?,
    val runtimeMib: Int? = null,
    val headroomMib: Int? = null,
    val availableMib: Int? = null,
    val shortMib: Int? = null,
    val maxContext: Int? = null,
    val basis: String = "",
    val errorMib: Int? = null,
)

data class RoomEstimate(
    val totalMib: Int?,
    val budgetMib: Int?,
    val gpuTotalMib: Int?,
    val reserveMib: Int?,
    val freeMib: Int?,
    val freeAfterStartMib: Int?,
    val fits: Boolean?,
    val maxContext: Int?,
    val kvTokens: Int?,
    val parts: List<RoomPart>,
    val hostParts: List<RoomPart>,
    val confidence: String,
    val basis: String,
    val notes: List<String>,
    /** Measured starts the costs were learned from. */
    val observations: Int = 0,
    /** ± MiB of the total; the verdict uses total + it. */
    val errorMib: Int? = null,
    /** "What changed since the last start", one line per setting. */
    val changes: List<String> = emptyList(),
    /** Model / Context / Leftover: what the bar shows (parts stay for detail). */
    val blocks: List<RoomBlock> = emptyList(),
    val engineCheck: EngineCheck? = null,
    val hostRam: HostRam? = null,
    /** Streamed KV: the GPU's and host RAM's bounds of the most context ([maxContext] = the smaller). */
    val maxContextGpu: Int? = null,
    val maxContextHostRam: Int? = null,
)

object RoomEstimateLogic {
    private fun JsonElement?.o(): JsonObject? = this as? JsonObject
    private fun JsonObject.i(k: String): Int? = (this[k] as? JsonPrimitive)?.takeIf { !it.isString }?.content?.toDoubleOrNull()?.roundToInt()
    private fun JsonObject.s(k: String): String? = (this[k] as? JsonPrimitive)?.takeIf { it.isString }?.contentOrNull

    private fun parts(e: JsonElement?): List<RoomPart> = ((e as? JsonArray) ?: JsonArray(emptyList())).mapNotNull { p ->
        val o = p.o() ?: return@mapNotNull null
        val key = o.s("key") ?: return@mapNotNull null
        val source = o.s("source") ?: "estimated"
        RoomPart(key, o.s("label") ?: key, o.i("mib") ?: 0, source, o.s("detail").orEmpty(), o.s("source_text") ?: source,
            o.s("basis").orEmpty(), o.i("error_mib"))
    }

    fun parse(e: JsonElement?): RoomEstimate? {
        val o = e.o() ?: return null
        return RoomEstimate(
            totalMib = o.i("total_mib"), budgetMib = o.i("budget_mib"), gpuTotalMib = o.i("gpu_total_mib"),
            reserveMib = o.i("reserve_mib"), freeMib = o.i("free_mib"), freeAfterStartMib = o.i("free_after_start_mib"),
            fits = (o["fits"] as? JsonPrimitive)?.booleanOrNull, maxContext = o.i("max_context_that_fits"),
            kvTokens = o.i("kv_tokens"), parts = parts(o["parts"]), hostParts = parts(o["host_parts"]),
            confidence = o.s("confidence") ?: "none", basis = o.s("basis").orEmpty(),
            notes = ((o["notes"] as? JsonArray) ?: JsonArray(emptyList())).mapNotNull { (it as? JsonPrimitive)?.contentOrNull },
            observations = o.i("observations") ?: 0,
            errorMib = o.i("error_mib"),
            changes = ((o["changes"] as? JsonArray) ?: JsonArray(emptyList())).mapNotNull { it.o()?.s("text") },
            blocks = ((o["blocks"] as? JsonArray) ?: JsonArray(emptyList())).mapNotNull { b ->
                val bo = b.o() ?: return@mapNotNull null
                val key = bo.s("key") ?: return@mapNotNull null
                fun words(k: String) = ((bo[k] as? JsonArray) ?: JsonArray(emptyList())).mapNotNull { (it as? JsonPrimitive)?.contentOrNull }
                RoomBlock(key, bo.s("label") ?: key, bo.i("mib") ?: 0, bo.i("error_mib") ?: 0, words("settings"), words("unmeasured"),
                    (bo["expert_cache"] as? JsonPrimitive)?.booleanOrNull == true)
            },
            engineCheck = o["engine_check"].o()?.let { c ->
                EngineCheck((c["fits"] as? JsonPrimitive)?.booleanOrNull, c.i("runtime_mib"), c.i("headroom_mib"), c.i("available_mib"),
                    c.i("short_mib"), c.i("max_context"), c.s("basis").orEmpty(), c.i("error_mib"))
            },
            hostRam = ModelSettingsLogic.hostRam(o["host_ram"]),
            maxContextGpu = o.i("max_context_gpu"), maxContextHostRam = o.i("max_context_host_ram"),
        )
    }

    /** fits | wont_fit | unknown (no parts or blocks: unknown, like the web's widget). */
    fun verdict(r: RoomEstimate?): String = when {
        r == null || r.parts.isEmpty() || r.blocks.isEmpty() -> "unknown"
        r.fits == true -> "fits"
        r.fits == false -> "wont_fit"
        else -> "unknown"
    }

    fun gib(mib: Int?): String = when {
        mib == null -> "?"
        abs(mib) >= 1024 -> String.format(Locale.UK, "%.1f GiB", mib / 1024.0)
        else -> String.format(Locale.UK, "%,d MiB", mib)
    }

    fun k(n: Int?): String = if (n == null) "?" else "${(n / 1000.0).roundToInt()}k"

    private fun block(r: RoomEstimate, key: String) = r.blocks.firstOrNull { it.key == key }

    /** Bar segments: Model, Context, Leftover (when positive), as shares of max(budget, model + context). */
    fun shares(r: RoomEstimate): List<Pair<String, Float>> {
        val used = (block(r, "model")?.mib ?: 0) + (block(r, "context")?.mib ?: 0)
        val scale = maxOf(r.budgetMib ?: 0, used).takeIf { it > 0 } ?: return emptyList()
        return r.blocks.filter { it.mib > 0 }.map { it.key to it.mib.toFloat() / scale }
    }

    fun headline(r: RoomEstimate?): String {
        val left = r?.let { block(it, "leftover") }
        val short = r?.engineCheck?.shortMib?.takeIf { it != 0 }
        return when {
            r == null -> "Estimating…"
            r.parts.isEmpty() || r.blocks.isEmpty() -> "Unknown"
            r.fits == null -> if (r.budgetMib == null) "GPU size not known yet" else "Unknown"
            r.fits == false && short != null -> "Won't fit · ${gib(short)} short (engine numbers)"
            r.fits == false -> "Won't fit" + (left?.mib?.takeIf { it < 0 }?.let { " · ${gib(-it)} over" } ?: "")
            left?.expertCache == true -> "Fits · expert cache ${gib(left.mib)}"
            else -> "Fits" + (left?.let { " · ${gib(it.mib)} left over" } ?: "")
        }
    }

    fun subline(r: RoomEstimate): String = listOfNotNull(
        r.budgetMib?.let { "GPU ${gib(r.gpuTotalMib)}, ${gib(r.reserveMib)} in use by others and the driver" },
        r.maxContext?.let { "most context that fits with these settings: ${k(it)}" +
            (r.maxContextHostRam?.let { h -> " (host RAM ${k(h)}, GPU ${r.maxContextGpu?.let { g -> k(g) } ?: "?"})" } ?: "") },
    ).joinToString(" · ")

    fun blockText(b: RoomBlock): String =
        "${b.label} ${gib(b.mib)}" + (if (b.errorMib > 0) " ±${gib(b.errorMib)}" else "") +
            (if (b.unmeasured.isNotEmpty()) " (partly engine figures)" else "")

    fun partText(p: RoomPart): String =
        "${p.label} ${gib(p.mib)}" + when {
            p.basis == "fitted" && (p.errorMib ?: 0) > 0 -> " ±${gib(p.errorMib)}"
            p.basis == "unmeasured" -> " (not measured)"
            p.basis == "figure" -> " (figure)"
            else -> ""
        }

    /** Where the numbers come from (web roomEstimate.js `basis`). */
    fun basisText(r: RoomEstimate): String = when {
        r.confidence == "measured" -> "Measured: these exact settings started before"
        r.confidence == "estimated" || r.observations == 0 -> "Engine figures: each start of this model measures them"
        else -> (if (r.confidence == "solved") "Solved" else "Partly solved") +
            " from ${r.observations} measured start" + if (r.observations == 1) "" else "s"
    }

    fun hostText(r: RoomEstimate): String =
        if (r.hostParts.isEmpty()) "" else "Host RAM: " + r.hostParts.joinToString(" · ") { "${it.label} ${gib(it.mib)}" }
}

/** Segment colour by part (theme colours only; headroom and free stay the track). */
private fun ColorScheme.roomColour(key: String): Color = when (key) {
    "model" -> accent
    "context" -> success
    "weights" -> accent
    "drafter" -> secondary
    "vision", "vision_workspace" -> tertiary
    "workspace", "graphs" -> warn
    "lane_state", "snapshots", "state_slots", "shared" -> primary.copy(alpha = 0.55f)
    "kv" -> success
    "kv_extra" -> success.copy(alpha = 0.45f)
    "other" -> muted
    else -> Color.Transparent
}

/** The stacked GPU bar with a legend; [stale] dims it while a newer estimate is on its way. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun RoomEstimateBar(r: RoomEstimate, stale: Boolean) {
    val c = MaterialTheme.colorScheme
    val alpha = if (stale) 0.5f else 1f
    val verdict = RoomEstimateLogic.verdict(r)
    Column(verticalArrangement = Arrangement.spacedBy(Space.xs)) {
        Text(RoomEstimateLogic.headline(r), style = MaterialTheme.typography.titleSmall,
            color = when (verdict) { "fits" -> c.success; "wont_fit" -> c.error; else -> c.muted }.let { if (stale) it.copy(alpha = 0.6f) else it })
        if (verdict == "unknown" && (r.parts.isEmpty() || r.blocks.isEmpty())) {
            r.notes.forEach { Text(it, style = MaterialTheme.typography.bodySmall, color = c.muted) }
            return@Column
        }
        Row(
            Modifier.fillMaxWidth().height(Space.md).clip(RoundedCornerShape(Radius.pill)).background(c.divider)
                .semantics { contentDescription = "GPU memory: " + r.blocks.joinToString(", ") { RoomEstimateLogic.blockText(it) } },
        ) {
            RoomEstimateLogic.shares(r).forEach { (key, share) ->
                if (share > 0f) Box(Modifier.weight(share).fillMaxHeight().background(c.roomColour(key).copy(alpha = c.roomColour(key).alpha * alpha)))
            }
            val used = RoomEstimateLogic.shares(r).sumOf { it.second.toDouble() }.toFloat()
            if (1f - used > 0.001f) Box(Modifier.weight(1f - used).fillMaxHeight())
        }
        Text(RoomEstimateLogic.subline(r), style = MaterialTheme.typography.bodySmall, color = c.muted)
        FlowRow(horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalArrangement = Arrangement.spacedBy(Space.xs)) {
            r.blocks.forEach { b ->
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Space.xs)) {
                    Box(Modifier.size(Space.sm).clip(RoundedCornerShape(Radius.xs)).background(c.roomColour(b.key)))
                    Text(RoomEstimateLogic.blockText(b), style = MaterialTheme.typography.bodySmall)
                }
            }
        }
        RoomEstimateLogic.hostText(r).takeIf { it.isNotEmpty() }?.let {
            Text(it, style = MaterialTheme.typography.bodySmall, color = c.muted)
        }
        if (r.changes.isNotEmpty()) {
            Text("Since the last start", style = MaterialTheme.typography.bodySmall, color = c.muted)
            r.changes.forEach { Text("- $it", style = MaterialTheme.typography.bodySmall) }
        }
        r.notes.forEach { Text("- $it", style = MaterialTheme.typography.bodySmall, color = c.muted) }
        Text(RoomEstimateLogic.basisText(r), style = MaterialTheme.typography.bodySmall, color = c.muted)
    }
}
