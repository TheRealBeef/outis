package dev.outis.app.feature.memory

import dev.outis.app.core.network.decode
import dev.outis.app.core.network.userText
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import dev.outis.app.core.network.ApiException
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.ui.OutisText
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisTextField
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.muted
import io.ktor.client.call.body
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.intOrNull

/**
 * "Test what the AI would see" (static/js/memory/injection.js:100-232, `GET /api/memory/dry-run`, admin only,
 * src/memory/routes.py `memory_dry_run`): the always-on set, the memories a sample message gets, near misses, what was
 * left out and why, the wiki sections, the possible entity matches, the matching skills, the token cost per kind and
 * the exact text the AI gets. Nothing is recorded.
 */
object DryRun {
    val SKIP_REASONS = mapOf(
        "approval_continuation" to "Continuing after an approval, so no new memories are looked up.",
        "no_content" to "The message has no words worth matching.",
        "slash_command" to "Slash commands do not get memories.",
        "tool_only_turn" to "Only tool calls are involved this turn.",
    )
    val ITEM_REASONS = mapOf(
        "below_threshold" to "not relevant enough (below the minimum relevance)",
        "word_only" to "shares only words, its meaning is too far (word-only matches: minimum meaning)",
        "stale" to "old auto-saved memory; scored lower and fell below the minimum",
        "recently_injected" to "already sent in the last few messages",
        "research_context" to "saved during research; kept out of normal chats",
        "persona_context" to "saved under a persona; kept out of normal chats",
    )

    fun sourceText(source: String?): String = when (source) {
        "auto" -> "auto-saved"
        "manual", "user" -> "added by you"
        null, "" -> "unknown"
        else -> source
    }

    private fun JsonObject.s(k: String) = (this[k] as? JsonPrimitive)?.contentOrNull
    private fun JsonObject.d(k: String) = (this[k] as? JsonPrimitive)?.doubleOrNull
    private fun fmt(v: Double?) = v?.let { String.format(java.util.Locale.ROOT, "%.2f", it) }

    /** "meaning #1, words #2" from {"meaning": 1, "words": 2} (`listRanks`). */
    fun listRanks(ranks: JsonObject?): String = listOf("meaning", "words").mapNotNull { k ->
        (ranks?.get(k) as? JsonPrimitive)?.intOrNull?.let { "$k #$it" }
    }.joinToString(", ")

    /** Place in the fused list + which lists found it, not the raw score (`rankText`, memory/injection.js). */
    fun rankText(m: JsonObject): String? {
        val now = listRanks(m["ranks"] as? JsonObject)
        val earlier = listRanks(m["earlier"] as? JsonObject)
        val lists = listOf(now, if (earlier.isNotEmpty()) "earlier messages: $earlier" else "").filter { it.isNotEmpty() }.joinToString("; ")
        val rank = (m["rank"] as? JsonPrimitive)?.intOrNull
        return when {
            rank != null -> "rank $rank" + if (lists.isNotEmpty()) " ($lists)" else ""
            lists.isNotEmpty() -> "found by $lists"
            else -> null
        }
    }

    /** The meta line under one memory (`memoryLine`, memory/injection.js). */
    fun meta(m: JsonObject, extra: String?): String = buildList {
        extra?.takeIf { it.isNotBlank() }?.let(::add)
        rankText(m)?.let(::add)
        val age = m.d("age_days")
        if (age != null) add("${Math.round(age)} days old") else m.s("saved")?.takeIf { it.isNotBlank() }?.let { add("saved $it") }
        add(sourceText(m.s("source")))
        m.s("kind")?.takeIf { it.isNotBlank() }?.let(::add)
        if ((m["stale"] as? JsonPrimitive)?.booleanOrNull == true) add("stale")
        (m["uses"] as? JsonPrimitive)?.intOrNull?.takeIf { it > 0 }?.let { add("shown ${it}x") }
        (m["used"] as? JsonPrimitive)?.intOrNull?.takeIf { it > 0 }?.let { add("used ${it}x") }
    }.joinToString(" · ")

    /** "Would be included at <setting> = 0.42 (now 0.50)." (`nearMissText`; the setting key stands in for its label). */
    fun nearMiss(m: JsonObject): String? {
        val nm = m["near_miss"] as? JsonObject ?: return null
        val at = fmt(nm.d("would_pass_at")) ?: return nm.s("hint")
        val floor = fmt(nm.d("floor"))
        return "Would be included at ${nm.s("setting") ?: "the setting"} = $at" + (floor?.let { " (now $it)" } ?: "") + "."
    }

    /** "Name (kind): summary" for one possible entity match (`entitySection`, memory/injection.js). */
    fun entityTitle(e: JsonObject): String {
        val name = e.s("name")?.ifBlank { null } ?: e.s("id").orEmpty()
        val kind = e.s("kind")?.ifBlank { null }?.let { " ($it)" }.orEmpty()
        val summary = e.s("summary")?.ifBlank { null }?.let { ": $it" }.orEmpty()
        return name + kind + summary
    }

    /** "rank 1 · matched by name, meaning". */
    fun entityMeta(e: JsonObject): String = listOfNotNull(
        (e["rank"] as? JsonPrimitive)?.intOrNull?.let { "rank $it" },
        e.s("matched")?.ifBlank { null }?.let { "matched by $it" },
    ).joinToString(" · ")

    /** "rank 1 · found by meaning, name" for one wiki section (`wikiSection`, memory/injection.js). */
    fun wikiMeta(w: JsonObject): String = listOfNotNull(
        (w["rank"] as? JsonPrimitive)?.intOrNull?.let { "rank $it" },
        (w["via"] as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }?.takeIf { it.isNotEmpty() }
            ?.let { "found by " + it.joinToString(", ") },
    ).joinToString(" · ")

    /** Est. tokens per kind (`COST_KINDS`, memory/injection.js; src/agent/prompt/usage.py INJECTED_KEYS). */
    val COST_KINDS = listOf("always" to "Always on (rules)", "atoms" to "Memories", "sections" to "Wiki sections",
        "howto" to "Skills", "entities" to "Entities", "related" to "Related")

    /** `always` (src/vault/library.py): rules + project_rules lines, project, pending, user_summary. */
    fun alwaysOn(o: JsonObject): JsonObject = (o["always"] as? JsonObject) ?: JsonObject(emptyMap())

    /** Global then project rule lines of [alwaysOn]. */
    fun alwaysLines(a: JsonObject): List<String> = listOf("rules", "project_rules").flatMap { k ->
        (a[k] as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }.orEmpty()
    }

    fun items(o: JsonObject, k: String): List<JsonObject> = (o[k] as? JsonArray)?.mapNotNull { it as? JsonObject }.orEmpty()

}

@Composable
fun MemoryDryRunCard(api: OutisApi) {
    val scope = rememberCoroutineScope()
    var message by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var result by remember { mutableStateOf<JsonObject?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var showRendered by remember { mutableStateOf(false) }
    CardGroup("Test what the AI would see", footer = "A sample message: which always-on rules, memories, wiki sections, entity matches and skills it would get, and what they cost. Nothing is recorded.") {
        Column(Modifier.padding(Space.md), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            OutisTextField(message, { message = it }, placeholder = "A message you might send", singleLine = false, minLines = 2, modifier = Modifier.fillMaxWidth())
            Row { PrimaryButton("Test", {
                if (message.isBlank()) return@PrimaryButton
                busy = true; error = null
                scope.launch {
                    try { result = api.get("/api/memory/dry-run", mapOf("message" to message.trim())).decode(); showRendered = false }
                    catch (e: ApiException) { error = if (e.status == 403) "Admin access is required for the test." else "Test failed: " + (e.message ?: "") }
                    catch (e: Exception) { if (e is kotlinx.coroutines.CancellationException) throw e; error = "Test failed: " + e.userText() }
                    busy = false
                }
            }, loading = busy, enabled = message.isNotBlank(), small = true) }
            error?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
        }
    }
    val r = result ?: return
    val s = { k: String -> (r[k] as? JsonPrimitive)?.contentOrNull }
    if (s("index_note") != null || (r["vector_index"] as? JsonPrimitive)?.booleanOrNull == false) {
        Banner("Search index offline: keyword matching only, so memories that say the same thing in other words are missed.",
            tone = BannerTone.Warn, modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.xs))
    }
    val skip = s("skip_reason")
    val always = DryRun.alwaysOn(r)
    if (!skip.isNullOrBlank()) Banner("No memories are looked up for this message. " + (DryRun.SKIP_REASONS[skip] ?: skip) +
        " Always-on rules are still sent.",
        modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.xs))
    run {
        val lines = DryRun.alwaysLines(always)
        val project = (always["project"] as? JsonPrimitive)?.contentOrNull.orEmpty()
        val pending = (always["pending"] as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }.orEmpty()
        val summary = (always["user_summary"] as? JsonPrimitive)?.contentOrNull.orEmpty()
        val footer = listOfNotNull(
            pending.takeIf { it.isNotEmpty() }?.let { "Changed, waiting in Trust (last trusted version sent): " + it.joinToString(", ") + "." },
            if (summary.isNotBlank()) "About the user (user page summary): $summary" else "About the user: nothing yet (your user page has no trusted summary).",
        ).joinToString("\n")
        CardGroup("Always on (Rules page" + (if (project.isNotBlank()) ", project $project" else "") + ")", count = lines.size.takeIf { it > 0 }, footer = footer) {
            if (lines.isEmpty()) Text("None. Rules go on Profile/Rules.md (a rule memory you save lands there).", style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(Space.md))
            lines.forEachIndexed { i, t -> ListRow(t, subtitle = null, divider = i < lines.lastIndex) }
        }
    }
    if (skip.isNullOrBlank()) {
        Section("Memories sent with this message", null, DryRun.items(r, "memories"), "None cleared the minimum relevance.") { null }
        val near = DryRun.items(r, "near_misses")
        val reason = { m: JsonObject -> (m["reason"] as? JsonPrimitive)?.contentOrNull?.let { DryRun.ITEM_REASONS[it] ?: it } ?: "skipped" }
        if (near.isNotEmpty()) Section("Almost included", null, near, "", reason)
        val nearIds = near.mapNotNull { (it["id"] as? JsonPrimitive)?.contentOrNull }.toSet()
        Section("Considered but left out", null, DryRun.items(r, "skipped").filter { (it["id"] as? JsonPrimitive)?.contentOrNull !in nearIds },
            "Nothing else came close.", reason)
    }
    if (skip.isNullOrBlank()) {
        val ents = DryRun.items(r, "entities")
        CardGroup("Possible entity matches sent with this message", count = ents.size.takeIf { it > 0 }) {
            if (ents.isEmpty()) Text("No entity matches this message by name or meaning.", style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(Space.md))
            ents.forEachIndexed { i, e -> ListRow(DryRun.entityTitle(e), subtitle = DryRun.entityMeta(e), divider = i < ents.lastIndex) }
        }
    }
    if (skip.isNullOrBlank()) {
        val wiki = DryRun.items(r, "wiki")
        CardGroup("Wiki sections sent with this message", count = wiki.size.takeIf { it > 0 }) {
            if (wiki.isEmpty()) Text("No trusted wiki page matches this message strongly.", style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(Space.md))
            wiki.forEachIndexed { i, w ->
                val title = (w["citation"] as? JsonPrimitive)?.contentOrNull?.ifBlank { null } ?: (w["title"] as? JsonPrimitive)?.contentOrNull.orEmpty()
                ListRow(title, subtitle = DryRun.wikiMeta(w), divider = i < wiki.lastIndex)
            }
        }
    }
    val skills = r["skills"] as? JsonObject
    val rel = skills?.let { DryRun.items(it, "relevant") }.orEmpty()
    val count = (skills?.get("index_count") as? JsonPrimitive)?.intOrNull ?: 0
    CardGroup("Skills", footer = "$count skill${if (count == 1) "" else "s"} listed in the prompt index" +
        if (rel.isNotEmpty()) "; how-tos whose When to use matches this message above (best first)." else "; no When to use matches this message closely.") {
        if (rel.isEmpty()) ListRow("None match", subtitle = null)
        rel.forEachIndexed { i, sk ->
            val whenText = (sk["when"] as? JsonPrimitive)?.contentOrNull?.ifBlank { null } ?: (sk["description"] as? JsonPrimitive)?.contentOrNull
            ListRow((sk["name"] as? JsonPrimitive)?.contentOrNull.orEmpty(), subtitle = whenText, divider = i < rel.lastIndex)
        }
    }
    (r["cost"] as? JsonObject)?.let { cost ->
        val vals = DryRun.COST_KINDS.map { (k, label) -> label to ((cost[k] as? JsonPrimitive)?.intOrNull ?: 0) }
        CardGroup("Cost per kind", footer = "Total %,d~ tokens (estimate).".format(vals.sumOf { it.second })) {
            vals.forEachIndexed { i, (label, v) -> ListRow(label, meta = "%,d~".format(v), divider = i < vals.lastIndex) }
        }
    }
    val rendered = r["rendered"] as? JsonObject
    val text = listOf("always", "howto", "related", "retrieved", "entities", "wiki")
        .mapNotNull { (rendered?.get(it) as? JsonPrimitive)?.contentOrNull }
        .filter { it.isNotBlank() }.joinToString("\n\n")
    if (text.isNotBlank()) {
        LinkButton(if (showRendered) "Hide the exact text" else "Exact text the AI gets", { showRendered = !showRendered }, modifier = Modifier.padding(horizontal = Space.gutter))
        if (showRendered) SelectionContainer {
            Text(text, style = OutisText.meta, modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.xs))
        }
    }
}

@Composable
private fun Section(title: String, footer: String?, items: List<JsonObject>, empty: String, extra: (JsonObject) -> String?) {
    CardGroup(title, count = items.size.takeIf { it > 0 }, footer = footer) {
        if (items.isEmpty()) Text(empty, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(Space.md))
        items.forEachIndexed { i, m ->
            val sub = listOfNotNull(DryRun.meta(m, extra(m)), DryRun.nearMiss(m)).joinToString("\n")
            ListRow((m["text"] as? JsonPrimitive)?.contentOrNull.orEmpty(), subtitle = sub, subtitleLines = 4, divider = i < items.lastIndex)
        }
    }
}
