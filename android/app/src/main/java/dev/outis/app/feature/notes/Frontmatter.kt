package dev.outis.app.feature.notes

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.longOrNull

/**
 * Frontmatter for the properties form. The server parses the YAML (`frontmatter` in the page
 * view, src/vault/store.py read_page l.1425) and takes edits as `set` / `remove` key maps
 * (PUT /api/vault/page, src/vault/routes/vault.py:183; vault_editor.save_page / _clean_props),
 * changing only those keys, so the app never writes YAML itself.
 */
object Frontmatter {
    /** Keys the form never shows or edits (static/js/vault/propertyCard.js INTERNAL_FM_KEYS; `id` is protected server-side). */
    val INTERNAL = setOf("id", "entity", LEGACY_ENTITY_FM_KEY, "reviewed_hash", "source_hash")

    /** Legacy Odysseus name of the entity key (vault/propertyCard.js LEGACY_ENTITY_FM_KEY), kept for stored pages. */
    const val LEGACY_ENTITY_FM_KEY = "odysseus"

    /** Keys whose value is always a list (vault_editor._clean_props). */
    val LIST_KEYS = setOf("tags", "aliases")
    private val KEY_RE = Regex("""^[A-Za-z_][\w.-]*$""")

    data class Row(val key: String, val text: String, val editable: Boolean = true, val type: PropType? = null)

    /** Typed properties (vault/propertyCard.js propType / PROP_TYPES): the input a value gets; stored as plain YAML. */
    enum class PropType(val label: String) {
        TEXT("Text"), NUMBER("Number"), CHECKBOX("Checkbox"), DATE("Date"), DATETIME("Date & time"),
        URL("URL"), LIST("List"), TAGS("Tags"), OBJECT("Nested");
        companion object { val ADDABLE = entries.filter { it != OBJECT } }
    }

    private val DATE_RE = Regex("""^\d{4}-\d{2}-\d{2}$""")
    private val DATETIME_RE = Regex("""^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2})?(\.\d+)?(Z|[+-]\d{2}:?\d{2})?$""")
    private val DATE_KEYS = setOf("created", "updated")

    /** Type of a value; date / date-time only when the text looks ISO (`created` / `updated` when empty). */
    fun typeOf(key: String, v: JsonElement?): PropType = when {
        v is JsonPrimitive && !v.isString && v.booleanOrNull != null -> PropType.CHECKBOX
        key == "tags" -> PropType.TAGS
        v is JsonArray || key == "aliases" -> PropType.LIST
        v is JsonObject -> PropType.OBJECT
        v is JsonPrimitive && !v.isString && v.doubleOrNull != null -> PropType.NUMBER
        else -> {
            val s = (v as? JsonPrimitive)?.takeIf { v !is JsonNull }?.content?.trim().orEmpty()
            when {
                DATE_RE.matches(s) || (s.isEmpty() && key in DATE_KEYS) -> PropType.DATE
                DATETIME_RE.matches(s) -> PropType.DATETIME
                Regex("""^https?://\S+$""", RegexOption.IGNORE_CASE).matches(s) -> PropType.URL
                else -> PropType.TEXT
            }
        }
    }

    /** Starting text of a new row of [type]. */
    fun blankText(type: PropType): String = if (type == PropType.CHECKBOX) "false" else ""

    fun isValidKey(k: String) = KEY_RE.matches(k)

    /** Entity page frontmatter (vault/propertyCard.js isEntityFm). */
    fun isEntityFm(fm: JsonObject): Boolean =
        (fm["type"] as? JsonPrimitive)?.content.equals("entity", ignoreCase = true) ||
            (fm[LEGACY_ENTITY_FM_KEY] as? JsonPrimitive)?.content == "entity"

    /** Key hidden on this page (vault/propertyCard.js hiddenFmKey): `summary` is internal (Tidy rewrites it)
     *  except on entity pages and the special pages, whose summary is the user's. */
    fun hidden(key: String, fm: JsonObject, path: String): Boolean =
        key in INTERNAL || (key == "summary" && !isEntityFm(fm) && specialPage(path) == null)

    /** Form rows for a frontmatter object (hidden keys left out; maps shown read-only). */
    fun rows(fm: JsonObject, path: String = ""): List<Row> = fm.entries.filter { !hidden(it.key, fm, path) }.map { (k, v) ->
        Row(k, toText(v), editable = v !is JsonObject, type = typeOf(k, v))
    }

    fun toText(v: JsonElement): String = when (v) {
        is JsonNull -> ""
        is JsonArray -> v.joinToString(", ") { toText(it) }
        is JsonObject -> v.toString()
        is JsonPrimitive -> v.content
    }

    /**
     * The value a form text stands for. A key that was a string stays a string; a list key or a
     * key that was a list splits on commas; otherwise `true` / `false` and numbers keep their type,
     * as YAML would read them.
     */
    fun fromText(key: String, text: String, original: JsonElement?, type: PropType? = null): JsonElement {
        val t = text.trim()
        if (key in LIST_KEYS || original is JsonArray || type == PropType.LIST || type == PropType.TAGS) {
            return JsonArray(t.split(',').map { it.trim().let { s -> if (key == "tags") s.removePrefix("#") else s } }
                .filter { it.isNotEmpty() }.map { JsonPrimitive(it) })
        }
        if (original is JsonPrimitive && original.isString) return JsonPrimitive(text)
        if (type in setOf(PropType.TEXT, PropType.DATE, PropType.DATETIME, PropType.URL) && original == null) return JsonPrimitive(text)
        if (type == PropType.CHECKBOX) return JsonPrimitive(t == "true")
        if (t.isEmpty()) return if (original == null || original is JsonNull) JsonNull else JsonPrimitive("")
        if (t == "true" || t == "false") return JsonPrimitive(t == "true")
        t.toLongOrNull()?.let { return JsonPrimitive(it) }
        if (Regex("""^-?\d+\.\d+$""").matches(t)) t.toDoubleOrNull()?.let { return JsonPrimitive(it) }
        return JsonPrimitive(text)
    }

    data class Diff(val set: Map<String, JsonElement>, val remove: List<String>) {
        val isEmpty get() = set.isEmpty() && remove.isEmpty()
    }

    /** What changed from [original] to the form [rows]: `set` (new or changed keys), `remove` (gone keys). */
    fun diff(original: JsonObject, rows: List<Row>, path: String = ""): Diff {
        val set = LinkedHashMap<String, JsonElement>()
        val seen = HashSet<String>()
        for (r in rows) {
            val k = r.key.trim()
            if (k.isEmpty() || k in INTERNAL || !isValidKey(k) || !r.editable) { seen += k; continue }
            seen += k
            val orig = original[k]
            val v = fromText(k, r.text, orig, r.type)
            if (orig == null || !same(orig, v)) set[k] = v
        }
        val remove = original.keys.filter { !hidden(it, original, path) && it !in seen }
        return Diff(set, remove)
    }

    /** Equal as values (1 == 1.0, "a" list order kept). */
    fun same(a: JsonElement, b: JsonElement): Boolean = when {
        a is JsonPrimitive && b is JsonPrimitive -> when {
            a.isString || b.isString -> a.isString == b.isString && a.content == b.content
            a.booleanOrNull != null || b.booleanOrNull != null -> a.booleanOrNull == b.booleanOrNull
            a.longOrNull != null && b.longOrNull != null -> a.longOrNull == b.longOrNull
            else -> a.content == b.content || (a.doubleOrNull != null && a.doubleOrNull == b.doubleOrNull)
        }
        a is JsonArray && b is JsonArray -> a.size == b.size && a.indices.all { same(a[it], b[it]) }
        else -> a == b
    }

    /** A frontmatter object with [diff] applied (what the server will hold after the save). */
    fun apply(original: JsonObject, diff: Diff): JsonObject =
        JsonObject(LinkedHashMap(original).apply { diff.remove.forEach { remove(it) }; putAll(diff.set) })

    /** (frontmatter text without fences, or null; body): a port of vault_store.split_frontmatter (l.239). */
    fun split(text: String): Pair<String?, String> {
        if (!text.startsWith("---")) return null to text
        val firstNl = text.indexOf('\n')
        if (firstNl < 0 || text.substring(0, firstNl).trim() != "---") return null to text
        val rest = text.substring(firstNl + 1)
        val m = Regex("""^---\s*$""", RegexOption.MULTILINE).find(rest) ?: return null to text
        val fm = rest.substring(0, m.range.first)
        var body = rest.substring(m.range.last + 1)
        if (body.startsWith("\r\n")) body = body.substring(2) else if (body.startsWith("\n")) body = body.substring(1)
        return fm.trimEnd('\n') to body
    }

    /** vault_store.join_frontmatter (l.347). */
    fun join(fm: String?, body: String): String {
        val text = if (!fm.isNullOrEmpty()) "---\n$fm\n---\n$body" else body
        return if (text.endsWith("\n")) text else text + "\n"
    }
}
