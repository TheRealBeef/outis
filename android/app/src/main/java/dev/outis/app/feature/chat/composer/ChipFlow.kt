package dev.outis.app.feature.chat.composer

import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.layout.SubcomposeLayout
import androidx.compose.ui.unit.Constraints
import dev.outis.app.core.ui.Space

/** How many chips of a wrapped strip fit in [maxLines] lines, leaving room for a "+N" pill when some don't. */
object ChipFlowLogic {
    /** Lines needed to wrap [widths] (each at most [maxWidth]) with [gap] between items. */
    fun lines(widths: List<Int>, maxWidth: Int, gap: Int): Int {
        if (widths.isEmpty()) return 0
        var lines = 1
        var x = 0
        for (w0 in widths) {
            val w = minOf(w0, maxWidth)
            if (x > 0 && x + gap + w > maxWidth) { lines++; x = w } else x += (if (x > 0) gap else 0) + w
        }
        return lines
    }

    /**
     * The number of leading chips to show. All of them when they fit; otherwise the most that fit together
     * with a trailing "+N" pill of width [moreWidth].
     */
    fun visible(widths: List<Int>, maxWidth: Int, gap: Int, maxLines: Int, moreWidth: Int): Int {
        if (lines(widths, maxWidth, gap) <= maxLines) return widths.size
        for (k in widths.size - 1 downTo 0) {
            if (lines(widths.take(k) + moreWidth, maxWidth, gap) <= maxLines) return k
        }
        return 0
    }
}

/**
 * Chips wrapped onto at most [maxLines] lines with no horizontal scrolling; the chips that don't fit become
 * one [more] pill ("+N"). [keys] name the chips (stable slot ids); [item] draws chip i.
 */
@Composable
fun ChipFlow(
    keys: List<Any>,
    maxLines: Int,
    modifier: Modifier = Modifier,
    item: @Composable (Int) -> Unit,
    more: @Composable (Int) -> Unit,
) {
    SubcomposeLayout(modifier) { cons ->
        val maxW = cons.maxWidth
        val gap = Space.xs.roundToPx()
        val loose = Constraints(maxWidth = maxW)
        val placeables = keys.mapIndexed { i, k -> subcompose(k) { item(i) }.map { it.measure(loose) } }
        val widths = placeables.map { ps -> ps.maxOfOrNull { it.width } ?: 0 }
        val moreEstimate = subcompose("__more_estimate") { more(keys.size) }.map { it.measure(loose) }.maxOfOrNull { it.width } ?: 0
        val shown = ChipFlowLogic.visible(widths, maxW, gap, maxLines, moreEstimate)
        val hidden = keys.size - shown
        val morePlaceable = if (hidden > 0) subcompose("__more") { more(hidden) }.map { it.measure(loose) } else emptyList()
        val all = placeables.take(shown) + listOfNotNull(morePlaceable.takeIf { it.isNotEmpty() })
        data class Pos(val x: Int, val y: Int)
        val pos = ArrayList<Pos>()
        var x = 0
        var y = 0
        var lineH = 0
        for (ps in all) {
            val w = ps.maxOfOrNull { it.width } ?: 0
            val h = ps.maxOfOrNull { it.height } ?: 0
            if (x > 0 && x + gap + w > maxW) { y += lineH + gap; x = 0; lineH = 0 }
            if (x > 0) x += gap
            pos += Pos(x, y)
            x += w
            lineH = maxOf(lineH, h)
        }
        val height = if (all.isEmpty()) 0 else y + lineH
        layout(maxW, height) {
            all.forEachIndexed { i, ps -> ps.forEach { it.placeRelative(pos[i].x, pos[i].y) } }
        }
    }
}
