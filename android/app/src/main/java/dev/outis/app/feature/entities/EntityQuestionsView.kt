package dev.outis.app.feature.entities

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import dev.outis.app.core.ui.OutisIcons
import dev.outis.app.core.ui.SheetAction
import dev.outis.app.core.ui.Space
import dev.outis.app.core.ui.components.Banner
import dev.outis.app.core.ui.components.BannerTone
import dev.outis.app.core.ui.components.CardGroup
import dev.outis.app.core.ui.components.LinkButton
import dev.outis.app.core.ui.components.ListRow
import dev.outis.app.core.ui.components.LoadingState
import dev.outis.app.core.ui.components.OutisTopBar
import dev.outis.app.core.ui.muted
import dev.outis.app.feature.today.KnowledgeQuestionCards
import dev.outis.app.feature.today.QuestionHome
import dev.outis.app.feature.today.rememberKnowledgeQuestions
import dev.outis.app.core.ui.components.OutisSnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.runtime.rememberCoroutineScope
import kotlinx.coroutines.launch

/** Questions view wording (pure; tested). */
object EntityQuestionsText {
    /** "3 values not confirmed". */
    fun unconfirmed(n: Int): String = "$n value${if (n == 1) "" else "s"} not confirmed"

    /** Questions entry badge: merge suggestions + asked questions waiting. */
    fun badge(c: EntityCounts?): Int? = c?.let { it.mergeSuggestions + it.questions }?.takeIf { it > 0 }
}

/**
 * Entities > Questions: what Outis asks about an entity (answered here), "possibly the same" pairs (Merge keeps the one picked / Not the same) and entities holding
 * values nobody confirmed (tap opens the entity, which shows Confirm / Not right per value).
 */
@Composable
internal fun EntityQuestionsScreen(vm: EntitiesViewModel, onBack: () -> Unit, onOpen: (String) -> Unit) {
    val s by vm.state.collectAsState()
    var merging by remember { mutableStateOf<EntityMergeSuggestion?>(null) }
    val asked = rememberKnowledgeQuestions(vm.raw, QuestionHome.Entities)
    val snack = remember { SnackbarHostState() }
    val scope = rememberCoroutineScope()
    LaunchedEffect(Unit) { vm.loadQuestions() }
    dev.outis.app.core.platform.events.OnLive("entities", busy = { merging != null }) { vm.loadQuestions() }
    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        topBar = { OutisTopBar("Questions", onBack = onBack) },
        snackbarHost = { OutisSnackbarHost(snack) },
    ) { pad ->
        val merge = s.mergeSuggestions
        val unconf = s.unconfirmed
        if (merge == null && unconf == null && s.questionsError == null) { LoadingState(Modifier.padding(pad)); return@Scaffold }
        Column(
            Modifier.fillMaxSize().padding(pad).verticalScroll(rememberScrollState()).padding(vertical = Space.sm),
            verticalArrangement = Arrangement.spacedBy(Space.sm),
        ) {
            KnowledgeQuestionCards(asked, showEmpty = false, toast = { t -> scope.launch { snack.showSnackbar(t) } })
            s.questionsError?.let { Banner(it, Modifier.padding(horizontal = Space.gutter), tone = BannerTone.Warn) }
            CardGroup("Possibly the same", count = merge?.size?.takeIf { it > 0 }) {
                if (merge.isNullOrEmpty()) Hint("No pairs to check.")
                merge.orEmpty().forEachIndexed { i, m ->
                    ListRow(
                        title = "${m.a.name} and ${m.b.name}",
                        subtitle = listOf(m.label, m.value).filter { it.isNotBlank() }.joinToString(": ").ifBlank { null },
                        icon = OutisIcons.GitMerge,
                        divider = i < merge!!.lastIndex,
                        trailing = {
                            Row {
                                LinkButton("Merge", onClick = { merging = m })
                                LinkButton("Not the same", onClick = { vm.notSame(m) })
                            }
                        },
                    )
                }
            }
            CardGroup("Not confirmed yet", count = unconf?.size?.takeIf { it > 0 }) {
                if (unconf.isNullOrEmpty()) Hint("Every value is confirmed.")
                unconf.orEmpty().forEachIndexed { i, u ->
                    ListRow(
                        title = u.name.ifBlank { u.id },
                        subtitle = EntityQuestionsText.unconfirmed(u.count),
                        icon = kindIcon(u.kind.orEmpty()),
                        divider = i < unconf!!.lastIndex,
                        chevron = true,
                        onClick = { onOpen(u.id) },
                    )
                }
            }
        }
    }
    merging?.let { m ->
        dev.outis.app.core.ui.ActionSheet("Merge: which one stays?", listOf(
            SheetAction("Keep ${m.a.name}", OutisIcons.GitMerge) { merging = null; vm.mergePair(m, m.a.id) },
            SheetAction("Keep ${m.b.name}", OutisIcons.GitMerge) { merging = null; vm.mergePair(m, m.b.id) },
        ), onDismiss = { merging = null })
    }
}

@Composable
private fun Hint(text: String) {
    Text(text, Modifier.padding(Space.md), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.muted)
}
