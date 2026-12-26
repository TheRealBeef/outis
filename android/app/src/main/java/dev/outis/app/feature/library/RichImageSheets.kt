package dev.outis.app.feature.library

import dev.outis.app.core.network.jsonElement
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.unit.dp
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.ui.Radius
import dev.outis.app.core.ui.ServerImage
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.SegmentedTabs
import dev.outis.app.core.ui.components.TabItem
import io.ktor.client.statement.bodyAsText
import kotlinx.coroutines.CancellationException

/** What tapping an image in the rich editor offers (web documents/index.js image toolbar): Size, Align, Remove,
 * and Swap image for a stored research image. */
@Composable
internal fun RichImageSheet(tap: RichImageTap, handle: RichEditorHandle, onSwap: () -> Unit, onDismiss: () -> Unit) {
    var size by remember(tap) { mutableStateOf(RichImageLogic.size(tap.classes)) }
    var align by remember(tap) { mutableStateOf(RichImageLogic.align(tap.classes)) }
    OutisSheet(onDismiss = { handle.imageDeselect(); onDismiss() }, title = "Image", subtitle = tap.alt.takeIf { it.isNotBlank() }, closeButton = true, fullHeight = false) {
        Column(Modifier.padding(horizontal = Space.gutter), verticalArrangement = Arrangement.spacedBy(Space.sm)) {
            SectionHeader("Size", gutter = Space.xs)
            SegmentedTabs(RichImageLogic.SIZES.map { TabItem(it.second) }, RichImageLogic.SIZES.indexOfFirst { it.first == size }.coerceAtLeast(0), { i ->
                size = RichImageLogic.SIZES[i].first
                handle.imageSize(size)
            })
            SectionHeader("Align", gutter = Space.xs)
            SegmentedTabs(RichImageLogic.ALIGNS.map { TabItem(it.second) }, RichImageLogic.ALIGNS.indexOfFirst { it.first == align }.coerceAtLeast(0), { i ->
                align = RichImageLogic.ALIGNS[i].first
                handle.imageAlign(align)
            })
            dev.outis.app.feature.settings.ButtonRow {
                if (tap.research != null) PrimaryButton("Swap image", onClick = onSwap, small = true)
                DangerButton("Remove image", onClick = { handle.imageRemove(); onDismiss() }, small = true)
                GhostButton("Done", onClick = { handle.imageDeselect(); onDismiss() }, small = true)
            }
        }
    }
}

/**
 * Swap image (documents/index.js `_showRichImageSwapMenu`): `GET /api/research/projects/{id}/images/{name}/choices`
 * (src/research/routes.py `project_image_choices`), alternates then the topic's other stored images,
 * each with its thumbnail, caption, host and kind. A pick replaces src, alt and the credit caption in one edit.
 */
@Composable
internal fun RichImageSwapSheet(api: OutisApi, ref: ResearchImageRef, handle: RichEditorHandle, onDismiss: () -> Unit) {
    var choices by remember(ref) { mutableStateOf<ImageChoices?>(null) }
    var error by remember(ref) { mutableStateOf<String?>(null) }
    var attempt by remember { mutableIntStateOf(0) }
    LaunchedEffect(ref, attempt) {
        error = null
        try {
            choices = RichImageLogic.choices(api.get(RichImageLogic.choicesPath(ref)).jsonElement())
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            error = "Could not load images"
        }
    }
    OutisSheet(onDismiss = { handle.imageDeselect(); onDismiss() }, title = "Swap image", closeButton = true, fullHeight = true) {
        val c = choices
        when {
            error != null -> ErrorState(error!!, onRetry = { attempt++ })
            c == null -> LoadingState(label = "Loading images")
            c.isEmpty -> EmptyState("No other images stored for this topic")
            else -> {
                fun pick(item: ImageChoice) { handle.imageSwap(RichImageLogic.swapPayload(ref, item).toString()); onDismiss() }
                if (c.alternates.isNotEmpty()) ChoiceGroup(api, "Alternates", c.alternates, ::pick)
                if (c.others.isNotEmpty()) ChoiceGroup(api, "Other images from this topic", c.others, ::pick)
            }
        }
    }
}

@Composable
private fun ChoiceGroup(api: OutisApi, title: String, items: List<ImageChoice>, onPick: (ImageChoice) -> Unit) {
    CardGroup(title, count = items.size) {
        items.forEachIndexed { i, item ->
            ListRow(
                RichImageLogic.title(item),
                subtitle = RichImageLogic.meta(item).ifEmpty { null },
                leading = {
                    ServerImage(api, item.url, RichImageLogic.title(item),
                        Modifier.size(56.dp).clip(androidx.compose.foundation.shape.RoundedCornerShape(Radius.md)), contentScale = ContentScale.Crop)
                },
                divider = i < items.size - 1,
                onClick = { onPick(item) },
            )
        }
    }
}
