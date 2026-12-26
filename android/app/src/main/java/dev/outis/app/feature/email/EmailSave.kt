package dev.outis.app.feature.email

import dev.outis.app.core.ui.attempt
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext

/**
 * "Download" on a phone: bytes saved where the user picks (system save dialog), as the web's download links
 * (mail/attachments.js:56-75, index.js:1055-1058). Returns `save(fileName, bytes)`; [onDone] gets the
 * result line for a toast.
 */
@Composable
fun rememberSaveBytes(mime: String, onDone: (String) -> Unit): (String, ByteArray) -> Unit {
    val context = LocalContext.current
    var pending by remember { mutableStateOf<ByteArray?>(null) }
    val launcher = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument(mime)) { uri ->
        val bytes = pending
        pending = null
        if (uri == null || bytes == null) return@rememberLauncherForActivityResult
        val ok = attempt { context.contentResolver.openOutputStream(uri)?.use { it.write(bytes) } != null }.getOrDefault(false)
        onDone(if (ok) "Saved" else "Could not save the file")
    }
    return remember(launcher) { { name: String, bytes: ByteArray -> pending = bytes; launcher.launch(name) } }
}
