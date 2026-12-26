package dev.outis.app.core.platform

import android.content.Context
import android.net.Uri
import androidx.core.content.FileProvider
import java.io.File

/**
 * The app's one FileProvider (authority `${applicationId}.files`, res/xml/file_paths.xml). It
 * serves only cache folders: `share/` (Workspace, Library, Gallery share-out), `email-attachments/`,
 * `capture/` (quick capture camera) and `composer/` (composer camera).
 */
class OutisFileProvider : FileProvider() {
    companion object {
        fun authority(context: Context): String = context.packageName + ".files"

        /** A content Uri for [file], which must sit in one of the cache folders above. */
        fun uriFor(context: Context, file: File): Uri = getUriForFile(context, authority(context), file)
    }
}
