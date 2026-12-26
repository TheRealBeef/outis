package dev.outis.app.core.platform.events

import android.content.Context
import android.graphics.Bitmap
import coil3.request.ImageRequest
import coil3.request.SuccessResult
import coil3.request.allowHardware
import coil3.toBitmap
import dev.outis.app.AppContainer
import dev.outis.app.core.ui.AuthImages
import dev.outis.app.core.ui.attempt
import kotlinx.coroutines.withTimeoutOrNull

/** Messages with pictures: the first picture of a notification (`data.attachments`, server
 * src/notify/notifications.py) as a still bitmap for BigPictureStyle. A wiki file is asked for as the server's
 * still (`thumb=1`: an animation's poster frame, an SVG's raster); fetched through the authenticated loader.
 * Null on any failure or after [TIMEOUT_MS]: the notification goes out as text. */
object NotifyPicture {
    private const val TIMEOUT_MS = 8_000L
    private const val SIDE_PX = 1024

    /** The URL to fetch: wiki files as their still. */
    fun stillUrl(url: String): String =
        if (url.startsWith("/api/vault/file?") && "thumb=" !in url) "$url&thumb=1" else url

    suspend fun load(context: Context, c: AppContainer, url: String): Bitmap? = attempt {
        withTimeoutOrNull(TIMEOUT_MS) {
            val model = AuthImages.model(stillUrl(url), c.api.baseUrlNow()) ?: return@withTimeoutOrNull null
            val req = ImageRequest.Builder(context).data(model).size(SIDE_PX).allowHardware(false).build()
            (AuthImages.loader(context, c.api).execute(req) as? SuccessResult)?.image?.toBitmap()
        }
    }.getOrNull()
}
