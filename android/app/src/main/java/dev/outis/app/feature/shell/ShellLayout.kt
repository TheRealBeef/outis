package dev.outis.app.feature.shell

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import dev.outis.app.AppContainer
import dev.outis.app.core.network.OutisJson
import dev.outis.app.core.platform.ShellPrefs
import dev.outis.app.core.platform.events.LiveEvents
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisIconButton
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.OutisSwitch
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.core.ui.muted
import io.ktor.client.statement.bodyAsText
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.flow.merge
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.put

/**
 * The More list's order and hidden windows (the web's rail order, static/js/ui/window/stripeOrder.js `_menuFor` Move up /
 * Move down / Reset, and Appearance visibility, static/js/ui/window/uiVisibility.js). Hidden windows sync through the
 * phone's own visibility profile, the server pref `ui_visibility_mobile` `{key: false}` (src/constants.py
 * APP_SYNC_PREF_TYPES, src/settings/routes/prefs.py:187-206); the order is this phone's (ShellPrefs `more_order`).
 */
object MoreLayout {
    const val KEY_ORDER = "more_order"
    const val KEY_HIDDEN = "more_hidden"
    const val PREF = "ui_visibility_mobile"

    /** Features in the saved order (unknown keys dropped, new features appended in their default place). */
    fun ordered(features: List<FeatureEntry>, order: List<String>): List<FeatureEntry> {
        if (order.isEmpty()) return features
        val byKey = features.associateBy { it.key }
        val saved = order.mapNotNull { byKey[it] }.distinct()
        return saved + features.filter { it !in saved }
    }

    fun move(keys: List<String>, key: String, delta: Int): List<String>? {
        val i = keys.indexOf(key)
        val j = i + delta
        if (i < 0 || j < 0 || j >= keys.size) return null
        return keys.toMutableList().apply { add(j, removeAt(i)) }
    }

    /** `{key: false}` -> hidden keys (true or missing = shown). */
    fun hiddenOf(value: kotlinx.serialization.json.JsonElement?): Set<String> =
        (value as? JsonObject).orEmpty().filter { (_, v) -> (v as? JsonPrimitive)?.booleanOrNull == false }.keys

    fun valueOf(hidden: Set<String>): JsonObject = buildJsonObject { hidden.sorted().forEach { put(it, false) } }
}

/** Live More order / hidden windows for the shell (first paint from ShellPrefs, then the server pref). */
class MoreState(private val container: AppContainer) {
    var order by mutableStateOf<List<String>>(emptyList())
        private set
    var hidden by mutableStateOf<Set<String>>(emptySet())
        private set

    suspend fun load() {
        order = ShellPrefs.parseStringList(container.shellPrefs.getString(MoreLayout.KEY_ORDER))
        hidden = ShellPrefs.parseStringList(container.shellPrefs.getString(MoreLayout.KEY_HIDDEN)).toSet()
        attempt {
            val v = dev.outis.app.core.network.ServerPrefs(container.api).get(MoreLayout.PREF)
            if (v is JsonObject) {
                hidden = MoreLayout.hiddenOf(v)
                container.shellPrefs.putString(MoreLayout.KEY_HIDDEN, JsonArray(hidden.map { JsonPrimitive(it) }).toString())
            }
        }
    }

    suspend fun setOrder(keys: List<String>?) {
        order = keys.orEmpty()
        container.shellPrefs.putString(MoreLayout.KEY_ORDER, keys?.let { k -> JsonArray(k.map { JsonPrimitive(it) }).toString() })
    }

    /** Hide or show [key]; returns an error line when the server refused (the local copy is kept either way). */
    suspend fun setHidden(key: String, hide: Boolean): String? {
        hidden = if (hide) hidden + key else hidden - key
        container.shellPrefs.putString(MoreLayout.KEY_HIDDEN, JsonArray(hidden.map { JsonPrimitive(it) }).toString())
        return attempt { container.api.putJson("/api/prefs/${MoreLayout.PREF}", buildJsonObject { put("value", MoreLayout.valueOf(hidden)) }) }
            .exceptionOrNull()?.let { "Not synced: ${it.userText()}" }
    }
}

/**
 * Needs-you counts per window for badges (static/js/notify/needsYou.js badge hosts): `GET /api/needs-you` source
 * `target` -> feature key. Refreshed on live events and on resume; polled every 60 s only while the events
 * stream is down (battery rule).
 */
object NeedsBadges {
    private val _counts = MutableStateFlow<Map<String, Int>>(emptyMap())
    val counts: StateFlow<Map<String, Int>> = _counts
    private val _total = MutableStateFlow(0)
    /** The server's Needs-you `total` (decisions + unread failures): the bell's only number. */
    val total: StateFlow<Int> = _total

    /** Source target (src/notify/needs_you.py `register`) -> app feature key; "chats" counts on the Chats tab. Decisions only
     *  (put-off items are not counted: the server leaves them out of `count`). */
    private val TARGET = mapOf(
        "chats" to "chats", "automations" to "automations", "memory" to "memory",
        "entities" to "entities", "research" to "research", "tasks" to "tasks", "email" to "email",
        "projects" to "projects", "trust" to "trust", "lookout" to "lookout", "notes" to "notes", "vault" to "vault",
    )

    fun parse(root: kotlinx.serialization.json.JsonElement?): Map<String, Int> {
        val out = mutableMapOf<String, Int>()
        for (s in ((root as? JsonObject)?.get("sources") as? JsonArray).orEmpty()) {
            val o = s as? JsonObject ?: continue
            val n = (o["count"] as? JsonPrimitive)?.intOrNull ?: 0
            if (n <= 0) continue
            val key = TARGET[(o["target"] as? JsonPrimitive)?.contentOrNull.orEmpty()] ?: continue
            out[key] = (out[key] ?: 0) + n
        }
        return out
    }

    /** `total` of a `GET /api/needs-you` body. */
    fun total(root: kotlinx.serialization.json.JsonElement?): Int =
        ((root as? JsonObject)?.get("total") as? JsonPrimitive)?.intOrNull ?: 0

    suspend fun refresh(container: AppContainer) {
        attempt { OutisJson.parseToJsonElement(container.api.needsYouBody()) }.onSuccess {
            _counts.value = parse(it)
            _total.value = total(it)
        }
    }
}

@Composable
internal fun NeedsBadgeUpdater(container: AppContainer) {
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(lifecycle) {
        lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
            launch { merge(LiveEvents.sessions, LiveEvents.messages).collectLatest { delay(1000); NeedsBadges.refresh(container) } }
            launch { LiveEvents.areas.collectLatest { if (it.area == "needs_you") { delay(500); NeedsBadges.refresh(container) } } }
            while (true) {
                NeedsBadges.refresh(container)
                delay(60_000)
                while (LiveEvents.streamUp) delay(60_000)
            }
        }
    }
}

/** Edit the More list: Move up / down, Show (hidden windows leave More and the palette), Reset order. */
@Composable
internal fun MoreEditSheet(
    features: List<FeatureEntry>,
    order: List<String>,
    hidden: Set<String>,
    onMove: (List<String>) -> Unit,
    onHide: (String, Boolean) -> Unit,
    onReset: () -> Unit,
    onDone: () -> Unit,
) {
    val keys = MoreLayout.ordered(features, order).map { it.key }
    OutisSheet(onDismiss = onDone, title = "Edit More", icon = MoreIcons.Edit, closeButton = true) {
        CardGroup("Windows", count = keys.size, footer = "Hidden windows leave this list and the search; links still open them.") {
            keys.forEachIndexed { i, k ->
                val f = features.first { it.key == k }
                ListRow(
                    f.label, icon = f.icon,
                    subtitle = if (k in hidden) "Hidden" else null,
                    divider = i < keys.size - 1,
                    trailing = {
                        OutisIconButton(MoreIcons.Up, contentDescription = "Move ${f.label} up", enabled = i > 0,
                            onClick = { MoreLayout.move(keys, k, -1)?.let(onMove) })
                        OutisIconButton(MoreIcons.Down, contentDescription = "Move ${f.label} down", enabled = i < keys.size - 1,
                            onClick = { MoreLayout.move(keys, k, 1)?.let(onMove) })
                        OutisSwitch(checked = k !in hidden, onCheckedChange = { onHide(k, !it) })
                    },
                )
            }
        }
        Row(Modifier.fillMaxWidth().padding(horizontal = Space.gutter, vertical = Space.md), horizontalArrangement = Arrangement.spacedBy(Space.sm), verticalAlignment = Alignment.CenterVertically) {
            GhostButton("Reset order", onClick = onReset, small = true)
            Row(Modifier.weight(1f), horizontalArrangement = Arrangement.End) { PrimaryButton("Done", onClick = onDone, small = true) }
        }
    }
}

internal object MoreIcons {
    val Up: ImageVector get() = OutisIcons.ArrowUp
    val Down: ImageVector get() = OutisIcons.ArrowDown
    val Edit: ImageVector get() = OutisIcons.Edit
}

/** Toasts the shell shows itself (after the palette closed: quick add, attach); an entry with a link offers Open. */
object ShellToasts {
    val flow = kotlinx.coroutines.flow.MutableSharedFlow<dev.outis.app.core.platform.ToastLog.Entry>(extraBufferCapacity = 4)

    fun show(text: String, link: dev.outis.app.core.platform.DeepLink? = null) {
        flow.tryEmit(dev.outis.app.core.platform.ToastLog.Entry(text, if (link != null) "Open" else null, System.currentTimeMillis(), link))
    }
}
