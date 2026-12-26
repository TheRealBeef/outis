package dev.outis.app.feature.library

import dev.outis.app.core.ui.attempt
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.put

/** An image the user tapped in the rich editor: its `src` / `alt` attributes and class list. */
data class RichImageTap(val src: String, val alt: String, val classes: List<String>) {
    val research: ResearchImageRef? get() = RichImageLogic.researchRef(src)
}

/** A stored research image in a src: what precedes `/api/...` (kept on swap), the topic and the file name. */
data class ResearchImageRef(val prefix: String, val projectId: String, val name: String)

/** One Swap image choice (src/research/images.py `_choice`). */
data class ImageChoice(
    val name: String,
    val url: String,
    val page: String,
    val host: String,
    val caption: String,
    val alt: String,
    val kind: String,
    val shows: String,
    val verified: Boolean,
)

/** `GET .../images/{name}/choices`: the image's alternates, then the topic's other stored images. */
data class ImageChoices(val alternates: List<ImageChoice>, val others: List<ImageChoice>) {
    val isEmpty get() = alternates.isEmpty() && others.isEmpty()
}

/** The rich editor's image actions (web static/js/documents/index.js `_ensureRichImageToolbar`,
 * `_applyRichImageAction`, `_showRichImageSwapMenu`, `_swapRichResearchImage`): size, align and remove for any
 * image; Swap image for a stored research image. The page applies them as one editor edit (`execCommand
 * insertHTML`, one undo step); this object holds the parts that are not DOM work. */
object RichImageLogic {
    /** documents/index.js `_RESEARCH_IMAGE_SRC_RE`. */
    private val RESEARCH_SRC = Regex("""^(.*?)/api/research/projects/([A-Za-z0-9-]{1,128})/images/([0-9a-f]{32}\.(?:jpg|png|webp))$""")

    /** Image size menu (documents/index.js:11051-11054 `image:size:*`): class suffix ("auto" = no class) and label. */
    val SIZES = listOf("auto" to "Original", "100" to "Full width", "60" to "Medium", "35" to "Small")
    /** Align (`image:align:*`); no class = left. */
    val ALIGNS = listOf("left" to "Left", "center" to "Center", "right" to "Right")

    fun researchRef(src: String): ResearchImageRef? {
        val m = RESEARCH_SRC.find(src.trim().split('?', '#').first()) ?: return null
        return ResearchImageRef(m.groupValues[1], m.groupValues[2], m.groupValues[3])
    }

    fun choicesPath(ref: ResearchImageRef): String =
        "/api/research/projects/${enc(ref.projectId)}/images/${enc(ref.name)}/choices"

    private fun enc(s: String) = java.net.URLEncoder.encode(s, "UTF-8").replace("+", "%20")

    private fun JsonObject.s(k: String) = (this[k] as? JsonPrimitive)?.contentOrNull.orEmpty()

    fun choice(e: JsonElement?): ImageChoice? {
        val o = e as? JsonObject ?: return null
        val url = o.s("url").takeIf { it.isNotEmpty() } ?: return null
        return ImageChoice(o.s("name"), url, o.s("page"), o.s("host"), o.s("caption"), o.s("alt"), o.s("kind"), o.s("shows"),
            (o["verified"] as? JsonPrimitive)?.booleanOrNull == true)
    }

    /** The menu's two groups; an alternate is not listed again under the topic's images. */
    fun choices(root: JsonElement?): ImageChoices {
        val o = root as? JsonObject ?: return ImageChoices(emptyList(), emptyList())
        val alts = (o["alternates"] as? JsonArray).orEmpty().mapNotNull(::choice)
        val names = alts.map { it.name }.toSet()
        val others = (o["images"] as? JsonArray).orEmpty().mapNotNull(::choice).filter { it.name !in names }
        return ImageChoices(alts, others)
    }

    /** documents/index.js `_researchImageCaption`: caption, else what it shows, else alt; whitespace collapsed. */
    fun caption(c: ImageChoice): String = c.caption.ifBlank { c.shows }.ifBlank { c.alt }.replace(Regex("\\s+"), " ").trim()

    fun title(c: ImageChoice): String = caption(c).ifEmpty { "Source image" }

    /** "host · kind · not seen by the image reader". */
    fun meta(c: ImageChoice): String = listOf(c.host, c.kind, if (c.verified) "" else "not seen by the image reader").filter(String::isNotEmpty).joinToString(" · ")

    /**
     * What the page puts in place of the tapped image: src (the old prefix kept, so a relative or absolute src
     * both work), alt (caption, else host, else "Source image"), the credit caption and its https link.
     */
    fun swapPayload(ref: ResearchImageRef, c: ImageChoice): JsonObject {
        val caption = caption(c)
        val page = c.page.takeIf { Regex("^https?://", RegexOption.IGNORE_CASE).containsMatchIn(it) }.orEmpty()
        return buildJsonObject {
            put("src", ref.prefix + c.url)
            put("alt", caption.ifEmpty { c.host.ifEmpty { "Source image" } })
            put("caption", caption)
            put("page", page)
            put("host", c.host)
        }
    }

    /** The size currently set ("auto" without a `richtext-image-size-*` class). */
    fun size(classes: List<String>): String = classes.firstOrNull { it.startsWith("richtext-image-size-") }?.removePrefix("richtext-image-size-") ?: "auto"

    fun align(classes: List<String>): String = classes.firstOrNull { it.startsWith("richtext-image-align-") }?.removePrefix("richtext-image-align-") ?: "left"

    /** The class list after a size / align change (others kept, order kept). */
    fun withSize(classes: List<String>, size: String): List<String> =
        classes.filterNot { it.startsWith("richtext-image-size-") } + if (size == "auto") emptyList() else listOf("richtext-image-size-$size")

    fun withAlign(classes: List<String>, align: String): List<String> =
        classes.filterNot { it.startsWith("richtext-image-align-") } + "richtext-image-align-$align"

    /** The page's tap message (`OutisRich.image(json)`), or null. */
    fun tap(json: String): RichImageTap? = attempt {
        val o = dev.outis.app.core.network.OutisJson.parseToJsonElement(json) as JsonObject
        RichImageTap(o.s("src"), o.s("alt"), o.s("cls").split(Regex("\\s+")).filter(String::isNotEmpty))
    }.getOrNull()
}
