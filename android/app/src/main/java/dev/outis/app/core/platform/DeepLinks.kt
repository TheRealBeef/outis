package dev.outis.app.core.platform

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.decode
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import java.net.URLDecoder

/** Where a link, notification, shortcut or widget wants the shell to go. */
sealed interface DeepLink {
    /** Open a chat on the Chats tab; null = a new chat. */
    data class Chat(val sessionId: String?) : DeepLink
    /** Open a feature window, optionally at an item (`FeatureContext.arg`). */
    data class Feature(val key: String, val arg: String? = null) : DeepLink
}

/**
 * Parses app and server links into [DeepLink]s. Pure Kotlin so it runs on the JVM in tests.
 *
 * Accepted forms:
 * - `outis://chat/<id>`, `outis://chat` or `outis://chat/new` (new chat);
 * - `outis://<featureKey>[/<arg>]`, e.g. `outis://tasks/<todoId>`, `outis://notes/<noteId>`;
 * - `outis://<kind>/<id>` for the web's item kinds (todo, automation, entity, document, note, ...);
 * - the server's own https links (`https://<server>/#<fragment>`), using the web's hash forms:
 *   `#todo-<id>` (a task), `#automation-<id>[&run=<run id>]` (an automation / one run: automations `run:<id>`),
 *   `#open=chat:<id>`, `#open=<memory|entity|automation|project|research>:<id>` (that item), `#entity-<id>`, `#document-<id>`, `#note-<id>`, `#session-<id>`,
 *   `#open=helper:<session id>/<helper id>`, a bare chat UUID, `#open=notes&note=<id>`, `#open=<window>`, `#<window>`, `#email=<folder>:<uid>`
 *   (static/js/chat/renderer.js:2245-2251, static/js/ui/boot/lazyModules.js:575-595, static/js/mail/inbox.js:419-435).
 *
 * Item kinds map to native features (`KIND_TO_FEATURE`); web window keys that have another native
 * home map through `WINDOW_ALIASES` (documents → library). `#open=archive[&kind=<kind>|&view=trash|&source=<source>]`
 * opens Archive & Trash ([archiveArg]); `#open=running[&view=activity]` the Running window. [route] maps in-app
 * opens of retired keys (`trash`, Library `archive:<kind>`) onto `archive`. Calendar links open Tasks with arg
 * `calendar`; `event-<uid>` / `outis://event/<uid>` with `calendar:event:<uid>` (the event sheet); `#email=__scheduled__` opens Email with `scheduled`, `#email=<folder>:<uid>` with `<folder>:<uid>`.
 */
object DeepLinks {
    const val SCHEME = "outis"

    /**
     * Feature arg formats (shared with the feature screens): tasks `<todo id>` / `calendar` /
     * `calendar:yyyy-mm-dd`; notes a vault path or note id; automations `review:<type>`; memory
     * `conflicts`; entities `new`; trust `new` / `all`; projects `<id>` / `archived`; email
     * `scheduled` or a message id; archive `archive[:<kind>]` / `trash[:<source>]` / `tidy:<what>`;
     * running `activity`.
     */
    const val CALENDAR_ARG = "calendar"

    /** Tasks arg that opens one calendar event's sheet: `calendar:event:<uid>` (the event `uid` of
     *  src/tasks/routes/calendar.py `_event_to_dict`, as `GET /api/calendar/events/{uid}` takes it). */
    fun eventArg(uid: String): String = "$CALENDAR_ARG:event:$uid"

    val KIND_TO_FEATURE: Map<String, String> = mapOf(
        "todo" to "tasks",
        "entity" to "entities",
        "document" to "library",
        "doc" to "library",
        "note" to "notes",
        "wiki" to "notes",
        "memory" to "memory",
        "image" to "gallery",
        "skill" to "skills",
        "research" to "research",
        "automation" to "automations",
    )

    val WINDOW_ALIASES: Map<String, String> = mapOf(
        "documents" to "library",
        "todos" to "tasks",
        "wiki" to "notes",
        "inbox" to "email",
    )

    /** Web window keys that are a view of another window (ui/window/registry.js:103-104 `of`/`view`): key -> (feature, arg). */
    val WINDOW_VIEWS: Map<String, Pair<String, String?>> = mapOf(
        "trash" to (ARCHIVE to TRASH_ARG),
        "calendar" to ("tasks" to CALENDAR_ARG),
        "model_settings" to ("settings" to "model_settings"),
        "storyboard" to ("studio" to "storyboard"),
        "video" to ("studio" to "video"),
    )

    /**
     * Web windows the chat screen shows rather than a feature screen: `plan` is the chat's right-drawer Plan tab
     * (MainShell `openFeature("plan")` opens the chat on screen and asks for the tab, ChatDrawerRequests).
     */
    const val PLAN_WINDOW = "plan"
    /** One helper of a chat (arg `<session id>/<helper id>`, web `#open=helper:<sid>/<hid>`): its sub-chat over that chat. */
    const val HELPER_WINDOW = "helper"
    val CHAT_WINDOWS: Set<String> = setOf(PLAN_WINDOW, HELPER_WINDOW)

    /** Archive & Trash window (web registry `archive`, view `trash`; data/archiveWindow.js). */
    const val ARCHIVE = "archive"
    const val ARCHIVE_ARG = "archive"
    const val TRASH_ARG = "trash"
    /** Running window (web registry `running`; running/index.js) and its Activity tab arg. */
    const val RUNNING = "running"
    const val ACTIVITY_ARG = "activity"

    /** Archive & Trash arg: `archive:<kind>` (an Archive chip), `trash` / `trash:<source>` (a Trash filter), else `archive`. */
    fun archiveArg(kind: String? = null, view: String? = null, source: String? = null): String = when {
        !source.isNullOrBlank() -> "$TRASH_ARG:$source"
        view == TRASH_ARG -> TRASH_ARG
        !kind.isNullOrBlank() -> "$ARCHIVE_ARG:$kind"
        else -> ARCHIVE_ARG
    }

    /**
     * In-app opens of keys folded into another window: `trash[, <source> | tidy:<what>]` and Library
     * `archive` / `archive:<kind>` / `trash` open Archive & Trash. Anything else is returned as is.
     */
    fun route(key: String, arg: String?): Pair<String, String?> = when {
        key == TRASH_ARG -> ARCHIVE to when {
            arg.isNullOrBlank() -> TRASH_ARG
            arg.startsWith("tidy:") || arg == TRASH_ARG || arg.startsWith("$TRASH_ARG:") -> arg
            else -> "$TRASH_ARG:$arg"
        }
        key == "library" && arg != null && (arg == ARCHIVE_ARG || arg == TRASH_ARG || arg.startsWith("$ARCHIVE_ARG:") || arg.startsWith("$TRASH_ARG:")) -> ARCHIVE to arg
        else -> key to arg
    }

    private val UUID = Regex("^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
    private val AUTOMATION_RUN = Regex("^automation-([^&]+)(?:&run=([^&]*))?$")
    /** `#open=<kind>:<id>` item links (src/app/status.py record hrefs, src/data/archived.py, src/items/talk.py). */
    private val OPEN_ITEM = Regex("^open=(memory|entity|automation|project|research):([^&]+)$")
    val OPEN_ITEM_FEATURE: Map<String, String> = mapOf(
        "memory" to "memory",
        "entity" to "entities",
        "automation" to "automations",
        "project" to "projects",
        "research" to "research",
    )
    private val HASH_ITEM = Regex("^(session|document|note|memory|image|email|event|automation|todo|entity|skill|research)-(.+)$")

    /**
     * [knownFeatures] is the set of native feature keys (`Features.all.map { it.key }`).
     * [serverHosts] limits https links to the paired server(s); empty accepts any host.
     */
    fun parse(link: String?, knownFeatures: Set<String>, serverHosts: Set<String> = emptySet()): DeepLink? {
        val s = link?.trim().orEmpty()
        if (s.isEmpty()) return null
        val schemeEnd = s.indexOf("://")
        if (schemeEnd <= 0) {
            return if (s.startsWith("#")) parseFragment(s.substring(1), knownFeatures) else null
        }
        val scheme = s.substring(0, schemeEnd).lowercase()
        val rest = s.substring(schemeEnd + 3)
        return when (scheme) {
            SCHEME -> parseOutis(rest, knownFeatures)
            "https", "http" -> {
                val authority = rest.substringBefore('/').substringBefore('#').substringBefore('?')
                val host = authority.substringBefore(':').lowercase()
                if (serverHosts.isNotEmpty() && host !in serverHosts.map { it.lowercase() }) return null
                val fragment = rest.substringAfter('#', "")
                if (fragment.isNotEmpty()) parseFragment(fragment, knownFeatures) else null
            }
            else -> null
        }
    }

    private fun parseOutis(rest: String, known: Set<String>): DeepLink? {
        val path = rest.substringBefore('?').substringBefore('#').trim('/')
        if (path.isEmpty()) return null
        val head = decode(path.substringBefore('/')).lowercase()
        val tail = path.substringAfter('/', "").takeIf { it.isNotEmpty() }?.let(::decode)
        if (head == "chat" || head == "chats" || head == "session") {
            return DeepLink.Chat(tail?.takeUnless { it == "new" })
        }
        if (head == "event" && tail != null) return feature("tasks", eventArg(tail), known)
        if (head == "event" || head == "calendar") return feature("tasks", CALENDAR_ARG, known)
        if (head == "email" && tail != null) return feature("email", tail, known)
        KIND_TO_FEATURE[head]?.let { return feature(it, tail, known) }
        WINDOW_VIEWS[head]?.let { (f, a) -> if (tail == null) return feature(f, a, known) }
        return feature(WINDOW_ALIASES[head] ?: head, tail, known)
    }

    fun parseFragment(fragmentRaw: String, known: Set<String>): DeepLink? {
        val fragment = fragmentRaw.trim()
        if (fragment.isEmpty()) return null
        if (fragment.startsWith("open=chat:")) return decode(fragment.removePrefix("open=chat:").substringBefore('&')).takeIf { it.isNotBlank() }?.let { DeepLink.Chat(it) }
        if (fragment.startsWith("open=helper:")) return decode(fragment.removePrefix("open=helper:")).takeIf { '/' in it }?.let { feature(HELPER_WINDOW, it, known) }
        AUTOMATION_RUN.find(fragment)?.let { m ->
            val run = m.groupValues[2].takeIf { it.isNotEmpty() }?.let(::decode)
            return feature("automations", if (run != null) "run:$run" else decode(m.groupValues[1]), known)
        }
        OPEN_ITEM.find(fragment)?.let { m ->
            return feature(OPEN_ITEM_FEATURE.getValue(m.groupValues[1]), decode(m.groupValues[2]).takeIf { it.isNotBlank() }, known)
        }
        if (fragment.startsWith("open=")) {
            val params = fragment.split('&').associate { it.substringBefore('=') to decode(it.substringAfter('=', "")) }
            val window = params["open"].orEmpty().lowercase()
            if (window.isEmpty()) return null
            if (window == "calendar") return feature("tasks", CALENDAR_ARG, known)
            if (window == "lookout") return feature("lookout", if (params["target"] == "lookout-review") "review" else null, known)
            if (window == "library" && params["tab"] == "wiki") return feature("notes", params["page"]?.takeIf { it.isNotEmpty() }, known)
            if (window == ARCHIVE || window == TRASH_ARG) return feature(ARCHIVE, archiveArg(params["kind"], if (window == TRASH_ARG) TRASH_ARG else params["view"], params["source"]), known)
            if (window == RUNNING) return feature(RUNNING, params["view"]?.takeIf { it == ACTIVITY_ARG }, known)
            WINDOW_VIEWS[window]?.let { (f, a) -> return feature(f, a, known) }
            if (window == "projects" && !params["id"].isNullOrBlank() && !params["tab"].isNullOrBlank())
                return feature("projects", params.getValue("id") + "/" + params.getValue("tab"), known)
            val arg = params["note"] ?: params["id"] ?: params["item"]
            return feature(WINDOW_ALIASES[window] ?: window, arg?.takeIf { it.isNotEmpty() }, known)
        }
        if (fragment.startsWith("email=")) {
            val v = decode(fragment.substringAfter('='))
            if (v == "__scheduled__") return feature("email", "scheduled", known)
            return feature("email", v.takeIf { it.isNotEmpty() }, known)
        }
        if (UUID.matches(fragment)) return DeepLink.Chat(fragment)
        HASH_ITEM.find(fragment)?.let { m ->
            val kind = m.groupValues[1]
            val id = decode(m.groupValues[2])
            return when (kind) {
                "session" -> DeepLink.Chat(id)
                "event" -> feature("tasks", eventArg(id), known)
                "email" -> feature("email", id, known)
                else -> KIND_TO_FEATURE[kind]?.let { feature(it, id, known) }
            }
        }
        val key = decode(fragment).lowercase()
        if (key == "calendar") return feature("tasks", CALENDAR_ARG, known)
        WINDOW_VIEWS[key]?.let { (f, a) -> return feature(f, a, known) }
        return feature(WINDOW_ALIASES[key] ?: key, null, known)
    }

    private fun feature(key0: String, arg0: String?, known: Set<String>): DeepLink? {
        val (key, routed) = route(key0, arg0)
        val arg = if (key == "notes" && routed == "review") null else routed
        return if (key in known || key in CHAT_WINDOWS) DeepLink.Feature(key, arg) else null
    }

    private fun decode(s: String): String = attempt { URLDecoder.decode(s.replace("+", "%2B"), "UTF-8") }.getOrDefault(s)

    private fun enc(s: String): String = java.net.URLEncoder.encode(s, "UTF-8").replace("+", "%20")

    /** The `outis://` link for a destination (used by notifications, shortcuts and widgets). */
    fun build(link: DeepLink): String = when (link) {
        is DeepLink.Chat -> "$SCHEME://chat" + (link.sessionId?.let { "/" + enc(it) } ?: "/new")
        is DeepLink.Feature -> "$SCHEME://${link.key}" + (link.arg?.let { "/" + enc(it) } ?: "")
    }
}

/**
 * Pending link for the shell. MainActivity posts here (cold start and onNewIntent);
 * MainShell consumes it once it is showing. A StateFlow so a link posted before the shell
 * composes (cold start, login screen) is not lost.
 */
object DeepLinkBus {
    private val _pending = MutableStateFlow<DeepLink?>(null)
    val pending: StateFlow<DeepLink?> = _pending.asStateFlow()

    fun post(link: DeepLink) { _pending.value = link }

    /** Take the pending link (null when there is none). */
    fun consume(): DeepLink? {
        val v = _pending.value
        _pending.value = null
        return v
    }
}
