package dev.outis.app.feature.automations

import androidx.compose.ui.graphics.vector.ImageVector
import dev.outis.app.core.ui.OutisIcons

/** Line icons for Automations (24 x 24, 2 px stroke). */
object AutomationsIcons {
    /** Clock with a circular arrow: a scheduled run. */
    val Automations: ImageVector get() = OutisIcons.Automations
    val Play: ImageVector get() = OutisIcons.Play
    val Pause: ImageVector get() = OutisIcons.Pause
    val Kebab: ImageVector get() = OutisIcons.More
    val Close: ImageVector get() = OutisIcons.Close
    /** New-automation sheet: start from a template, with the assistant, or a blank form. */
    val Template: ImageVector get() = OutisIcons.LayoutTemplate
    val Sparkle: ImageVector get() = OutisIcons.Sparkles
    val Blank: ImageVector get() = OutisIcons.FilePlus
    /** Row action sheet. */
    val Open: ImageVector get() = OutisIcons.FileText
    val Edit: ImageVector get() = OutisIcons.Edit
    val Copy: ImageVector get() = OutisIcons.Copy
    val Trash: ImageVector get() = OutisIcons.Trash
    val Eraser: ImageVector get() = OutisIcons.Eraser
}
