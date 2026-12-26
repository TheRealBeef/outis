package dev.outis.app.core.ui

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.PathFillType
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.graphics.vector.PathParser
import androidx.compose.ui.unit.dp

/**
 * The app's one icon set, same names and drawings as the web registry (static/js/ui/widgets/icons.js).
 * Standard: Lucide 0.460 (ISC, lucide.dev), val = the web name in PascalCase. Custom: glyphs with no
 * Lucide equivalent. Concepts: what a val means (Tasks, Plan, ...) mapped to one of those, like the web `CONCEPT`.
 * 24 x 24, 2 px stroke, monochrome (tinted by `Icon`). No emoji or Unicode glyphs as icons.
 * Feature `*Icons` objects only alias these.
 */
object OutisIcons {
    /** Builds an icon from SVG path strings (stroked, or [filled]). */
    fun line(name: String, vararg paths: String, filled: Boolean = false): ImageVector {
        val b = ImageVector.Builder(name = name, defaultWidth = 24.dp, defaultHeight = 24.dp, viewportWidth = 24f, viewportHeight = 24f)
        for (p in paths) {
            val nodes = PathParser().parsePathString(p).toNodes()
            if (filled) {
                b.addPath(nodes, fill = SolidColor(Color.Black))
            } else {
                b.addPath(
                    nodes,
                    stroke = SolidColor(Color.Black),
                    strokeLineWidth = 2f,
                    strokeLineCap = StrokeCap.Round,
                    strokeLineJoin = StrokeJoin.Round,
                )
            }
        }
        return b.build()
    }

    /** Stroked [stroke] paths plus filled [fill] paths (Lucide dots drawn with fill). */
    fun glyph(name: String, stroke: List<String>, fill: List<String>): ImageVector {
        val b = ImageVector.Builder(name = name, defaultWidth = 24.dp, defaultHeight = 24.dp, viewportWidth = 24f, viewportHeight = 24f)
        for (p in stroke) {
            b.addPath(nodes(p), stroke = SolidColor(Color.Black), strokeLineWidth = 2f, strokeLineCap = StrokeCap.Round, strokeLineJoin = StrokeJoin.Round)
        }
        for (p in fill) b.addPath(nodes(p), fill = SolidColor(Color.Black))
        return b.build()
    }

    private fun nodes(d: String) = PathParser().parsePathString(d).toNodes()

    // ── Standard (Lucide) ───────────────────────────────────────────

    val Compass: ImageVector by lazy { line("compass", "m16.24 7.76-1.804 5.411a2 2 0 0 1-1.265 1.265L7.76 16.24l1.804-5.411a2 2 0 0 1 1.265-1.265z", "M2 12a10 10 0 1 0 20 0a10 10 0 1 0-20 0") }
    val Pen: ImageVector by lazy { line("pen", "M21.174 6.812a1 1 0 0 0-3.986-3.987L3.842 16.174a2 2 0 0 0-.5.83l-1.321 4.352a.5.5 0 0 0 .623.622l4.353-1.32a2 2 0 0 0 .83-.497z") }
    val AlignLeft: ImageVector by lazy { line("align-left", "M15 12H3", "M17 18H3", "M21 6H3") }
    val AlignRight: ImageVector by lazy { line("align-right", "M21 12H9", "M21 18H7", "M21 6H3") }
    val Archive: ImageVector by lazy { line("archive", "M3 3h18a1 1 0 0 1 1 1v3a1 1 0 0 1-1 1h-18a1 1 0 0 1-1-1v-3a1 1 0 0 1 1-1z", "M4 8v11a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8", "M10 12h4") }
    val ArchiveRestore: ImageVector by lazy { line("archive-restore", "M3 3h18a1 1 0 0 1 1 1v3a1 1 0 0 1-1 1h-18a1 1 0 0 1-1-1v-3a1 1 0 0 1 1-1z", "M4 8v11a2 2 0 0 0 2 2h2", "M20 8v11a2 2 0 0 1-2 2h-2", "m9 15 3-3 3 3", "M12 12v9") }
    val ArrowDown: ImageVector by lazy { line("arrow-down", "M12 5v14", "m19 12-7 7-7-7") }
    val ArrowDownWideNarrow: ImageVector by lazy { line("arrow-down-wide-narrow", "m3 16 4 4 4-4", "M7 20V4", "M11 4h10", "M11 8h7", "M11 12h4") }
    val ArrowLeft: ImageVector by lazy { line("arrow-left", "m12 19-7-7 7-7", "M19 12H5") }
    val ArrowRight: ImageVector by lazy { line("arrow-right", "M5 12h14", "m12 5 7 7-7 7") }
    val ArrowRightLeft: ImageVector by lazy { line("arrow-right-left", "m16 3 4 4-4 4", "M20 7H4", "m8 21-4-4 4-4", "M4 17h16") }
    val ArrowUp: ImageVector by lazy { line("arrow-up", "m5 12 7-7 7 7", "M12 19V5") }
    val ArrowUpDown: ImageVector by lazy { line("arrow-up-down", "m21 16-4 4-4-4", "M17 20V4", "m3 8 4-4 4 4", "M7 4v16") }
    val AtSign: ImageVector by lazy { line("at-sign", "M8 12a4 4 0 1 0 8 0a4 4 0 1 0-8 0", "M16 8v5a3 3 0 0 0 6 0v-1a10 10 0 1 0-4 8") }
    val Bell: ImageVector by lazy { line("bell", "M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9", "M10.3 21a1.94 1.94 0 0 0 3.4 0") }
    val BellDot: ImageVector by lazy { line("bell-dot", "M19.4 14.9C20.2 16.4 21 17 21 17H3s3-2 3-9c0-3.3 2.7-6 6-6 .7 0 1.3 .1 1.9 .3", "M10.3 21a1.94 1.94 0 0 0 3.4 0", "M15 8a3 3 0 1 0 6 0a3 3 0 1 0-6 0") }
    val Bold: ImageVector by lazy { line("bold", "M6 12h9a4 4 0 0 1 0 8H7a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1h7a4 4 0 0 1 0 8") }
    val Book: ImageVector by lazy { line("book", "M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H19a1 1 0 0 1 1 1v18a1 1 0 0 1-1 1H6.5a1 1 0 0 1 0-5H20") }
    val BookOpen: ImageVector by lazy { line("book-open", "M12 7v14", "M3 18a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h5a4 4 0 0 1 4 4 4 4 0 0 1 4-4h5a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1h-6a3 3 0 0 0-3 3 3 3 0 0 0-3-3z") }
    val BookOpenText: ImageVector by lazy { line("book-open-text", "M12 7v14", "M16 12h2", "M16 8h2", "M3 18a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h5a4 4 0 0 1 4 4 4 4 0 0 1 4-4h5a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1h-6a3 3 0 0 0-3 3 3 3 0 0 0-3-3z", "M6 12h2", "M6 8h2") }
    val BookText: ImageVector by lazy { line("book-text", "M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H19a1 1 0 0 1 1 1v18a1 1 0 0 1-1 1H6.5a1 1 0 0 1 0-5H20", "M8 11h8", "M8 7h6") }
    val Bot: ImageVector by lazy { line("bot", "M12 8V4H8", "M6 8h12a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-12a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2z", "M2 14h2", "M20 14h2", "M15 13v2", "M9 13v2") }
    val Box: ImageVector by lazy { line("box", "M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z", "m3.3 7 8.7 5 8.7-5", "M12 22V12") }
    val Brackets: ImageVector by lazy { line("brackets", "M16 3h3v18h-3", "M8 21H5V3h3") }
    val Brain: ImageVector by lazy { line("brain", "M12 5a3 3 0 1 0-5.997 .125 4 4 0 0 0-2.526 5.77 4 4 0 0 0 .556 6.588A4 4 0 1 0 12 18Z", "M12 5a3 3 0 1 1 5.997 .125 4 4 0 0 1 2.526 5.77 4 4 0 0 1-.556 6.588A4 4 0 1 1 12 18Z", "M15 13a4.5 4.5 0 0 1-3-4 4.5 4.5 0 0 1-3 4", "M17.599 6.5a3 3 0 0 0 .399-1.375", "M6.003 5.125A3 3 0 0 0 6.401 6.5", "M3.477 10.896a4 4 0 0 1 .585-.396", "M19.938 10.5a4 4 0 0 1 .585 .396", "M6 18a4 4 0 0 1-1.967-.516", "M19.967 17.484A4 4 0 0 1 18 18") }
    val Brush: ImageVector by lazy { line("brush", "m9.06 11.9 8.07-8.06a2.85 2.85 0 1 1 4.03 4.03l-8.06 8.08", "M7.07 14.94c-1.66 0-3 1.35-3 3.02 0 1.33-2.5 1.52-2 2.02 1.08 1.1 2.49 2.02 4 2.02 2.2 0 4-1.8 4-4.04a3.01 3.01 0 0 0-3-3.02z") }
    val Building2: ImageVector by lazy { line("building-2", "M6 22V4a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v18Z", "M6 12H4a2 2 0 0 0-2 2v6a2 2 0 0 0 2 2h2", "M18 9h2a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-2", "M10 6h4", "M10 10h4", "M10 14h4", "M10 18h4") }
    val CalendarDays: ImageVector by lazy { line("calendar-days", "M8 2v4", "M16 2v4", "M5 4h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-14a2 2 0 0 1-2-2v-14a2 2 0 0 1 2-2z", "M3 10h18", "M8 14h.01", "M12 14h.01", "M16 14h.01", "M8 18h.01", "M12 18h.01", "M16 18h.01") }
    val CalendarPlus: ImageVector by lazy { line("calendar-plus", "M8 2v4", "M16 2v4", "M21 13V6a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h8", "M3 10h18", "M16 19h6", "M19 16v6") }
    val CalendarRange: ImageVector by lazy { line("calendar-range", "M5 4h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-14a2 2 0 0 1-2-2v-14a2 2 0 0 1 2-2z", "M16 2v4", "M3 10h18", "M8 2v4", "M17 14h-6", "M13 18H7", "M7 14h.01", "M17 18h.01") }
    val CalendarX: ImageVector by lazy { line("calendar-x", "M8 2v4", "M16 2v4", "M5 4h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-14a2 2 0 0 1-2-2v-14a2 2 0 0 1 2-2z", "M3 10h18", "m14 14-4 4", "m10 14 4 4") }
    val Camera: ImageVector by lazy { line("camera", "M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3l-2.5-3z", "M9 13a3 3 0 1 0 6 0a3 3 0 1 0-6 0") }
    val Car: ImageVector by lazy { line("car", "M19 17h2c.6 0 1-.4 1-1v-3c0-.9-.7-1.7-1.5-1.9C18.7 10.6 16 10 16 10s-1.3-1.4-2.2-2.3c-.5-.4-1.1-.7-1.8-.7H5c-.6 0-1.1.4-1.4.9l-1.4 2.9A3.7 3.7 0 0 0 2 12v4c0 .6.4 1 1 1h2", "M5 17a2 2 0 1 0 4 0a2 2 0 1 0-4 0", "M9 17h6", "M15 17a2 2 0 1 0 4 0a2 2 0 1 0-4 0") }
    val ChartColumn: ImageVector by lazy { line("chart-column", "M3 3v16a2 2 0 0 0 2 2h16", "M18 17V9", "M13 17V5", "M8 17v-3") }
    val ChartNoAxesColumn: ImageVector by lazy { line("chart-no-axes-column", "M18 20L18 10", "M12 20L12 4", "M6 20L6 14") }
    val Check: ImageVector by lazy { line("check", "M20 6 9 17l-5-5") }
    val ChevronDown: ImageVector by lazy { line("chevron-down", "m6 9 6 6 6-6") }
    val ChevronLeft: ImageVector by lazy { line("chevron-left", "m15 18-6-6 6-6") }
    val ChevronRight: ImageVector by lazy { line("chevron-right", "m9 18 6-6-6-6") }
    val ChevronUp: ImageVector by lazy { line("chevron-up", "m18 15-6-6-6 6") }
    val Circle: ImageVector by lazy { line("circle", "M2 12a10 10 0 1 0 20 0a10 10 0 1 0-20 0") }
    val CircleAlert: ImageVector by lazy { line("circle-alert", "M2 12a10 10 0 1 0 20 0a10 10 0 1 0-20 0", "M12 8L12 12", "M12 16L12.01 16") }
    val CircleCheck: ImageVector by lazy { line("circle-check", "M2 12a10 10 0 1 0 20 0a10 10 0 1 0-20 0", "m9 12 2 2 4-4") }
    val CircleDashed: ImageVector by lazy { line("circle-dashed", "M10.1 2.182a10 10 0 0 1 3.8 0", "M13.9 21.818a10 10 0 0 1-3.8 0", "M17.609 3.721a10 10 0 0 1 2.69 2.7", "M2.182 13.9a10 10 0 0 1 0-3.8", "M20.279 17.609a10 10 0 0 1-2.7 2.69", "M21.818 10.1a10 10 0 0 1 0 3.8", "M3.721 6.391a10 10 0 0 1 2.7-2.69", "M6.391 20.279a10 10 0 0 1-2.69-2.7") }
    val CircleDot: ImageVector by lazy { line("circle-dot", "M2 12a10 10 0 1 0 20 0a10 10 0 1 0-20 0", "M11 12a1 1 0 1 0 2 0a1 1 0 1 0-2 0") }
    val CircleHelp: ImageVector by lazy { line("circle-help", "M2 12a10 10 0 1 0 20 0a10 10 0 1 0-20 0", "M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3", "M12 17h.01") }
    val CirclePlus: ImageVector by lazy { line("circle-plus", "M2 12a10 10 0 1 0 20 0a10 10 0 1 0-20 0", "M8 12h8", "M12 8v8") }
    val CircleX: ImageVector by lazy { line("circle-x", "M2 12a10 10 0 1 0 20 0a10 10 0 1 0-20 0", "m15 9-6 6", "m9 9 6 6") }
    val Clipboard: ImageVector by lazy { line("clipboard", "M9 2h6a1 1 0 0 1 1 1v2a1 1 0 0 1-1 1h-6a1 1 0 0 1-1-1v-2a1 1 0 0 1 1-1z", "M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2") }
    val ClipboardCheck: ImageVector by lazy { line("clipboard-check", "M9 2h6a1 1 0 0 1 1 1v2a1 1 0 0 1-1 1h-6a1 1 0 0 1-1-1v-2a1 1 0 0 1 1-1z", "M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2", "m9 14 2 2 4-4") }
    val ClipboardPaste: ImageVector by lazy { line("clipboard-paste", "M15 2H9a1 1 0 0 0-1 1v2c0 .6 .4 1 1 1h6c.6 0 1-.4 1-1V3c0-.6-.4-1-1-1Z", "M8 4H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2M16 4h2a2 2 0 0 1 2 2v2M11 14h10", "m17 10 4 4-4 4") }
    val Clock: ImageVector by lazy { line("clock", "M2 12a10 10 0 1 0 20 0a10 10 0 1 0-20 0", "M12 6L12 12L16 14") }
    val Cloud: ImageVector by lazy { line("cloud", "M17.5 19H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9Z") }
    val Code: ImageVector by lazy { line("code", "M16 18L22 12L16 6", "M8 6L2 12L8 18") }
    val Columns3: ImageVector by lazy { line("columns-3", "M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-14a2 2 0 0 1-2-2v-14a2 2 0 0 1 2-2z", "M9 3v18", "M15 3v18") }
    val Contact: ImageVector by lazy { line("contact", "M16 2v2", "M7 22v-2a2 2 0 0 1 2-2h6a2 2 0 0 1 2 2v2", "M8 2v2", "M9 11a3 3 0 1 0 6 0a3 3 0 1 0-6 0", "M5 4h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-14a2 2 0 0 1-2-2v-14a2 2 0 0 1 2-2z") }
    val Contrast: ImageVector by lazy { line("contrast", "M2 12a10 10 0 1 0 20 0a10 10 0 1 0-20 0", "M12 18a6 6 0 0 0 0-12v12z") }
    val Copy: ImageVector by lazy { line("copy", "M10 8h10a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-10a2 2 0 0 1-2-2v-10a2 2 0 0 1 2-2z", "M4 16c-1.1 0-2-.9-2-2V4c0-1.1 .9-2 2-2h10c1.1 0 2 .9 2 2") }
    val CornerDownLeft: ImageVector by lazy { line("corner-down-left", "M9 10L4 15L9 20", "M20 4v7a4 4 0 0 1-4 4H4") }
    val CornerDownRight: ImageVector by lazy { line("corner-down-right", "M15 10L20 15L15 20", "M4 4v7a4 4 0 0 0 4 4h12") }
    val Cpu: ImageVector by lazy { line("cpu", "M6 4h12a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-12a2 2 0 0 1-2-2v-12a2 2 0 0 1 2-2z", "M10 9h4a1 1 0 0 1 1 1v4a1 1 0 0 1-1 1h-4a1 1 0 0 1-1-1v-4a1 1 0 0 1 1-1z", "M15 2v2", "M15 20v2", "M2 15h2", "M2 9h2", "M20 15h2", "M20 9h2", "M9 2v2", "M9 20v2") }
    val CreditCard: ImageVector by lazy { line("credit-card", "M4 5h16a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2z", "M2 10L22 10") }
    val Crop: ImageVector by lazy { line("crop", "M6 2v14a2 2 0 0 0 2 2h14", "M18 22V8a2 2 0 0 0-2-2H2") }
    val Crown: ImageVector by lazy { line("crown", "M11.562 3.266a.5 .5 0 0 1 .876 0L15.39 8.87a1 1 0 0 0 1.516 .294L21.183 5.5a.5 .5 0 0 1 .798 .519l-2.834 10.246a1 1 0 0 1-.956 .734H5.81a1 1 0 0 1-.957-.734L2.02 6.02a.5 .5 0 0 1 .798-.519l4.276 3.664a1 1 0 0 0 1.516-.294z", "M5 21h14") }
    val Database: ImageVector by lazy { line("database", "M3 5a9 3 0 1 0 18 0a9 3 0 1 0-18 0", "M3 5V19A9 3 0 0 0 21 19V5", "M3 12A9 3 0 0 0 21 12") }
    val Disc: ImageVector by lazy { line("disc", "M2 12a10 10 0 1 0 20 0a10 10 0 1 0-20 0", "M10 12a2 2 0 1 0 4 0a2 2 0 1 0-4 0") }
    val DollarSign: ImageVector by lazy { line("dollar-sign", "M12 2L12 22", "M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6") }
    val Download: ImageVector by lazy { line("download", "M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4", "M7 10L12 15L17 10", "M12 15L12 3") }
    val Droplet: ImageVector by lazy { line("droplet", "M12 22a7 7 0 0 0 7-7c0-2-1-3.9-3-5.5s-3.5-4-4-6.5c-.5 2.5-2 4.9-4 6.5C6 11.1 5 13 5 15a7 7 0 0 0 7 7z") }
    val Dumbbell: ImageVector by lazy { line("dumbbell", "M14.4 14.4 9.6 9.6", "M18.657 21.485a2 2 0 1 1-2.829-2.828l-1.767 1.768a2 2 0 1 1-2.829-2.829l6.364-6.364a2 2 0 1 1 2.829 2.829l-1.768 1.767a2 2 0 1 1 2.828 2.829z", "m21.5 21.5-1.4-1.4", "M3.9 3.9 2.5 2.5", "M6.404 12.768a2 2 0 1 1-2.829-2.829l1.768-1.767a2 2 0 1 1-2.828-2.829l2.828-2.828a2 2 0 1 1 2.829 2.828l1.767-1.768a2 2 0 1 1 2.829 2.829z") }
    val Earth: ImageVector by lazy { line("earth", "M21.54 15H17a2 2 0 0 0-2 2v4.54", "M7 3.34V5a3 3 0 0 0 3 3a2 2 0 0 1 2 2c0 1.1.9 2 2 2a2 2 0 0 0 2-2c0-1.1.9-2 2-2h3.17", "M11 21.95V18a2 2 0 0 0-2-2a2 2 0 0 1-2-2v-1a2 2 0 0 0-2-2H2.05", "M2 12a10 10 0 1 0 20 0a10 10 0 1 0-20 0") }
    val Ellipsis: ImageVector by lazy { line("ellipsis", "M11 12a1 1 0 1 0 2 0a1 1 0 1 0-2 0", "M18 12a1 1 0 1 0 2 0a1 1 0 1 0-2 0", "M4 12a1 1 0 1 0 2 0a1 1 0 1 0-2 0") }
    val Eraser: ImageVector by lazy { line("eraser", "m7 21-4.3-4.3c-1-1-1-2.5 0-3.4l9.6-9.6c1-1 2.5-1 3.4 0l5.6 5.6c1 1 1 2.5 0 3.4L13 21", "M22 21H7", "m5 11 9 9") }
    val ExternalLink: ImageVector by lazy { line("external-link", "M15 3h6v6", "M10 14 21 3", "M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6") }
    val Eye: ImageVector by lazy { line("eye", "M2.062 12.348a1 1 0 0 1 0-.696 10.75 10.75 0 0 1 19.876 0 1 1 0 0 1 0 .696 10.75 10.75 0 0 1-19.876 0", "M9 12a3 3 0 1 0 6 0a3 3 0 1 0-6 0") }
    val EyeOff: ImageVector by lazy { line("eye-off", "M10.733 5.076a10.744 10.744 0 0 1 11.205 6.575 1 1 0 0 1 0 .696 10.747 10.747 0 0 1-1.444 2.49", "M14.084 14.158a3 3 0 0 1-4.242-4.242", "M17.479 17.499a10.75 10.75 0 0 1-15.417-5.151 1 1 0 0 1 0-.696 10.75 10.75 0 0 1 4.446-5.143", "m2 2 20 20") }
    val Feather: ImageVector by lazy { line("feather", "M12.67 19a2 2 0 0 0 1.416-.588l6.154-6.172a6 6 0 0 0-8.49-8.49L5.586 9.914A2 2 0 0 0 5 11.328V18a1 1 0 0 0 1 1z", "M16 8 2 22", "M17.5 15H9") }
    val File: ImageVector by lazy { line("file", "M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z", "M14 2v4a2 2 0 0 0 2 2h4") }
    val FileClock: ImageVector by lazy { line("file-clock", "M16 22h2a2 2 0 0 0 2-2V7l-5-5H6a2 2 0 0 0-2 2v3", "M14 2v4a2 2 0 0 0 2 2h4", "M2 16a6 6 0 1 0 12 0a6 6 0 1 0-12 0", "M9.5 17.5 8 16.25V14") }
    val FilePen: ImageVector by lazy { line("file-pen", "M12.5 22H18a2 2 0 0 0 2-2V7l-5-5H6a2 2 0 0 0-2 2v9.5", "M14 2v4a2 2 0 0 0 2 2h4", "M13.378 15.626a1 1 0 1 0-3.004-3.004l-5.01 5.012a2 2 0 0 0-.506 .854l-.837 2.87a.5 .5 0 0 0 .62 .62l2.87-.837a2 2 0 0 0 .854-.506z") }
    val FilePlus: ImageVector by lazy { line("file-plus", "M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z", "M14 2v4a2 2 0 0 0 2 2h4", "M9 15h6", "M12 18v-6") }
    val FileText: ImageVector by lazy { line("file-text", "M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z", "M14 2v4a2 2 0 0 0 2 2h4", "M10 9H8", "M16 13H8", "M16 17H8") }
    val Flag: ImageVector by lazy { line("flag", "M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1z", "M4 22L4 15") }
    val Flame: ImageVector by lazy { line("flame", "M8.5 14.5A2.5 2.5 0 0 0 11 12c0-1.38-.5-2-1-3-1.072-2.143-.224-4.054 2-6 .5 2.5 2 4.9 4 6.5 2 1.6 3 3.5 3 5.5a7 7 0 1 1-14 0c0-1.153 .433-2.294 1-3a2.5 2.5 0 0 0 2.5 2.5z") }
    val FlipHorizontal: ImageVector by lazy { line("flip-horizontal", "M8 3H5a2 2 0 0 0-2 2v14c0 1.1 .9 2 2 2h3", "M16 3h3a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-3", "M12 20v2", "M12 14v2", "M12 8v2", "M12 2v2") }
    val Folder: ImageVector by lazy { line("folder", "M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z") }
    val FolderInput: ImageVector by lazy { line("folder-input", "M2 9V5a2 2 0 0 1 2-2h3.9a2 2 0 0 1 1.69 .9l.81 1.2a2 2 0 0 0 1.67 .9H20a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2v-1", "M2 13h10", "m9 16 3-3-3-3") }
    val FolderPlus: ImageVector by lazy { line("folder-plus", "M12 10v6", "M9 13h6", "M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z") }
    val FolderTree: ImageVector by lazy { line("folder-tree", "M20 10a1 1 0 0 0 1-1V6a1 1 0 0 0-1-1h-2.5a1 1 0 0 1-.8-.4l-.9-1.2A1 1 0 0 0 15 3h-2a1 1 0 0 0-1 1v5a1 1 0 0 0 1 1Z", "M20 21a1 1 0 0 0 1-1v-3a1 1 0 0 0-1-1h-2.9a1 1 0 0 1-.88-.55l-.42-.85a1 1 0 0 0-.92-.6H13a1 1 0 0 0-1 1v5a1 1 0 0 0 1 1Z", "M3 5a2 2 0 0 0 2 2h3", "M3 3v13a2 2 0 0 0 2 2h3") }
    val Forward: ImageVector by lazy { line("forward", "M15 17L20 12L15 7", "M4 18v-2a4 4 0 0 1 4-4h12") }
    val Funnel: ImageVector by lazy { line("funnel", "M22 3L2 3L10 12.46L10 19L14 21L14 12.46L22 3z") }
    val Gift: ImageVector by lazy { line("gift", "M4 8h16a1 1 0 0 1 1 1v2a1 1 0 0 1-1 1h-16a1 1 0 0 1-1-1v-2a1 1 0 0 1 1-1z", "M12 8v13", "M19 12v7a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2v-7", "M7.5 8a2.5 2.5 0 0 1 0-5A4.8 8 0 0 1 12 8a4.8 8 0 0 1 4.5-5 2.5 2.5 0 0 1 0 5") }
    val GitBranch: ImageVector by lazy { line("git-branch", "M6 3L6 15", "M15 6a3 3 0 1 0 6 0a3 3 0 1 0-6 0", "M3 18a3 3 0 1 0 6 0a3 3 0 1 0-6 0", "M18 9a9 9 0 0 1-9 9") }
    val GitMerge: ImageVector by lazy { line("git-merge", "M15 18a3 3 0 1 0 6 0a3 3 0 1 0-6 0", "M3 6a3 3 0 1 0 6 0a3 3 0 1 0-6 0", "M6 21V9a9 9 0 0 0 9 9") }
    val Globe: ImageVector by lazy { line("globe", "M2 12a10 10 0 1 0 20 0a10 10 0 1 0-20 0", "M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20", "M2 12h20") }
    val GraduationCap: ImageVector by lazy { line("graduation-cap", "M21.42 10.922a1 1 0 0 0-.019-1.838L12.83 5.18a2 2 0 0 0-1.66 0L2.6 9.08a1 1 0 0 0 0 1.832l8.57 3.908a2 2 0 0 0 1.66 0z", "M22 10v6", "M6 12.5V16a6 3 0 0 0 12 0v-3.5") }
    val Grid2x2: ImageVector by lazy { line("grid-2x2", "M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-14a2 2 0 0 1-2-2v-14a2 2 0 0 1 2-2z", "M3 12h18", "M12 3v18") }
    val Grid3x3: ImageVector by lazy { line("grid-3x3", "M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-14a2 2 0 0 1-2-2v-14a2 2 0 0 1 2-2z", "M3 9h18", "M3 15h18", "M9 3v18", "M15 3v18") }
    val GripVertical: ImageVector by lazy { line("grip-vertical", "M8 12a1 1 0 1 0 2 0a1 1 0 1 0-2 0", "M8 5a1 1 0 1 0 2 0a1 1 0 1 0-2 0", "M8 19a1 1 0 1 0 2 0a1 1 0 1 0-2 0", "M14 12a1 1 0 1 0 2 0a1 1 0 1 0-2 0", "M14 5a1 1 0 1 0 2 0a1 1 0 1 0-2 0", "M14 19a1 1 0 1 0 2 0a1 1 0 1 0-2 0") }
    val Hand: ImageVector by lazy { line("hand", "M18 11V6a2 2 0 0 0-2-2a2 2 0 0 0-2 2", "M14 10V4a2 2 0 0 0-2-2a2 2 0 0 0-2 2v2", "M10 10.5V6a2 2 0 0 0-2-2a2 2 0 0 0-2 2v8", "M18 8a2 2 0 1 1 4 0v6a8 8 0 0 1-8 8h-2c-2.8 0-4.5-.86-5.99-2.34l-3.6-3.6a2 2 0 0 1 2.83-2.82L7 15") }
    val HardDrive: ImageVector by lazy { line("hard-drive", "M22 12L2 12", "M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z", "M6 16L6.01 16", "M10 16L10.01 16") }
    val Hash: ImageVector by lazy { line("hash", "M4 9L20 9", "M4 15L20 15", "M10 3L8 21", "M16 3L14 21") }
    val Heading: ImageVector by lazy { line("heading", "M6 12h12", "M6 20V4", "M18 20V4") }
    val Heart: ImageVector by lazy { line("heart", "M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z") }
    val Highlighter: ImageVector by lazy { line("highlighter", "m9 11-6 6v3h9l3-3", "m22 12-4.6 4.6a2 2 0 0 1-2.8 0l-5.2-5.2a2 2 0 0 1 0-2.8L14 4") }
    val Hourglass: ImageVector by lazy { line("hourglass", "M5 22h14", "M5 2h14", "M17 22v-4.172a2 2 0 0 0-.586-1.414L12 12l-4.414 4.414A2 2 0 0 0 7 17.828V22", "M7 2v4.172a2 2 0 0 0 .586 1.414L12 12l4.414-4.414A2 2 0 0 0 17 6.172V2") }
    val House: ImageVector by lazy { line("house", "M15 21v-8a1 1 0 0 0-1-1h-4a1 1 0 0 0-1 1v8", "M3 10a2 2 0 0 1 .709-1.528l7-5.999a2 2 0 0 1 2.582 0l7 5.999A2 2 0 0 1 21 10v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z") }
    val IdCard: ImageVector by lazy { line("id-card", "M16 10h2", "M16 14h2", "M6.17 15a3 3 0 0 1 5.66 0", "M7 11a2 2 0 1 0 4 0a2 2 0 1 0-4 0", "M4 5h16a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-16a2 2 0 0 1-2-2v-10a2 2 0 0 1 2-2z") }
    val Image: ImageVector by lazy { line("image", "M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-14a2 2 0 0 1-2-2v-14a2 2 0 0 1 2-2z", "M7 9a2 2 0 1 0 4 0a2 2 0 1 0-4 0", "m21 15-3.086-3.086a2 2 0 0 0-2.828 0L6 21") }
    val Images: ImageVector by lazy { line("images", "M18 22H4a2 2 0 0 1-2-2V6", "m22 13-1.296-1.296a2.41 2.41 0 0 0-3.408 0L11 18", "M10 8a2 2 0 1 0 4 0a2 2 0 1 0-4 0", "M8 2h12a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-12a2 2 0 0 1-2-2v-12a2 2 0 0 1 2-2z") }
    val Inbox: ImageVector by lazy { line("inbox", "M22 12L16 12L14 15L10 15L8 12L2 12", "M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z") }
    val IndentDecrease: ImageVector by lazy { line("indent-decrease", "M21 12H11", "M21 18H11", "M21 6H11", "m7 8-4 4 4 4") }
    val IndentIncrease: ImageVector by lazy { line("indent-increase", "M21 12H11", "M21 18H11", "M21 6H11", "m3 8 4 4-4 4") }
    val Info: ImageVector by lazy { line("info", "M2 12a10 10 0 1 0 20 0a10 10 0 1 0-20 0", "M12 16v-4", "M12 8h.01") }
    val Italic: ImageVector by lazy { line("italic", "M19 4L10 4", "M14 20L5 20", "M15 4L9 20") }
    val Kanban: ImageVector by lazy { line("kanban", "M6 5v11", "M12 5v6", "M18 5v14") }
    val Key: ImageVector by lazy { line("key", "m15.5 7.5 2.3 2.3a1 1 0 0 0 1.4 0l2.1-2.1a1 1 0 0 0 0-1.4L19 4", "m21 2-9.6 9.6", "M2 15.5a5.5 5.5 0 1 0 11 0a5.5 5.5 0 1 0-11 0") }
    val KeyRound: ImageVector by lazy { glyph("key-round", stroke = listOf("M2.586 17.414A2 2 0 0 0 2 18.828V21a1 1 0 0 0 1 1h3a1 1 0 0 0 1-1v-1a1 1 0 0 1 1-1h1a1 1 0 0 0 1-1v-1a1 1 0 0 1 1-1h.172a2 2 0 0 0 1.414-.586l.814-.814a6.5 6.5 0 1 0-4-4z"), fill = listOf("M16 7.5a0.5 0.5 0 1 0 1 0a0.5 0.5 0 1 0-1 0")) }
    val Keyboard: ImageVector by lazy { line("keyboard", "M10 8h.01", "M12 12h.01", "M14 8h.01", "M16 12h.01", "M18 8h.01", "M6 8h.01", "M7 16h10", "M8 12h.01", "M4 4h16a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-16a2 2 0 0 1-2-2v-12a2 2 0 0 1 2-2z") }
    val Languages: ImageVector by lazy { line("languages", "m5 8 6 6", "m4 14 6-6 2-3", "M2 5h12", "M7 2h1", "m22 22-5-10-5 10", "M14 18h6") }
    val Lasso: ImageVector by lazy { line("lasso", "M7 22a5 5 0 0 1-2-4", "M3.3 14A6.8 6.8 0 0 1 2 10c0-4.4 4.5-8 10-8s10 3.6 10 8-4.5 8-10 8a12 12 0 0 1-5-1", "M5 18a2 2 0 1 0 0-4 2 2 0 0 0 0 4z") }
    val Layers: ImageVector by lazy { line("layers", "m12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83Z", "m22 17.65-9.17 4.16a2 2 0 0 1-1.66 0L2 17.65", "m22 12.65-9.17 4.16a2 2 0 0 1-1.66 0L2 12.65") }
    val LayoutDashboard: ImageVector by lazy { line("layout-dashboard", "M4 3h5a1 1 0 0 1 1 1v7a1 1 0 0 1-1 1h-5a1 1 0 0 1-1-1v-7a1 1 0 0 1 1-1z", "M15 3h5a1 1 0 0 1 1 1v3a1 1 0 0 1-1 1h-5a1 1 0 0 1-1-1v-3a1 1 0 0 1 1-1z", "M15 12h5a1 1 0 0 1 1 1v7a1 1 0 0 1-1 1h-5a1 1 0 0 1-1-1v-7a1 1 0 0 1 1-1z", "M4 16h5a1 1 0 0 1 1 1v3a1 1 0 0 1-1 1h-5a1 1 0 0 1-1-1v-3a1 1 0 0 1 1-1z") }
    val LayoutGrid: ImageVector by lazy { line("layout-grid", "M4 3h5a1 1 0 0 1 1 1v5a1 1 0 0 1-1 1h-5a1 1 0 0 1-1-1v-5a1 1 0 0 1 1-1z", "M15 3h5a1 1 0 0 1 1 1v5a1 1 0 0 1-1 1h-5a1 1 0 0 1-1-1v-5a1 1 0 0 1 1-1z", "M15 14h5a1 1 0 0 1 1 1v5a1 1 0 0 1-1 1h-5a1 1 0 0 1-1-1v-5a1 1 0 0 1 1-1z", "M4 14h5a1 1 0 0 1 1 1v5a1 1 0 0 1-1 1h-5a1 1 0 0 1-1-1v-5a1 1 0 0 1 1-1z") }
    val LayoutTemplate: ImageVector by lazy { line("layout-template", "M4 3h16a1 1 0 0 1 1 1v5a1 1 0 0 1-1 1h-16a1 1 0 0 1-1-1v-5a1 1 0 0 1 1-1z", "M4 14h7a1 1 0 0 1 1 1v5a1 1 0 0 1-1 1h-7a1 1 0 0 1-1-1v-5a1 1 0 0 1 1-1z", "M17 14h3a1 1 0 0 1 1 1v5a1 1 0 0 1-1 1h-3a1 1 0 0 1-1-1v-5a1 1 0 0 1 1-1z") }
    val Lightbulb: ImageVector by lazy { line("lightbulb", "M15 14c.2-1 .7-1.7 1.5-2.5 1-.9 1.5-2.2 1.5-3.5A6 6 0 0 0 6 8c0 1 .2 2.2 1.5 3.5 .7 .7 1.3 1.5 1.5 2.5", "M9 18h6", "M10 22h4") }
    val Link: ImageVector by lazy { line("link", "M10 13a5 5 0 0 0 7.54 .54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71", "M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71") }
    val List: ImageVector by lazy { line("list", "M3 12h.01", "M3 18h.01", "M3 6h.01", "M8 12h13", "M8 18h13", "M8 6h13") }
    val ListChecks: ImageVector by lazy { line("list-checks", "m3 17 2 2 4-4", "m3 7 2 2 4-4", "M13 6h8", "M13 12h8", "M13 18h8") }
    val ListFilter: ImageVector by lazy { line("list-filter", "M3 6h18", "M7 12h10", "M10 18h4") }
    val ListTodo: ImageVector by lazy { line("list-todo", "M4 5h4a1 1 0 0 1 1 1v4a1 1 0 0 1-1 1h-4a1 1 0 0 1-1-1v-4a1 1 0 0 1 1-1z", "m3 17 2 2 4-4", "M13 6h8", "M13 12h8", "M13 18h8") }
    val ListTree: ImageVector by lazy { line("list-tree", "M21 12h-8", "M21 6H8", "M21 18h-8", "M3 6v4c0 1.1 .9 2 2 2h3", "M3 10v6c0 1.1 .9 2 2 2h3") }
    val LoaderCircle: ImageVector by lazy { line("loader-circle", "M21 12a9 9 0 1 1-6.219-8.56") }
    val Lock: ImageVector by lazy { line("lock", "M5 11h14a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2h-14a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2z", "M7 11V7a5 5 0 0 1 10 0v4") }
    val LockOpen: ImageVector by lazy { line("lock-open", "M5 11h14a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2h-14a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2z", "M7 11V7a5 5 0 0 1 9.9-1") }
    val LogOut: ImageVector by lazy { line("log-out", "M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4", "M16 17L21 12L16 7", "M21 12L9 12") }
    val Mail: ImageVector by lazy { line("mail", "M4 4h16a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-16a2 2 0 0 1-2-2v-12a2 2 0 0 1 2-2z", "m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7") }
    val MailOpen: ImageVector by lazy { line("mail-open", "M21.2 8.4c.5 .38 .8 .97 .8 1.6v10a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V10a2 2 0 0 1 .8-1.6l8-6a2 2 0 0 1 2.4 0l8 6Z", "m22 10-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 10") }
    val MailX: ImageVector by lazy { line("mail-x", "M22 13V6a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2v12c0 1.1 .9 2 2 2h9", "m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7", "m17 17 4 4", "m21 17-4 4") }
    val Map: ImageVector by lazy { line("map", "M14.106 5.553a2 2 0 0 0 1.788 0l3.659-1.83A1 1 0 0 1 21 4.619v12.764a1 1 0 0 1-.553 .894l-4.553 2.277a2 2 0 0 1-1.788 0l-4.212-2.106a2 2 0 0 0-1.788 0l-3.659 1.83A1 1 0 0 1 3 19.381V6.618a1 1 0 0 1 .553-.894l4.553-2.277a2 2 0 0 1 1.788 0z", "M15 5.764v15", "M9 3.236v15") }
    val MapPin: ImageVector by lazy { line("map-pin", "M20 10c0 4.993-5.539 10.193-7.399 11.799a1 1 0 0 1-1.202 0C9.539 20.193 4 14.993 4 10a8 8 0 0 1 16 0", "M15 10a3 3 0 1 1-6 0a3 3 0 1 1 6 0") }
    val Maximize: ImageVector by lazy { line("maximize", "M8 3H5a2 2 0 0 0-2 2v3", "M21 8V5a2 2 0 0 0-2-2h-3", "M3 16v3a2 2 0 0 0 2 2h3", "M16 21h3a2 2 0 0 0 2-2v-3") }
    val Menu: ImageVector by lazy { line("menu", "M4 12L20 12", "M4 6L20 6", "M4 18L20 18") }
    val MessageCircle: ImageVector by lazy { line("message-circle", "M7.9 20A9 9 0 1 0 4 16.1L2 22Z") }
    val MessageSquare: ImageVector by lazy { line("message-square", "M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z") }
    val MessageSquarePlus: ImageVector by lazy { line("message-square-plus", "M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z", "M12 7v6", "M9 10h6") }
    val MessageSquareText: ImageVector by lazy { line("message-square-text", "M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z", "M13 8H7", "M17 12H7") }
    val Mic: ImageVector by lazy { line("mic", "M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z", "M19 10v2a7 7 0 0 1-14 0v-2", "M12 19L12 22") }
    val Microscope: ImageVector by lazy { line("microscope", "M6 18h8", "M3 22h18", "M14 22a7 7 0 1 0 0-14h-1", "M9 14h2", "M9 12a2 2 0 0 1-2-2V6h6v4a2 2 0 0 1-2 2Z", "M12 6V3a1 1 0 0 0-1-1H9a1 1 0 0 0-1 1v3") }
    val Milestone: ImageVector by lazy { line("milestone", "M12 13v8", "M12 3v3", "M4 6a1 1 0 0 0-1 1v5a1 1 0 0 0 1 1h13a2 2 0 0 0 1.152-.365l3.424-2.317a1 1 0 0 0 0-1.635l-3.424-2.318A2 2 0 0 0 17 6z") }
    val Minimize: ImageVector by lazy { line("minimize", "M8 3v3a2 2 0 0 1-2 2H3", "M21 8h-3a2 2 0 0 1-2-2V3", "M3 16h3a2 2 0 0 1 2 2v3", "M16 21v-3a2 2 0 0 1 2-2h3") }
    val Minimize2: ImageVector by lazy { line("minimize-2", "M4 14L10 14L10 20", "M20 10L14 10L14 4", "M14 10L21 3", "M3 21L10 14") }
    val Minus: ImageVector by lazy { line("minus", "M5 12h14") }
    val Monitor: ImageVector by lazy { line("monitor", "M4 3h16a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-16a2 2 0 0 1-2-2v-10a2 2 0 0 1 2-2z", "M8 21L16 21", "M12 17L12 21") }
    val Music: ImageVector by lazy { line("music", "M9 18V5l12-2v13", "M3 18a3 3 0 1 0 6 0a3 3 0 1 0-6 0", "M15 16a3 3 0 1 0 6 0a3 3 0 1 0-6 0") }
    val OctagonAlert: ImageVector by lazy { line("octagon-alert", "M12 16h.01", "M12 8v4", "M15.312 2a2 2 0 0 1 1.414 .586l4.688 4.688A2 2 0 0 1 22 8.688v6.624a2 2 0 0 1-.586 1.414l-4.688 4.688a2 2 0 0 1-1.414 .586H8.688a2 2 0 0 1-1.414-.586l-4.688-4.688A2 2 0 0 1 2 15.312V8.688a2 2 0 0 1 .586-1.414l4.688-4.688A2 2 0 0 1 8.688 2z") }
    val Palette: ImageVector by lazy { glyph("palette", stroke = listOf("M12 2C6.5 2 2 6.5 2 12s4.5 10 10 10c.926 0 1.648-.746 1.648-1.688 0-.437-.18-.835-.437-1.125-.29-.289-.438-.652-.438-1.125a1.64 1.64 0 0 1 1.668-1.668h1.996c3.051 0 5.555-2.503 5.555-5.554C21.965 6.012 17.461 2 12 2z"), fill = listOf("M13 6.5a0.5 0.5 0 1 0 1 0a0.5 0.5 0 1 0-1 0", "M17 10.5a0.5 0.5 0 1 0 1 0a0.5 0.5 0 1 0-1 0", "M8 7.5a0.5 0.5 0 1 0 1 0a0.5 0.5 0 1 0-1 0", "M6 12.5a0.5 0.5 0 1 0 1 0a0.5 0.5 0 1 0-1 0")) }
    val PanelBottom: ImageVector by lazy { line("panel-bottom", "M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-14a2 2 0 0 1-2-2v-14a2 2 0 0 1 2-2z", "M3 15h18") }
    val PanelLeft: ImageVector by lazy { line("panel-left", "M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-14a2 2 0 0 1-2-2v-14a2 2 0 0 1 2-2z", "M9 3v18") }
    val PanelRight: ImageVector by lazy { line("panel-right", "M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-14a2 2 0 0 1-2-2v-14a2 2 0 0 1 2-2z", "M15 3v18") }
    val Paperclip: ImageVector by lazy { line("paperclip", "m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l8.57-8.57A4 4 0 1 1 18 8.84l-8.59 8.57a2 2 0 0 1-2.83-2.83l8.49-8.48") }
    val Pause: ImageVector by lazy { line("pause", "M15 4h2a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1h-2a1 1 0 0 1-1-1v-14a1 1 0 0 1 1-1z", "M7 4h2a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1h-2a1 1 0 0 1-1-1v-14a1 1 0 0 1 1-1z") }
    val PawPrint: ImageVector by lazy { line("paw-print", "M9 4a2 2 0 1 0 4 0a2 2 0 1 0-4 0", "M16 8a2 2 0 1 0 4 0a2 2 0 1 0-4 0", "M18 16a2 2 0 1 0 4 0a2 2 0 1 0-4 0", "M9 10a5 5 0 0 1 5 5v3.5a3.5 3.5 0 0 1-6.84 1.045Q6.52 17.48 4.46 16.84A3.5 3.5 0 0 1 5.5 10Z") }
    val PenTool: ImageVector by lazy { line("pen-tool", "M15.707 21.293a1 1 0 0 1-1.414 0l-1.586-1.586a1 1 0 0 1 0-1.414l5.586-5.586a1 1 0 0 1 1.414 0l1.586 1.586a1 1 0 0 1 0 1.414z", "m18 13-1.375-6.874a1 1 0 0 0-.746-.776L3.235 2.028a1 1 0 0 0-1.207 1.207L5.35 15.879a1 1 0 0 0 .776 .746L13 18", "m2.3 2.3 7.286 7.286", "M9 11a2 2 0 1 0 4 0a2 2 0 1 0-4 0") }
    val PencilLine: ImageVector by lazy { line("pencil-line", "M12 20h9", "M16.376 3.622a1 1 0 0 1 3.002 3.002L7.368 18.635a2 2 0 0 1-.855 .506l-2.872 .838a.5 .5 0 0 1-.62-.62l.838-2.872a2 2 0 0 1 .506-.854z", "m15 5 3 3") }
    val Pentagon: ImageVector by lazy { line("pentagon", "M10.83 2.38a2 2 0 0 1 2.34 0l8 5.74a2 2 0 0 1 .73 2.25l-3.04 9.26a2 2 0 0 1-1.9 1.37H7.04a2 2 0 0 1-1.9-1.37L2.1 10.37a2 2 0 0 1 .73-2.25z") }
    val Phone: ImageVector by lazy { line("phone", "M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72 12.84 12.84 0 0 0 .7 2.81 2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45 12.84 12.84 0 0 0 2.81 .7A2 2 0 0 1 22 16.92z") }
    val PictureInPicture2: ImageVector by lazy { line("picture-in-picture-2", "M21 9V6a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2v10c0 1.1 .9 2 2 2h4", "M14 13h6a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2h-6a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2z") }
    val Pin: ImageVector by lazy { line("pin", "M12 17v5", "M9 10.76a2 2 0 0 1-1.11 1.79l-1.78 .9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V7a1 1 0 0 1 1-1 2 2 0 0 0 0-4H8a2 2 0 0 0 0 4 1 1 0 0 1 1 1z") }
    val Pipette: ImageVector by lazy { line("pipette", "m2 22 1-1h3l9-9", "M3 21v-3l9-9", "m15 6 3.4-3.4a2.1 2.1 0 1 1 3 3L18 9l.4 .4a2.1 2.1 0 1 1-3 3l-3.8-3.8a2.1 2.1 0 1 1 3-3l.4 .4Z") }
    val Plane: ImageVector by lazy { line("plane", "M17.8 19.2 16 11l3.5-3.5C21 6 21.5 4 21 3c-1-.5-3 0-4.5 1.5L13 8 4.8 6.2c-.5-.1-.9 .1-1.1 .5l-.3 .5c-.2 .5-.1 1 .3 1.3L9 12l-2 3H4l-1 1 3 2 2 3 1-1v-3l3-2 3.5 5.3c.3 .4 .8 .5 1.3 .3l.5-.2c.4-.3 .6-.7 .5-1.2z") }
    val Play: ImageVector by lazy { line("play", "M6 3L20 12L6 21L6 3z") }
    val Plug: ImageVector by lazy { line("plug", "M12 22v-5", "M9 8V2", "M15 8V2", "M18 8v5a4 4 0 0 1-4 4h-4a4 4 0 0 1-4-4V8Z") }
    val Plus: ImageVector by lazy { line("plus", "M5 12h14", "M12 5v14") }
    val Printer: ImageVector by lazy { line("printer", "M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2", "M6 9V3a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v6", "M7 14h10a1 1 0 0 1 1 1v6a1 1 0 0 1-1 1h-10a1 1 0 0 1-1-1v-6a1 1 0 0 1 1-1z") }
    val Quote: ImageVector by lazy { line("quote", "M16 3a2 2 0 0 0-2 2v6a2 2 0 0 0 2 2 1 1 0 0 1 1 1v1a2 2 0 0 1-2 2 1 1 0 0 0-1 1v2a1 1 0 0 0 1 1 6 6 0 0 0 6-6V5a2 2 0 0 0-2-2z", "M5 3a2 2 0 0 0-2 2v6a2 2 0 0 0 2 2 1 1 0 0 1 1 1v1a2 2 0 0 1-2 2 1 1 0 0 0-1 1v2a1 1 0 0 0 1 1 6 6 0 0 0 6-6V5a2 2 0 0 0-2-2z") }
    val RectangleHorizontal: ImageVector by lazy { line("rectangle-horizontal", "M4 6h16a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-16a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2z") }
    val RectangleVertical: ImageVector by lazy { line("rectangle-vertical", "M8 2h8a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2h-8a2 2 0 0 1-2-2v-16a2 2 0 0 1 2-2z") }
    val Redo2: ImageVector by lazy { line("redo-2", "m15 14 5-5-5-5", "M20 9H9.5A5.5 5.5 0 0 0 4 14.5A5.5 5.5 0 0 0 9.5 20H13") }
    val RefreshCw: ImageVector by lazy { line("refresh-cw", "M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8", "M21 3v5h-5", "M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16", "M8 16H3v5") }
    val RemoveFormatting: ImageVector by lazy { line("remove-formatting", "M4 7V4h16v3", "M5 20h6", "M13 4 8 20", "m15 15 5 5", "m20 15-5 5") }
    val Repeat: ImageVector by lazy { line("repeat", "m17 2 4 4-4 4", "M3 11v-1a4 4 0 0 1 4-4h14", "m7 22-4-4 4-4", "M21 13v1a4 4 0 0 1-4 4H3") }
    val Replace: ImageVector by lazy { line("replace", "M14 4a2 2 0 0 1 2-2", "M16 10a2 2 0 0 1-2-2", "M20 2a2 2 0 0 1 2 2", "M22 8a2 2 0 0 1-2 2", "m3 7 3 3 3-3", "M6 10V5a3 3 0 0 1 3-3h1", "M4 14h4a2 2 0 0 1 2 2v4a2 2 0 0 1-2 2h-4a2 2 0 0 1-2-2v-4a2 2 0 0 1 2-2z") }
    val Reply: ImageVector by lazy { line("reply", "M9 17L4 12L9 7", "M20 18v-2a4 4 0 0 0-4-4H4") }
    val ReplyAll: ImageVector by lazy { line("reply-all", "M7 17L2 12L7 7", "M12 17L7 12L12 7", "M22 18v-2a4 4 0 0 0-4-4H7") }
    val RotateCcw: ImageVector by lazy { line("rotate-ccw", "M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8", "M3 3v5h5") }
    val RotateCw: ImageVector by lazy { line("rotate-cw", "M21 12a9 9 0 1 1-9-9c2.52 0 4.93 1 6.74 2.74L21 8", "M21 3v5h-5") }
    val Rows2: ImageVector by lazy { line("rows-2", "M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-14a2 2 0 0 1-2-2v-14a2 2 0 0 1 2-2z", "M3 12h18") }
    val Save: ImageVector by lazy { line("save", "M15.2 3a2 2 0 0 1 1.4 .6l3.8 3.8a2 2 0 0 1 .6 1.4V19a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z", "M17 21v-7a1 1 0 0 0-1-1H8a1 1 0 0 0-1 1v7", "M7 3v4a1 1 0 0 0 1 1h7") }
    val Scan: ImageVector by lazy { line("scan", "M3 7V5a2 2 0 0 1 2-2h2", "M17 3h2a2 2 0 0 1 2 2v2", "M21 17v2a2 2 0 0 1-2 2h-2", "M7 21H5a2 2 0 0 1-2-2v-2") }
    val Scissors: ImageVector by lazy { line("scissors", "M3 6a3 3 0 1 0 6 0a3 3 0 1 0-6 0", "M8.12 8.12 12 12", "M20 4 8.12 15.88", "M3 18a3 3 0 1 0 6 0a3 3 0 1 0-6 0", "M14.8 14.8 20 20") }
    val Search: ImageVector by lazy { line("search", "M3 11a8 8 0 1 0 16 0a8 8 0 1 0-16 0", "m21 21-4.3-4.3") }
    val Send: ImageVector by lazy { line("send", "M14.536 21.686a.5 .5 0 0 0 .937-.024l6.5-19a.496 .496 0 0 0-.635-.635l-19 6.5a.5 .5 0 0 0-.024 .937l7.93 3.18a2 2 0 0 1 1.112 1.11z", "m21.854 2.147-10.94 10.939") }
    val Server: ImageVector by lazy { line("server", "M4 2h16a2 2 0 0 1 2 2v4a2 2 0 0 1-2 2h-16a2 2 0 0 1-2-2v-4a2 2 0 0 1 2-2z", "M4 14h16a2 2 0 0 1 2 2v4a2 2 0 0 1-2 2h-16a2 2 0 0 1-2-2v-4a2 2 0 0 1 2-2z", "M6 6L6.01 6", "M6 18L6.01 18") }
    val Settings: ImageVector by lazy { line("settings", "M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43 .25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73 .73l-.22 .38a2 2 0 0 0 .73 2.73l.15 .1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15 .09a2 2 0 0 0-.73 2.73l.22 .38a2 2 0 0 0 2.73 .73l.15-.08a2 2 0 0 1 2 0l.43 .25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15 .08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15 .08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z", "M9 12a3 3 0 1 0 6 0a3 3 0 1 0-6 0") }
    val Shapes: ImageVector by lazy { line("shapes", "M8.3 10a.7 .7 0 0 1-.626-1.079L11.4 3a.7 .7 0 0 1 1.198-.043L16.3 8.9a.7 .7 0 0 1-.572 1.1Z", "M4 14h5a1 1 0 0 1 1 1v5a1 1 0 0 1-1 1h-5a1 1 0 0 1-1-1v-5a1 1 0 0 1 1-1z", "M14 17.5a3.5 3.5 0 1 0 7 0a3.5 3.5 0 1 0-7 0") }
    val Share: ImageVector by lazy { line("share", "M4 12v8a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-8", "M16 6L12 2L8 6", "M12 2L12 15") }
    val Share2: ImageVector by lazy { line("share-2", "M15 5a3 3 0 1 0 6 0a3 3 0 1 0-6 0", "M3 12a3 3 0 1 0 6 0a3 3 0 1 0-6 0", "M15 19a3 3 0 1 0 6 0a3 3 0 1 0-6 0", "M8.59 13.51L15.42 17.49", "M15.41 6.51L8.59 10.49") }
    val ShieldAlert: ImageVector by lazy { line("shield-alert", "M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z", "M12 8v4", "M12 16h.01") }
    val ShieldCheck: ImageVector by lazy { line("shield-check", "M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z", "m9 12 2 2 4-4") }
    val ShoppingCart: ImageVector by lazy { line("shopping-cart", "M7 21a1 1 0 1 0 2 0a1 1 0 1 0-2 0", "M18 21a1 1 0 1 0 2 0a1 1 0 1 0-2 0", "M2.05 2.05h2l2.66 12.42a2 2 0 0 0 2 1.58h9.78a2 2 0 0 0 1.95-1.57l1.65-7.43H5.12") }
    val Signature: ImageVector by lazy { line("signature", "m21 17-2.156-1.868A.5 .5 0 0 0 18 15.5v.5a1 1 0 0 1-1 1h-2a1 1 0 0 1-1-1c0-2.545-3.991-3.97-8.5-4a1 1 0 0 0 0 5c4.153 0 4.745-11.295 5.708-13.5a2.5 2.5 0 1 1 3.31 3.284", "M3 21h18") }
    val SkipForward: ImageVector by lazy { line("skip-forward", "M5 4L15 12L5 20L5 4z", "M19 5L19 19") }
    val Slash: ImageVector by lazy { line("slash", "M22 2 2 22") }
    val SlidersHorizontal: ImageVector by lazy { line("sliders-horizontal", "M21 4L14 4", "M10 4L3 4", "M21 12L12 12", "M8 12L3 12", "M21 20L16 20", "M12 20L3 20", "M14 2L14 6", "M8 10L8 14", "M16 18L16 22") }
    val SlidersVertical: ImageVector by lazy { line("sliders-vertical", "M4 21L4 14", "M4 10L4 3", "M12 21L12 12", "M12 8L12 3", "M20 21L20 16", "M20 12L20 3", "M2 14L6 14", "M10 8L14 8", "M18 16L22 16") }
    val Smartphone: ImageVector by lazy { line("smartphone", "M7 2h10a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2h-10a2 2 0 0 1-2-2v-16a2 2 0 0 1 2-2z", "M12 18h.01") }
    val Smile: ImageVector by lazy { line("smile", "M2 12a10 10 0 1 0 20 0a10 10 0 1 0-20 0", "M8 14s1.5 2 4 2 4-2 4-2", "M9 9L9.01 9", "M15 9L15.01 9") }
    val Sparkles: ImageVector by lazy { line("sparkles", "M9.937 15.5A2 2 0 0 0 8.5 14.063l-6.135-1.582a.5 .5 0 0 1 0-.962L8.5 9.936A2 2 0 0 0 9.937 8.5l1.582-6.135a.5 .5 0 0 1 .963 0L14.063 8.5A2 2 0 0 0 15.5 9.937l6.135 1.581a.5 .5 0 0 1 0 .964L15.5 14.063a2 2 0 0 0-1.437 1.437l-1.582 6.135a.5 .5 0 0 1-.963 0z", "M20 3v4", "M22 5h-4", "M4 17v2", "M5 18H3") }
    val SpellCheck: ImageVector by lazy { line("spell-check", "m6 16 6-12 6 12", "M8 12h8", "m16 20 2 2 4-4") }
    val Split: ImageVector by lazy { line("split", "M16 3h5v5", "M8 3H3v5", "M12 22v-8.3a4 4 0 0 0-1.172-2.872L3 3", "m15 9 6-6") }
    val Square: ImageVector by lazy { line("square", "M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-14a2 2 0 0 1-2-2v-14a2 2 0 0 1 2-2z") }
    val SquareCheckBig: ImageVector by lazy { line("square-check-big", "M21 10.5V19a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h12.5", "m9 11 3 3L22 4") }
    val SquareDashed: ImageVector by lazy { line("square-dashed", "M5 3a2 2 0 0 0-2 2", "M19 3a2 2 0 0 1 2 2", "M21 19a2 2 0 0 1-2 2", "M5 21a2 2 0 0 1-2-2", "M9 3h1", "M9 21h1", "M14 3h1", "M14 21h1", "M3 9v1", "M21 9v1", "M3 14v1", "M21 14v1") }
    val SquareMenu: ImageVector by lazy { line("square-menu", "M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-14a2 2 0 0 1-2-2v-14a2 2 0 0 1 2-2z", "M7 8h10", "M7 12h10", "M7 16h10") }
    val SquarePen: ImageVector by lazy { line("square-pen", "M12 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7", "M18.375 2.625a1 1 0 0 1 3 3l-9.013 9.014a2 2 0 0 1-.853 .505l-2.873 .84a.5 .5 0 0 1-.62-.62l.84-2.873a2 2 0 0 1 .506-.852z") }
    val SquarePlay: ImageVector by lazy { line("square-play", "M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-14a2 2 0 0 1-2-2v-14a2 2 0 0 1 2-2z", "m9 8 6 4-6 4Z") }
    val SquarePlus: ImageVector by lazy { line("square-plus", "M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-14a2 2 0 0 1-2-2v-14a2 2 0 0 1 2-2z", "M8 12h8", "M12 8v8") }
    val SquareSquare: ImageVector by lazy { line("square-square", "M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-14a2 2 0 0 1-2-2v-14a2 2 0 0 1 2-2z", "M9 8h6a1 1 0 0 1 1 1v6a1 1 0 0 1-1 1h-6a1 1 0 0 1-1-1v-6a1 1 0 0 1 1-1z") }
    val Squircle: ImageVector by lazy { line("squircle", "M12 3c7.2 0 9 1.8 9 9s-1.8 9-9 9-9-1.8-9-9 1.8-9 9-9") }
    val Star: ImageVector by lazy { line("star", "M11.525 2.295a.53 .53 0 0 1 .95 0l2.31 4.679a2.123 2.123 0 0 0 1.595 1.16l5.166 .756a.53 .53 0 0 1 .294 .904l-3.736 3.638a2.123 2.123 0 0 0-.611 1.878l.882 5.14a.53 .53 0 0 1-.771 .56l-4.618-2.428a2.122 2.122 0 0 0-1.973 0L6.396 21.01a.53 .53 0 0 1-.77-.56l.881-5.139a2.122 2.122 0 0 0-.611-1.879L2.16 9.795a.53 .53 0 0 1 .294-.906l5.165-.755a2.122 2.122 0 0 0 1.597-1.16z") }
    val Sun: ImageVector by lazy { line("sun", "M8 12a4 4 0 1 0 8 0a4 4 0 1 0-8 0", "M12 2v2", "M12 20v2", "m4.93 4.93 1.41 1.41", "m17.66 17.66 1.41 1.41", "M2 12h2", "M20 12h2", "m6.34 17.66-1.41 1.41", "m19.07 4.93-1.41 1.41") }
    val Sunrise: ImageVector by lazy { line("sunrise", "M12 2v8", "m4.93 10.93 1.41 1.41", "M2 18h2", "M20 18h2", "m19.07 10.93-1.41 1.41", "M22 22H2", "m8 6 4-4 4 4", "M16 18a4 4 0 0 0-8 0") }
    val Syringe: ImageVector by lazy { line("syringe", "m18 2 4 4", "m17 7 3-3", "M19 9 8.7 19.3c-1 1-2.5 1-3.4 0l-.6-.6c-1-1-1-2.5 0-3.4L15 5", "m9 11 4 4", "m5 19-3 3", "m14 4 6 6") }
    val Table2: ImageVector by lazy { line("table-2", "M9 3H5a2 2 0 0 0-2 2v4m6-6h10a2 2 0 0 1 2 2v4M9 3v18m0 0h10a2 2 0 0 0 2-2V9M9 21H5a2 2 0 0 1-2-2V9m0 0h18") }
    val Tag: ImageVector by lazy { glyph("tag", stroke = listOf("M12.586 2.586A2 2 0 0 0 11.172 2H4a2 2 0 0 0-2 2v7.172a2 2 0 0 0 .586 1.414l8.704 8.704a2.426 2.426 0 0 0 3.42 0l6.58-6.58a2.426 2.426 0 0 0 0-3.42z"), fill = listOf("M7 7.5a0.5 0.5 0 1 0 1 0a0.5 0.5 0 1 0-1 0")) }
    val Target: ImageVector by lazy { line("target", "M2 12a10 10 0 1 0 20 0a10 10 0 1 0-20 0", "M6 12a6 6 0 1 0 12 0a6 6 0 1 0-12 0", "M10 12a2 2 0 1 0 4 0a2 2 0 1 0-4 0") }
    val Terminal: ImageVector by lazy { line("terminal", "M4 17L10 11L4 5", "M12 19L20 19") }
    val Trash2: ImageVector by lazy { line("trash-2", "M3 6h18", "M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6", "M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2", "M10 11L10 17", "M14 11L14 17") }
    val TrendingUp: ImageVector by lazy { line("trending-up", "M22 7L13.5 15.5L8.5 10.5L2 17", "M16 7L22 7L22 13") }
    val TriangleAlert: ImageVector by lazy { line("triangle-alert", "m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3", "M12 9v4", "M12 17h.01") }
    val Type: ImageVector by lazy { line("type", "M4 7L4 4L20 4L20 7", "M9 20L15 20", "M12 4L12 20") }
    val Undo2: ImageVector by lazy { line("undo-2", "M9 14 4 9l5-5", "M4 9h10.5a5.5 5.5 0 0 1 5.5 5.5a5.5 5.5 0 0 1-5.5 5.5H11") }
    val Unlink: ImageVector by lazy { line("unlink", "m18.84 12.25 1.72-1.71h-.02a5.004 5.004 0 0 0-.12-7.07 5.006 5.006 0 0 0-6.95 0l-1.72 1.71", "m5.17 11.75-1.71 1.71a5.004 5.004 0 0 0 .12 7.07 5.006 5.006 0 0 0 6.95 0l1.71-1.71", "M8 2L8 5", "M2 8L5 8", "M16 19L16 22", "M19 16L22 16") }
    val Unplug: ImageVector by lazy { line("unplug", "m19 5 3-3", "m2 22 3-3", "M6.3 20.3a2.4 2.4 0 0 0 3.4 0L12 18l-6-6-2.3 2.3a2.4 2.4 0 0 0 0 3.4Z", "M7.5 13.5 10 11", "M10.5 16.5 13 14", "m12 6 6 6 2.3-2.3a2.4 2.4 0 0 0 0-3.4l-2.6-2.6a2.4 2.4 0 0 0-3.4 0Z") }
    val Upload: ImageVector by lazy { line("upload", "M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4", "M17 8L12 3L7 8", "M12 3L12 15") }
    val User: ImageVector by lazy { line("user", "M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2", "M8 7a4 4 0 1 0 8 0a4 4 0 1 0-8 0") }
    val UserPlus: ImageVector by lazy { line("user-plus", "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2", "M5 7a4 4 0 1 0 8 0a4 4 0 1 0-8 0", "M19 8L19 14", "M22 11L16 11") }
    val UserRound: ImageVector by lazy { line("user-round", "M7 8a5 5 0 1 0 10 0a5 5 0 1 0-10 0", "M20 21a8 8 0 0 0-16 0") }
    val Users: ImageVector by lazy { line("users", "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2", "M5 7a4 4 0 1 0 8 0a4 4 0 1 0-8 0", "M22 21v-2a4 4 0 0 0-3-3.87", "M16 3.13a4 4 0 0 1 0 7.75") }
    val Video: ImageVector by lazy { line("video", "m16 13 5.223 3.482a.5 .5 0 0 0 .777-.416V7.87a.5 .5 0 0 0-.752-.432L16 10.5", "M4 6h10a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-10a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2z") }
    val Volume1: ImageVector by lazy { line("volume-1", "M11 4.702a.705 .705 0 0 0-1.203-.498L6.413 7.587A1.4 1.4 0 0 1 5.416 8H3a1 1 0 0 0-1 1v6a1 1 0 0 0 1 1h2.416a1.4 1.4 0 0 1 .997 .413l3.383 3.384A.705 .705 0 0 0 11 19.298z", "M16 9a5 5 0 0 1 0 6") }
    val Volume2: ImageVector by lazy { line("volume-2", "M11 4.702a.705 .705 0 0 0-1.203-.498L6.413 7.587A1.4 1.4 0 0 1 5.416 8H3a1 1 0 0 0-1 1v6a1 1 0 0 0 1 1h2.416a1.4 1.4 0 0 1 .997 .413l3.383 3.384A.705 .705 0 0 0 11 19.298z", "M16 9a5 5 0 0 1 0 6", "M19.364 18.364a9 9 0 0 0 0-12.728") }
    val Wand: ImageVector by lazy { line("wand", "M15 4V2", "M15 16v-2", "M8 9h2", "M20 9h2", "M17.8 11.8 19 13", "M15 9h.01", "M17.8 6.2 19 5", "m3 21 9-9", "M12.2 6.2 11 5") }
    val Webhook: ImageVector by lazy { line("webhook", "M18 16.98h-5.99c-1.1 0-1.95 .94-2.48 1.9A4 4 0 0 1 2 17c.01-.7 .2-1.4 .57-2", "m6 17 3.13-5.78c.53-.97 .1-2.18-.5-3.1a4 4 0 1 1 6.89-4.06", "m12 6 3.13 5.73C15.66 12.7 16.9 13 18 13a4 4 0 0 1 0 8") }
    val WifiOff: ImageVector by lazy { line("wifi-off", "M12 20h.01", "M8.5 16.429a5 5 0 0 1 7 0", "M5 12.859a10 10 0 0 1 5.17-2.69", "M19 12.859a10 10 0 0 0-2.007-1.523", "M2 8.82a15 15 0 0 1 4.177-2.643", "M22 8.82a15 15 0 0 0-11.288-3.764", "m2 2 20 20") }
    val Wrench: ImageVector by lazy { line("wrench", "M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z") }
    val X: ImageVector by lazy { line("x", "M18 6 6 18", "m6 6 12 12") }
    val Zap: ImageVector by lazy { line("zap", "M4 14a1 1 0 0 1-.78-1.63l9.9-10.2a.5 .5 0 0 1 .86 .46l-1.92 6.02A1 1 0 0 0 13 10h7a1 1 0 0 1 .78 1.63l-9.9 10.2a.5 .5 0 0 1-.86-.46l1.92-6.02A1 1 0 0 0 11 14z") }
    val ZoomIn: ImageVector by lazy { line("zoom-in", "M3 11a8 8 0 1 0 16 0a8 8 0 1 0-16 0", "M21 21L16.65 16.65", "M11 8L11 14", "M8 11L14 11") }
    val ZoomOut: ImageVector by lazy { line("zoom-out", "M3 11a8 8 0 1 0 16 0a8 8 0 1 0-16 0", "M21 21L16.65 16.65", "M8 11L14 11") }

    // ── Custom (no Lucide equivalent) ───────────────────────────────

    val Briefcase: ImageVector by lazy { line("briefcase", "M5 7h14a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-14a2 2 0 0 1-2-2v-9a2 2 0 0 1 2-2z", "M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2", "M3 12h18") }
    val ClockRepeat: ImageVector by lazy { line("clock-repeat", "M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8", "M3 3v5h5", "M12 7v5l4 2") }
    val Diff: ImageVector by lazy { line("diff", "M12 3v18", "M5 12H2l5-5 5 5H9", "M19 12h3l-5 5-5-5h3") }
    val Dot: ImageVector by lazy { line("dot", "M8 12a4 4 0 1 0 8 0a4 4 0 1 0-8 0", filled = true) }
    val CircleHalf: ImageVector by lazy { line("circle-half", "M2 12a10 10 0 1 0 20 0a10 10 0 1 0-20 0", "M12 2v20") }
    val FilePdf: ImageVector by lazy { line("file-pdf", "M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z", "M14 2L14 8L20 8", "M9 15v-2h2a1.5 1.5 0 0 1 0 3H9z") }
    val Graph: ImageVector by lazy { line("graph", "M3.5 6a2.5 2.5 0 1 0 5 0a2.5 2.5 0 1 0-5 0", "M15.5 8a2.5 2.5 0 1 0 5 0a2.5 2.5 0 1 0-5 0", "M7.5 18a2.5 2.5 0 1 0 5 0a2.5 2.5 0 1 0-5 0", "M8.2 7L15.6 7.7", "M7 8.3L9.2 15.6", "M16.4 10L11.8 16.3") }
    val Incognito: ImageVector by lazy { line("incognito", "M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z", "M8 16L16 8", "M8 8L16 16") }
    val PlayFilled: ImageVector by lazy { line("play-filled", "M6 4L20 12L6 20L6 4z", filled = true) }
    val SquareFilled: ImageVector by lazy { line("square-filled", "M7 5h10a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-10a2 2 0 0 1-2-2v-10a2 2 0 0 1 2-2z", filled = true) }

    /** Filled star (favourite on). */
    val StarFilled: ImageVector by lazy { line("star-filled", "M11.525 2.295a.53.53 0 0 1 .95 0l2.31 4.679a2.123 2.123 0 0 0 1.595 1.16l5.166.756a.53.53 0 0 1 .294.904l-3.736 3.638a2.123 2.123 0 0 0-.611 1.878l.882 5.14a.53.53 0 0 1-.771.56l-4.618-2.428a2.122 2.122 0 0 0-1.973 0L6.396 21.01a.53.53 0 0 1-.77-.56l.881-5.139a2.122 2.122 0 0 0-.611-1.879L2.16 9.795a.53.53 0 0 1 .294-.906l5.165-.755a2.122 2.122 0 0 0 1.597-1.16z", filled = true) }

    /** Empty 24 dp slot: keeps an unpicked row's label in line with iconed rows. */
    val Blank: ImageVector by lazy { line("blank") }

    /** Lookout's cow (web theme/branding.js `_COW`), filled; spots, eye, ear and muzzle cut out. */
    val Cow: ImageVector by lazy {
        val ink = SolidColor(Color.Black)
        ImageVector.Builder(name = "cow", defaultWidth = 24.dp, defaultHeight = 24.dp, viewportWidth = 42f, viewportHeight = 42f).apply {
            addGroup(translationX = -13f, translationY = -8f)
            addPath(nodes("M20.5 35H23.5V44H20.5ZM25.5 37H28.5V44H25.5ZM35 37H38V44H35ZM40 34H43V44H40Z"), fill = ink)
            addGroup(scaleX = 0.8f, scaleY = 0.8f, translationX = 8.2f, translationY = 6.2f)
            addPath(nodes("M14 30Q8 32 9.5 39"), stroke = ink, strokeLineWidth = 2.2f, strokeLineCap = StrokeCap.Round)
            addPath(
                nodes(
                    "M21 23h16a8 8 0 0 1 8 8v2a8 8 0 0 1-8 8h-16a8 8 0 0 1-8-8v-2a8 8 0 0 1 8-8z" +
                        "M18.17 31.294A5 3.8 -15 1 0 27.83 28.706A5 3.8 -15 1 0 18.17 31.294z" +
                        "M31.5 27.5a3 2.2 0 1 0 6 0a3 2.2 0 1 0-6 0z" +
                        "M28.4 36a2.6 1.8 0 1 0 5.2 0a2.6 1.8 0 1 0-5.2 0z",
                ),
                fill = ink, pathFillType = PathFillType.EvenOdd,
            )
            val head = "M44.5 15h2a5.5 5.5 0 0 1 5.5 5.5v4a5.5 5.5 0 0 1-5.5 5.5h-2a5.5 5.5 0 0 1-5.5-5.5v-4a5.5 5.5 0 0 1 5.5-5.5z"
            addGroup(clipPathData = nodes(head))
            addPath(
                nodes(
                    head +
                        "M50 23.5h3a4 4 0 0 1 4 4v1a4 4 0 0 1-4 4h-3a4 4 0 0 1-4-4v-1a4 4 0 0 1 4-4z" +
                        "M43.7 21a1.3 1.3 0 1 0 2.6 0a1.3 1.3 0 1 0-2.6 0z" +
                        "M35.197 20.24A5.3 2.7 -25 1 0 44.803 15.76A5.3 2.7 -25 1 0 35.197 20.24z",
                ),
                fill = ink, pathFillType = PathFillType.EvenOdd,
            )
            clearGroup()
            addPath(
                nodes("M50 23.5h3a4 4 0 0 1 4 4v1a4 4 0 0 1-4 4h-3a4 4 0 0 1-4-4v-1a4 4 0 0 1 4-4z" + "M52.6 27a0.9 0.9 0 1 0 1.8 0a0.9 0.9 0 1 0-1.8 0z"),
                fill = ink, fillAlpha = 0.6f, pathFillType = PathFillType.EvenOdd,
            )
            addPath(nodes("M36.194 19.775A4.2 1.7 -25 1 0 43.806 16.225A4.2 1.7 -25 1 0 36.194 19.775z"), fill = ink)
            clearGroup()
            clearGroup()
        }.build()
    }

    // ── Concepts (web CONCEPT) ──────────────────────────────────────

    val Tasks: ImageVector get() = SquareCheckBig
    val Plan: ImageVector get() = Milestone
    val Automations: ImageVector get() = ClockRepeat
    val Notes: ImageVector get() = PencilLine
    val Library: ImageVector get() = BookOpenText
    val Workspace: ImageVector get() = HardDrive
    val Projects: ImageVector get() = Briefcase
    val Research: ImageVector get() = Microscope
    val Email: ImageVector get() = Mail
    val Gallery: ImageVector get() = Images
    val Memory: ImageVector get() = Brain
    val Entities: ImageVector get() = Contact
    val Skills: ImageVector get() = GraduationCap
    val Trust: ImageVector get() = ShieldCheck
    val Lookout: ImageVector get() = Cow
    val ModelSettings: ImageVector get() = Cpu
    val Vault: ImageVector get() = KeyRound
    val Calendar: ImageVector get() = CalendarDays
    val Documents: ImageVector get() = FileText
    val Trash: ImageVector get() = Trash2
    val Dashboard: ImageVector get() = LayoutDashboard
    val Today: ImageVector get() = LayoutDashboard
    val Chat: ImageVector get() = MessageSquare
    val Running: ImageVector get() = LoaderCircle
    val Done: ImageVector get() = Check
    val Failed: ImageVector get() = CircleX
    val Paused: ImageVector get() = Pause
    val Partial: ImageVector get() = CircleHalf
    val Queued: ImageVector get() = Hourglass
    val Stopped: ImageVector get() = Square
    val Skipped: ImageVector get() = SkipForward
    val Interrupted: ImageVector get() = Unplug
    val Retry: ImageVector get() = RotateCw
    val Approval: ImageVector get() = Hand
    /** Held for the user's approval. */
    val Waiting: ImageVector get() = Hand
    val NeedsYou: ImageVector get() = BellDot
    val Untrusted: ImageVector get() = ShieldAlert
    val Unread: ImageVector get() = Dot
    val Pinned: ImageVector get() = Pin
    val Favourite: ImageVector get() = Star
    val Draft: ImageVector get() = FilePen
    val Unconfirmed: ImageVector get() = CircleDashed
    val Attachment: ImageVector get() = Paperclip
    val Ai: ImageVector get() = Sparkles
    val Agent: ImageVector get() = Bot
    val Helper: ImageVector get() = Split
    val Lead: ImageVector get() = Crown
    val Goal: ImageVector get() = Target
    val Sync: ImageVector get() = ArrowRightLeft
    val Offline: ImageVector get() = WifiOff
    val Warning: ImageVector get() = TriangleAlert
    val Spam: ImageVector get() = OctagonAlert
    val History: ImageVector get() = FileClock
    val More: ImageVector get() = Ellipsis
    val Grip: ImageVector get() = GripVertical
    val Edit: ImageVector get() = SquarePen
    val MoveTo: ImageVector get() = FolderInput
    val Undo: ImageVector get() = Undo2
    val Restore: ImageVector get() = ArchiveRestore
    val Refresh: ImageVector get() = RefreshCw
    val Dock: ImageVector get() = PanelRight
    val Fullscreen: ImageVector get() = Maximize
    val Close: ImageVector get() = X
    val Cross: ImageVector get() = X
    val Filter: ImageVector get() = Funnel
    val Sort: ImageVector get() = ArrowDownWideNarrow
    val External: ImageVector get() = ExternalLink
    val OpenExternal: ImageVector get() = ExternalLink
    val Back: ImageVector get() = ArrowLeft
    val Tool: ImageVector get() = Wrench
    /** Stop generating. */
    val Stop: ImageVector get() = SquareFilled

    /** Icons by their Lucide name (the web registry's names, static/js/ui/widgets/icons.js). */
    private val BY_NAME: Map<String, () -> ImageVector> by lazy {
        mapOf(
        "align-left" to { AlignLeft },
        "align-right" to { AlignRight },
        "archive" to { Archive },
        "archive-restore" to { ArchiveRestore },
        "arrow-down" to { ArrowDown },
        "arrow-down-wide-narrow" to { ArrowDownWideNarrow },
        "arrow-left" to { ArrowLeft },
        "arrow-right" to { ArrowRight },
        "arrow-right-left" to { ArrowRightLeft },
        "arrow-up" to { ArrowUp },
        "arrow-up-down" to { ArrowUpDown },
        "at-sign" to { AtSign },
        "bell" to { Bell },
        "bell-dot" to { BellDot },
        "blank" to { Blank },
        "bold" to { Bold },
        "book" to { Book },
        "book-open" to { BookOpen },
        "book-open-text" to { BookOpenText },
        "book-text" to { BookText },
        "bot" to { Bot },
        "box" to { Box },
        "brackets" to { Brackets },
        "brain" to { Brain },
        "briefcase" to { Briefcase },
        "brush" to { Brush },
        "building-2" to { Building2 },
        "calendar-days" to { CalendarDays },
        "calendar-plus" to { CalendarPlus },
        "calendar-range" to { CalendarRange },
        "calendar-x" to { CalendarX },
        "camera" to { Camera },
        "car" to { Car },
        "chart-column" to { ChartColumn },
        "chart-no-axes-column" to { ChartNoAxesColumn },
        "check" to { Check },
        "chevron-down" to { ChevronDown },
        "chevron-left" to { ChevronLeft },
        "chevron-right" to { ChevronRight },
        "chevron-up" to { ChevronUp },
        "circle" to { Circle },
        "circle-alert" to { CircleAlert },
        "circle-check" to { CircleCheck },
        "circle-dashed" to { CircleDashed },
        "circle-dot" to { CircleDot },
        "circle-half" to { CircleHalf },
        "circle-help" to { CircleHelp },
        "circle-plus" to { CirclePlus },
        "circle-x" to { CircleX },
        "clipboard" to { Clipboard },
        "clipboard-check" to { ClipboardCheck },
        "clipboard-paste" to { ClipboardPaste },
        "clock" to { Clock },
        "clock-repeat" to { ClockRepeat },
        "cloud" to { Cloud },
        "code" to { Code },
        "columns-3" to { Columns3 },
        "compass" to { Compass },
        "contact" to { Contact },
        "contrast" to { Contrast },
        "copy" to { Copy },
        "corner-down-left" to { CornerDownLeft },
        "corner-down-right" to { CornerDownRight },
        "cpu" to { Cpu },
        "credit-card" to { CreditCard },
        "crop" to { Crop },
        "crown" to { Crown },
        "database" to { Database },
        "diff" to { Diff },
        "disc" to { Disc },
        "dollar-sign" to { DollarSign },
        "dot" to { Dot },
        "download" to { Download },
        "droplet" to { Droplet },
        "dumbbell" to { Dumbbell },
        "earth" to { Earth },
        "ellipsis" to { Ellipsis },
        "eraser" to { Eraser },
        "external-link" to { ExternalLink },
        "eye" to { Eye },
        "eye-off" to { EyeOff },
        "feather" to { Feather },
        "file" to { File },
        "file-clock" to { FileClock },
        "file-pdf" to { FilePdf },
        "file-pen" to { FilePen },
        "file-plus" to { FilePlus },
        "file-text" to { FileText },
        "flag" to { Flag },
        "flame" to { Flame },
        "flip-horizontal" to { FlipHorizontal },
        "folder" to { Folder },
        "folder-input" to { FolderInput },
        "folder-plus" to { FolderPlus },
        "folder-tree" to { FolderTree },
        "forward" to { Forward },
        "funnel" to { Funnel },
        "gift" to { Gift },
        "git-branch" to { GitBranch },
        "git-merge" to { GitMerge },
        "globe" to { Globe },
        "graduation-cap" to { GraduationCap },
        "graph" to { Graph },
        "grid-2x2" to { Grid2x2 },
        "grid-3x3" to { Grid3x3 },
        "grip-vertical" to { GripVertical },
        "hand" to { Hand },
        "hard-drive" to { HardDrive },
        "hash" to { Hash },
        "heading" to { Heading },
        "heart" to { Heart },
        "highlighter" to { Highlighter },
        "hourglass" to { Hourglass },
        "house" to { House },
        "id-card" to { IdCard },
        "image" to { Image },
        "images" to { Images },
        "inbox" to { Inbox },
        "incognito" to { Incognito },
        "indent-decrease" to { IndentDecrease },
        "indent-increase" to { IndentIncrease },
        "info" to { Info },
        "italic" to { Italic },
        "kanban" to { Kanban },
        "key" to { Key },
        "keyboard" to { Keyboard },
        "languages" to { Languages },
        "lasso" to { Lasso },
        "layers" to { Layers },
        "layout-dashboard" to { LayoutDashboard },
        "layout-grid" to { LayoutGrid },
        "layout-template" to { LayoutTemplate },
        "lightbulb" to { Lightbulb },
        "link" to { Link },
        "list" to { List },
        "list-checks" to { ListChecks },
        "list-filter" to { ListFilter },
        "list-todo" to { ListTodo },
        "list-tree" to { ListTree },
        "loader-circle" to { LoaderCircle },
        "lock" to { Lock },
        "lock-open" to { LockOpen },
        "log-out" to { LogOut },
        "mail" to { Mail },
        "mail-open" to { MailOpen },
        "mail-x" to { MailX },
        "map" to { Map },
        "map-pin" to { MapPin },
        "maximize" to { Maximize },
        "menu" to { Menu },
        "message-circle" to { MessageCircle },
        "message-square" to { MessageSquare },
        "message-square-plus" to { MessageSquarePlus },
        "message-square-text" to { MessageSquareText },
        "mic" to { Mic },
        "microscope" to { Microscope },
        "milestone" to { Milestone },
        "minimize" to { Minimize },
        "minimize-2" to { Minimize2 },
        "minus" to { Minus },
        "monitor" to { Monitor },
        "music" to { Music },
        "octagon-alert" to { OctagonAlert },
        "panel-bottom" to { PanelBottom },
        "panel-left" to { PanelLeft },
        "panel-right" to { PanelRight },
        "paperclip" to { Paperclip },
        "pause" to { Pause },
        "paw-print" to { PawPrint },
        "pen" to { Pen },
        "pen-tool" to { PenTool },
        "pencil-line" to { PencilLine },
        "pentagon" to { Pentagon },
        "phone" to { Phone },
        "picture-in-picture-2" to { PictureInPicture2 },
        "pin" to { Pin },
        "pipette" to { Pipette },
        "plane" to { Plane },
        "play" to { Play },
        "play-filled" to { PlayFilled },
        "plug" to { Plug },
        "plus" to { Plus },
        "printer" to { Printer },
        "quote" to { Quote },
        "rectangle-horizontal" to { RectangleHorizontal },
        "rectangle-vertical" to { RectangleVertical },
        "redo-2" to { Redo2 },
        "refresh-cw" to { RefreshCw },
        "remove-formatting" to { RemoveFormatting },
        "repeat" to { Repeat },
        "replace" to { Replace },
        "reply" to { Reply },
        "reply-all" to { ReplyAll },
        "rotate-ccw" to { RotateCcw },
        "rotate-cw" to { RotateCw },
        "rows-2" to { Rows2 },
        "save" to { Save },
        "scan" to { Scan },
        "scissors" to { Scissors },
        "search" to { Search },
        "send" to { Send },
        "server" to { Server },
        "settings" to { Settings },
        "shapes" to { Shapes },
        "share" to { Share },
        "share-2" to { Share2 },
        "shield-alert" to { ShieldAlert },
        "shield-check" to { ShieldCheck },
        "shopping-cart" to { ShoppingCart },
        "signature" to { Signature },
        "skip-forward" to { SkipForward },
        "slash" to { Slash },
        "sliders-horizontal" to { SlidersHorizontal },
        "sliders-vertical" to { SlidersVertical },
        "smartphone" to { Smartphone },
        "smile" to { Smile },
        "sparkles" to { Sparkles },
        "spell-check" to { SpellCheck },
        "split" to { Split },
        "square" to { Square },
        "square-check-big" to { SquareCheckBig },
        "square-dashed" to { SquareDashed },
        "square-filled" to { SquareFilled },
        "square-menu" to { SquareMenu },
        "square-pen" to { SquarePen },
        "square-play" to { SquarePlay },
        "square-plus" to { SquarePlus },
        "square-square" to { SquareSquare },
        "squircle" to { Squircle },
        "star" to { Star },
        "star-filled" to { StarFilled },
        "sun" to { Sun },
        "sunrise" to { Sunrise },
        "syringe" to { Syringe },
        "table-2" to { Table2 },
        "target" to { Target },
        "terminal" to { Terminal },
        "trash-2" to { Trash2 },
        "trending-up" to { TrendingUp },
        "triangle-alert" to { TriangleAlert },
        "type" to { Type },
        "undo-2" to { Undo2 },
        "unlink" to { Unlink },
        "unplug" to { Unplug },
        "upload" to { Upload },
        "user" to { User },
        "user-plus" to { UserPlus },
        "user-round" to { UserRound },
        "users" to { Users },
        "video" to { Video },
        "volume-1" to { Volume1 },
        "volume-2" to { Volume2 },
        "wand" to { Wand },
        "webhook" to { Webhook },
        "wifi-off" to { WifiOff },
        "wrench" to { Wrench },
        "x" to { X },
        "zap" to { Zap },
        "zoom-in" to { ZoomIn },
        "zoom-out" to { ZoomOut },
        )
    }

    /** The icon called [name] in the web registry; null when the app has none by that name. */
    fun byName(name: String?): ImageVector? = name?.trim()?.lowercase()?.let { BY_NAME[it]?.invoke() }

    /** Lucide names the app can draw. */
    val names: Set<String> get() = BY_NAME.keys
}
