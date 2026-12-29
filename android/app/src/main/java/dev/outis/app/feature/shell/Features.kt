package dev.outis.app.feature.shell

import kotlinx.coroutines.flow.getAndUpdate
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.vector.ImageVector
import dev.outis.app.AppContainer
import dev.outis.app.core.data.Account
import kotlinx.coroutines.flow.MutableSharedFlow

/**
 * What a feature screen gets from the shell. Features keep their own inner navigation
 * (list -> detail) and use these to leave it.
 */
class FeatureContext(
    val container: AppContainer,
    val account: Account,
    /** Opens a chat on the Chats tab (null = a new chat). */
    val openChat: (sessionId: String?) -> Unit,
    /** Opens another feature, optionally at an item id ("todo id", "note path", ...). */
    val openFeature: (key: String, arg: String?) -> Unit,
    /** Leaves the feature (More entries); tabs have no back target. */
    val onBack: (() -> Unit)?,
    /** Item to open on entry (deep link / openFeature), feature-defined. */
    val arg: String?,
    /** Opens a chat whose Back returns to (feature key, arg); default = [openChat]. */
    val openChatFrom: (sessionId: String, backKey: String, backArg: String?) -> Unit = { sid, _, _ -> openChat(sid) },
    /** This phone's notification setup (connection, permission, battery). */
    val openPhoneSetup: () -> Unit = {},
)

/**
 * One native window. The key matches the web's `WINDOWS` key (static/js/ui/window/registry.js)
 * where there is one, so `#<key>` links and `ui_control open_panel` map 1:1.
 */
class FeatureEntry(
    val key: String,
    val label: String,
    val icon: ImageVector,
    val content: @Composable (FeatureContext) -> Unit,
)

/**
 * Every feature, in More-list order. Each lives in its own package (feature/<key>/) with its
 * own DTOs, endpoint calls (via OutisApi generic helpers) and icons; only this list is shared.
 */
object Features {
    val all: List<FeatureEntry> by lazy {
        listOf(
            dev.outis.app.feature.today.todayFeature,
            dev.outis.app.feature.tasks.tasksFeature,
            dev.outis.app.feature.notes.notesFeature,
            dev.outis.app.feature.email.emailFeature,
            dev.outis.app.feature.messages.messagesFeature,
            dev.outis.app.feature.library.libraryFeature,
            dev.outis.app.feature.research.researchFeature,
            dev.outis.app.feature.projects.projectsFeature,
            dev.outis.app.feature.memory.memoryFeature,
            dev.outis.app.feature.skills.skillsFeature,
            dev.outis.app.feature.entities.entitiesFeature,
            dev.outis.app.feature.automations.automationsFeature,
            dev.outis.app.feature.running.runningFeature,
            dev.outis.app.feature.trust.trustFeature,
            lookoutFeature,
            dev.outis.app.feature.workspace.workspaceFeature,
            dev.outis.app.feature.gallery.galleryFeature,
            dev.outis.app.feature.gallery.studioFeature,
            dev.outis.app.feature.trash.archiveFeature,
            dev.outis.app.feature.vault.vaultFeature,
            dev.outis.app.feature.theme.themeFeature,
            dev.outis.app.feature.settings.settingsFeature,
        )
    }

    fun byKey(key: String): FeatureEntry? = all.firstOrNull { it.key == key }
}

/**
 * Requests to open a chat (from features, notifications, deep links). Consume-once, like DeepLinkBus: the
 * request waits in [pending] until ChatsPane is composed and takes it, so an open from another tab or a cold
 * start from a notification is never lost.
 */
object ChatNav {
    /** [sessionId] null = a new chat; [seq] tells two opens of the same chat apart; [back] = (feature key, arg) Back returns to. */
    data class Request(val sessionId: String?, val seq: Long, val back: Pair<String, String?>? = null)

    private val _pending = kotlinx.coroutines.flow.MutableStateFlow<Request?>(null)
    val pending: kotlinx.coroutines.flow.StateFlow<Request?> = _pending
    private val counter = java.util.concurrent.atomic.AtomicLong()

    /** Open [sessionId] (null = new chat). */
    fun open(sessionId: String?, back: Pair<String, String?>? = null) {
        _pending.value = Request(sessionId, counter.incrementAndGet(), back)
    }

    /** Take the pending request (null when there is none). */
    fun consume(): Request? = _pending.getAndUpdate { null }

    /** (chat id, text) to send once that chat is open (a new page review chat's first message). */
    val sendOnOpen = kotlinx.coroutines.flow.MutableStateFlow<Pair<String, String>?>(null)

    /** Persona id the next new chat starts with (persona editor "Try it"); cleared once the chat exists or another is picked. */
    val personaOnOpen = kotlinx.coroutines.flow.MutableStateFlow<String?>(null)

    /** Open a new chat that answers as [personaId]. */
    fun newChatWith(personaId: String) {
        personaOnOpen.value = personaId.removePrefix("persona:")
        open(null)
    }
}

/** Requests to open a feature from code without a [FeatureContext] (chat screen, cards); the shell collects it. */
object FeatureNav {
    /** (feature key, arg) as for [FeatureContext.openFeature]. */
    val requests = MutableSharedFlow<Pair<String, String?>>(extraBufferCapacity = 8)
}
