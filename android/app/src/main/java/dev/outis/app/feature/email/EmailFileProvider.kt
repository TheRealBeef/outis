package dev.outis.app.feature.email

import android.content.Context
import android.content.Intent
import dev.outis.app.core.platform.OutisFileProvider
import java.io.File

/**
 * Email attachments written to `cache/email-attachments/` for one open / share, served through the
 * app's one FileProvider ([OutisFileProvider], res/xml/file_paths.xml).
 */
class EmailFileProvider private constructor() {
    companion object {
        private const val DIR = "email-attachments"

        private fun safeName(name: String): String =
            name.replace(Regex("[^\\w\\s\\-.]"), "_").trim().ifBlank { "attachment" }.take(120)

        /** Writes [bytes] to the share cache and returns the file. */
        fun write(context: Context, name: String, bytes: ByteArray): File {
            val dir = File(context.cacheDir, DIR).apply { mkdirs() }
            dir.listFiles()?.filter { System.currentTimeMillis() - it.lastModified() > 24 * 3600_000L }?.forEach { it.delete() }
            return File(dir, safeName(name)).apply { writeBytes(bytes) }
        }

        /** Opens [file] with an app that handles [mime], via a chooser. */
        fun open(context: Context, file: File, mime: String) {
            val uri = OutisFileProvider.uriFor(context, file)
            val view = Intent(Intent.ACTION_VIEW).setDataAndType(uri, mime.ifBlank { "application/octet-stream" })
                .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            val chooser = Intent.createChooser(view, file.name).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            context.startActivity(chooser)
        }

        /** Shares [file] (send to another app). */
        fun share(context: Context, file: File, mime: String) {
            val uri = OutisFileProvider.uriFor(context, file)
            val send = Intent(Intent.ACTION_SEND).setType(mime.ifBlank { "application/octet-stream" })
                .putExtra(Intent.EXTRA_STREAM, uri)
                .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            context.startActivity(Intent.createChooser(send, file.name).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        }
    }
}
