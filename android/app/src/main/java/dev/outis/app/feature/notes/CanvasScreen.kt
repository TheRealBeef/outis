package dev.outis.app.feature.notes

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Scaffold
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import dev.outis.app.core.ui.components.OutisTopBar

/** `.canvas` paths (JSON Canvas, src/vault/canvas.py) open the read-only viewer (CanvasView.kt). */
object CanvasFiles {
    fun isCanvas(path: String?): Boolean = path?.trim()?.lowercase()?.endsWith(".canvas") == true

    /** A `[[x.canvas]]` target the server didn't resolve: a bare name sits beside the page, a path is from the root. */
    fun near(target: String, fromPage: String): String {
        val t = target.trim().removePrefix("/")
        if ('/' in t) return t
        val dir = fromPage.substringBeforeLast('/', "")
        return if (dir.isEmpty()) t else "$dir/$t"
    }
}

@Composable
fun CanvasScreen(ui: NotesUi, path: String) {
    Scaffold(topBar = {
        OutisTopBar(WikiResolver.stem(path).removeSuffix(".canvas"), onBack = { ui.back() }, subtitle = path.substringBeforeLast('/', "").ifEmpty { null })
    }) { pad ->
        Box(Modifier.fillMaxSize().padding(pad)) {
            CanvasViewer(ui.api.http, path, onOpenPage = { ui.openPage(it) }, onOpenUrl = { ui.openUrl(it) })
        }
    }
}
