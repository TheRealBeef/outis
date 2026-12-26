package dev.outis.app.feature.notes

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import dev.outis.app.core.network.ApiException

/**
 * Save conflicts: PUT /api/vault/page carries the hash the editor loaded; a file changed since answers 409
 * (vault_editor.save_page). The UI shows both versions: keep mine (`force_over` = the disk hash seen), take the
 * disk version, or keep both (a copy).
 */
object ConflictLogic {
    fun isConflict(e: Throwable): Boolean = e is ApiException && e.status == 409

    /** The file changed since [baseHash] was loaded. */
    fun isStale(baseHash: String?, diskHash: String?): Boolean =
        !baseHash.isNullOrEmpty() && !diskHash.isNullOrEmpty() && baseHash != diskHash

    /** Edits not yet saved: the editor text differs from what was loaded (or from the last save). */
    fun isDirty(loadedBody: String, body: String, propsDirty: Boolean): Boolean = propsDirty || loadedBody != body

    /** A conflict worth asking about: the disk text is not what we would write anyway. */
    fun needsChoice(mine: String, disk: String): Boolean = normalize(mine) != normalize(disk)

    private fun normalize(s: String) = s.replace("\r\n", "\n").trimEnd()

    /** Line diff for showing both versions side by side (LCS; marks lines only in one version). */
    fun lineDiff(mine: String, disk: String): List<DiffLine> {
        val a = normalize(mine).split('\n')
        val b = normalize(disk).split('\n')
        if (a.size * b.size > 400_000) {
            return a.map { DiffLine(it, DiffLine.Side.MINE) } + b.map { DiffLine(it, DiffLine.Side.DISK) }
        }
        val lcs = Array(a.size + 1) { IntArray(b.size + 1) }
        for (i in a.indices.reversed()) for (j in b.indices.reversed()) {
            lcs[i][j] = if (a[i] == b[j]) lcs[i + 1][j + 1] + 1 else maxOf(lcs[i + 1][j], lcs[i][j + 1])
        }
        val out = ArrayList<DiffLine>()
        var i = 0
        var j = 0
        while (i < a.size && j < b.size) {
            when {
                a[i] == b[j] -> { out += DiffLine(a[i], DiffLine.Side.BOTH); i++; j++ }
                lcs[i + 1][j] >= lcs[i][j + 1] -> { out += DiffLine(a[i], DiffLine.Side.MINE); i++ }
                else -> { out += DiffLine(b[j], DiffLine.Side.DISK); j++ }
            }
        }
        while (i < a.size) out += DiffLine(a[i++], DiffLine.Side.MINE)
        while (j < b.size) out += DiffLine(b[j++], DiffLine.Side.DISK)
        return out
    }
}

data class DiffLine(val text: String, val side: Side) {
    enum class Side { BOTH, MINE, DISK }
}

/** The conflict the editor shows: what the user wrote and what is on disk now. */
data class PageConflict(val mine: String, val disk: VaultPage) {
    val diff: List<DiffLine> by lazy { ConflictLogic.lineDiff(mine, disk.body) }
}

/** Lines only in my version / only on disk, marked; shared lines plain. */
@Composable
fun DiffView(lines: List<DiffLine>, mineLabel: String = "+ yours", diskLabel: String = "- on disk") {
    Column(Modifier.fillMaxWidth()) {
        Row { Text("$mineLabel   ", color = MaterialTheme.colorScheme.tertiary, style = MaterialTheme.typography.labelSmall); Text(diskLabel, color = MaterialTheme.colorScheme.primary, style = MaterialTheme.typography.labelSmall) }
        Spacer(Modifier.height(4.dp))
        lines.forEach { l ->
            val (mark, c) = when (l.side) {
                DiffLine.Side.BOTH -> "  " to MaterialTheme.colorScheme.onSurfaceVariant
                DiffLine.Side.MINE -> "+ " to MaterialTheme.colorScheme.tertiary
                DiffLine.Side.DISK -> "- " to MaterialTheme.colorScheme.primary
            }
            Text(mark + l.text, color = c, style = MaterialTheme.typography.bodySmall.copy(fontFamily = dev.outis.app.core.ui.FiraCode))
        }
    }
}
