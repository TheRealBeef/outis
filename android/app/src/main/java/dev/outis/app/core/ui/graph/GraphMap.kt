package dev.outis.app.core.ui.graph

import dev.outis.app.core.ui.attempt
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.calculateCentroid
import androidx.compose.foundation.gestures.calculatePan
import androidx.compose.foundation.gestures.calculateZoom
import androidx.compose.material3.ColorScheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.runtime.withFrameMillis
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.text.TextMeasurer
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.unit.sp
import dev.outis.app.core.ui.FiraCode
import dev.outis.app.core.ui.accent
import dev.outis.app.core.ui.isLightScheme
import dev.outis.app.core.ui.label
import dev.outis.app.core.ui.muted
import dev.outis.app.core.ui.success
import dev.outis.app.core.ui.warn
import kotlinx.coroutines.channels.Channel
import kotlin.math.exp
import kotlin.math.hypot
import kotlin.math.ln
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.roundToInt
import kotlin.math.sqrt

/** Theme colours of the web's group tokens (static/css/00-tokens.css, dark / `:root.light`). */
object GraphColors {
    private fun hex(dark: Long, light: Long, c: ColorScheme) = Color(if (c.isLightScheme) light else dark)

    fun of(token: String, c: ColorScheme): Color = when (token) {
        "--hl-function" -> hex(0xFF61AFEF, 0xFF005CC5, c)
        "--hl-string" -> hex(0xFFE5C07B, 0xFF986801, c)
        "--hl-keyword" -> hex(0xFFC678DD, 0xFF7928A1, c)
        "--hl-builtin" -> hex(0xFF56B6C2, 0xFF0070A0, c)
        "--hl-params" -> hex(0xFFA8C0D4, 0xFF4A4F5C, c)
        "--hl-comment" -> hex(0xFF828997, 0xFF6A737D, c)
        "--hl-number" -> hex(0xFFD19A66, 0xFF986801, c)
        "--accent-warm" -> c.label(Color(0xFFD19A66))
        "--color-accent" -> c.label(Color(0xFF00AAFF))
        "--color-blind-orange" -> c.label(Color(0xFFFF9800))
        "--green" -> c.success
        "--warn" -> c.warn
        "--red" -> c.accent
        else -> c.muted
    }
}

/**
 * What a map shows and how (graphView.js `createGraphView` opts). [key] = remembered layout; [focusId] + [pinFocus]
 * = a local graph centred on its page; [compact] = side pane (no legend room, labels slide inward).
 * [groupOf] / [groupLabel] / [groupColor] = default colour groups (folder, kind); [sub] = the selection card's line.
 */
class GraphConfig(
    val key: String,
    val compact: Boolean = false,
    val focusId: String? = null,
    val pinFocus: Boolean = false,
    val directed: Boolean = true,
    val groupOf: (MapNode) -> String = { "" },
    val groupLabel: (String) -> String = { it.ifEmpty { "Other" } },
    val groupColor: (String) -> String? = { null },
    val sub: (MapNode) -> String = { it.path },
    /** Link looks by [MapEdge.style]; unknown ids fall back to [EdgeStyles.BASE]. */
    val edgeStyles: List<EdgeStyle> = EdgeStyles.BASE,
)

/** One link look (entities map: server `edge_styles`): [dash] in dp ([] = solid), [alpha] factor, [arrow]. */
@kotlinx.serialization.Serializable
data class EdgeStyle(
    val id: Int = 0,
    val name: String = "",
    val dash: List<Float> = emptyList(),
    val alpha: Float = 1f,
    val arrow: Boolean = true,
)

object EdgeStyles {
    /** 0 solid, 1 dashed, 2 dotted. */
    val BASE = listOf(EdgeStyle(0, "solid"), EdgeStyle(1, "dashed", listOf(4f, 3f)), EdgeStyle(2, "dotted", listOf(1f, 3f)))

    fun of(styles: List<EdgeStyle>, id: Int): EdgeStyle =
        styles.firstOrNull { it.id == id } ?: BASE.firstOrNull { it.id == id } ?: BASE[0]
}

/** One legend entry: group id, label, colour token, node count, hidden. */
data class LegendItem(val id: String, val label: String, val token: String, val count: Int, val hidden: Boolean)

/** Timelapse: position 0..1, playing, speed (1x = whole history in [GraphMapState.TIMELAPSE_MS]). */
data class Timelapse(val t: Float = 0f, val playing: Boolean = false, val speed: Float = 1f)

/**
 * The model behind [GraphMap]: nodes + simulation, view transform, selection, eased emphasis, timelapse.
 * Pure state; the composable draws it and feeds gestures in.
 */
class GraphMapState(data: MapData, val config: GraphConfig, prefs: GraphPrefs, private val store: GraphStore?) {
    val nodes: List<MapNode>
    private val ids: List<String>
    val sim: List<SimNode>
    private val links: List<SimLink>
    private val linkStyle: IntArray
    private val linkTip: List<String>
    private val adj: List<List<Int>>
    private val index: Map<String, Int>
    private val groupOfNode: Array<String>
    private val rankBoost: FloatArray
    private val topLabels: Set<Int>
    private val times: LongArray
    private val sortedTimes: List<Long>
    val legend: List<LegendItem> get() = legendState
    private var legendState by mutableStateOf<List<LegendItem>>(emptyList())
    private val groupToken = HashMap<String, String>()
    private val groupCounts = LinkedHashMap<String, Int>()
    private val orderedGroups: List<String>
    private val simulation: GraphPhysics.Simulation
    val focusIdx: Int
    val warm: Boolean
    var prefs: GraphPrefs = prefs
        private set

    var width = 0f
        private set
    var height = 0f
        private set
    /** Screen px per dp; world units are dp at scale [density]. */
    private var px = 1f
    var scale = 1f
        private set
    var tx = 0f
        private set
    var ty = 0f
        private set
    private var tween: Pair<ViewXf, ViewXf>? = null
    private var tweenT0 = 0L
    private var interacted = false
    private var autoFitUntil = 0L
    private var refit = false
    private var hiddenGroups: Set<String>
    private var terms: List<QueryTerm>
    private var timeCut: Long? = null
    private var matches: Set<Int>? = null
    var timelapse by mutableStateOf<Timelapse?>(null)
        private set
    /** Selected node index (tap), -1 none. */
    var selected by mutableIntStateOf(-1)
        private set
    /** Selected link index (tap on a link with a tip), -1 none. */
    var selectedEdge by mutableIntStateOf(-1)
        private set
    /** Bumped every frame that changed something; the canvas reads it. */
    var redraw by mutableIntStateOf(0)
    val shownCount: Int get() = sim.count { !it.hidden }

    private val dim: FloatArray
    private val lab: FloatArray
    private val grow: FloatArray
    private val born: FloatArray
    internal val textCache: Array<TextLayoutResult?>
    private var dragging = -1
    private var lastSave = 0L
    private val wake = Channel<Unit>(Channel.CONFLATED)

    init {
        val groupsParsed = prefs.groups.map { GraphQuery.parse(it.query) }
        fun groupFor(n: MapNode): String {
            if (n.kind == "tag") return TAG_GROUP
            val base = config.groupOf(n)
            val gi = GraphQuery.groupIndex(groupsParsed, n, base)
            return if (gi >= 0) "$USER_GROUP$gi" else base
        }
        nodes = data.nodes
        ids = nodes.map { it.id }
        index = ids.withIndex().associate { it.value to it.index }
        groupOfNode = Array(nodes.size) { groupFor(nodes[it]) }
        for (g in groupOfNode) groupCounts[g] = (groupCounts[g] ?: 0) + 1
        val ls = ArrayList<SimLink>()
        val st = ArrayList<Int>()
        val tips = ArrayList<String>()
        for (e in data.edges) {
            val a = index[e.s] ?: continue
            val b = index[e.t] ?: continue
            if (a == b) continue
            ls += SimLink(a, b); st += e.style; tips += e.tip
        }
        links = ls
        linkStyle = st.toIntArray()
        linkTip = tips
        adj = List(nodes.size) { ArrayList<Int>() }.also { l -> links.forEachIndexed { k, e -> l[e.a] += k; l[e.b] += k } }
        sim = nodes.map { SimNode().also { s -> s.r = GraphPhysics.nodeRadius(it.degree) * prefs.nodeSize } }
        val byDegree = nodes.indices.sortedBy { adj[it].size }
        rankBoost = FloatArray(nodes.size)
        byDegree.forEachIndexed { k, i ->
            val p = if (nodes.size > 1) k.toFloat() / (nodes.size - 1) else 1f
            rankBoost[i] = if (adj[i].isNotEmpty()) 1 + 1.6f * p * p * p else 1f
        }
        topLabels = byDegree.reversed().take(5).toSet()
        orderedGroups = groupCounts.entries.sortedWith(Comparator<Map.Entry<String, Int>> { x, y ->
            val ux = userKey(x.key)
            val uy = userKey(y.key)
            when {
                (ux >= 0) != (uy >= 0) -> if (ux >= 0) -1 else 1
                ux >= 0 -> ux - uy
                y.value != x.value -> y.value - x.value
                else -> x.key.compareTo(y.key)
            }
        }).map { it.key }
        val used = prefs.groups.map { it.color }.toSet()
        val free = GraphTokens.PALETTE.filter { it !in used }
        var pi = 0
        for (g in orderedGroups) {
            val u = userKey(g)
            groupToken[g] = when {
                u >= 0 -> prefs.groups[u].color
                g == TAG_GROUP -> GraphTokens.TAG
                else -> config.groupColor(g) ?: if (pi < free.size) free[pi++] else GraphTokens.MUTED
            }
        }
        times = LongArray(nodes.size) { i -> nodes[i].created?.let { parseTime(it) } ?: Long.MIN_VALUE }
        sortedTimes = times.filter { it != Long.MIN_VALUE }.sorted()
        hiddenGroups = prefs.hidden.filter { it in groupCounts }.toSet()
        terms = GraphQuery.parse(prefs.query)
        dim = FloatArray(nodes.size)
        lab = FloatArray(nodes.size)
        grow = FloatArray(nodes.size)
        born = FloatArray(nodes.size) { 1f }
        textCache = arrayOfNulls(nodes.size)
        val share = GraphPhysics.seed(ids, sim, links, store?.layout(config.key))
        warm = share >= 0.8f
        simulation = GraphPhysics.Simulation(sim, links, prefs.forces, alpha = if (warm) 0.06f else 1f, labelPad = if (config.compact) 4f else 8f)
        if (!warm) simulation.settle(if (nodes.size > 1500) 40 else 90, 120)
        focusIdx = config.focusId?.let { index[it] } ?: -1
        if (focusIdx >= 0 && config.pinFocus) sim[focusIdx].hold()
        autoFitUntil = if (warm) 0L else System.currentTimeMillis() + AUTOFIT_MS
        applyHidden()
        legendState = buildLegend()
    }

    private fun userKey(g: String) = if (g.startsWith(USER_GROUP)) g.removePrefix(USER_GROUP).toIntOrNull() ?: -1 else -1

    fun groupName(g: String): String {
        val u = userKey(g)
        return when {
            u >= 0 -> prefs.groups.getOrNull(u)?.query.orEmpty()
            g == TAG_GROUP -> "Tags"
            else -> config.groupLabel(g)
        }
    }

    fun tokenOf(i: Int): String = groupToken[groupOfNode[i]] ?: GraphTokens.MUTED

    private fun buildLegend() = orderedGroups.map { LegendItem(it, groupName(it), groupToken[it] ?: GraphTokens.MUTED, groupCounts[it] ?: 0, it in hiddenGroups) }

    private fun applyHidden() {
        for (i in nodes.indices) {
            val n = nodes[i]
            val was = sim[i].hidden
            val cut = timeCut
            sim[i].hidden = i != focusIdx && (groupOfNode[i] in hiddenGroups || (cut != null && times[i] > cut) ||
                (terms.isNotEmpty() && n.kind != "tag" && !GraphQuery.matches(terms, n, groupOfNode[i])))
            if (was && !sim[i].hidden) born[i] = 0f
        }
        if (selected >= 0 && sim[selected].hidden) selected = -1
    }

    fun kick() { wake.trySend(Unit) }
    suspend fun awaitWake() { wake.receive() }

    /** Live prefs (forces, sizes, labels, query, hidden groups); groups / tag nodes need a new state. */
    fun update(p: GraphPrefs) {
        val old = prefs
        prefs = p
        if (p.forces != old.forces) { simulation.setForces(p.forces); simulation.reheat(0.25f) }
        if (p.nodeSize != old.nodeSize) { sim.forEachIndexed { i, s -> s.r = GraphPhysics.nodeRadius(nodes[i].degree) * p.nodeSize }; simulation.reheat(0.08f) }
        if (p.query != old.query || p.hidden != old.hidden) {
            terms = GraphQuery.parse(p.query)
            hiddenGroups = p.hidden.filter { it in groupCounts }.toSet()
            applyHidden()
            legendState = buildLegend()
            simulation.reheat(0.08f)
            refit = true
        }
        kick()
    }

    /** [p] with group [g] shown / hidden (the caller stores it and calls [update]). */
    fun toggledGroup(p: GraphPrefs, g: String): GraphPrefs {
        val now = p.hidden.filter { it in groupCounts }.toMutableSet()
        if (!now.remove(g)) now += g
        return p.copy(hidden = now.toList())
    }


    fun resize(w: Float, h: Float, density: Float) {
        if (w <= 0f || h <= 0f) return
        px = density
        val first = width == 0f
        if (!first) { tx += (w - width) / 2; ty += (h - height) / 2 }
        width = w; height = h
        simulation.setAspect(w / h)
        if (first || !interacted) setView(fitFor(visible()), animate = false)
        kick()
    }

    private fun visible(): List<Int> = sim.indices.filter { !sim[it].hidden }

    private fun fitFor(list: List<Int>, pad: Float = 28f, maxS: Float = if (config.compact) 2.6f else 1.5f): ViewXf {
        val h = max(80f * px, height)
        val p = min(pad * px, min(width, height) / 8)
        val lh = (LABEL_PX + 5) * px
        val pts = list.map { i ->
            val s = sim[i]
            if (config.compact || i == focusIdx || i !in topLabels) FitPoint(s.x, s.y, s.r, lh = lh)
            else FitPoint(s.x, s.y, s.r, lw = min(labelWidth(i) / 2 + 3 * px, width * 0.2f), lh = lh)
        }
        if (focusIdx >= 0 && config.pinFocus && pts.isNotEmpty()) {
            val f = sim[focusIdx]
            val mirror = pts.flatMap { listOf(it, FitPoint(2 * f.x - it.x, 2 * f.y - it.y, it.r)) }
            return GraphPhysics.fit(mirror, width, h, p, maxS * px, MIN_SCALE * px)
        }
        return GraphPhysics.fit(pts, width, h, p, maxS * px, MIN_SCALE * px)
    }

    private fun labelWidth(i: Int): Float = textCache[i]?.size?.width?.toFloat() ?: (min(nodes[i].title.length, 32) * LABEL_PX * 0.6f * px)

    private fun setView(v: ViewXf, animate: Boolean = true) {
        if (!animate) { scale = v.scale; tx = v.tx; ty = v.ty; tween = null; kick(); return }
        tween = ViewXf(scale, tx, ty) to v
        tweenT0 = System.currentTimeMillis()
        kick()
    }

    private fun stopAuto() { interacted = true; autoFitUntil = 0L }

    fun fit() { stopAuto(); setView(fitFor(visible())) }

    fun zoomBy(factor: Float, cx: Float = width / 2, cy: Float = height / 2) {
        stopAuto(); tween = null
        val s = (scale * factor).coerceIn(MIN_SCALE * px, MAX_SCALE * px)
        val wx = (cx - tx) / scale
        val wy = (cy - ty) / scale
        setView(ViewXf(s, cx - wx * s, cy - wy * s))
    }

    fun gesture(pan: Offset, zoom: Float, centroid: Offset) {
        stopAuto(); tween = null
        val s = (scale * zoom).coerceIn(MIN_SCALE * px, MAX_SCALE * px)
        val wx = (centroid.x - tx) / scale
        val wy = (centroid.y - ty) / scale
        scale = s
        tx = centroid.x - wx * s + pan.x
        ty = centroid.y - wy * s + pan.y
        kick()
    }

    fun resetLayout() {
        store?.clearLayout(config.key)
        sim.forEach { it.pinned = false; it.release() }
        if (focusIdx >= 0 && config.pinFocus) sim[focusIdx].hold()
        GraphPhysics.seed(ids, sim, links, null)
        simulation.reheat(1f)
        simulation.settle(if (nodes.size > 1500) 30 else 60, 80)
        interacted = false
        autoFitUntil = System.currentTimeMillis() + AUTOFIT_MS
        kick()
    }

    /** Lights titles containing [q] and fits them; returns the match count. */
    fun search(q: String): Int {
        val s = q.trim().lowercase()
        if (s.isEmpty()) { matches = null; kick(); return 0 }
        val m = nodes.indices.filter { !sim[it].hidden && nodes[it].title.lowercase().contains(s) }.toSet()
        matches = m
        if (m.isNotEmpty()) { stopAuto(); setView(fitFor(m.toList(), 60f, 2f)) }
        kick()
        return m.size
    }

    fun centreOn(id: String, minScale: Float = 1.4f) {
        val i = index[id] ?: return
        stopAuto()
        val s = max(scale, minScale * px)
        setView(ViewXf(s, width / 2 - sim[i].x * s, height / 2 - sim[i].y * s))
    }


    fun pick(x: Float, y: Float, slackPx: Float): Int {
        val wx = (x - tx) / scale
        val wy = (y - ty) / scale
        val slack = slackPx / scale
        var best = -1
        var bestD = Float.MAX_VALUE
        for (i in sim.indices) {
            val n = sim[i]
            if (n.hidden) continue
            val d = (n.x - wx) * (n.x - wx) + (n.y - wy) * (n.y - wy)
            val hit = (max(n.r, 1.6f * px / scale) + slack).pow(2)
            if (d <= hit && d < bestD) { best = i; bestD = d }
        }
        return best
    }

    fun pickEdge(x: Float, y: Float, slackPx: Float): Int {
        val wx = (x - tx) / scale
        val wy = (y - ty) / scale
        var best = -1
        var bestD = (slackPx / scale).pow(2)
        links.forEachIndexed { k, e ->
            if (linkTip[k].isBlank()) return@forEachIndexed
            val a = sim[e.a]
            val b = sim[e.b]
            if (a.hidden || b.hidden) return@forEachIndexed
            val d = GraphPhysics.segDist2(wx, wy, a.x, a.y, b.x, b.y)
            if (d < bestD) { best = k; bestD = d }
        }
        return best
    }

    /** A tap: a selected node opens ([onOpen]); another node / a link selects; empty space clears. */
    fun tap(x: Float, y: Float, slackPx: Float, onOpen: (MapNode) -> Unit) {
        val i = pick(x, y, slackPx)
        when {
            i >= 0 && i == selected -> onOpen(nodes[i])
            i >= 0 -> { selected = i; selectedEdge = -1 }
            else -> { selected = -1; selectedEdge = pickEdge(x, y, slackPx) }
        }
        kick()
    }

    fun clearSelection() { selected = -1; selectedEdge = -1; kick() }
    fun select(id: String?) { selected = id?.let { index[it] } ?: -1; selectedEdge = -1; kick() }

    fun linksOf(i: Int): Int = adj[i].size
    fun edgeText(k: Int): String = linkTip.getOrNull(k).orEmpty()
    fun isPinned(i: Int): Boolean = sim.getOrNull(i)?.pinned == true

    fun togglePin(i: Int) {
        val n = sim.getOrNull(i) ?: return
        n.pinned = !n.pinned
        if (n.pinned) n.hold() else if (!(i == focusIdx && config.pinFocus)) n.release()
        simulation.reheat(0.12f)
        persist(true)
        kick()
    }

    fun dragStart(i: Int) {
        stopAuto()
        dragging = i
        sim[i].hold()
        simulation.target(0.12f); simulation.reheat(0.16f)
        kick()
    }

    fun dragTo(i: Int, x: Float, y: Float) {
        val n = sim[i]
        n.fx = (x - tx) / scale; n.fy = (y - ty) / scale
        n.x = n.fx; n.y = n.fy
        kick()
    }

    fun dragEnd(i: Int) {
        val n = sim[i]
        if (!n.pinned && !(i == focusIdx && config.pinFocus)) n.release() else n.hold()
        dragging = -1
        simulation.target(0f)
        persist(true)
        kick()
    }

    fun persist(force: Boolean = false) {
        val now = System.currentTimeMillis()
        if (!force && now - lastSave < 1500) return
        lastSave = now
        store?.saveLayout(config.key, ids, sim)
    }


    val hasTimes: Boolean get() = sortedTimes.isNotEmpty()

    fun openTimelapse(on: Boolean) {
        if (on) { timelapse = Timelapse(); setTime(0f) }
        else { timelapse = null; timeCut = null; applyHidden(); kick() }
    }

    fun setTime(t: Float, playing: Boolean? = null) {
        val tl = timelapse ?: return
        val v = t.coerceIn(0f, 1f)
        timelapse = tl.copy(t = v, playing = (playing ?: tl.playing) && v < 1f)
        timeCut = GraphPhysics.timeCut(sortedTimes, v)
        applyHidden()
        simulation.reheat(0.05f)
        kick()
    }

    fun play(on: Boolean) {
        val tl = timelapse ?: return
        if (on && tl.t >= 1f) setTime(0f)
        timelapse = timelapse?.copy(playing = on)
        kick()
    }

    fun setSpeed(s: Float) { timelapse = timelapse?.copy(speed = s) }

    /** The day the timelapse shows ("now" at the end). */
    fun timeLabel(): String = timeCut?.let { java.time.Instant.ofEpochMilli(it).atZone(java.time.ZoneId.systemDefault()).toLocalDate().toString() } ?: "now"


    private fun emphasis(): Set<Int>? = when {
        selected >= 0 -> buildSet { add(selected); for (k in adj[selected]) { add(links[k].a); add(links[k].b) } }
        selectedEdge >= 0 -> setOf(links[selectedEdge].a, links[selectedEdge].b)
        else -> matches?.takeIf { it.isNotEmpty() }
    }

    /** Advances one frame ([dt] ms); true while anything still moves. */
    fun frame(now: Long, dt: Float): Boolean {
        var busy = false
        if (simulation.active) {
            simulation.tick()
            if (nodes.size < 600 && simulation.alpha > 0.05f) simulation.tick()
            busy = true
            if (!simulation.active) {
                persist(true)
                if (refit || !interacted) { refit = false; setView(fitFor(visible())) }
            }
        }
        if (autoFitUntil != 0L && !interacted) {
            if (now < autoFitUntil) {
                val goal = fitFor(visible())
                val k = 1 - exp(-dt / 140f)
                scale += (goal.scale - scale) * k; tx += (goal.tx - tx) * k; ty += (goal.ty - ty) * k
                busy = true
            } else autoFitUntil = 0L
        }
        val tw = tween
        if (tw != null) {
            val (from, to) = tw
            val p = ((now - tweenT0) / 420f).coerceIn(0f, 1f)
            val e = 1 - (1 - p).pow(3)
            val s = exp(ln(from.scale) + (ln(to.scale) - ln(from.scale)) * e)
            val c0x = (width / 2 - from.tx) / from.scale
            val c0y = (height / 2 - from.ty) / from.scale
            val c1x = (width / 2 - to.tx) / to.scale
            val c1y = (height / 2 - to.ty) / to.scale
            scale = s; tx = width / 2 - (c0x + (c1x - c0x) * e) * s; ty = height / 2 - (c0y + (c1y - c0y) * e) * s
            if (p >= 1f) tween = null
            else busy = true
        }
        val tl = timelapse
        if (tl != null && tl.playing) {
            setTime(tl.t + dt * tl.speed / TIMELAPSE_MS)
            busy = true
        }
        val emph = emphasis()
        val k = 1 - exp(-dt / 110f)
        for (i in nodes.indices) {
            if (born[i] < 1f) { born[i] = min(1f, born[i] + dt / 380f); busy = true }
            val want = if (emph != null && i !in emph) 1f else 0f
            val d = want - dim[i]
            if (kotlin.math.abs(d) > 0.004f) { dim[i] += d * k; busy = true } else dim[i] = want
            val gw = (if (i == selected) 1f else 0f) - grow[i]
            if (kotlin.math.abs(gw) > 0.004f) { grow[i] += gw * k; busy = true } else grow[i] = if (i == selected) 1f else 0f
        }
        if (dragging >= 0) busy = true
        redraw++
        return busy
    }


    internal fun draw(scope: DrawScope, c: ColorScheme, measurer: TextMeasurer, style: TextStyle, density: Float) = with(scope) {
        val fg = c.onSurface
        val red = c.accent
        val bg = c.background
        val emph = emphasis()
        val pad = 40f / scale
        val vx0 = -tx / scale - pad
        val vy0 = -ty / scale - pad
        val vx1 = (width - tx) / scale + pad
        val vy1 = (height - ty) / scale + pad
        fun sx(n: SimNode) = n.x * scale + tx
        fun sy(n: SimNode) = n.y * scale + ty
        val baseW = (0.9f * sqrt(scale / density)).coerceIn(0.55f, 1.6f) * prefs.linkWidth * density
        val edgeAlpha = (0.3f * sqrt(220f / max(220, links.size))).coerceIn(0.1f, 0.3f)
        val paths = HashMap<Int, androidx.compose.ui.graphics.Path>()
        val hot = ArrayList<Int>()
        links.forEachIndexed { k, e ->
            val a = sim[e.a]
            val b = sim[e.b]
            if (a.hidden || b.hidden) return@forEachIndexed
            if ((a.x < vx0 && b.x < vx0) || (a.x > vx1 && b.x > vx1) || (a.y < vy0 && b.y < vy0) || (a.y > vy1 && b.y > vy1)) return@forEachIndexed
            if (k == selectedEdge || (selected >= 0 && (e.a == selected || e.b == selected))) { hot += k; return@forEachIndexed }
            val bucket = min(BUCKETS - 1, (max(dim[e.a], dim[e.b]) * (BUCKETS - 1)).roundToInt())
            val p = paths.getOrPut(linkStyle[k] * BUCKETS + bucket) { androidx.compose.ui.graphics.Path() }
            p.moveTo(sx(a), sy(a)); p.lineTo(sx(b), sy(b))
        }
        fun look(style: Int) = EdgeStyles.of(config.edgeStyles, style)
        fun dash(style: Int): PathEffect? = look(style).dash.takeIf { it.size >= 2 }
            ?.let { d -> PathEffect.dashPathEffect(FloatArray(d.size) { d[it] * density }) }
        for ((id, p) in paths) {
            val bucket = id % BUCKETS
            drawPath(p, fg, alpha = look(id / BUCKETS).alpha * edgeAlpha * (1 - 0.85f * bucket / (BUCKETS - 1)), style = Stroke(baseW, pathEffect = dash(id / BUCKETS)))
        }
        val arrows = prefs.arrows && config.directed && scale > 0.35f * density
        if (arrows) {
            val tri = androidx.compose.ui.graphics.Path()
            links.forEachIndexed { k, e -> if (k !in hot && look(linkStyle[k]).arrow && !sim[e.a].hidden && !sim[e.b].hidden) arrow(tri, sim[e.a], sim[e.b], 5f * density, ::sx, ::sy) }
            drawPath(tri, fg, alpha = edgeAlpha * 1.4f)
        }
        if (hot.isNotEmpty()) {
            for (style in hot.map { linkStyle[it] }.distinct()) {
                val p = androidx.compose.ui.graphics.Path()
                for (k in hot) if (linkStyle[k] == style) { val e = links[k]; p.moveTo(sx(sim[e.a]), sy(sim[e.a])); p.lineTo(sx(sim[e.b]), sy(sim[e.b])) }
                drawPath(p, red, alpha = 0.85f * look(style).alpha.coerceAtLeast(0.6f), style = Stroke(baseW * 1.8f, pathEffect = dash(style)))
            }
            if (prefs.arrows && config.directed) {
                val tri = androidx.compose.ui.graphics.Path()
                for (k in hot) if (look(linkStyle[k]).arrow) arrow(tri, sim[links[k].a], sim[links[k].b], 7f * density, ::sx, ::sy)
                drawPath(tri, red)
            }
        }
        val order = ArrayList<Int>()
        val minR = 2.2f * density
        for (i in sim.indices) {
            val n = sim[i]
            if (n.hidden || n.x < vx0 || n.x > vx1 || n.y < vy0 || n.y > vy1) continue
            order += i
            val special = i == selected || i == focusIdx
            val color = if (special) red else GraphColors.of(tokenOf(i), c)
            val a = if (special) 1f else (1 - 0.82f * dim[i]) * (if (nodes[i].kind == "unresolved") 0.6f else 1f)
            val pop = if (born[i] < 1f) 1 - (1 - born[i]).pow(3) else 1f
            val r = max(minR, n.r * scale * (1 + 0.28f * grow[i])) * pop
            drawCircle(color, r, Offset(sx(n), sy(n)), alpha = a)
            val ring = when {
                special -> red
                n.pinned -> fg
                matches?.contains(i) == true -> red
                else -> null
            }
            if (ring != null) drawCircle(ring, r + 3 * density, Offset(sx(n), sy(n)), alpha = if (n.pinned && ring == fg) 0.7f else 1f, style = Stroke(1.6f * density))
        }
        drawLabels(this, order, emph, fg, red, bg, measurer, style, density)
    }

    private fun arrow(p: androidx.compose.ui.graphics.Path, a: SimNode, b: SimNode, s: Float, sx: (SimNode) -> Float, sy: (SimNode) -> Float) {
        val ax = sx(a)
        val ay = sy(a)
        val bx = sx(b)
        val by = sy(b)
        val d = hypot(bx - ax, by - ay).takeIf { it > 0f } ?: 1f
        val ux = (bx - ax) / d
        val uy = (by - ay) / d
        val back = b.r * scale + 2f
        val px = bx - ux * back
        val py = by - uy * back
        p.moveTo(px, py)
        p.lineTo(px - ux * s - uy * s * 0.55f, py - uy * s + ux * s * 0.55f)
        p.lineTo(px - ux * s + uy * s * 0.55f, py - uy * s - ux * s * 0.55f)
        p.close()
    }

    private fun drawLabels(scope: DrawScope, order: List<Int>, emph: Set<Int>?, fg: Color, red: Color, bg: Color,
                           measurer: TextMeasurer, style: TextStyle, density: Float) = with(scope) {
        val small = nodes.size <= 24
        val fs = LABEL_PX * density
        val boxes = ArrayList<LabelBox>()
        val who = ArrayList<FloatArray>()
        for (i in order) {
            val n = sim[i]
            val sr = n.r * scale
            val special = i == selected || i == focusIdx || (emph != null && i in emph)
            var want = if (special) 1f else GraphPhysics.labelAlpha(sr / density * rankBoost[i], prefs.labels, small) * (1 - dim[i])
            if (emph != null && i !in emph) want *= 0.25f
            if (want < 0.02f && lab[i] < 0.02f) { lab[i] = 0f; continue }
            val t = textCache[i] ?: measurer.measure(label(nodes[i]), style).also { textCache[i] = it }
            val tw = t.size.width.toFloat()
            val grown = sr * (1 + 0.28f * grow[i])
            var x = n.x * scale + tx
            var y = n.y * scale + ty + grown + 3 * density
            if (x < -tw || x > width + tw || y > height || y < -fs) continue
            if (width > tw + 8 * density) x = x.coerceIn(tw / 2 + 4 * density, width - tw / 2 - 4 * density)
            if (y + fs > height - 3 * density) y = n.y * scale + ty - grown - t.size.height - 3 * density
            boxes += LabelBox(x, y, tw, t.size.height.toFloat(), (if (special) 1e6f else 0f) + (if (i == selected) 1e7f else 0f) + n.r * 10 + want, special)
            who += floatArrayOf(i.toFloat(), want, x, y)
        }
        val obstacles = order.map { i ->
            val n = sim[i]
            val r = max(1.6f * density, n.r * scale * (1 + 0.28f * grow[i])) + density
            val x = n.x * scale + tx
            val y = n.y * scale + ty
            floatArrayOf(x - r, y - r, x + r, y + r)
        }
        val keep = GraphPhysics.placeLabels(boxes, 2 * density, 48 * density, obstacles, 1)
        val halo = Stroke(3 * density, join = StrokeJoin.Round)
        for (k in who.indices) {
            val (fi, want0, x, y) = who[k]
            val i = fi.toInt()
            val want = if (k in keep) want0 else 0f
            lab[i] += (want - lab[i]) * 0.22f
            if (kotlin.math.abs(lab[i] - want) > 0.01f) kick()
            if (lab[i] < 0.02f) continue
            val t = textCache[i] ?: continue
            val topLeft = Offset(x - t.size.width / 2f, y)
            drawText(t, color = bg, topLeft = topLeft, alpha = lab[i], drawStyle = halo)
            drawText(t, color = if (i == selected) red else fg, topLeft = topLeft, alpha = lab[i])
        }
    }

    private fun label(n: MapNode): String = if (n.title.length > 32) n.title.take(31) + "…" else n.title

    companion object {
        const val TAG_GROUP = "~tag"
        const val USER_GROUP = "~g"
        const val MIN_SCALE = 0.04f
        const val MAX_SCALE = 6f
        const val AUTOFIT_MS = 1600L
        const val TIMELAPSE_MS = 12000f
        const val LABEL_PX = 11f
        private const val BUCKETS = 6

        fun parseTime(iso: String): Long? = dev.outis.app.core.ui.RelTime.millis(iso)
            ?: attempt { java.time.LocalDate.parse(iso.take(10)).atStartOfDay(java.time.ZoneId.systemDefault()).toInstant().toEpochMilli() }.getOrNull()
    }
}

/**
 * The map canvas (graphView.js): drag a node to move it, drag empty space to pan, pinch to zoom; tap a node to light it
 * and its neighbours (tap again opens it), tap a link to read it, tap empty space to clear. Layout is remembered per
 * [GraphConfig.key].
 */
@Composable
fun GraphMap(state: GraphMapState, modifier: Modifier = Modifier, onOpen: (MapNode) -> Unit) {
    val c = MaterialTheme.colorScheme
    val open by rememberUpdatedState(onOpen)
    val dens = LocalDensity.current.density
    val measurer = rememberTextMeasurer()
    val style = TextStyle(fontSize = GraphMapState.LABEL_PX.sp, fontFamily = FiraCode, color = c.onSurface)
    LaunchedEffect(state) {
        var last = 0L
        while (true) {
            val now = withFrameMillis { it }
            val dt = if (last == 0L) 16f else min(64L, now - last).toFloat()
            last = now
            val busy = state.frame(System.currentTimeMillis(), dt)
            if (!busy) { state.awaitWake(); last = 0L }
        }
    }
    DisposableEffect(state) { onDispose { state.persist(true) } }
    Canvas(
        modifier
            .onSizeChanged { state.resize(it.width.toFloat(), it.height.toFloat(), dens) }
            .semantics { contentDescription = "Map, ${state.shownCount} nodes" }
            .pointerInput(state) {
                val slack = 10 * density
                awaitEachGesture {
                    val down = awaitFirstDown(requireUnconsumed = false)
                    val start = down.position
                    val hit = state.pick(start.x, start.y, slack)
                    var moved = false
                    var multi = false
                    var nodeDrag = false
                    while (true) {
                        val ev = awaitPointerEvent()
                        val pressed = ev.changes.filter { it.pressed }
                        if (pressed.isEmpty()) break
                        if (pressed.size >= 2) {
                            if (nodeDrag) { state.dragEnd(hit); nodeDrag = false }
                            multi = true; moved = true
                            state.gesture(ev.calculatePan(), ev.calculateZoom(), ev.calculateCentroid(useCurrent = true))
                            ev.changes.forEach { it.consume() }
                            continue
                        }
                        if (multi) continue
                        val ch = pressed[0]
                        if (!moved && (ch.position - start).getDistance() > viewConfiguration.touchSlop) {
                            moved = true
                            if (hit >= 0) { state.dragStart(hit); nodeDrag = true }
                        }
                        if (moved) {
                            if (nodeDrag) state.dragTo(hit, ch.position.x, ch.position.y)
                            else state.gesture(ch.position - ch.previousPosition, 1f, ch.position)
                            ch.consume()
                        }
                    }
                    if (nodeDrag) state.dragEnd(hit)
                    else if (!moved) state.tap(start.x, start.y, slack, open)
                }
            },
    ) {
        @Suppress("UNUSED_EXPRESSION") state.redraw
        state.draw(this, c, measurer, style, density)
    }
}
