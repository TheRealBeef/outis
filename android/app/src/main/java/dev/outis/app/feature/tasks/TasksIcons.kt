package dev.outis.app.feature.tasks

import androidx.compose.ui.graphics.vector.ImageVector
import dev.outis.app.core.ui.OutisIcons

/** Line icons of the Tasks screens (paths from static/js/tasks/util.js ICON). */
object TasksIcons {
    val Sun: ImageVector get() = OutisIcons.Sun
    val Sunrise: ImageVector get() = OutisIcons.Sunrise
    val Week: ImageVector get() = OutisIcons.CalendarRange
    val Calendar: ImageVector get() = OutisIcons.Calendar
    val Inbox: ImageVector get() = OutisIcons.Inbox
    val All: ImageVector get() = OutisIcons.LayoutGrid
    val Done: ImageVector get() = OutisIcons.CircleCheck
    val Note: ImageVector get() = OutisIcons.FileText
    val ListIcon: ImageVector get() = OutisIcons.List
    val Repeat: ImageVector get() = OutisIcons.Repeat
    val Bell: ImageVector get() = OutisIcons.Bell
    val Flag: ImageVector get() = OutisIcons.Flag
    val Sync: ImageVector get() = OutisIcons.Sync
    val Trash: ImageVector get() = OutisIcons.Trash
    val Search: ImageVector get() = OutisIcons.Search
    val Tag: ImageVector get() = OutisIcons.Tag
    val Checklist: ImageVector get() = OutisIcons.ListChecks
    val Folder: ImageVector get() = OutisIcons.Folder
    val Copy: ImageVector get() = OutisIcons.Copy
    val Drag: ImageVector get() = OutisIcons.Grip
    val Clock: ImageVector get() = OutisIcons.Clock
    val ChevronLeft: ImageVector get() = OutisIcons.ChevronLeft
    val Circle: ImageVector get() = OutisIcons.Circle
    val CircleCheck: ImageVector get() = OutisIcons.CircleCheck
    val Lock: ImageVector get() = OutisIcons.Lock
    val More: ImageVector get() = OutisIcons.More
    val Archive: ImageVector get() = OutisIcons.Archive
    val Board: ImageVector get() = OutisIcons.Kanban
    val Comment: ImageVector get() = OutisIcons.MessageSquare
    val Upload: ImageVector get() = OutisIcons.Upload
    val Download: ImageVector get() = OutisIcons.Download
    val Pencil: ImageVector get() = OutisIcons.Edit
    val Palette: ImageVector get() = OutisIcons.Palette
    val Entity: ImageVector get() = OutisIcons.Entities
    val ZoomIn: ImageVector get() = OutisIcons.ZoomIn
    val ZoomOut: ImageVector get() = OutisIcons.ZoomOut
    val ArrowUp: ImageVector get() = OutisIcons.ArrowUp
    val ArrowDownLine: ImageVector get() = OutisIcons.ArrowDown
    /** Won't do, and the Outis-only list marker (not synced to TickTick). */
    val WontDo: ImageVector get() = OutisIcons.Slash
    val OutisOnly: ImageVector get() = OutisIcons.Unlink
    /** An Outis-only list's task mirrored to TickTick. */
    val Mirrored: ImageVector get() = OutisIcons.Link
    /** Tasks parity (pin, saved filters, sort / group, Select, matrix, Plan my day, planning fields). */
    val Pin: ImageVector get() = OutisIcons.Pin
    val Filter: ImageVector get() = OutisIcons.Funnel
    val ViewOptions: ImageVector get() = OutisIcons.ArrowUpDown
    val Select: ImageVector get() = OutisIcons.ListChecks
    val Picked: ImageVector get() = OutisIcons.SquareCheckBig
    val Unpicked: ImageVector get() = OutisIcons.Square
    val Matrix: ImageVector get() = OutisIcons.Grid2x2
    val Plan: ImageVector get() = OutisIcons.Sparkles
    val Project: ImageVector get() = OutisIcons.Briefcase
    val Estimate: ImageVector get() = OutisIcons.Clock
    val Blocked: ImageVector get() = OutisIcons.Hourglass
    val Template: ImageVector get() = OutisIcons.LayoutTemplate
    val Stats: ImageVector get() = OutisIcons.ChartColumn
    /** List icons a list can carry (static/js/tasks/util.js LIST_ICONS / ICON; src/constants.py LIST_ICONS). */
    val LIST_ICONS: List<Pair<String, ImageVector>> by lazy {
        listOf(
            "list" to OutisIcons.List,
            "briefcase" to OutisIcons.Briefcase,
            "home" to OutisIcons.House,
            "cart" to OutisIcons.ShoppingCart,
            "heart" to OutisIcons.Heart,
            "book" to OutisIcons.Book,
            "star" to OutisIcons.Star,
            "flag" to OutisIcons.Flag,
            "week" to OutisIcons.CalendarRange,
            "plane" to OutisIcons.Plane,
            "dumbbell" to OutisIcons.Dumbbell,
            "music" to OutisIcons.Music,
            "code" to OutisIcons.Code,
            "gift" to OutisIcons.Gift,
            "money" to OutisIcons.DollarSign,
            "people" to OutisIcons.Users,
            "sun" to OutisIcons.Sun,
            "tasks" to OutisIcons.ListChecks,
        )
    }
    fun listIcon(name: String?): ImageVector? = name?.takeIf { it.isNotBlank() }?.let { n -> LIST_ICONS.firstOrNull { it.first == n }?.second }
}
