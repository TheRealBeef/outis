package dev.outis.app.core.ui

import androidx.compose.ui.Modifier
import androidx.compose.ui.layout.layout
import androidx.compose.ui.unit.Dp

/**
 * Grows the layout to at least [min] x [min] around smaller content, centred: invisible padding
 * that becomes touch area for a click handler placed before it in the chain
 * (`Modifier.clickable(...).minTouch().size(28.dp).background(...)`). The visual keeps its size.
 */
fun Modifier.minTouch(min: Dp = Dimens.touch): Modifier = layout { measurable, constraints ->
    val p = measurable.measure(constraints.copy(minWidth = 0, minHeight = 0))
    val m = min.roundToPx()
    val w = maxOf(p.width, m).coerceIn(constraints.minWidth, maxOf(constraints.maxWidth, p.width))
    val h = maxOf(p.height, m).coerceIn(constraints.minHeight, maxOf(constraints.maxHeight, p.height))
    layout(w, h) { p.place((w - p.width) / 2, (h - p.height) / 2) }
}
