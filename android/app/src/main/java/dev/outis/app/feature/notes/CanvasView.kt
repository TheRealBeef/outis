package dev.outis.app.feature.notes

import dev.outis.app.core.ui.attempt
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.clickable
import androidx.compose.material3.ColorScheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.TransformOrigin
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.ui.graph.GraphColors
import dev.outis.app.core.network.jsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.contentOrNull
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

/** read-only JSON Canvas viewer (wiki `.canvas` files; GET /api/vault/canvas, web editor
 * static/js/vault/canvas.js). Pinch to zoom, drag to pan; a page card opens its page, a link card its URL. */
data class CanvasNode(
    val id: String, val type: String, val x: Float, val y: Float, val width: Float, val height: Float,
    val color: String? = null, val text: String = "", val file: String = "", val url: String = "", val label: String = "",
)

data class CanvasEdge(
    val id: String, val from: String, val to: String, val fromSide: String? = null, val toSide: String? = null,
    val label: String = "", val color: String? = null, val toArrow: Boolean = true,
)

data class CanvasDoc(val path: String, val nodes: List<CanvasNode>, val edges: List<CanvasEdge>)

object CanvasLogic {
    private fun JsonObject.str(k: String): String? = (this[k] as? JsonPrimitive)?.contentOrNull
    private fun JsonObject.num(k: String): Float = (this[k] as? JsonPrimitive)?.doubleOrNull?.toFloat() ?: 0f

    /** The route's answer (`{path, canvas: {nodes, edges}}`) as a [CanvasDoc]; unknown node types skipped. */
    fun parse(obj: JsonObject): CanvasDoc {
        val canvas = obj["canvas"] as? JsonObject ?: obj
        val nodes = (canvas["nodes"] as? JsonArray).orEmpty().mapNotNull { el ->
            val n = el as? JsonObject ?: return@mapNotNull null
            val type = n.str("type") ?: return@mapNotNull null
            if (type !in setOf("text", "file", "link", "group")) return@mapNotNull null
            CanvasNode(n.str("id") ?: return@mapNotNull null, type, n.num("x"), n.num("y"),
                max(1f, n.num("width")), max(1f, n.num("height")), n.str("color"), n.str("text").orEmpty(),
                n.str("file").orEmpty(), n.str("url").orEmpty(), n.str("label").orEmpty())
        }
        val ids = nodes.map { it.id }.toSet()
        val edges = (canvas["edges"] as? JsonArray).orEmpty().mapNotNull { el ->
            val e = el as? JsonObject ?: return@mapNotNull null
            val from = e.str("fromNode") ?: return@mapNotNull null
            val to = e.str("toNode") ?: return@mapNotNull null
            if (from !in ids || to !in ids) return@mapNotNull null
            CanvasEdge(e.str("id").orEmpty(), from, to, e.str("fromSide"), e.str("toSide"), e.str("label").orEmpty(),
                e.str("color"), (e.str("toEnd") ?: "arrow") == "arrow")
        }
        return CanvasDoc(obj.str("path").orEmpty(), nodes, edges)
    }

    /** Groups first (drawn under the cards). */
    fun drawOrder(nodes: List<CanvasNode>): List<CanvasNode> = nodes.filter { it.type == "group" } + nodes.filter { it.type != "group" }

    fun anchor(n: CanvasNode, side: String): Pair<Float, Float> = when (side) {
        "top" -> n.x + n.width / 2 to n.y
        "bottom" -> n.x + n.width / 2 to n.y + n.height
        "left" -> n.x to n.y + n.height / 2
        else -> n.x + n.width to n.y + n.height / 2
    }

    /** Outward unit vector of a side. */
    fun normal(side: String): Pair<Float, Float> = when (side) {
        "top" -> 0f to -1f; "bottom" -> 0f to 1f; "left" -> -1f to 0f; else -> 1f to 0f
    }

    /** Sides facing each other (an edge naming none), as the web editor's `facingSides`. */
    fun facing(a: CanvasNode, b: CanvasNode): Pair<String, String> {
        val dx = (b.x + b.width / 2) - (a.x + a.width / 2)
        val dy = (b.y + b.height / 2) - (a.y + a.height / 2)
        return if (abs(dx) >= abs(dy)) (if (dx >= 0) "right" to "left" else "left" to "right")
        else (if (dy >= 0) "bottom" to "top" else "top" to "bottom")
    }

    /** Scale and offset showing every node in a [w] x [h] box (zoom never above 1). */
    fun fit(nodes: List<CanvasNode>, w: Float, h: Float, margin: Float = 24f): Triple<Float, Float, Float> {
        if (nodes.isEmpty() || w <= 0f || h <= 0f) return Triple(1f, 0f, 0f)
        val x0 = nodes.minOf { it.x }; val y0 = nodes.minOf { it.y }
        val x1 = nodes.maxOf { it.x + it.width }; val y1 = nodes.maxOf { it.y + it.height }
        val z = min(1f, min((w - 2 * margin) / max(1f, x1 - x0), (h - 2 * margin) / max(1f, y1 - y0))).coerceAtLeast(0.05f)
        return Triple(z, (w - (x1 - x0) * z) / 2 - x0 * z, (h - (y1 - y0) * z) / 2 - y0 * z)
    }

    /** Preset 1-6 / #rrggbb -> colour on the theme tokens (web canvas.js COLOUR_VARS); null = theme default. */
    fun colour(c: String?, scheme: ColorScheme): Color? = when (c) {
        "1" -> GraphColors.of("--red", scheme); "2" -> GraphColors.of("--hl-number", scheme)
        "3" -> GraphColors.of("--hl-string", scheme); "4" -> GraphColors.of("--green", scheme)
        "5" -> GraphColors.of("--hl-builtin", scheme); "6" -> GraphColors.of("--hl-keyword", scheme)
        null, "" -> null
        else -> if (Regex("^#[0-9a-fA-F]{6}$").matches(c)) Color(0xFF000000 or c.substring(1).toLong(16)) else null
    }
}

suspend fun loadCanvas(api: OutisApi, path: String): CanvasDoc =
    CanvasLogic.parse(api.get("/api/vault/canvas", mapOf("path" to path)).jsonElement() as? JsonObject ?: JsonObject(emptyMap()))

/** Read-only canvas; [onOpenPage] for page cards, [onOpenUrl] for link cards. */
@Composable
fun CanvasViewer(api: OutisApi, path: String, onOpenPage: (String) -> Unit, onOpenUrl: (String) -> Unit) {
    var doc by remember(path) { mutableStateOf<CanvasDoc?>(null) }
    var error by remember(path) { mutableStateOf<String?>(null) }
    LaunchedEffect(path) {
        attempt { loadCanvas(api, path) }.onSuccess { doc = it }.onFailure { error = it.message ?: "Couldn't open the canvas" }
    }
    val d = doc
    if (d == null) {
        Box(Modifier.fillMaxSize().padding(16.dp)) { Text(error ?: "Loading canvas…", style = MaterialTheme.typography.bodyMedium) }
        return
    }
    if (d.nodes.isEmpty()) {
        Box(Modifier.fillMaxSize().padding(16.dp)) { Text("Empty canvas", style = MaterialTheme.typography.bodyMedium) }
        return
    }
    val scheme = MaterialTheme.colorScheme
    val fg = scheme.onSurface
    val card = MaterialTheme.colorScheme.surfaceVariant
    val line = MaterialTheme.colorScheme.outline
    BoxWithConstraints(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.surface)) {
        val density = LocalDensity.current
        val wPx = with(density) { maxWidth.toPx() }
        val hPx = with(density) { maxHeight.toPx() }
        val unit = density.density
        val start = remember(d, wPx, hPx) { CanvasLogic.fit(d.nodes, wPx / unit, hPx / unit) }
        var zoom by remember(d) { mutableFloatStateOf(start.first) }
        var panX by remember(d) { mutableFloatStateOf(start.second * unit) }
        var panY by remember(d) { mutableFloatStateOf(start.third * unit) }
        Box(Modifier.fillMaxSize().pointerInput(d) {
            detectTransformGestures { centroid, pan, gesture, _ ->
                val z2 = (zoom * gesture).coerceIn(0.05f, 4f)
                val k = z2 / zoom
                panX = centroid.x - (centroid.x - panX) * k + pan.x
                panY = centroid.y - (centroid.y - panY) * k + pan.y
                zoom = z2
            }
        }) {
            Box(Modifier.graphicsLayer {
                transformOrigin = TransformOrigin(0f, 0f)
                translationX = panX; translationY = panY; scaleX = zoom; scaleY = zoom
            }) {
                val byId = d.nodes.associateBy { it.id }
                Canvas(Modifier.size(1.dp)) {
                    for (e in d.edges) {
                        val a = byId[e.from] ?: continue
                        val b = byId[e.to] ?: continue
                        val (fs0, ts0) = CanvasLogic.facing(a, b)
                        val (x1, y1) = CanvasLogic.anchor(a, e.fromSide ?: fs0)
                        val (x2, y2) = CanvasLogic.anchor(b, e.toSide ?: ts0)
                        val p = Path().apply {
                            moveTo(x1 * unit, y1 * unit)
                            val mx = (x1 + x2) / 2 * unit
                            cubicTo(mx, y1 * unit, mx, y2 * unit, x2 * unit, y2 * unit)
                        }
                        val col = CanvasLogic.colour(e.color, scheme) ?: line
                        drawPath(p, col, style = Stroke(width = 2f * unit))
                        if (e.toArrow) {
                            val (nx, ny) = CanvasLogic.normal(e.toSide ?: ts0)
                            val tip = Offset(x2 * unit, y2 * unit)
                            val back = Offset(tip.x + nx * 9f * unit, tip.y + ny * 9f * unit)
                            drawLine(col, tip, Offset(back.x - ny * 5f * unit, back.y + nx * 5f * unit), 2f * unit)
                            drawLine(col, tip, Offset(back.x + ny * 5f * unit, back.y - nx * 5f * unit), 2f * unit)
                        }
                    }
                }
                for (n in CanvasLogic.drawOrder(d.nodes)) {
                    val c = CanvasLogic.colour(n.color, scheme)
                    val shape = RoundedCornerShape(8.dp)
                    var mod = Modifier.offset { IntOffset((n.x * unit).toInt(), (n.y * unit).toInt()) }
                        .size(n.width.dp, n.height.dp)
                        .border(if (c != null) 2.dp else 1.dp, c ?: line, shape)
                    mod = if (n.type == "group") mod.background((c ?: fg).copy(alpha = 0.05f), shape)
                    else mod.background(if (c != null) lerp(card, c, 0.12f) else card, shape)
                    if (n.type == "file" && n.file.endsWith(".md", ignoreCase = true)) mod = mod.clickable { onOpenPage(n.file) }
                    if (n.type == "link") mod = mod.clickable { onOpenUrl(n.url) }
                    Column(mod.padding(8.dp)) {
                        val text = when (n.type) {
                            "text" -> n.text
                            "file" -> n.file.substringAfterLast('/').removeSuffix(".md")
                            "link" -> n.url
                            else -> n.label
                        }
                        Text(text, color = fg, style = if (n.type == "group") MaterialTheme.typography.titleSmall else MaterialTheme.typography.bodySmall,
                            overflow = TextOverflow.Ellipsis)
                    }
                }
            }
        }
    }
}
