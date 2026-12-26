package dev.outis.app.feature.skills

import dev.outis.app.core.ui.attempt
import dev.outis.app.core.network.userText
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.material3.SnackbarHostState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.border
import dev.outis.app.core.ui.components.EmptyState
import dev.outis.app.core.ui.components.OutisSnackbarHost
import androidx.activity.compose.BackHandler
import dev.outis.app.feature.shell.FeatureContext
import dev.outis.app.feature.shell.FeatureEntry

/**
 * Skills: list with search and filter chips, detail with an editor
 * and Checks / Preview / In chat / Assist / History tabs. `ctx.arg` is a skill id: its slug name
 * (src/skills/format.py:428, e.g. `"git-rebase-cleanup"`).
 */
val skillsFeature = FeatureEntry(
    key = "skills",
    label = "Skills",
    icon = SkillsIcons.Skill,
    content = { ctx -> SkillsRoot(ctx) },
)

@Composable
private fun SkillsRoot(ctx: FeatureContext) {
    val snackbar = remember { SnackbarHostState() }
    val scope = rememberCoroutineScope()
    val model = remember { SkillsModel(SkillsApi(ctx.container.api), scope, snackbar) }
    model.openFeature = ctx.openFeature
    val reviewPicked = dev.outis.app.feature.projects.rememberReviewPicked(ctx.container.api) { ctx.openFeature("projects", "$it/overview") }
    val review: @Composable () -> Unit = {
        dev.outis.app.feature.projects.ListReviewButton("skills", ctx.container.api, openProject = { ctx.openFeature("projects", "$it/overview") },
            onUpdates = { ctx.openFeature("automations", "review:skills") })
    }
    val draftArg = ctx.arg?.takeIf { it.startsWith("draft:") }?.removePrefix("draft:")
    var selected by rememberSaveable { mutableStateOf(ctx.arg?.takeIf { it.isNotBlank() && draftArg == null }) }
    var draft by remember { mutableStateOf<SkillDraft?>(null) }
    LaunchedEffect(Unit) { model.refresh() }
    dev.outis.app.core.platform.events.OnLive("skills") { model.refresh(quiet = true) }
    LaunchedEffect(draftArg) {
        val id = draftArg ?: return@LaunchedEffect
        attempt { model.api.skillDraft(id) }
            .onSuccess { d ->
                when {
                    d == null -> snackbar.showSnackbar("This draft is gone.")
                    d.status != "pending" -> snackbar.showSnackbar("This draft is already ${d.status}.")
                    else -> { draft = d; selected = d.name ?: NEW_SKILL_KEY }
                }
            }
            .onFailure { snackbar.showSnackbar(it.userText("Could not open the draft")) }
    }
    val draftFor: (String) -> SkillDraft? = { k -> draft?.takeIf { d -> k == (d.name ?: NEW_SKILL_KEY) } }

    Box(Modifier.fillMaxSize()) {
        BoxWithConstraints(Modifier.fillMaxSize()) {
            val wide = maxWidth >= 840.dp
            if (wide) {
                Row(Modifier.fillMaxSize()) {
                    Box(Modifier.width(360.dp).fillMaxHeight()) {
                        SkillListScreen(model, selected, onBack = ctx.onBack, onOpen = { selected = it }, reviewAction = review, reviewPicked = { reviewPicked("skills", it) })
                    }
                    androidx.compose.material3.VerticalDivider(thickness = dev.outis.app.core.ui.Borders.width, color = androidx.compose.material3.MaterialTheme.colorScheme.border)
                    Box(Modifier.weight(1f).fillMaxHeight()) {
                        val sel = selected
                        if (sel != null) {
                            SkillDetailScreen(model, sel, onBack = null, onGone = { selected = null }, onCreated = { selected = it }, draft = draftFor(sel), onDraftDone = { draft = null })
                        } else {
                            EmptyState("Pick a skill.", Modifier.padding(Space.xl))
                        }
                    }
                }
            } else {
                val sel = selected
                if (sel != null) {
                    BackHandler { selected = null }
                    SkillDetailScreen(model, sel, onBack = { selected = null; draft = null }, onGone = { selected = null }, onCreated = { selected = it }, draft = draftFor(sel), onDraftDone = { draft = null })
                } else {
                    SkillListScreen(model, null, onBack = ctx.onBack, onOpen = { selected = it }, reviewAction = review, reviewPicked = { reviewPicked("skills", it) })
                }
            }
        }
        OutisSnackbarHost(snackbar, Modifier.align(Alignment.BottomCenter).padding(Space.gutter))
    }
}
