package dev.outis.app.feature.gallery

import dev.outis.app.core.ui.rememberAuthImageLoader
import dev.outis.app.core.ui.AuthImage
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.rememberTransformableState
import androidx.compose.foundation.gestures.transformable
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import coil3.compose.AsyncImage
import dev.outis.app.AppContainer

/**
 * Pinch / double-tap zoom on an authenticated image. While zoomed in, the transform consumes
 * drags (pan); at 1x the gesture is left alone so a parent pager can swipe.
 */
@Composable
fun ZoomImage(container: AppContainer, image: AuthImage, description: String?, modifier: Modifier = Modifier, animate: Boolean = false) =
    ZoomImage(container.api, image, description, modifier, animate)

@Composable
fun ZoomImage(api: dev.outis.app.core.network.OutisApi, image: AuthImage, description: String?, modifier: Modifier = Modifier, animate: Boolean = false) {
    val loader = rememberAuthImageLoader(api)
    val context = androidx.compose.ui.platform.LocalContext.current
    val model: Any = remember(image, animate) { if (animate) AnimatedImages.request(context, image) else image }
    var scale by remember(image) { mutableFloatStateOf(1f) }
    var offset by remember(image) { mutableStateOf(Offset.Zero) }
    val state = rememberTransformableState { zoom, pan, _ ->
        scale = (scale * zoom).coerceIn(1f, 6f)
        offset = if (scale == 1f) Offset.Zero else offset + pan
    }
    AsyncImage(
        model = model,
        imageLoader = loader,
        contentDescription = description,
        contentScale = ContentScale.Fit,
        modifier = modifier
            .fillMaxSize()
            .pointerInput(image) {
                detectTapGestures(onDoubleTap = {
                    if (scale > 1f) { scale = 1f; offset = Offset.Zero } else scale = 2.5f
                })
            }
            .transformable(state, canPan = { scale > 1f })
            .graphicsLayer {
                scaleX = scale
                scaleY = scale
                translationX = offset.x
                translationY = offset.y
            },
    )
}
