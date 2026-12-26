package dev.outis.app.feature.gallery

import android.content.Context
import android.graphics.ImageDecoder
import android.graphics.drawable.AnimatedImageDrawable
import coil3.Extras
import coil3.ImageLoader
import coil3.asImage
import coil3.decode.DecodeResult
import coil3.decode.Decoder
import coil3.fetch.SourceFetchResult
import coil3.getExtra
import coil3.request.ImageRequest
import coil3.request.Options
import dev.outis.app.core.ui.AuthImage
import java.nio.ByteBuffer

/** Animated WebP / GIF / APNG playback. Off by default: grid tiles and covers stay the first frame (Coil's bitmap
 * decoder); a request made by [request] decodes with the platform `ImageDecoder` (API 28+) into an
 * `AnimatedImageDrawable`, which Coil's Compose painter starts. No extra library (coil-gif is the same idea). */
object AnimatedImages {
    val ANIMATE = Extras.Key(default = false)

    /** Coil request that plays [image] when it is animated (a still decodes as a still). */
    fun request(context: Context, image: AuthImage): ImageRequest =
        ImageRequest.Builder(context).data(image)
            .memoryCacheKeyExtra("animate", "1")
            .apply { extras[ANIMATE] = true }
            .build()

    /** True for a file type that can hold an animation. */
    fun mayAnimate(mime: String?): Boolean = mime.orEmpty().lowercase() in setOf("image/webp", "image/gif", "image/png", "image/apng")

    class Factory : Decoder.Factory {
        override fun create(result: SourceFetchResult, options: Options, imageLoader: ImageLoader): Decoder? {
            if (!options.getExtra(ANIMATE) || !mayAnimate(result.mimeType)) return null
            return AnimatedDecoder(result)
        }
    }

    private class AnimatedDecoder(private val result: SourceFetchResult) : Decoder {
        override suspend fun decode(): DecodeResult {
            val bytes = result.source.use { it.source().readByteArray() }
            val drawable = ImageDecoder.decodeDrawable(ImageDecoder.createSource(ByteBuffer.wrap(bytes)))
            if (drawable is AnimatedImageDrawable) drawable.repeatCount = AnimatedImageDrawable.REPEAT_INFINITE
            return DecodeResult(image = drawable.asImage(), isSampled = false)
        }
    }
}
