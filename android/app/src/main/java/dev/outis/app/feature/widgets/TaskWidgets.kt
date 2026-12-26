package dev.outis.app.feature.widgets

import android.appwidget.AppWidgetManager
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.fragment.app.FragmentActivity
import androidx.glance.ColorFilter
import androidx.glance.GlanceId
import androidx.glance.GlanceModifier
import androidx.glance.GlanceTheme
import androidx.glance.Image
import androidx.glance.ImageProvider
import androidx.glance.action.Action
import androidx.glance.action.clickable
import androidx.glance.appwidget.GlanceAppWidget
import androidx.glance.appwidget.GlanceAppWidgetManager
import androidx.glance.appwidget.GlanceAppWidgetReceiver
import androidx.glance.appwidget.action.actionStartActivity
import androidx.glance.appwidget.cornerRadius
import androidx.glance.appwidget.provideContent
import androidx.glance.appwidget.updateAll
import androidx.glance.background
import androidx.glance.layout.Alignment
import androidx.glance.layout.Column
import androidx.glance.layout.Row
import androidx.glance.layout.Spacer
import androidx.glance.layout.fillMaxHeight
import androidx.glance.layout.fillMaxSize
import androidx.glance.layout.fillMaxWidth
import androidx.glance.layout.height
import androidx.glance.layout.padding
import androidx.glance.layout.size
import androidx.glance.layout.width
import androidx.glance.text.FontWeight
import androidx.glance.text.TextStyle
import androidx.lifecycle.lifecycleScope
import dev.outis.app.MainActivity
import dev.outis.app.OutisApp
import dev.outis.app.R
import dev.outis.app.core.data.cache.CacheKeys
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.network.jsonElement
import dev.outis.app.core.platform.DeepLink
import dev.outis.app.core.platform.DeepLinks
import dev.outis.app.core.ui.AppLockGate
import dev.outis.app.core.ui.LockOverlay
import dev.outis.app.core.ui.OutisTheme
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.SectionHeader
import dev.outis.app.core.ui.components.cardItems
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.tasks.TaskFilter
import dev.outis.app.feature.tasks.TaskSel
import dev.outis.app.feature.tasks.TasksApi
import dev.outis.app.feature.tasks.TasksArg
import dev.outis.app.feature.tasks.TasksFormat
import dev.outis.app.feature.tasks.TasksView
import dev.outis.app.feature.tasks.TodoItem
import dev.outis.app.feature.tasks.TodoList
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull
import kotlinx.serialization.Serializable
import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import java.time.LocalDate
import java.time.ZoneId

/** Task widgets beside Today: a list widget (one picked list, smart view or saved filter), a quick-add task bar
 * and the Eisenhower matrix. Each draws live data when it can, else the last cached copy. */
@Serializable
data class TaskWidgetDigest(val title: String = "", val lines: List<TodayDigest.Line> = emptyList(), val more: Int = 0, val updatedAt: Long = 0)

@Serializable
data class MatrixDigest(val quadrants: List<Quadrant> = emptyList(), val updatedAt: Long = 0) {
    @Serializable
    data class Quadrant(val key: String, val name: String, val count: Int, val lines: List<TodayDigest.Line> = emptyList())
}

object TaskWidgetData {
    /** Views a list widget can show (the drawer's smart views without Completed / Won't do / Notes). */
    val SMART = listOf("today", "tomorrow", "upcoming", "inbox", "all")
    const val DEFAULT_KEY = "smart:today"
    private const val FETCH_MS = 8_000L

    /** `/api/todos/items` params for a widget key (`smart:<view>`, `list:<id>`, `filter:<id>`); null = unknown key. */
    fun params(key: String): Map<String, Any?>? {
        val id = key.substringAfter(':', "")
        if (id.isEmpty()) return null
        return when (key.substringBefore(':')) {
            "smart" -> if (id in SMART) mapOf("view" to id, "days" to if (id == "upcoming") 7 else null) else null
            "list" -> mapOf("view" to "list", "list_id" to id)
            "filter" -> mapOf("view" to "filter", "filter_id" to id)
            else -> null
        }
    }

    fun smartTitle(view: String): String = TaskSel.SMART.firstOrNull { it.view == view }?.title ?: "Tasks"

    fun items(el: JsonElement): List<TodoItem> {
        val arr = (el as? JsonObject)?.get("items") as? JsonArray ?: return emptyList()
        return attempt { OutisJson.decodeFromJsonElement(ListSerializer(TodoItem.serializer()), arr) }.getOrDefault(emptyList())
    }

    /** Open top-level tasks (no notes), pinned first, each with its date text (the app's row date). */
    fun lines(items: List<TodoItem>, today: LocalDate, zone: ZoneId, max: Int = 8): Pair<List<TodayDigest.Line>, Int> {
        val ids = items.map { it.id }.toSet()
        val open = TasksView.sortItems(items.filter { it.isOpen && !it.isNote && (it.parentId == null || it.parentId !in ids) }, "due")
        return open.take(max).map { TodayDigest.Line(it.id, it.title.ifBlank { "(untitled)" }, TasksFormat.rowDue(it, today, zone)) } to
            (open.size - max).coerceAtLeast(0)
    }

    /** The four quadrants with counts and their first [max] tasks (open tasks, notes left out). */
    fun matrix(items: List<TodoItem>, today: LocalDate, zone: ZoneId, max: Int = 3): List<MatrixDigest.Quadrant> {
        val open = TasksView.sortItems(items.filter { it.isOpen && !it.isNote }, "due")
        return TasksView.MATRIX_LANES.map { (k, name) ->
            val rows = open.filter { TasksView.quadrant(it, today) == k }
            MatrixDigest.Quadrant(k, name, rows.size, rows.take(max).map { TodayDigest.Line(it.id, it.title.ifBlank { "(untitled)" }, TasksFormat.rowDue(it, today, zone)) })
        }
    }

    // ── per widget choice (SharedPreferences: the widget id is local to this device) ───

    private fun prefs(c: Context) = c.getSharedPreferences("task_widgets", Context.MODE_PRIVATE)

    fun choice(c: Context, appWidgetId: Int): Pair<String, String> {
        val p = prefs(c)
        val key = p.getString("key:$appWidgetId", null) ?: DEFAULT_KEY
        return key to (p.getString("title:$appWidgetId", null) ?: smartTitle(key.substringAfter(':')))
    }

    fun saveChoice(c: Context, appWidgetId: Int, key: String, title: String) {
        prefs(c).edit().putString("key:$appWidgetId", key).putString("title:$appWidgetId", title).apply()
    }

    fun forget(c: Context, ids: IntArray) {
        prefs(c).edit().apply { ids.forEach { remove("key:$it"); remove("title:$it") } }.apply()
    }

    /** Live items for [params], cached under [cacheKey]; the cached copy when the server cannot be read. */
    suspend fun fetch(context: Context, params: Map<String, Any?>, cacheKey: String): Pair<List<TodoItem>, Boolean>? {
        val c = (context.applicationContext as? OutisApp)?.container ?: return null
        val live = withTimeoutOrNull(FETCH_MS) { attempt { c.api.get("/api/todos/items", params).jsonElement() }.getOrNull() }
        if (live != null) {
            attempt { c.cache.put(CacheKeys.WIDGETS, cacheKey, live.toString()) }
            return items(live) to true
        }
        val cached = attempt { c.cache.get(CacheKeys.WIDGETS, cacheKey) }.getOrNull() ?: return null
        return attempt { items(OutisJson.parseToJsonElement(cached)) }.getOrNull()?.let { it to false }
    }

    /** Redraw every task widget (after the background poll and on app open). */
    suspend fun updateAll(context: Context) {
        attempt { TaskListWidget().updateAll(context) }
        attempt { MatrixWidget().updateAll(context) }
    }
}

private fun openTasks(context: Context, arg: String?): Action =
    actionStartActivity(
        Intent(Intent.ACTION_VIEW, Uri.parse(DeepLinks.build(DeepLink.Feature("tasks", arg))), context, MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP),
    )

private fun captureTask(context: Context, listId: String? = null): Action =
    actionStartActivity(
        Intent(Intent.ACTION_VIEW, Uri.parse("${QuickCaptureActivity.SCHEME}://${QuickCaptureActivity.MODE_TASK}" +
            (listId?.let { "?list=" + Uri.encode(it) } ?: "")), context, QuickCaptureActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
    )

@Composable
private fun PlusIcon(action: Action) {
    Image(
        provider = ImageProvider(R.drawable.ic_sc_task),
        contentDescription = "Add a task",
        colorFilter = ColorFilter.tint(GlanceTheme.colors.primary),
        modifier = GlanceModifier.size(28.dp).padding(2.dp).clickable(action),
    )
}

@Composable
private fun GText(text: String, size: Int = 13, primary: Boolean = false, muted: Boolean = false, bold: Boolean = false, modifier: GlanceModifier = GlanceModifier, maxLines: Int = 1) {
    androidx.glance.text.Text(
        text, maxLines = maxLines, modifier = modifier,
        style = TextStyle(
            color = when { primary -> GlanceTheme.colors.primary; muted -> GlanceTheme.colors.onSurfaceVariant; else -> GlanceTheme.colors.onSurface },
            fontSize = size.sp, fontWeight = if (bold) FontWeight.Bold else null,
        ),
    )
}

/** One list, smart view or saved filter: title (opens the view), +, then its open tasks with their dates. */
class TaskListWidget : GlanceAppWidget() {
    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val wid = attempt { GlanceAppWidgetManager(context).getAppWidgetId(id) }.getOrDefault(AppWidgetManager.INVALID_APPWIDGET_ID)
        val (key, title) = TaskWidgetData.choice(context, wid)
        val params = TaskWidgetData.params(key)
        val zone = ZoneId.systemDefault()
        val got = params?.let { TaskWidgetData.fetch(context, it, "list:$key") }
        val (lines, more) = got?.let { TaskWidgetData.lines(it.first, LocalDate.now(zone), zone) } ?: (emptyList<TodayDigest.Line>() to 0)
        val listId = key.takeIf { it.startsWith("list:") }?.substringAfter(':')
        provideContent {
            GlanceTheme {
                Column(GlanceModifier.fillMaxSize().background(GlanceTheme.colors.surface).cornerRadius(16.dp).padding(12.dp)) {
                    Row(GlanceModifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                        GText(title, 15, primary = true, bold = true,
                            modifier = GlanceModifier.defaultWeight().clickable(openTasks(context, TasksArg.viewArg(key))))
                        PlusIcon(captureTask(context, listId))
                    }
                    Spacer(GlanceModifier.height(6.dp))
                    when {
                        got == null -> GText("Open Outis once to fill this in", muted = true)
                        lines.isEmpty() -> GText("No open tasks", muted = true)
                        else -> {
                            lines.forEach { l ->
                                Row(GlanceModifier.fillMaxWidth().padding(vertical = 3.dp).clickable(openTasks(context, l.id)), verticalAlignment = Alignment.CenterVertically) {
                                    GText(l.title, modifier = GlanceModifier.defaultWeight())
                                    if (!l.time.isNullOrBlank()) { Spacer(GlanceModifier.width(8.dp)); GText(l.time, 12, primary = true) }
                                }
                            }
                            if (more > 0) GText("and $more more", 12, muted = true, modifier = GlanceModifier.clickable(openTasks(context, TasksArg.viewArg(key))))
                        }
                    }
                }
            }
        }
    }
}

/** A one-line "Add a task" bar: opens the quick task composer (Inbox). */
class QuickTaskWidget : GlanceAppWidget() {
    override suspend fun provideGlance(context: Context, id: GlanceId) {
        provideContent {
            GlanceTheme {
                Row(
                    GlanceModifier.fillMaxSize().background(GlanceTheme.colors.surface).cornerRadius(24.dp).padding(horizontal = 12.dp, vertical = 6.dp)
                        .clickable(captureTask(context)),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    GText("Add a task", 15, muted = true, modifier = GlanceModifier.defaultWeight())
                    PlusIcon(captureTask(context))
                }
            }
        }
    }
}

/** Open tasks as the Eisenhower matrix: four quadrants with counts and their first tasks; a quadrant opens All as the matrix. */
class MatrixWidget : GlanceAppWidget() {
    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val zone = ZoneId.systemDefault()
        val got = TaskWidgetData.fetch(context, mapOf("view" to "all"), "matrix")
        val quads = got?.let { TaskWidgetData.matrix(it.first, LocalDate.now(zone), zone) }
        provideContent {
            GlanceTheme {
                Column(GlanceModifier.fillMaxSize().background(GlanceTheme.colors.surface).cornerRadius(16.dp).padding(8.dp)) {
                    if (quads == null) {
                        GText("Open Outis once to fill this in", muted = true, modifier = GlanceModifier.padding(4.dp))
                    } else {
                        quads.chunked(2).forEach { row ->
                            Row(GlanceModifier.fillMaxWidth().defaultWeight()) {
                                row.forEach { q -> Quadrant(context, q, GlanceModifier.defaultWeight().fillMaxHeight()) }
                            }
                        }
                    }
                }
            }
        }
    }

    @Composable
    private fun Quadrant(context: Context, q: MatrixDigest.Quadrant, modifier: GlanceModifier) {
        Column(modifier.padding(4.dp).clickable(openTasks(context, TasksArg.MATRIX))) {
            Row(GlanceModifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                GText(q.name, 11, primary = true, bold = true, modifier = GlanceModifier.defaultWeight())
                GText(q.count.toString(), 11, muted = true)
            }
            q.lines.forEach { l -> GText(l.title, 12, modifier = GlanceModifier.padding(top = 2.dp).clickable(openTasks(context, l.id))) }
        }
    }
}

class TaskListWidgetReceiver : GlanceAppWidgetReceiver() {
    override val glanceAppWidget: GlanceAppWidget = TaskListWidget()
    override fun onDeleted(context: Context, appWidgetIds: IntArray) {
        super.onDeleted(context, appWidgetIds)
        TaskWidgetData.forget(context, appWidgetIds)
    }
}
class QuickTaskWidgetReceiver : GlanceAppWidgetReceiver() { override val glanceAppWidget: GlanceAppWidget = QuickTaskWidget() }
class MatrixWidgetReceiver : GlanceAppWidgetReceiver() { override val glanceAppWidget: GlanceAppWidget = MatrixWidget() }

/** Picks what a list widget shows: a smart view, a list or a saved filter (also on reconfigure). */
class TaskListWidgetConfigActivity : FragmentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val wid = intent?.extras?.getInt(AppWidgetManager.EXTRA_APPWIDGET_ID, AppWidgetManager.INVALID_APPWIDGET_ID) ?: AppWidgetManager.INVALID_APPWIDGET_ID
        setResult(RESULT_CANCELED, Intent().putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, wid))
        if (wid == AppWidgetManager.INVALID_APPWIDGET_ID) { finish(); return }
        val container = (application as OutisApp).container
        AppLockGate.watch(this, container)
        setContent {
            OutisTheme {
                LockOverlay(this) {
                    WidgetViewPicker(TasksApi(container.api)) { key, title ->
                        TaskWidgetData.saveChoice(this, wid, key, title)
                        lifecycleScope.launch {
                            attempt { TaskListWidget().update(this@TaskListWidgetConfigActivity, GlanceAppWidgetManager(this@TaskListWidgetConfigActivity).getGlanceIdBy(wid)) }
                            setResult(RESULT_OK, Intent().putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, wid))
                            finish()
                        }
                    }
                }
            }
        }
    }

    override fun onResume() {
        super.onResume()
        AppLockGate.onResume(this, (application as OutisApp).container)
    }
}

@Composable
private fun WidgetViewPicker(api: TasksApi, onPick: (String, String) -> Unit) {
    val lists by produceState<List<TodoList>?>(null) { value = attempt { api.lists() }.getOrDefault(emptyList()) }
    val filters by produceState<List<TaskFilter>?>(null) { value = attempt { api.filters() }.getOrDefault(emptyList()) }
    LazyColumn(androidx.compose.ui.Modifier.fillMaxSize().statusBarsPadding(), contentPadding = PaddingValues(bottom = Space.xl)) {
        item("title") {
            Text("Show in the widget", style = MaterialTheme.typography.titleLarge, modifier = androidx.compose.ui.Modifier.padding(Space.gutter))
        }
        item("h-smart") { SectionHeader("Views") }
        cardItems(TaskWidgetData.SMART, key = { "s:$it" }) { v ->
            ListRow(TaskWidgetData.smartTitle(v), onClick = { onPick("smart:$v", TaskWidgetData.smartTitle(v)) })
        }
        item("h-lists") { SectionHeader("Lists") }
        val ls = lists
        if (ls == null) item("l-load") { LoadingState() }
        else cardItems(ls.filter { !it.closed && it.kind != "note" }, key = { "l:" + it.id }) { l ->
            val name = if (l.isInbox) "Inbox" else l.name
            ListRow(name, onClick = { onPick("list:${l.id}", name) })
        }
        val fs = filters
        if (!fs.isNullOrEmpty()) {
            item("h-filters") { SectionHeader("Filters") }
            cardItems(fs, key = { "f:" + it.id }) { f -> ListRow(f.name, onClick = { onPick("filter:${f.id}", f.name) }) }
        }
        if (ls != null && ls.isEmpty()) item("hint") {
            Text("Sign in to Outis first to pick a list.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted,
                modifier = androidx.compose.ui.Modifier.padding(Space.gutter))
        }
    }
}
