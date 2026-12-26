package dev.outis.app.feature.widgets

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.decode
import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.compose.runtime.Composable
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.glance.GlanceId
import androidx.glance.GlanceModifier
import androidx.glance.GlanceTheme
import androidx.glance.Image
import androidx.glance.ImageProvider
import androidx.glance.action.Action
import androidx.glance.action.clickable
import androidx.glance.appwidget.GlanceAppWidget
import androidx.glance.appwidget.GlanceAppWidgetReceiver
import androidx.glance.appwidget.action.actionStartActivity
import androidx.glance.appwidget.cornerRadius
import androidx.glance.appwidget.provideContent
import androidx.glance.background
import androidx.glance.layout.Alignment
import androidx.glance.layout.Column
import androidx.glance.layout.Row
import androidx.glance.layout.Spacer
import androidx.glance.layout.fillMaxSize
import androidx.glance.layout.fillMaxWidth
import androidx.glance.layout.height
import androidx.glance.layout.padding
import androidx.glance.layout.size
import androidx.glance.layout.width
import androidx.glance.text.FontWeight
import androidx.glance.text.Text
import androidx.glance.text.TextStyle
import androidx.glance.ColorFilter
import dev.outis.app.MainActivity
import dev.outis.app.OutisApp
import dev.outis.app.R
import dev.outis.app.core.data.cache.CacheKeys
import dev.outis.app.core.platform.DeepLink
import dev.outis.app.core.platform.DeepLinks

private fun openApp(context: Context, link: DeepLink): Action =
    actionStartActivity(
        Intent(Intent.ACTION_VIEW, Uri.parse(DeepLinks.build(link)), context, MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP),
    )

private fun capture(context: Context, mode: String): Action =
    actionStartActivity(
        Intent(Intent.ACTION_VIEW, Uri.parse("${QuickCaptureActivity.SCHEME}://$mode"), context, QuickCaptureActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
    )

private suspend fun digest(context: Context): TodayDigest? {
    val c = (context.applicationContext as? OutisApp)?.container ?: return null
    return TodayDigest.decode(attempt { c.cache.get(CacheKeys.WIDGETS, "today") }.getOrNull())
}

@Composable
private fun Icon(res: Int, action: Action) {
    Image(
        provider = ImageProvider(res),
        contentDescription = null,
        colorFilter = ColorFilter.tint(GlanceTheme.colors.onSurface),
        modifier = GlanceModifier.size(28.dp).padding(2.dp).clickable(action),
    )
}

/** Quick ask: a composer-looking bar (text), plus voice and camera buttons; all open QuickCaptureActivity. */
class QuickAskWidget : GlanceAppWidget() {
    override suspend fun provideGlance(context: Context, id: GlanceId) {
        provideContent {
            GlanceTheme {
                Row(
                    GlanceModifier.fillMaxSize().background(GlanceTheme.colors.surface).cornerRadius(24.dp).padding(horizontal = 12.dp, vertical = 6.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        "Ask Outis",
                        style = TextStyle(color = GlanceTheme.colors.onSurfaceVariant, fontSize = 15.sp),
                        modifier = GlanceModifier.defaultWeight().clickable(capture(context, QuickCaptureActivity.MODE_CHAT)),
                    )
                    Icon(R.drawable.ic_sc_mic, capture(context, QuickCaptureActivity.MODE_VOICE))
                    Spacer(GlanceModifier.width(8.dp))
                    Icon(R.drawable.ic_sc_camera, capture(context, QuickCaptureActivity.MODE_CAMERA))
                }
            }
        }
    }
}

/**
 * Today, laid out like TickTick's Today widget: the title with the Needs-you count, the next events,
 * then today's open tasks with their time on the right; from the cached digest.
 */
class TodayWidget : GlanceAppWidget() {
    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val d = digest(context)
        provideContent {
            GlanceTheme {
                Column(
                    GlanceModifier.fillMaxSize().background(GlanceTheme.colors.surface).cornerRadius(16.dp).padding(12.dp)
                        .clickable(openApp(context, DeepLink.Feature("today"))),
                ) {
                    Row(GlanceModifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                        Text("Today", style = TextStyle(color = GlanceTheme.colors.primary, fontWeight = FontWeight.Bold, fontSize = 15.sp),
                            modifier = GlanceModifier.defaultWeight())
                        if ((d?.needsYou ?: 0) > 0) {
                            Text("Needs you ${d!!.needsYou}", style = TextStyle(color = GlanceTheme.colors.primary, fontSize = 12.sp))
                        }
                    }
                    Spacer(GlanceModifier.height(6.dp))
                    when {
                        d == null -> Text("Open Outis once to fill this in", style = TextStyle(color = GlanceTheme.colors.onSurfaceVariant, fontSize = 13.sp))
                        d.tasks.isEmpty() && d.events.isEmpty() ->
                            Text("Nothing due today", style = TextStyle(color = GlanceTheme.colors.onSurfaceVariant, fontSize = 13.sp))
                        else -> {
                            if (d.events.isNotEmpty()) {
                                Label("AGENDA")
                                d.events.forEach { e -> Line(e.time, e.title, openApp(context, DeepLink.Feature("tasks", DeepLinks.eventArg(e.id)))) }
                            }
                            if (d.tasks.isNotEmpty()) {
                                if (d.events.isNotEmpty()) Spacer(GlanceModifier.height(4.dp))
                                Label("TASKS")
                                d.tasks.forEach { t -> Line(t.time, t.title, openApp(context, DeepLink.Feature("tasks", t.id))) }
                            }
                        }
                    }
                }
            }
        }
    }

    @Composable
    private fun Label(text: String) {
        Text(text, style = TextStyle(color = GlanceTheme.colors.onSurfaceVariant, fontSize = 11.sp, fontWeight = FontWeight.Medium),
            modifier = GlanceModifier.padding(bottom = 2.dp))
    }

    /** One row: the title, its time on the right (TickTick's row). */
    @Composable
    private fun Line(time: String?, title: String, action: Action) {
        Row(GlanceModifier.fillMaxWidth().padding(vertical = 3.dp).clickable(action), verticalAlignment = Alignment.CenterVertically) {
            Text(title, style = TextStyle(color = GlanceTheme.colors.onSurface, fontSize = 13.sp), maxLines = 1, modifier = GlanceModifier.defaultWeight())
            if (!time.isNullOrBlank()) {
                Spacer(GlanceModifier.width(8.dp))
                Text(time, style = TextStyle(color = GlanceTheme.colors.primary, fontSize = 12.sp))
            }
        }
    }
}

/** Needs-you count; tap opens Today. */
class NeedsYouWidget : GlanceAppWidget() {
    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val n = digest(context)?.needsYou
        provideContent {
            GlanceTheme {
                Column(
                    GlanceModifier.fillMaxSize().background(GlanceTheme.colors.surface).cornerRadius(16.dp).padding(10.dp)
                        .clickable(openApp(context, DeepLink.Feature("today"))),
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(n?.toString() ?: "-", style = TextStyle(color = GlanceTheme.colors.primary, fontWeight = FontWeight.Bold, fontSize = 24.sp))
                    Text("Needs you", style = TextStyle(color = GlanceTheme.colors.onSurfaceVariant, fontSize = 12.sp))
                }
            }
        }
    }
}

class QuickAskWidgetReceiver : GlanceAppWidgetReceiver() { override val glanceAppWidget: GlanceAppWidget = QuickAskWidget() }
class TodayWidgetReceiver : GlanceAppWidgetReceiver() { override val glanceAppWidget: GlanceAppWidget = TodayWidget() }
class NeedsYouWidgetReceiver : GlanceAppWidgetReceiver() { override val glanceAppWidget: GlanceAppWidget = NeedsYouWidget() }
