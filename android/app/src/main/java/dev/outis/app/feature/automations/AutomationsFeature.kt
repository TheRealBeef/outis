package dev.outis.app.feature.automations

import androidx.activity.compose.BackHandler
import androidx.compose.runtime.Composable
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.remember
import dev.outis.app.core.ui.WebStopgapScreen
import dev.outis.app.feature.shell.FeatureContext
import dev.outis.app.feature.shell.FeatureEntry

/**
 * Automations: scheduled agent runs (Prompt / Research / Action). Not "Tasks" (todos).
 * `ctx.arg`: an automation id opens its detail; `run:<run_id>` opens one run ([AutomationsArg]).
 */
val automationsFeature = FeatureEntry(
    key = "automations",
    label = "Automations",
    icon = AutomationsIcons.Automations,
    content = { ctx -> AutomationsRoot(ctx) },
)

/** Inner navigation of the feature (one screen at a time; system back pops). */
internal sealed interface AutoScreen {
    data object Home : AutoScreen
    data class Detail(val id: String) : AutoScreen
    /** The form: edit [id], or a new automation (blank, or [seed] from a starter / Duplicate). */
    data class Form(val id: String?, val seed: AutomationDraft? = null, val draft: DraftEdit? = null) : AutoScreen
    data class Run(val runId: String) : AutoScreen
    /** The starter gallery ("From a template"); [describe] opens on "Describe it yourself" ("With the assistant"). */
    data class Starters(val describe: Boolean) : AutoScreen
    /** "Review for updates" (web static/js/agent/reviewUpdates.js) for [type] automations / skills. */
    data class Review(val type: String) : AutoScreen
    /** A server page in the app's web view (the research Visual report). */
    data class Web(val title: String, val path: String) : AutoScreen
}

/** Web address of the Automations window (app.py:1139 `/automations`). */
internal const val AUTOMATIONS_WEB_PATH = "/automations"

/**
 * The web link that opens Automations on one automation (and run): `#automation-<id>&run=<run id>`
 * (static/js/ui/boot/lazyModules.js `openFromHash` -> automations/index.js `openAutomations(id, {runId})`).
 */
internal fun automationWebPath(automationId: String?, runId: String? = null): String {
    if (automationId.isNullOrBlank()) return AUTOMATIONS_WEB_PATH
    val enc = { s: String -> java.net.URLEncoder.encode(s, "UTF-8").replace("+", "%20") }
    return "$AUTOMATIONS_WEB_PATH#automation-${enc(automationId)}" + (runId?.takeIf { it.isNotBlank() }?.let { "&run=${enc(it)}" } ?: "")
}

@Composable
private fun AutomationsRoot(ctx: FeatureContext) {
    val api = remember { AutomationsApi(ctx.container.api) }
    val stack = remember {
        mutableStateListOf<AutoScreen>(AutoScreen.Home).apply {
            when (val a = AutomationsArg.parse(ctx.arg)) {
                is AutomationsArg.Open -> add(AutoScreen.Detail(a.automationId))
                is AutomationsArg.Run -> add(AutoScreen.Run(a.runId))
                is AutomationsArg.Review -> add(AutoScreen.Review(a.type))
                AutomationsArg.Queue, null -> Unit
            }
        }
    }
    val nav = object : AutoNav {
        override val appScope get() = ctx.container.appScope
        override fun push(s: AutoScreen) { stack.add(s) }
        override fun pop() { if (stack.size > 1) stack.removeAt(stack.lastIndex) else ctx.onBack?.invoke() }
        override fun replace(s: AutoScreen) { stack[stack.lastIndex] = s }
        override fun openChat(sessionId: String) = ctx.openChat(sessionId)
        override fun openFeature(key: String, arg: String?) = ctx.openFeature(key, arg)
        override fun openLink(href: String) {
            val known = dev.outis.app.feature.shell.Features.all.map { it.key }.toSet()
            when (val l = dev.outis.app.core.platform.DeepLinks.parse(href, known)) {
                is dev.outis.app.core.platform.DeepLink.Chat -> l.sessionId?.let(ctx.openChat) ?: ctx.openChat(null)
                is dev.outis.app.core.platform.DeepLink.Feature ->
                    if (l.key == "automations") AutomationsArg.parse(l.arg)?.let { a ->
                        when (a) {
                            is AutomationsArg.Open -> push(AutoScreen.Detail(a.automationId))
                            is AutomationsArg.Run -> push(AutoScreen.Run(a.runId))
                            is AutomationsArg.Review -> push(AutoScreen.Review(a.type))
                            AutomationsArg.Queue -> Unit
                        }
                    } else ctx.openFeature(l.key, l.arg)
                null -> Unit
            }
        }
    }
    BackHandler(enabled = stack.size > 1) { nav.pop() }
    when (val s = stack.last()) {
        AutoScreen.Home -> AutomationsHome(api, nav, ctx.onBack, queueFirst = AutomationsArg.parse(ctx.arg) == AutomationsArg.Queue)
        is AutoScreen.Detail -> AutomationDetailScreen(api, s.id, nav)
        is AutoScreen.Form -> AutomationFormScreen(api, s.id, s.seed, nav, s.draft)
        is AutoScreen.Starters -> StartersScreen(api, ctx.container, s.describe, nav)
        is AutoScreen.Run -> RunScreen(api, s.runId, nav)
        is AutoScreen.Review -> ReviewUpdatesScreen(api, ctx.container.api, s.type, nav)
        is AutoScreen.Web -> WebStopgapScreen(ctx.container, s.path, s.title) { nav.pop() }
    }
}

internal interface AutoNav {
    /** Work that outlives the screen (an Activity delete after its Undo window). */
    val appScope: kotlinx.coroutines.CoroutineScope
    fun push(s: AutoScreen)
    fun pop()
    fun replace(s: AutoScreen)
    fun openChat(sessionId: String)
    fun openFeature(key: String, arg: String?)
    /** Opens a web hash link of a change (`#todo-<id>`, `#open=notes&note=...`) natively. */
    fun openLink(href: String)
}
