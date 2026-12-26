package dev.outis.app.core.ui.graph

import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.floor
import kotlin.math.ln
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.sin
import kotlin.math.sqrt

/**
 * Map physics and layout helpers (static/js/ui/widgets/graphPhysics.js), no Android types (unit-tested):
 * link / Barnes-Hut charge / centre / collision forces, velocity decay, cooling alpha; fit, label placement.
 */
data class Forces(val link: Float = 40f, val repel: Float = 260f, val center: Float = 0.04f) {
    fun normalised() = Forces(link.coerceIn(LINK.start, LINK.endInclusive), repel.coerceIn(REPEL.start, REPEL.endInclusive),
        center.coerceIn(CENTER.start, CENTER.endInclusive))

    companion object {
        val LINK = 10f..200f
        val REPEL = 10f..800f
        val CENTER = 0f..0.3f
    }
}

/** A simulated node; [fx] / [fy] (not NaN) hold it in place. */
class SimNode(var x: Float = 0f, var y: Float = 0f) {
    var vx = 0f
    var vy = 0f
    var r = 4f
    var w = 1f
    var fx = Float.NaN
    var fy = Float.NaN
    var pinned = false
    var hidden = false
    val fixed: Boolean get() = !fx.isNaN()
    fun hold() { fx = x; fy = y }
    fun release() { fx = Float.NaN; fy = Float.NaN }
}

/** A link between node indices. */
data class SimLink(val a: Int, val b: Int)

/** Screen view: world point p shows at p * scale + (tx, ty). */
data class ViewXf(val scale: Float, val tx: Float, val ty: Float)

/** A point to fit: [lw] = half label width, [lh] = label height below the node (screen px; labels don't scale). */
data class FitPoint(val x: Float, val y: Float, val r: Float, val lw: Float = 0f, val lh: Float = 0f)

/** A label box (screen px, [x] = centre, [y] = top); [force] ignores node obstacles. */
data class LabelBox(val x: Float, val y: Float, val w: Float, val h: Float, val prio: Float, val force: Boolean = false)

object GraphPhysics {
    const val ALPHA_MIN = 0.002f
    val ALPHA_DECAY = 1f - ALPHA_MIN.pow(1f / 300f)
    private const val VELOCITY_DECAY = 0.42f
    private const val THETA2 = 0.81f
    private const val THETA2_BIG = 1.69f
    private const val BIG_GRAPH = 1500

    fun smoothstep(lo: Float, hi: Float, x: Float): Float {
        if (hi <= lo) return if (x >= hi) 1f else 0f
        val t = ((x - lo) / (hi - lo)).coerceIn(0f, 1f)
        return t * t * (3 - 2 * t)
    }

    /** Sunflower seed position [i] (even spread, no overlap). */
    fun phyllotaxis(i: Int, spacing: Float = 12f): Pair<Float, Float> {
        val r = spacing * sqrt(0.5f + i)
        val a = i * Math.PI.toFloat() * (3 - sqrt(5f))
        return r * cos(a) to r * sin(a)
    }

    /** Repel / link multipliers: bigger, denser graphs spread wider. */
    fun sizeScale(n: Int, edges: Float = 0f): Pair<Float, Float> {
        val s = sqrt(max(1, n) / 60f)
        val density = edges / max(1, n)
        val repel = s.coerceIn(1f, 3.2f) * (1 + (density - 1.5f) * 0.18f).coerceIn(1f, 1.8f)
        val link = (1 + (ln(max(1, n) / 60f) / ln(2f)) * 0.18f).coerceIn(1f, 1.6f)
        return repel to link
    }

    /** World radius from degree: sqrt growth, capped. */
    fun nodeRadius(degree: Int): Float = min(18f, 4 + sqrt(max(0, degree).toFloat()) * 2)

    fun adjacency(n: Int, links: List<SimLink>): List<List<Int>> {
        val adj = List(n) { ArrayList<Int>() }
        for (l in links) { adj[l.a] += l.b; adj[l.b] += l.a }
        return adj
    }

    /**
     * Warm start: saved `id -> [x, y, pinned]` where known; else near placed neighbours, else sunflower around the
     * placed centroid. Returns the placed share.
     */
    fun seed(ids: List<String>, nodes: List<SimNode>, links: List<SimLink>, saved: Map<String, FloatArray>?): Float {
        val adj = adjacency(nodes.size, links)
        val seeded = BooleanArray(nodes.size)
        var placed = 0
        var cx = 0f
        var cy = 0f
        nodes.forEachIndexed { i, n ->
            n.vx = 0f; n.vy = 0f
            val p = saved?.get(ids[i])
            if (p != null && p.size >= 2 && p[0].isFinite() && p[1].isFinite()) {
                n.x = p[0]; n.y = p[1]; seeded[i] = true; placed++
                cx += n.x; cy += n.y
                if (p.size > 2 && p[2] != 0f) { n.pinned = true; n.hold() }
            }
        }
        if (placed > 0) { cx /= placed; cy /= placed }
        var k = 0
        nodes.forEachIndexed { i, n ->
            if (seeded[i]) return@forEachIndexed
            var sx = 0f
            var sy = 0f
            var c = 0
            for (j in adj[i]) if (seeded[j]) { sx += nodes[j].x; sy += nodes[j].y; c++ }
            if (c > 0) {
                val a = ((i.toLong() * 2654435761L) % 6283L) / 1000f
                n.x = sx / c + cos(a) * 18; n.y = sy / c + sin(a) * 18
            } else {
                val (px, py) = phyllotaxis(k++, if (placed > 0) 16f else 12f)
                n.x = cx + px; n.y = cy + py
            }
        }
        return if (nodes.isEmpty()) 0f else placed.toFloat() / nodes.size
    }


    private class Quad(val x0: Float, val y0: Float, val size: Float) {
        var m = 0f
        var cx = 0f
        var cy = 0f
        var body = -1
        var more: MutableList<Int>? = null
        var kids: Array<Quad>? = null
    }

    private fun child(q: Quad, n: SimNode): Quad {
        val h = q.size / 2
        return q.kids!![(if (n.x >= q.x0 + h) 1 else 0) + (if (n.y >= q.y0 + h) 2 else 0)]
    }

    private fun insert(q: Quad, nodes: List<SimNode>, i: Int, depth: Int) {
        if (q.kids == null && q.body < 0 && q.more == null) { q.body = i; return }
        if (q.kids == null) {
            if (depth > 24) { (q.more ?: ArrayList<Int>().also { q.more = it }) += i; return }
            val h = q.size / 2
            q.kids = arrayOf(Quad(q.x0, q.y0, h), Quad(q.x0 + h, q.y0, h), Quad(q.x0, q.y0 + h, h), Quad(q.x0 + h, q.y0 + h, h))
            val old = q.body
            q.body = -1
            if (old >= 0) insert(child(q, nodes[old]), nodes, old, depth + 1)
        }
        insert(child(q, nodes[i]), nodes, i, depth + 1)
    }

    private fun mass(q: Quad, nodes: List<SimNode>) {
        var m = 0f
        var x = 0f
        var y = 0f
        q.kids?.forEach { k -> mass(k, nodes); if (k.m != 0f) { m += k.m; x += k.cx * k.m; y += k.cy * k.m } }
        if (q.body >= 0) { val n = nodes[q.body]; m += n.w; x += n.x * n.w; y += n.y * n.w }
        q.more?.forEach { i -> val n = nodes[i]; m += n.w; x += n.x * n.w; y += n.y * n.w }
        q.m = m
        if (m != 0f) { q.cx = x / m; q.cy = y / m }
    }

    private fun tree(nodes: List<SimNode>, idx: IntArray): Quad? {
        if (idx.isEmpty()) return null
        var x0 = Float.POSITIVE_INFINITY
        var y0 = Float.POSITIVE_INFINITY
        var x1 = Float.NEGATIVE_INFINITY
        var y1 = Float.NEGATIVE_INFINITY
        for (i in idx) { val n = nodes[i]; x0 = min(x0, n.x); y0 = min(y0, n.y); x1 = max(x1, n.x); y1 = max(y1, n.y) }
        val root = Quad(x0, y0, max(max(x1 - x0, y1 - y0), 1f) * 1.0001f + 1)
        for (i in idx) insert(root, nodes, i, 0)
        mass(root, nodes)
        return root
    }

    private class Charge(val k: Float, val theta2: Float, val distMax2: Float)

    private fun repel(q: Quad?, nodes: List<SimNode>, i: Int, c: Charge) {
        if (q == null || q.m == 0f) return
        val n = nodes[i]
        val dx = q.cx - n.x
        val dy = q.cy - n.y
        var l2 = dx * dx + dy * dy
        val kids = q.kids
        if (kids != null && (q.size * q.size) / c.theta2 < l2) {
            if (l2 < c.distMax2) {
                if (l2 < 1) l2 = sqrt(l2).takeIf { it > 0f } ?: 1f
                val f = (c.k * q.m) / l2
                n.vx -= dx * f; n.vy -= dy * f
            }
            return
        }
        if (kids != null) { for (k in kids) repel(k, nodes, i, c); return }
        if (q.body >= 0 && q.body != i) pair(nodes, i, q.body, c)
        q.more?.forEach { j -> if (j != i) pair(nodes, i, j, c) }
    }

    private fun pair(nodes: List<SimNode>, i: Int, j: Int, c: Charge) {
        val n = nodes[i]
        val m = nodes[j]
        var ex = m.x - n.x
        var ey = m.y - n.y
        var d2 = ex * ex + ey * ey
        if (d2 >= c.distMax2) return
        if (d2 < 1e-6f) {
            ex = (((i * 31 + j) % 7 - 3) * 0.01f).takeIf { it != 0f } ?: 0.01f
            ey = (((j * 17 + i) % 5 - 2) * 0.01f).takeIf { it != 0f } ?: 0.01f
            d2 = ex * ex + ey * ey
        }
        if (d2 < 1) d2 = sqrt(d2)
        val f = (c.k * m.w) / d2
        n.vx -= ex * f; n.vy -= ey * f
    }


    /** The view fitting [points] into [w] x [h] with [pad]; labels keep their pixel size, so the scale is bisected. */
    fun fit(points: List<FitPoint>, w: Float, h: Float, pad: Float = 40f, maxScale: Float = 2.2f, minScale: Float = 0.05f): ViewXf {
        if (points.isEmpty()) return ViewXf(1f, w / 2, h / 2)
        val pw = max(20f, w - pad * 2)
        val ph = max(20f, h - pad * 2)
        fun box(scale: Float): FloatArray {
            var x0 = Float.POSITIVE_INFINITY
            var y0 = Float.POSITIVE_INFINITY
            var x1 = Float.NEGATIVE_INFINITY
            var y1 = Float.NEGATIVE_INFINITY
            for (p in points) {
                val r = p.r * scale
                val half = max(r, p.lw)
                val sx = p.x * scale
                val sy = p.y * scale
                x0 = min(x0, sx - half); x1 = max(x1, sx + half)
                y0 = min(y0, sy - r); y1 = max(y1, sy + r + p.lh)
            }
            return floatArrayOf(x0, y0, x1, y1)
        }
        fun fits(b: FloatArray) = b[2] - b[0] <= pw && b[3] - b[1] <= ph
        var lo = minScale
        var hi = maxScale
        if (fits(box(hi))) lo = hi
        else repeat(24) { val mid = (lo + hi) / 2; if (fits(box(mid))) lo = mid else hi = mid }
        val b = box(lo)
        return ViewXf(lo, w / 2 - (b[0] + b[2]) / 2, h / 2 - (b[1] + b[3]) / 2)
    }

    private fun cells(r: FloatArray, cell: Float, each: (Long) -> Boolean): Boolean {
        val cx0 = floor(r[0] / cell).toInt()
        val cx1 = floor(r[2] / cell).toInt()
        val cy0 = floor(r[1] / cell).toInt()
        val cy1 = floor(r[3] / cell).toInt()
        for (cx in cx0..cx1) for (cy in cy0..cy1) if (each((cx.toLong() shl 32) or (cy.toLong() and 0xffffffffL))) return true
        return false
    }

    private fun overlap(r: FloatArray, o: FloatArray) = r[0] < o[2] && r[2] > o[0] && r[1] < o[3] && r[3] > o[1]

    /** Non-overlapping labels: greedy by prio; [obstacles] block all but forced boxes; up to [allow] obstacles
     * may sit under one label (a lone dot, never a cluster). Returns accepted indices. */
    fun placeLabels(boxes: List<LabelBox>, gap: Float = 2f, cell: Float = 48f, obstacles: List<FloatArray> = emptyList(), allow: Int = 0): Set<Int> {
        val order = boxes.indices.sortedByDescending { boxes[it].prio }
        val labels = HashMap<Long, MutableList<FloatArray>>()
        val blocks = HashMap<Long, MutableList<FloatArray>>()
        for (o in obstacles) cells(o, cell) { blocks.getOrPut(it) { ArrayList() } += o; false }
        val keep = LinkedHashSet<Int>()
        for (i in order) {
            val b = boxes[i]
            val rect = floatArrayOf(b.x - b.w / 2 - gap, b.y - gap, b.x + b.w / 2 + gap, b.y + b.h + gap)
            val hitsLabel = cells(rect, cell) { k -> labels[k]?.any { overlap(rect, it) } == true }
            if (hitsLabel) continue
            if (!b.force && obstacles.isNotEmpty()) {
                val seen = HashSet<FloatArray>()
                val blocked = cells(rect, cell) { k ->
                    var over = false
                    blocks[k]?.forEach { o -> if (!over && overlap(rect, o)) { seen += o; if (seen.size > allow) over = true } }
                    over
                }
                if (blocked) continue
            }
            keep += i
            cells(rect, cell) { labels.getOrPut(it) { ArrayList() } += rect; false }
        }
        return keep
    }

    /** Label opacity from screen radius (zoom x size) and the fade threshold; small graphs always label. */
    fun labelAlpha(screenR: Float, threshold: Float = 6f, small: Boolean = false): Float =
        if (small) 1f else smoothstep(threshold * 0.55f, threshold, screenR)

    /** Squared distance from a point to a segment. */
    fun segDist2(px: Float, py: Float, ax: Float, ay: Float, bx: Float, by: Float): Float {
        val dx = bx - ax
        val dy = by - ay
        val l2 = dx * dx + dy * dy
        val t = (if (l2 != 0f) ((px - ax) * dx + (py - ay) * dy) / l2 else 0f).coerceIn(0f, 1f)
        val x = ax + t * dx - px
        val y = ay + t * dy - py
        return x * x + y * y
    }

    /** Time cut for timelapse position [t] (0..1) over sorted [times]: nodes newer than it hide; null = all shown. */
    fun timeCut(times: List<Long>, t: Float): Long? =
        if (times.isEmpty() || t >= 1f) null else times[((t.coerceIn(0f, 1f)) * (times.size - 1)).let { kotlin.math.round(it).toInt() }]

    internal fun runaway(v: Float) = if (abs(v) > 80f) 80f * kotlin.math.sign(v) else v

    /** A simulation over [nodes] / [links] (graphPhysics.js `createSimulation`). */
    class Simulation(
        private val nodes: List<SimNode>,
        private val links: List<SimLink>,
        forces: Forces = Forces(),
        alpha: Float = 1f,
        private val labelPad: Float = 6f,
        private val scaleBySize: Boolean = true,
    ) {
        var forces: Forces = forces.normalised()
            private set
        var alpha: Float = alpha
            private set
        private var alphaTarget = 0f
        private var aspect = 1f
        private val count = FloatArray(nodes.size)
        private var scaleRepel = 1f
        private var scaleLink = 1f
        private var scaledFor = -1
        private var distMax2 = 900f * 900f

        init {
            for (l in links) { count[l.a]++; count[l.b]++ }
            nodes.forEachIndexed { i, n -> n.w = 1 + sqrt(count[i]) * 0.35f }
        }

        val active: Boolean get() = alpha > ALPHA_MIN || alphaTarget > 0f

        fun reheat(a: Float = 0.3f) { alpha = max(alpha, a) }
        fun target(a: Float = 0f) { alphaTarget = a }
        fun setForces(f: Forces) { forces = f.normalised() }
        fun setAspect(a: Float) { aspect = a.coerceIn(0.25f, 4f) }

        private fun linkForce() {
            val dist = forces.link * scaleLink
            for (l in links) {
                val s = nodes[l.a]
                val t = nodes[l.b]
                if (s.hidden || t.hidden) continue
                var x = t.x + t.vx - s.x - s.vx
                var y = t.y + t.vy - s.y - s.vy
                var d = sqrt(x * x + y * y).takeIf { it > 0f } ?: 1e-3f
                val want = dist + s.r + t.r
                val strength = 1f / max(1f, min(count[l.a], count[l.b]))
                d = ((d - want) / d) * alpha * strength
                x *= d; y *= d
                val sum = count[l.a] + count[l.b]
                val bias = if (sum != 0f) count[l.a] / sum else 0f
                t.vx -= x * bias; t.vy -= y * bias
                s.vx += x * (1 - bias); s.vy += y * (1 - bias)
            }
        }

        private fun collide(idx: IntArray) {
            var maxR = 1f
            for (i in idx) maxR = max(maxR, nodes[i].r)
            val cell = maxR * 2 + 4
            val grid = HashMap<Long, MutableList<Int>>()
            fun key(gx: Int, gy: Int) = (gx.toLong() shl 32) or (gy.toLong() and 0xffffffffL)
            for (i in idx) {
                val n = nodes[i]
                grid.getOrPut(key(floor(n.x / cell).toInt(), floor(n.y / cell).toInt())) { ArrayList() } += i
            }
            for (i in idx) {
                val n = nodes[i]
                val gx = floor(n.x / cell).toInt()
                val gy = floor(n.y / cell).toInt()
                for (ox in -1..1) for (oy in -1..1) {
                    val c = grid[key(gx + ox, gy + oy)] ?: continue
                    for (j in c) {
                        if (j <= i) continue
                        val m = nodes[j]
                        val rr = n.r + m.r + labelPad
                        var dx = n.x + n.vx - m.x - m.vx
                        var dy = n.y + n.vy - m.y - m.vy
                        val d2 = dx * dx + dy * dy
                        if (d2 >= rr * rr) continue
                        val d = sqrt(d2).takeIf { it > 0f } ?: 1e-3f
                        val f = ((rr - d) / d) * 0.5f
                        dx *= f; dy *= f
                        n.vx += dx; n.vy += dy; m.vx -= dx; m.vy -= dy
                    }
                }
            }
        }

        /** One step; returns the alpha. */
        fun tick(): Float {
            alpha += (alphaTarget - alpha) * ALPHA_DECAY
            val idx = nodes.indices.filter { !nodes[it].hidden }.toIntArray()
            if (scaleBySize && idx.size != scaledFor) {
                scaledFor = idx.size
                val (r, l) = sizeScale(idx.size, links.size * idx.size / max(1, nodes.size).toFloat())
                scaleRepel = r; scaleLink = l
                distMax2 = (900f * scaleRepel).pow(2)
            }
            linkForce()
            val c = Charge(forces.repel * scaleRepel * alpha, if (idx.size > BIG_GRAPH) THETA2_BIG else THETA2, distMax2)
            val root = tree(nodes, idx)
            for (i in idx) repel(root, nodes, i, c)
            val k = forces.center * alpha
            val ar = aspect.pow(0.75f)
            for (i in idx) { val n = nodes[i]; n.vx -= n.x * (k / ar); n.vy -= n.y * (k * ar) }
            collide(idx)
            for (i in idx) {
                val n = nodes[i]
                if (n.fixed) { n.x = n.fx; n.y = n.fy; n.vx = 0f; n.vy = 0f; continue }
                n.vx = runaway(n.vx * (1 - VELOCITY_DECAY))
                n.vy = runaway(n.vy * (1 - VELOCITY_DECAY))
                n.x += n.vx; n.y += n.vy
            }
            return alpha
        }

        /** Ticks until rest, [maxTicks] or [budgetMs]; returns ticks run. */
        fun settle(maxTicks: Int = 300, budgetMs: Long = Long.MAX_VALUE): Int {
            val t0 = System.currentTimeMillis()
            var k = 0
            while (alpha > ALPHA_MIN && k < maxTicks && System.currentTimeMillis() - t0 < budgetMs) { tick(); k++ }
            return k
        }
    }
}
