package dev.outis.app.feature.today

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import dev.outis.app.core.network.OutisApi
import dev.outis.app.core.ui.components.SeenText
import dev.outis.app.core.network.Decisions
import dev.outis.app.core.network.userText
import dev.outis.app.core.platform.events.OnLive
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.attempt
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.ErrorState
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.questions.QUESTION_STALE_SHOW_MS
import dev.outis.app.feature.shell.FeatureNav
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull


enum class QuestionHome(val path: String, val itemType: String?, val source: String, val live: String, val empty: String) {
    Entities(EntityQuestions.API, null, EntityQuestions.SOURCE, "entity_questions", "No questions."),
    Memory(ITEM_QUESTIONS_API, "memory", EntityQuestions.ITEM_SOURCE, "item_questions",
        "When Outis is not sure about a memory, it asks here."),
    Wiki(ITEM_QUESTIONS_API, "wiki", EntityQuestions.ITEM_SOURCE, "item_questions",
        "When Outis is not sure about a page, it asks here.");

    /** The Needs-you item id of a question (Decide later). */
    fun itemId(q: EntityQuestion): String = (if (itemType == null) "eq-" else "iq-") + q.id
}

private const val ITEM_QUESTIONS_API = "/api/items/questions"

/** Pure rules (tested). */
object KnowledgeQuestions {
    /** `{questions:[...]}` of one home; the item API lists memories and pages together. */
    fun parse(o: JsonObject?, home: QuestionHome): List<EntityQuestion> =
        (o?.get("questions") as? JsonArray).orEmpty().mapNotNull { it as? JsonObject }
            .filter { home.itemType == null || (it["item"] as? JsonObject)?.s("type") == home.itemType }
            .mapNotNull(EntityQuestions::parse)

    /** Where a card's source link goes: (feature key, arg); null = no link here. */
    fun target(link: JsonObject?): Pair<String, String?>? = when (link?.s("kind")) {
        "vault_page" -> link.s("path")?.let { "notes" to it }
        "memory" -> link.s("id")?.let { "memory" to it }
        "memory_conflicts" -> "memory" to "conflicts"
        else -> null
    }
}

/** Waiting questions of [home], kept current; `null` list = loading. */
class KnowledgeQuestionsState(private val api: TodayApi, val home: QuestionHome) {
    var list by mutableStateOf<List<EntityQuestion>?>(null)
        private set
    var error by mutableStateOf<String?>(null)
        private set
    val count: Int get() = list?.size ?: 0

    suspend fun load() {
        attempt { api.questions(home) }.onSuccess { list = it; error = null }.onFailure { error = it.userText() }
    }

    fun drop(id: String) { list = list?.filterNot { it.id == id } }

    /** The server's reply; null for Decide later. */
    suspend fun send(q: EntityQuestion, option: String?, text: String?, act: String?): JsonObject? {
        if (act == "later") { api.later(home.source, home.itemId(q)); return null }
        return api.sendQuestion(q, option, text, act)
    }

    suspend fun unskip(q: EntityQuestion) { api.unskipQuestion(q.api, q.id); load() }
}

@Composable
fun rememberKnowledgeQuestions(api: OutisApi, home: QuestionHome): KnowledgeQuestionsState {
    val state = remember(api, home) { KnowledgeQuestionsState(TodayApi(api), home) }
    var reload by remember { mutableIntStateOf(0) }
    LaunchedEffect(state, reload) { state.load() }
    OnLive(home.live) { reload++ }
    return state
}

/** The cards of [rows] (default: all); [showEmpty] false = nothing drawn while none wait (a block above others).
 * [undoable] = toast with Undo (a skip); [fieldModifier] / [onTyped]: the caller moves the focus on after a typed answer. */
@Composable
fun KnowledgeQuestionCards(state: KnowledgeQuestionsState, modifier: Modifier = Modifier, showEmpty: Boolean = true, toast: (String) -> Unit = {},
                           rows: List<EntityQuestion>? = state.list, undoable: ((String, suspend () -> Unit) -> Unit)? = null,
                           fieldModifier: (EntityQuestion) -> Modifier = { Modifier }, onTyped: (EntityQuestion) -> Unit = {}) {
    val scope = rememberCoroutineScope()
    Column(modifier) {
        if (rows == null) {
            if (showEmpty) state.error?.let { ErrorState("The questions could not be loaded: $it", onRetry = { scope.launch { state.load() } }) } ?: LoadingState()
            return@Column
        }
        if (rows.isEmpty()) {
            if (showEmpty) EmptyState("No questions", body = state.home.empty, icon = OutisIcons.CircleHelp)
            return@Column
        }
        rows.forEach { q ->
            val off = q.laterUntil?.takeIf { it * 1000 > System.currentTimeMillis() }
            key(q.id, off) {
                if (off != null) Text(SeenText.back(off), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted,
                    modifier = Modifier.padding(horizontal = Space.gutter))
                EntityQuestionCard(q, onAnswer = { option, text, act, onError ->
                    if (text != null) onTyped(q)
                    scope.launch {
                        attempt { state.send(q, option, text, act) }
                            .onSuccess { reply ->
                                if (act == null) toast(Answers.sentText(reply))
                                if (act == "skip" && (reply?.get("can_undo") as? JsonPrimitive)?.booleanOrNull == true)
                                    undoable?.invoke("Skipped") { state.unskip(q) }
                                if (act == "later") toast("Off Needs you for a few days; it stays here") else state.drop(q.id)
                            }
                            .onFailure { e ->
                                onError(if (Decisions.isStale(e)) Decisions.staleText(e) else e.userText("Not saved"))
                                if (Decisions.isStale(e)) { delay(QUESTION_STALE_SHOW_MS); state.drop(q.id) }
                            }
                        state.load()
                    }
                }, onOpen = KnowledgeQuestions.target(q.link)?.let { t -> { FeatureNav.requests.tryEmit(t); Unit } }, canLater = off == null, fieldModifier = fieldModifier(q))
            }
        }
        Text("Answers are taken in shortly; what each did is in Needs you > Answered.", style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.muted, modifier = Modifier.padding(horizontal = Space.gutter, vertical = Space.sm))
    }
}
