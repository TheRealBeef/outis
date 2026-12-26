package dev.outis.app.feature.library

/**
 * Line diff for the version compare view (the web diffs client-side too, documents/index.js:8885-8903).
 * Plain LCS; above [MAX_CELLS] it gives up (null) and the UI offers the web compare.
 */
object LineDiff {
    enum class Op { SAME, ADDED, REMOVED }
    data class Line(val op: Op, val text: String)

    const val MAX_CELLS = 4_000_000L

    fun diff(old: String, new: String): List<Line>? {
        val a = old.split('\n')
        val b = new.split('\n')
        var head = 0
        while (head < a.size && head < b.size && a[head] == b[head]) head++
        var tail = 0
        while (tail < a.size - head && tail < b.size - head && a[a.size - 1 - tail] == b[b.size - 1 - tail]) tail++
        val am = a.subList(head, a.size - tail)
        val bm = b.subList(head, b.size - tail)
        if (am.size.toLong() * bm.size.toLong() > MAX_CELLS) return null
        val n = am.size
        val m = bm.size
        val dp = Array(n + 1) { IntArray(m + 1) }
        for (i in n - 1 downTo 0) for (j in m - 1 downTo 0) {
            dp[i][j] = if (am[i] == bm[j]) dp[i + 1][j + 1] + 1 else maxOf(dp[i + 1][j], dp[i][j + 1])
        }
        val out = ArrayList<Line>(head + tail + n + m)
        for (k in 0 until head) out += Line(Op.SAME, a[k])
        var i = 0
        var j = 0
        while (i < n && j < m) {
            when {
                am[i] == bm[j] -> { out += Line(Op.SAME, am[i]); i++; j++ }
                dp[i + 1][j] >= dp[i][j + 1] -> { out += Line(Op.REMOVED, am[i]); i++ }
                else -> { out += Line(Op.ADDED, bm[j]); j++ }
            }
        }
        while (i < n) { out += Line(Op.REMOVED, am[i]); i++ }
        while (j < m) { out += Line(Op.ADDED, bm[j]); j++ }
        for (k in a.size - tail until a.size) out += Line(Op.SAME, a[k])
        return out
    }

    fun counts(lines: List<Line>): Pair<Int, Int> = lines.count { it.op == Op.ADDED } to lines.count { it.op == Op.REMOVED }
}
