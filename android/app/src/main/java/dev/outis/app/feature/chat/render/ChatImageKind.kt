package dev.outis.app.feature.chat.render

import dev.outis.app.feature.gallery.GalleryLogic

/** What a chat image card shows, from its URL and first bytes (web ui/widgets/imageLabel.js `webpIsAnimated` /
 * `svgIsAnimated`). Coil has no SVG decoder: an SVG visual shows the server's poster (`thumb=1`) and plays as
 * the animated WebP `/api/visuals/{id}/export?fmt=webp`. */
data class ChatImageKind(val svg: Boolean, val animated: Boolean) {
    companion object {
        fun of(url: String, head: ByteArray?): ChatImageKind {
            val b = head ?: ByteArray(0)
            val svg = GalleryLogic.isSvgName(url) || svgHead(b)
            return ChatImageKind(svg, if (svg) svgIsAnimated(b) else webpIsAnimated(b))
        }

        /** VP8X animation flag in the first 21 bytes of a WebP. */
        fun webpIsAnimated(b: ByteArray): Boolean {
            fun tag(o: Int) = String(b, o, 4, Charsets.US_ASCII)
            return b.size >= 21 && tag(0) == "RIFF" && tag(8) == "WEBP" && tag(12) == "VP8X" && (b[20].toInt() and 0x02) != 0
        }

        /** An Outis SVG visual marks itself animated on the root element (`data-outis-animated="1"`). */
        fun svgIsAnimated(b: ByteArray): Boolean =
            Regex("^<svg\\b[^>]*\\sdata-outis-animated=\"1\"").containsMatchIn(String(b.copyOf(minOf(b.size, 256)), Charsets.ISO_8859_1))

        private fun svgHead(b: ByteArray): Boolean {
            val t = String(b.copyOf(minOf(b.size, 256)), Charsets.ISO_8859_1).trimStart('\uFEFF', ' ', '\n', '\r', '\t')
            return t.startsWith("<svg") || (t.startsWith("<?xml") && "<svg" in t)
        }

        /** The still shown in the card: an SVG's poster, else the image itself. */
        fun stillUrl(url: String, imageId: String?, kind: ChatImageKind): String = when {
            !kind.svg -> url
            imageId != null -> "/api/vault/gallery/image/$imageId?thumb=1"
            else -> url + (if ('?' in url) "&" else "?") + "thumb=1"
        }

        /** What plays: an SVG visual as its animated WebP render (needs the gallery id), else the image. */
        fun playUrl(url: String, imageId: String?, kind: ChatImageKind): String =
            if (kind.svg && imageId != null) "/api/visuals/$imageId/export?fmt=webp" else stillUrl(url, imageId, kind)
    }
}
