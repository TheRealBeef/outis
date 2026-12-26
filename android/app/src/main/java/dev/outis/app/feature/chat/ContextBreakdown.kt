package dev.outis.app.feature.chat

import dev.outis.app.core.network.i
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject

/** One row of the context breakdown (chat/contextHeader.js `_contextBreakdownGroups`); children sum to [tokens]. */
data class ContextPart(val key: String, val label: String, val tokens: Int, val children: List<ContextPart> = emptyList())

private val CONTEXT_PARTS = listOf(
    "system" to "System prompt", "tools" to "Tool schemas", "injected" to "Context blocks",
    "summary" to "Compaction summary", "messages" to "Conversation",
)
private val INJECTED_PARTS = listOf(
    "always" to "Always-on pages", "atoms" to "Memories", "sections" to "Wiki sections", "howto" to "Skills",
    "entities" to "Entities", "related" to "Related", "other" to "Other (web, files, date)",
)

/** Children fitted to [total]: shortfall to [restKey], excess off the largest. */
internal fun fitParts(total: Int, parts: List<ContextPart>, restKey: String): List<ContextPart> {
    val tokens = parts.map { it.tokens.coerceAtLeast(0) }.toMutableList()
    var diff = total - tokens.sum()
    if (diff > 0) {
        val rest = parts.indexOfFirst { it.key == restKey }
        if (rest >= 0) tokens[rest] += diff
        diff = 0
    }
    for (idx in tokens.indices.sortedByDescending { tokens[it] }) {
        if (diff >= 0) break
        val cut = minOf(tokens[idx], -diff)
        tokens[idx] -= cut
        diff += cut
    }
    return parts.mapIndexed { idx, p -> p.copy(tokens = tokens[idx]) }.filter { it.tokens > 0 }
}

private fun children(key: String, total: Int, d: JsonObject): List<ContextPart> {
    if (key == "injected") {
        val inj = d["usage_injected"] as? JsonObject ?: return emptyList()
        return fitParts(total, INJECTED_PARTS.map { (k, l) -> ContextPart(k, l, inj.i(k) ?: 0) }, "other")
    }
    val trail = d["usage_trail"] as? JsonObject
    val work = trail.i("tokens") ?: 0
    if (key == "messages" && work > 0) {
        val think = minOf(work, trail.i("thinking") ?: 0)
        return fitParts(total, listOf(
            ContextPart("chat", "Chat messages", total - work),
            ContextPart("work", "Earlier tool work", work - think),
            ContextPart("thinking", "Earlier thinking", think),
        ), "chat")
    }
    return emptyList()
}

/** Top-level parts of the last prompt, then Free; a part's children only when there are two or more. */
fun contextBreakdown(d: JsonObject?): List<ContextPart> {
    if (d == null) return emptyList()
    val b = d["breakdown"] as? JsonObject
    val toolCount = d.i("usage_tool_count") ?: 0
    val out = CONTEXT_PARTS.mapNotNull { (k, label) ->
        val v = b.i(k) ?: 0
        if (v <= 0) return@mapNotNull null
        val kids = children(k, v, d)
        ContextPart(k, if (k == "tools" && toolCount > 0) "$label ($toolCount)" else label, v, if (kids.size > 1) kids else emptyList())
    }.toMutableList()
    val ctx = d.i("context_length") ?: 0
    val free = ctx - (d.i("used_tokens") ?: 0)
    if (out.isNotEmpty() && ctx > 0 && free > 0) out += ContextPart("free", "Free", free)
    return out
}

/** "82% of 50,100": server prompt cache over the last turn's rounds; null without a cache count. */
fun contextCacheLine(d: JsonObject?): String? {
    val c = d?.get("usage_cache") as? JsonObject ?: return null
    val input = c.i("input") ?: 0
    val cached = minOf(input, c.i("cached") ?: 0)
    if (input <= 0) return null
    return "${Math.round(cached * 100.0 / input)}% of ${"%,d".format(input)}"
}

/** One per-chat generation field to save; the other stays as stored (backend applies only keys present). */
sealed class GenerationChange {
    data class Temperature(val value: Double?) : GenerationChange()

    fun body(): JsonObject = buildJsonObject {
        when (this@GenerationChange) {
            is Temperature -> put("temperature_override", value?.let { JsonPrimitive(it) } ?: JsonNull)
        }
    }
}
