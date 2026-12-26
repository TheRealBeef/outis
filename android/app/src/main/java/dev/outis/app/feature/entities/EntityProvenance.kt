package dev.outis.app.feature.entities

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** Where a value came from (`provenance` P: src/entities provenance). [link] = [source] when openable. */
@Serializable
data class EntitySource(
    val source: String = "",
    val kind: String = "",
    val label: String = "",
    val link: String? = null,
    val at: String? = null,
    val confirmed: Boolean = true,
)

/** `provenance` on the detail: core / kind fields, list values by casefolded value, relations by id. */
@Serializable
data class EntityProvenanceMap(
    val fields: Map<String, EntitySource> = emptyMap(),
    val values: Map<String, Map<String, EntitySource>> = emptyMap(),
    val relations: Map<String, EntitySource> = emptyMap(),
) {
    fun field(key: String): EntitySource? = fields[key]

    fun value(key: String, value: String): EntitySource? {
        val m = values[key] ?: return null
        return m[value.lowercase()] ?: m.entries.firstOrNull { it.key.equals(value, ignoreCase = true) }?.value
    }

    fun hasValues(key: String): Boolean = !values[key].isNullOrEmpty()
    fun relation(id: String): EntitySource? = relations[id]
}

/** A detail another entity shares (`shared[]`): "same phone as Bob". */
@Serializable
data class EntityShared(
    @SerialName("other_id") val otherId: String = "",
    @SerialName("other_name") val otherName: String = "",
    @SerialName("other_kind") val otherKind: String? = null,
    val detail: String = "",
    val label: String = "",
    val value: String = "",
)

@Serializable
data class EntityRef(val id: String = "", val name: String = "", val kind: String? = null)

/** Two entities that may be one (`merge_suggestions[]`, `GET /api/entities/merge-suggestions`). */
@Serializable
data class EntityMergeSuggestion(
    val a: EntityRef = EntityRef(),
    val b: EntityRef = EntityRef(),
    val detail: String = "",
    val label: String = "",
    val value: String = "",
)

/** `GET /api/entities/unconfirmed` row: [count] values not confirmed yet. */
@Serializable
data class EntityUnconfirmed(val id: String = "", val name: String = "", val kind: String? = null, val count: Int = 0)

@Serializable
data class EntityUnconfirmedList(val entities: List<EntityUnconfirmed> = emptyList(), val count: Int = 0)

@Serializable
data class EntityMergeSuggestions(val suggestions: List<EntityMergeSuggestion> = emptyList(), val count: Int = 0)

/** One `GET /api/entities/{id}/history` event; [text] is the ready line. */
@Serializable
data class EntityHistoryEvent(
    val at: String? = null,
    val type: String = "",
    val key: String? = null,
    val field: String? = null,
    val action: String? = null,
    val text: String = "",
    @SerialName("other_id") val otherId: String? = null,
    val source: String? = null,
    val kind: String? = null,
    val label: String? = null,
    val link: String? = null,
    val confirmed: Boolean = true,
)

@Serializable
data class EntityHistoryList(val id: String = "", val events: List<EntityHistoryEvent> = emptyList())

/** Where a source link opens in the app. */
sealed interface SourceTarget {
    data class Chat(val id: String) : SourceTarget
    data class Feature(val key: String, val arg: String) : SourceTarget
}

/** Display rules for relation dates, source chips and links (pure; tested). */
object EntityHistory {
    private val PARTIAL = Regex("""^(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?$""")

    /** "" or YYYY / YYYY-MM / YYYY-MM-DD with a real month and day. */
    fun validDate(s: String): Boolean {
        val t = s.trim()
        if (t.isEmpty()) return true
        val m = PARTIAL.matchEntire(t) ?: return false
        val month = m.groupValues[2].takeIf { it.isNotEmpty() }?.toInt() ?: return true
        if (month !in 1..12) return false
        val day = m.groupValues[3].takeIf { it.isNotEmpty() }?.toInt() ?: return true
        val year = m.groupValues[1].toInt()
        val leap = year % 4 == 0 && (year % 100 != 0 || year % 400 == 0)
        val max = when (month) { 2 -> if (leap) 29 else 28; 4, 6, 9, 11 -> 30; else -> 31 }
        return day in 1..max
    }

    /** "2019–2022", "since 2019", "until 2022" or "". */
    fun dates(since: String?, until: String?): String {
        val s = since?.trim().orEmpty()
        val u = until?.trim().orEmpty()
        return when {
            s.isNotEmpty() && u.isNotEmpty() -> "$s–$u"
            s.isNotEmpty() -> "since $s"
            u.isNotEmpty() -> "until $u"
            else -> ""
        }
    }

    /** "works at Acme · 2019–2022"; an ended relation without an end date says "ended". */
    fun relationLine(r: EntityRelation): String {
        val tail = dates(r.since, r.until).ifEmpty { if (!r.current) "ended" else "" }
        return "${r.typeLabel} ${r.otherName}" + if (tail.isNotEmpty()) " · $tail" else ""
    }

    /** Chip word: you / chat / email / wiki / note / doc / research / task / assistant. */
    fun chipWord(p: EntitySource): String {
        val k = p.kind.trim().ifEmpty { p.source.substringBefore(':').trim() }.lowercase()
        return when (k) {
            "", "user" -> "you"
            "agent", "assistant", "extracted" -> "assistant"
            "document" -> "doc"
            else -> k
        }
    }

    fun detail(label: String?, at: String?): String =
        listOfNotNull(label?.trim()?.ifEmpty { null }, at?.take(10)?.ifBlank { null }).joinToString(" · ")

    /** The app screen for a source link, or null when the app has none. */
    fun target(link: String?): SourceTarget? {
        val l = link?.trim().orEmpty()
        val head = l.substringBefore(':', "")
        val rest = l.substringAfter(':', "").trim()
        if (head.isEmpty() || rest.isEmpty()) return null
        return when (head) {
            "chat" -> SourceTarget.Chat(rest)
            "email" -> SourceTarget.Feature("email", l)
            "wiki", "note" -> SourceTarget.Feature("notes", rest)
            "doc" -> SourceTarget.Feature("library", rest)
            "research" -> SourceTarget.Feature("research", "topic:$rest")
            "task" -> SourceTarget.Feature("tasks", rest)
            else -> null
        }
    }

    /** Confirm / reject key: `field:<name>` or `rel:<id>`. */
    fun fieldKey(name: String) = "field:$name"
    fun relationKey(id: String) = "rel:$id"

    /** "Possibly the same: A and B (same email)". */
    fun mergeText(m: EntityMergeSuggestion): String =
        "Possibly the same: ${m.a.name} and ${m.b.name}" + if (m.label.isNotBlank()) " (${m.label})" else ""

    /** "same phone as Bob". */
    fun sharedText(s: EntityShared): String = "${s.label.ifBlank { "shares a detail" }} as ${s.otherName}"
}
