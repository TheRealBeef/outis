package dev.outis.app.feature.trust

import androidx.compose.ui.graphics.vector.ImageVector
import dev.outis.app.core.ui.OutisIcons

/** Line icons for Trust (paths from static/js/trust/review.js ICONS). */
object TrustIcons {
    val Shield: ImageVector get() = OutisIcons.Trust
    val History: ImageVector get() = OutisIcons.History
    val Keep: ImageVector get() = OutisIcons.Eye
    val Clock: ImageVector get() = OutisIcons.Clock
    val Spark: ImageVector get() = OutisIcons.Ai
    /** An empty 24 dp slot: an unpicked choice in a sheet keeps its label in line with the ticked and iconed rows. */
    val Blank: ImageVector get() = OutisIcons.Blank
    val Search: ImageVector get() = OutisIcons.Search
}
