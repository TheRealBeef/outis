package dev.outis.app.feature.workspace.ui

import androidx.compose.ui.graphics.vector.ImageVector
import dev.outis.app.core.ui.OutisIcons

/** Line icons for the files-style screens (workspace, projects, library, gallery). */
object FileIcons {
    val Folder: ImageVector get() = OutisIcons.Folder
    val NewFolder: ImageVector get() = OutisIcons.FolderPlus
    val File: ImageVector get() = OutisIcons.File
    val Text: ImageVector get() = OutisIcons.FileText
    val Image: ImageVector get() = OutisIcons.Image
    val Pdf: ImageVector get() = OutisIcons.FilePdf
    val Upload: ImageVector get() = OutisIcons.Upload
    val Download: ImageVector get() = OutisIcons.Download
    val Share: ImageVector get() = OutisIcons.Share2
    val MoreVert: ImageVector get() = OutisIcons.More
    val Edit: ImageVector get() = OutisIcons.Edit
    val Trash: ImageVector get() = OutisIcons.Trash
    val History: ImageVector get() = OutisIcons.History
    val Comment: ImageVector get() = OutisIcons.MessageSquare
    val Link: ImageVector get() = OutisIcons.Link
    val Tag: ImageVector get() = OutisIcons.Tag
    val Album: ImageVector get() = OutisIcons.Images
    val Sparkle: ImageVector get() = OutisIcons.Sparkles
    val Star: ImageVector get() = OutisIcons.Star
    val Archive: ImageVector get() = OutisIcons.Archive
    val Graph: ImageVector get() = OutisIcons.Graph
    val Web: ImageVector get() = OutisIcons.Globe

    fun forKind(kind: String): ImageVector = when (kind) {
        "folder" -> Folder
        "image" -> Image
        "pdf" -> Pdf
        "text" -> Text
        else -> File
    }
}
