package dev.outis.app.feature.chat.composer

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import dev.outis.app.core.network.PlanState
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.DangerButton
import dev.outis.app.core.ui.components.GhostButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.OutisSheet
import dev.outis.app.core.ui.components.PrimaryButton
import dev.outis.app.feature.chat.GoalView

val PlanState.icon: ImageVector get() = when (this) {
    PlanState.AUTO -> OutisIcons.Sparkles
    PlanState.ASK -> OutisIcons.MessageSquare
    PlanState.PLAN -> OutisIcons.ListChecks
    PlanState.GOAL -> OutisIcons.Target
    PlanState.RESEARCH -> OutisIcons.Search
}

private val APPROVALS = listOf("ask" to "Ask me first", "auto" to "Auto-review")

/** "What should this chat do?" (web static/js/agent/chatType.js); while a goal runs, only that goal. */
@Composable
internal fun ChatTypeSheet(
    s: ComposerState,
    goal: GoalView?,
    helpers: Int,
    onPick: (PlanState, String?) -> Unit,
    onGoal: (String) -> Unit,
    onDismiss: () -> Unit,
) {
    if (s.chatType.running) { GoalSheet(goal, helpers, onGoal, onDismiss); return }
    OutisSheet(onDismiss = onDismiss, title = "What should this chat do?") {
        CardGroup(null, footer = if (s.planLocked && !dev.outis.app.feature.chat.list.IncognitoChats.contains(s.sessionId)) "${s.persona?.name} always plans first" else null) {
            val types = PlanRules.types(s.privileges.research)
            val nobody = dev.outis.app.feature.chat.list.IncognitoChats.contains(s.sessionId)
            types.forEach { t ->
                val no = if (nobody) PlanRules.privateRefusal(t) else null
                val on = t == if (nobody) PlanState.AUTO else s.planState
                val plan = on && t == PlanState.PLAN
                ListRow(
                    t.label,
                    subtitle = no ?: t.about,
                    icon = t.icon,
                    selected = on,
                    enabled = no == null && (nobody || !s.planLocked || t == PlanState.PLAN),
                    divider = t != types.last() && !plan,
                    trailing = { Picked(on) },
                    onClick = { onPick(t, null); if (t != PlanState.PLAN || plan) onDismiss() },
                )
                if (plan) Row(Modifier.padding(horizontal = Space.gutter).padding(bottom = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                    APPROVALS.forEach { (key, label) ->
                        if (s.chatType.approval == key) PrimaryButton(label, small = true, onClick = { onPick(PlanState.PLAN, key) })
                        else GhostButton(label, small = true, onClick = { onPick(PlanState.PLAN, key) })
                    }
                }
            }
        }
    }
}

@Composable
private fun GoalSheet(goal: GoalView?, helpers: Int, onGoal: (String) -> Unit, onDismiss: () -> Unit) {
    OutisSheet(onDismiss = onDismiss, title = "Working on a goal", icon = OutisIcons.Target) {
        CardGroup(null) {
            val meta = listOfNotNull(
                goal?.turns?.takeIf { it > 0 }?.let { "Turn $it" },
                helpers.takeIf { it > 0 }?.let { "$it helper${if (it == 1) "" else "s"} at work" },
                "Paused".takeIf { goal?.paused == true },
            ).joinToString(" \u00b7 ")
            ListRow(goal?.text?.takeIf { it.isNotBlank() } ?: "Goal", subtitle = meta.ifEmpty { null })
            Row(Modifier.padding(horizontal = Space.gutter).padding(bottom = Space.sm), horizontalArrangement = Arrangement.spacedBy(Space.sm)) {
                if (goal?.paused == true) PrimaryButton("Continue", small = true, onClick = { onGoal("resume"); onDismiss() })
                else GhostButton("Pause", small = true, icon = OutisIcons.Pause, onClick = { onGoal("pause"); onDismiss() })
                DangerButton("Stop", small = true, icon = OutisIcons.Stop, onClick = { onGoal("stop"); onDismiss() })
            }
        }
        CardGroup("Next message") {
            ListRow("Steer the goal", subtitle = "The agent reads it and goes on", icon = OutisIcons.MessageSquare, selected = true, trailing = { Picked(true) }, onClick = onDismiss)
        }
    }
}
