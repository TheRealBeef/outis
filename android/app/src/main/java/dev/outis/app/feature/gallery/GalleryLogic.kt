package dev.outis.app.feature.gallery

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.decode
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.ui.AuthImage
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull

/** Pure Gallery rules (unit-tested), mirroring static/js/gallery/index.js and gallery/create.js. */
object GalleryLogic {
    /** The built-in Wiki album's id (src/gallery/albums.py `builtin_id("wiki")`): page-linked images are deleted only here. */
    const val WIKI_ALBUM = "builtin:wiki"

    /** Delete-confirm label (gallery/deleteCopies.js). */
    fun trashAllLabel(n: Int): String = if (n > 1) "Move all $n copies to Trash" else "Move to Trash"

    private val VIDEO_EXT = setOf("mp4", "mov", "webm", "mkv", "m4v")

    /** gallery/index.js:439 `_isVideoUrl`: the extension of the file (a `?path=` link names it there). */
    fun isVideoName(name: String?): Boolean = extOf(name) in VIDEO_EXT

    /** An SVG file by name or `?path=` URL. */
    fun isSvgName(name: String?): Boolean = extOf(name) == "svg"

    private fun extOf(name: String?): String {
        var s = name.orEmpty()
        Regex("[?&]path=([^&#]*)").find(s)?.let { m ->
            s = attempt { java.net.URLDecoder.decode(m.groupValues[1], "UTF-8") }.getOrDefault(m.groupValues[1])
        } ?: run { s = s.substringBefore('?') }
        return s.substringAfterLast('.', "").lowercase()
    }

    /** "N photo(s)" as the web's toasts word it. */
    fun photos(n: Int) = "$n photo${if (n == 1) "" else "s"}"

    fun albums(n: Int) = "$n album${if (n == 1) "" else "s"}"

    // ── albums ──────────────────────────────────────────────────────

    /** Albums an image can be added to: the user's own; built-ins follow the files. */
    fun userAlbums(all: List<Album>): List<Album> = all.filter { !it.builtin }

    /** Library order for an album's stored sort (date / name / manual). */
    fun sortOfAlbum(sort: String?): String = when (sort) { "name" -> "name"; "manual" -> "manual"; else -> "recent" }

    /** Album sort to store for a chosen library order, or null when the order is not an album order. */
    fun albumSortOf(order: String): String? = when (order) { "recent" -> "date"; "name" -> "name"; "manual" -> "manual"; else -> null }

    /** Orders offered: name and hand order only inside a user album. */
    fun orders(inUserAlbum: Boolean): List<Pair<String, String>> =
        listOf("shuffle" to "Random order", "recent" to "Newest first", "oldest" to "Oldest first") +
            if (inUserAlbum) listOf("name" to "By name", "manual" to "Hand order") else emptyList()

    /** Hand order after moving [id] by [step] places; unchanged at an end. */
    fun moved(ids: List<String>, id: String, step: Int): List<String> {
        val at = ids.indexOf(id)
        val to = at + step
        if (at < 0 || to !in ids.indices) return ids
        return ids.toMutableList().apply { add(to, removeAt(at)) }
    }

    /** "N image(s)" for album cards. */
    fun images(n: Int) = "$n image${if (n == 1) "" else "s"}"

    /** A typed tag: no leading '#', trimmed, at most 60 chars (gallery/index.js:3314 bulk tag prompt). */
    fun cleanTag(raw: String): String? = raw.trim().trimStart('#').trim().take(60).takeIf { it.isNotEmpty() }

    /** Bulk "Add tag": the merged user-tags string, or null when the photo already has it (gallery/index.js:3315-3320). */
    fun addTag(existing: String?, tag: String): String? {
        val list = GalleryTags.split(existing)
        if (tag in list) return null
        return (list + tag).joinToString(", ")
    }

    /** Documents a visual can be attached to (gallery/create.js:393 `_TEXT_LANGS`). */
    fun isTextDoc(language: String?): Boolean = language.orEmpty().lowercase() in setOf("", "markdown", "md", "text", "plaintext", "txt")

    /** gallery/create.js:430 `_attachToDocument`: `![alt](url)` after the trimmed body. */
    fun appendImage(content: String, alt: String, url: String): String {
        val a = alt.replace("[", "").replace("]", "").take(200).ifBlank { "Image" }
        val body = content.trimEnd()
        return "$body${if (body.isNotEmpty()) "\n\n" else ""}![$a]($url)\n"
    }

    /** "lat, lng" for the Location line (gallery/index.js:1909). */
    fun location(g: Gps?): String? = if (g?.lat == null || g.lng == null) null else "${g.lat}, ${g.lng}"

    // ── visual form values (gallery/create.js `_subFormValue` / `_collect`) ───

    /** Editors drawn as their own input; the rest (rows, outline, any) edit as JSON. */
    val SIMPLE_EDITORS = setOf("text", "textarea", "number", "bool", "choice", "lines", "numbers")

    fun editorOf(f: VisualField): String = f.editor ?: f.kind

    /** A field value as the text shown in its input. */
    fun fieldText(editor: String, v: JsonElement?): String = when {
        v == null || v is JsonNull -> ""
        editor == "lines" && v is JsonArray -> v.joinToString("\n") { (it as? JsonPrimitive)?.content ?: it.toString() }
        editor == "numbers" && v is JsonArray -> v.joinToString(", ") { if (it is JsonNull) "-" else (it as? JsonPrimitive)?.content ?: it.toString() }
        v is JsonPrimitive && editor in SIMPLE_EDITORS -> v.content
        else -> PRETTY.encodeToString(JsonElement.serializer(), v)
    }

    /**
     * Input text back to a field value; null = leave the field out (empty). Throws [IllegalArgumentException]
     * on bad JSON or a bad number, with a message for the field.
     */
    fun fieldValue(editor: String, text: String): JsonElement? {
        val t = text.trim()
        if (t.isEmpty()) return null
        return when (editor) {
            "text", "textarea", "choice" -> JsonPrimitive(text)
            "number" -> JsonPrimitive(t.toDoubleOrNull()?.let { if (it % 1.0 == 0.0 && kotlin.math.abs(it) < 1e15) it.toLong() as Number else it }
                ?: throw IllegalArgumentException("not a number"))
            "bool" -> JsonPrimitive(t == "true")
            "lines" -> JsonArray(t.lines().map { it.trim() }.filter { it.isNotEmpty() }.map(::JsonPrimitive))
            "numbers" -> JsonArray(splitNumbers(t).map { x ->
                if (x == null) JsonNull else JsonPrimitive(x.toDoubleOrNull()?.let { if (it % 1.0 == 0.0) it.toLong() as Number else it } ?: throw IllegalArgumentException("\"$x\" is not a number"))
            })
            else -> attempt { OutisJson.parseToJsonElement(t) }.getOrElse { throw IllegalArgumentException("not valid JSON") }
        }
    }

    /** gallery/create.js `_splitNumbers`: spaces / semicolons / commas; null, none, -, n/a are gaps. */
    fun splitNumbers(s: String): List<String?> =
        s.split(Regex("[\\s;]+|,\\s*")).map { it.trim() }.filter { it.isNotEmpty() }
            .map { if (Regex("^(null|none|-|n/a)$", RegexOption.IGNORE_CASE).matches(it)) null else it }

    fun isTrue(v: JsonElement?): Boolean = (v as? JsonPrimitive)?.booleanOrNull == true

    /** The example with a variant's overrides, empty values dropped (catalog.py `variant_fields`). */
    fun variantFields(t: VisualTemplate, variant: String?): JsonObject {
        val m = t.example.toMutableMap()
        t.variants.firstOrNull { it.id == variant }?.let { m.putAll(it.fields) }
        return JsonObject(m.filterValues { v ->
            !(v is JsonNull || (v is JsonPrimitive && v.isString && v.content.isEmpty()) || (v is JsonArray && v.isEmpty()))
        })
    }

    /** Templates shown under a group chip ("all" = every one). */
    fun inGroup(all: List<VisualTemplate>, group: String): List<VisualTemplate> = if (group == "all") all else all.filter { it.group == group }

    private val PRETTY = kotlinx.serialization.json.Json { prettyPrint = true }

    // ── pixel editor ────────────────────────────────────────────────

    /**
     * Brightness (-100..100), contrast (-100..100), saturation (-100..100) as a 4x5 colour matrix
     * (row-major, the android.graphics.ColorMatrix layout).
     */
    fun adjustMatrix(brightness: Float, contrast: Float, saturation: Float): FloatArray {
        val s = 1f + saturation / 100f
        val lr = 0.213f; val lg = 0.715f; val lb = 0.072f
        val sr = (1 - s) * lr; val sg = (1 - s) * lg; val sb = (1 - s) * lb
        val sat = floatArrayOf(
            sr + s, sg, sb, 0f, 0f,
            sr, sg + s, sb, 0f, 0f,
            sr, sg, sb + s, 0f, 0f,
            0f, 0f, 0f, 1f, 0f,
        )
        val c = 1f + contrast / 100f
        val off = 128f * (1 - c) + brightness * 1.28f
        return FloatArray(20) { i ->
            val row = i / 5; val col = i % 5
            if (row == 3) sat[i]
            else if (col == 4) sat[i] * c + off
            else sat[i] * c
        }
    }

    /** A crop rectangle in image pixels from fractions (0..1), clamped and at least 1 px. */
    fun cropRect(w: Int, h: Int, l: Float, t: Float, r: Float, b: Float): IntArray {
        val x0 = (minOf(l, r).coerceIn(0f, 1f) * w).toInt().coerceIn(0, w - 1)
        val y0 = (minOf(t, b).coerceIn(0f, 1f) * h).toInt().coerceIn(0, h - 1)
        val x1 = (maxOf(l, r).coerceIn(0f, 1f) * w).toInt().coerceIn(x0 + 1, w)
        val y1 = (maxOf(t, b).coerceIn(0f, 1f) * h).toInt().coerceIn(y0 + 1, h)
        return intArrayOf(x0, y0, x1 - x0, y1 - y0)
    }

    /** Fractions of a centred crop with aspect [ratio] (w/h) inside a w x h image; null = free. */
    fun aspectCrop(w: Int, h: Int, ratio: Float?): FloatArray {
        if (ratio == null || w <= 0 || h <= 0) return floatArrayOf(0f, 0f, 1f, 1f)
        val img = w.toFloat() / h
        return if (img > ratio) {
            val fw = ratio / img
            floatArrayOf((1 - fw) / 2, 0f, (1 + fw) / 2, 1f)
        } else {
            val fh = img / ratio
            floatArrayOf(0f, (1 - fh) / 2, 1f, (1 + fh) / 2)
        }
    }

    /** A same-server URL ("/api/vault/file?path=a%2Fb.jpg") as an [AuthImage] (path + decoded params); null if absolute. */
    fun authImageOf(url: String?, version: String? = null): AuthImage? {
        val u = url?.trim().orEmpty()
        if (!u.startsWith("/")) return null
        val path = u.substringBefore('?')
        val params = u.substringAfter('?', "").split('&').filter { it.contains('=') }.associate {
            val k = it.substringBefore('='); val v = it.substringAfter('=')
            k to attempt { java.net.URLDecoder.decode(v, "UTF-8") }.getOrDefault(v)
        }
        return AuthImage(path, params, version)
    }
}
