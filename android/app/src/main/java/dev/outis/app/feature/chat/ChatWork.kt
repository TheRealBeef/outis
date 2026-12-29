package dev.outis.app.feature.chat

import androidx.compose.runtime.Composable
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.ui.Modifier
import dev.outis.app.core.network.a
import dev.outis.app.core.network.b
import dev.outis.app.core.network.i
import dev.outis.app.core.network.o
import dev.outis.app.core.network.obj
import dev.outis.app.core.network.s
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.feature.chat.cards.HELPER_LIVE
import dev.outis.app.feature.status.StatusRecord
import dev.outis.app.feature.status.StatusText
import kotlinx.serialization.json.JsonObject

/** What holds a chat's own work, in the server's words (src/agent/autonomy.py `pause_view`). */
data class ChatPause(val kind: String, val head: String, val detail: String) {
    /** The user's own pause: the Goal chip and tab show it. */
    val byUser: Boolean get() = kind == "goal"
}

/** What goes on in a chat beside its answer, from the autonomy snapshot (web chat/autonomy.js `tabState`, `_bgWords`). */
data class ChatWork(
    val pause: ChatPause? = null,
    /** Helper id -> status. */
    val helpers: Map<String, String> = emptyMap(),
    /** Under an ended answer: "2 helpers running", "Paused after a restart", "Goal: continues by itself"; "" = nothing. */
    val words: String = "",
    /** An active goal carries the plan on between its turns; [goalAsks]: it waits for an answer. */
    val goalRuns: Boolean = false,
    val goalAsks: Boolean = false,
) {
    val helpersWork: Boolean get() = helpers.values.any { it in WORKING }

    companion object {
        private val WORKING = setOf("queued", "running", "waiting")

        fun from(snap: JsonObject?): ChatWork {
            snap ?: return ChatWork()
            val helpers = snap.a("helpers").mapNotNull { it.obj() }.associate { it.s("id").orEmpty() to it.s("status").orEmpty() }
            val pause = snap.o("pause")?.let { p ->
                val waits = (snap.a("wakeups") + snap.a("paused_wakeups")).count { it.obj().s("origin") != "goal" }
                ChatPause(p.s("kind").orEmpty(), p.s("head") ?: "Paused", listOfNotNull(
                    p.i("count")?.takeIf { it > 0 }?.let { "$it runs without you" },
                    p.s("detail")?.takeIf { it.isNotBlank() },
                    waits.takeIf { it > 0 && p.s("kind") != "goal" }?.let { "$it continuation${if (it == 1) "" else "s"} on hold" },
                ).joinToString(" · "))
            }
            val goal = snap.o("goal")?.takeIf { it.s("status") == "active" }
            return ChatWork(pause, helpers, pause?.head ?: words(snap, helpers.values.filter { it in HELPER_LIVE }),
                goalRuns = goal != null, goalAsks = goal.o("wait") != null)
        }

        private fun words(snap: JsonObject, live: List<String>): String {
            val held = live.count { it == "paused" }
            val asks = live.count { it == "waiting" }
            fun some(n: Int, word: String) = if (n > 0) "$n helper${if (n == 1) "" else "s"} $word" else null
            val goal = snap.o("goal")?.takeIf { live.isEmpty() && it.s("status") == "active" }
                ?.let { StatusText.find(StatusRecord.list(snap["statuses"]), "goal", it.s("id"))?.text() ?: "Continues by itself" }
            return listOfNotNull(some(live.size - held - asks, "running"), some(asks, "waiting for you"), some(held, "paused"),
                goal?.let { "Goal: " + it.replaceFirstChar(Char::lowercase) }).joinToString(" · ")
        }
    }
}

val LocalChatWork = compositionLocalOf { ChatWork() }

/** Why the chat's own work stands still, with Continue; one for the chat, its Plan and its Background tab. */
@Composable
fun PauseBanner(pause: ChatPause?, modifier: Modifier = Modifier, onContinue: () -> Unit) {
    if (pause == null || pause.byUser) return
    Banner(pause.detail.ifBlank { "Continue goes on where it was; or write what to do instead." }, modifier = modifier, title = pause.head,
        tone = BannerTone.Warn, actionLabel = CONTINUE, onAction = onContinue)
}

const val CONTINUE = "Continue"
const val GOES_ON = "The chat goes on with its work"
const val NOT_CONTINUED = "Not continued"
