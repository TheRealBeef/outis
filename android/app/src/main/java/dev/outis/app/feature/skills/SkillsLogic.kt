package dev.outis.app.feature.skills

/** Hunk states shown on the Assist list (web skills/editor.js:1170-1176, 1269-1273). */
enum class HunkState { OPEN, ACCEPTED, REJECTED, STALE }

/**
 * `before` with [hunks] applied, bottom-up so earlier line numbers stay valid. Same rule as the
 * server's `apply_hunks` (src/skills/assist.py:123-128): `start`/`end` index lines of
 * `before` (end exclusive), split on "\n".
 */
fun applyHunks(before: String, hunks: Collection<AssistHunk>): String {
    val lines = before.split("\n").toMutableList()
    for (h in hunks.sortedWith(compareByDescending<AssistHunk> { it.start }.thenByDescending { it.end })) {
        val s = h.start.coerceIn(0, lines.size)
        val e = h.end.coerceIn(s, lines.size)
        repeat(e - s) { lines.removeAt(s) }
        lines.addAll(s, h.new)
    }
    return lines.joinToString("\n")
}

/** Label as the web shows it (skills/editor.js:1140-1143). */
fun hunkLabel(h: AssistHunk): String = when {
    h.old.isEmpty() -> "Add before line ${h.start + 1}"
    h.end - h.start > 1 -> "Lines ${h.start + 1}-${h.end}"
    else -> "Line ${h.start + 1}"
}

/**
 * An Assist proposal as an accept / reject list. The editor text is derived: while it still equals
 * [expected], accepting a hunk gives the base with every accepted hunk applied. A hand edit since
 * the proposal makes the line numbers stale, so the hunk is marked [HunkState.STALE]
 * ("text changed: ask again", as the web does).
 */
data class AssistProposal(
    val base: String,
    val hunks: List<AssistHunk>,
    val states: Map<Int, HunkState> = hunks.associate { it.id to HunkState.OPEN },
    val note: String = "",
    val bodyChars: Int? = null,
    val budget: Int? = null,
) {
    val accepted: List<AssistHunk> get() = hunks.filter { states[it.id] == HunkState.ACCEPTED }
    val openCount: Int get() = hunks.count { states[it.id] == HunkState.OPEN }
    val anyAccepted: Boolean get() = accepted.isNotEmpty()

    /** The text the editor should hold given the accepted hunks. */
    fun expected(): String = applyHunks(base, accepted)

    fun state(id: Int): HunkState = states[id] ?: HunkState.OPEN

    /** Result of [accept]: the new proposal and the editor text to show. */
    data class Step(val proposal: AssistProposal, val text: String)

    fun accept(id: Int, currentText: String): Step {
        if (state(id) != HunkState.OPEN) return Step(this, currentText)
        if (currentText != expected()) return Step(copy(states = states + (id to HunkState.STALE)), currentText)
        val next = copy(states = states + (id to HunkState.ACCEPTED))
        return Step(next, next.expected())
    }

    fun reject(id: Int): AssistProposal =
        if (state(id) != HunkState.OPEN) this else copy(states = states + (id to HunkState.REJECTED))

    fun acceptAll(currentText: String): Step {
        var step = Step(this, currentText)
        for (h in hunks.filter { state(it.id) == HunkState.OPEN }) step = step.proposal.accept(h.id, step.text)
        return step
    }

    fun rejectAll(): AssistProposal =
        copy(states = states.mapValues { (_, s) -> if (s == HunkState.OPEN) HunkState.REJECTED else s })

    companion object {
        fun from(base: String, r: AssistResult) =
            AssistProposal(base, r.hunks, note = r.note, bodyChars = r.bodyChars, budget = r.budget)
    }
}

/**
 * List filter chips (resources/manual/Integrations and skills.md:59: All / Built-in / Approved / Draft),
 * plus Archived: the web's "Open Trash" filter / editor "Archived" view (index.html `#skills-sort`,
 * skills/editor.js:455), where Restore and Delete forever live.
 */
enum class SkillFilter(val label: String) { ALL("All"), BUILTIN("Built-in"), APPROVED("Approved"), DRAFT("Draft"), ARCHIVED("Archived") }

/** The web's sort options (static/index.html `#skills-sort`; skills/index.js:279-298). Pinned stay first. */
enum class SkillSort(val label: String) {
    CONFIDENCE("Confidence"), SAVED_TURNS("Most saved turns"), USES("Most used"), ALPHA("A-Z"), RECENT("Recent"),
}

/** "Confidence ≤ N%" filters of the web select (index.html `#skills-sort` filter group; skills/index.js:671-674). */
val SKILL_CONF_CEILINGS = listOf(95, 90, 85, 80, 75, 70)

/** A number on the skill or in its verdict (`auditNumber`, static/js/skills/metrics.js:1-11). */
fun auditNumber(s: Skill, key: String): Int? {
    fun num(e: kotlinx.serialization.json.JsonElement?): Int? =
        (e as? kotlinx.serialization.json.JsonPrimitive)?.content?.takeIf { it.isNotBlank() }?.toDoubleOrNull()?.takeIf { it.isFinite() }?.toInt()
    val direct = if (key == "saved_turns") num(s.savedTurns) else null
    return direct ?: num((s.verdict as? kotlinx.serialization.json.JsonObject)?.get(key))
}

/** Epoch-ish sort key of updated_at / created_at (numbers or ISO text). */
fun recentKey(s: Skill): Double {
    fun v(e: kotlinx.serialization.json.JsonElement?): Double? {
        val c = (e as? kotlinx.serialization.json.JsonPrimitive)?.content ?: return null
        return c.toDoubleOrNull() ?: dev.outis.app.core.ui.RelTime.parse(c)?.epochSecond?.toDouble()
    }
    return v(s.updatedAt) ?: v(s.createdAt) ?: 0.0
}

fun necessityKind(s: Skill): String? {
    val n = s.necessity ?: return null
    if ((n["necessary"] as? kotlinx.serialization.json.JsonPrimitive)?.content != "false") return null
    val reason = (n["reason"] as? kotlinx.serialization.json.JsonPrimitive)?.content.orEmpty().lowercase()
    val redundant = (n["redundant_with"] as? kotlinx.serialization.json.JsonArray)?.isNotEmpty() == true
    return when {
        redundant || Regex("duplicat|redundan|overlap|same skill|same procedure").containsMatchIn(reason) -> "duplicate"
        Regex("trivial|generic|capable assistant|without a saved|not need|unnecessary").containsMatchIn(reason) -> "trivial"
        else -> "irrelevant"
    }
}

/** "Bin non passing" targets (skills/index.js:2037-2048): duplicates / trivial / irrelevant, not a pass, or under the threshold. */
const val SKILL_APPROVAL_THRESHOLD_DEFAULT = 0.85

fun nonPassing(selected: List<Skill>, threshold: Double = SKILL_APPROVAL_THRESHOLD_DEFAULT): List<Skill> = selected.filter { s ->
    necessityKind(s) != null || s.auditVerdict != "pass" || (s.confidence ?: 0.0) < threshold
}

/**
 * Rows to show: archived (binned) skills live in the Trash, not the list; search matches name,
 * description, category and tags; pinned first (manual "Skill editor: list (search, pinned first ...)"),
 * then published, then most used.
 */
fun filterSkills(all: List<Skill>, filter: SkillFilter, query: String, sort: SkillSort? = null, confMax: Int? = null): List<Skill> {
    val q = query.trim().lowercase()
    val by: Comparator<Skill> = when (sort) {
        null -> compareByDescending<Skill> { it.isPublished }.thenByDescending { it.uses }.thenBy { it.key }
        SkillSort.CONFIDENCE -> compareByDescending<Skill> { it.confidence ?: 0.0 }.thenBy { it.key }
        SkillSort.USES -> compareByDescending<Skill> { it.uses }.thenBy { it.key }
        SkillSort.ALPHA -> compareBy { it.key }
        SkillSort.SAVED_TURNS -> compareByDescending<Skill> { auditNumber(it, "saved_turns") ?: Int.MIN_VALUE }
            .thenByDescending { it.confidence ?: 0.0 }.thenBy { it.key }
        SkillSort.RECENT -> compareByDescending { recentKey(it) }
    }
    return all.asSequence()
        .filter { it.isBinned == (filter == SkillFilter.ARCHIVED) }
        .filter {
            when (filter) {
                SkillFilter.ALL, SkillFilter.ARCHIVED -> true
                SkillFilter.BUILTIN -> it.isBuiltin
                SkillFilter.APPROVED -> !it.isBuiltin && it.isPublished
                SkillFilter.DRAFT -> !it.isBuiltin && !it.isPublished
            }
        }
        .filter { confMax == null || Math.round((it.confidence ?: 0.0) * 100) <= confMax }
        .filter {
            q.isEmpty() || it.key.lowercase().contains(q) ||
                it.description.orEmpty().lowercase().contains(q) ||
                it.category.orEmpty().lowercase().contains(q) ||
                it.tags.any { t -> t.lowercase().contains(q) }
        }
        .sortedWith(compareByDescending<Skill> { it.pinned }.then(by))
        .toList()
}

private val LIST_FIELDS = setOf("procedure", "pitfalls", "verification")
private val COMMA_FIELDS = setOf("tags", "requires_toolsets", "requires_any_toolsets", "fallback_for_toolsets", "platforms")

/** The web editor's Form fields in order (skills/editor.js:240-275): key, label, multi-line. */
val SKILL_FORM_FIELDS: List<Triple<String, String, Boolean>> = listOf(
    Triple("name", "Name", false),
    Triple("description", "Description", false),
    Triple("category", "Category", false),
    Triple("tags", "Tags (comma-separated)", false),
    Triple("when_to_use", "When to use", true),
    Triple("procedure", "Procedure (one step per line)", true),
    Triple("pitfalls", "Pitfalls (one per line)", true),
    Triple("verification", "Verification (one per line): how to tell it worked", true),
)

/** The Advanced fields (skills/editor.js:262-273). */
val SKILL_ADVANCED_FIELDS: List<Triple<String, String, Boolean>> = listOf(
    Triple("requires_toolsets", "Requires tools (comma-separated)", false),
    Triple("requires_any_toolsets", "Requires any of these tools", false),
    Triple("fallback_for_toolsets", "Fallback when these tools are on", false),
    Triple("platforms", "Platforms", false),
    Triple("body_extra", "Extra notes (kept above the sections)", true),
)

/** Form values (strings) from the server's form fields, as the web's `_fillForm` (skills/editor.js:540-553). */
fun formFromJson(o: kotlinx.serialization.json.JsonObject?): Map<String, String> {
    val keys = (SKILL_FORM_FIELDS + SKILL_ADVANCED_FIELDS).map { it.first } + "version"
    return keys.associateWith { k ->
        val v = o?.get(k)
        when {
            v == null || v is kotlinx.serialization.json.JsonNull -> ""
            v is kotlinx.serialization.json.JsonArray -> v.mapNotNull { (it as? kotlinx.serialization.json.JsonPrimitive)?.content }
                .joinToString(if (k in LIST_FIELDS) "\n" else ", ")
            v is kotlinx.serialization.json.JsonPrimitive -> v.content
            else -> v.toString()
        }
    }
}

/** The JSON the web's `_formFields` sends (skills/editor.js:555-566): list fields split per line, bullets stripped. */
fun formToJson(form: Map<String, String>): kotlinx.serialization.json.JsonObject {
    val bullet = Regex("^\\s*(?:[-*]|\\d+[.)])\\s+")
    val out = LinkedHashMap<String, kotlinx.serialization.json.JsonElement>()
    for ((k, v) in form) {
        when {
            k in LIST_FIELDS -> out[k] = kotlinx.serialization.json.JsonArray(
                v.split("\n").map { it.replace(bullet, "").trim() }.filter { it.isNotEmpty() }.map { kotlinx.serialization.json.JsonPrimitive(it) })
            k in COMMA_FIELDS -> out[k] = kotlinx.serialization.json.JsonArray(
                v.split(",").map { it.trim() }.filter { it.isNotEmpty() }.map { kotlinx.serialization.json.JsonPrimitive(it) })
            k == "version" -> if (v.isNotBlank()) out[k] = kotlinx.serialization.json.JsonPrimitive(v.trim())
            else -> out[k] = kotlinx.serialization.json.JsonPrimitive(v)
        }
    }
    return kotlinx.serialization.json.JsonObject(out)
}

/** The blank New skill template (src/skills/editor.py:25-29 TEMPLATES["blank"]). */
val BLANK_SKILL_FORM: Map<String, String> = formFromJson(null) + mapOf("category" to "general")

/** Try a query verdict words (skills/editor.js:944-955). */
fun tryVerdict(r: TryResult): List<String> = buildList {
    val t = r.target
    if (t != null) {
        add(
            when {
                t.selected -> "Would be listed as a how-to for this message."
                t.matched && !t.blocked.isNullOrBlank() -> "Matches, but is not listed yet: ${t.blocked}"
                t.matched -> "Matches, but other skills ranked higher (limit ${r.maxInjected ?: "?"} per message)."
                else -> "No match: its When to use is too far from this message."
            },
        )
        val lex = t.lexical?.let { "shared words $it (needs ${t.lexicalThreshold})" }
        val sem = t.semantic?.takeIf { it >= 0 }?.let { "meaning $it (needs ${t.semanticThreshold})" }
        listOfNotNull(lex, sem).takeIf { it.isNotEmpty() }?.let { add(it.joinToString(" · ")) }
    }
    add("Listed for this message: " + (if (r.selected.isEmpty()) "no skills" else r.selected.joinToString(", ")) + ".")
}

/** Test log lines as the web renders them (skills/index.js:1321-1345). */
fun testLogLines(log: List<kotlinx.serialization.json.JsonObject>): List<String> = log.mapNotNull { ev ->
    fun f(k: String) = (ev[k] as? kotlinx.serialization.json.JsonPrimitive)?.content.orEmpty()
    when (f("type")) {
        "skill_test_start" -> "Task: ${f("task")}\nModel: ${f("model")}"
        "agent_step" -> "— round ${f("round")} —"
        "tool_start" -> "> ${f("tool")}  ${f("command").take(200)}"
        "tool_output" -> f("output").take(500)
        "approval_granted", "approval_denied", "say" -> f("text")
        "evaluating" -> "Evaluating run…"
        "error" -> "Error: " + f("error").ifBlank { "run failed" }
        else -> null
    }?.takeIf { it.isNotBlank() }
}

/** Verdict badge words (skills/index.js:1561-1563). */
fun verdictLabel(v: TestVerdict?): String {
    val label = when (v?.verdict) {
        "pass" -> "PASS"; "needs_work" -> "NEEDS WORK"; "fail" -> "FAIL"; "inconclusive" -> "INCONCLUSIVE"; else -> "UNCLEAR"
    }
    val conf = v?.confidence?.let { " · ${(it * 100).toInt()}%" }.orEmpty()
    return label + conf
}

/** History row words (web skills/editor.js:1314-1320). */
private val HISTORY_AUTHOR = mapOf(
    "user" to "you", "agent" to "agent", "audit" to "audit", "teacher" to "teacher", "import" to "import", "system" to "app",
)
private val HISTORY_OP = mapOf(
    "create" to "created", "edit" to "edited", "patch" to "patched", "repair" to "repaired", "rewrite" to "rewrote",
    "merge" to "merged", "assist" to "edited with Assist", "restore" to "restored", "undo" to "undid a run",
    "import" to "imported", "baseline" to "text before history", "approve" to "approved", "review" to "reviewed",
)

fun historyLine(v: SkillVersion): String =
    "${HISTORY_AUTHOR[v.author] ?: v.author} ${HISTORY_OP[v.op] ?: v.op}"
